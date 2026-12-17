"""Printing a big set: which plates are off the printer, what is left, and the pieces that failed.

What counts is how many pieces of each part (in each color) have come off the printer good, so a rebuild that
packs the plates differently keeps what you have printed. Which plates you checked is kept too, with the layout
they were checked on; after a rebuild the plates are checked again from the pieces, first plate first.

``share`` deals the plates still to print between several printers, so a big set finishes sooner.

A piece that came out wrong is taken off the count and put on a reprint list; ``reprint`` writes
``reprint.3mf`` in the build's folder with just those pieces (one color to a plate), and ``reprinted``
counts them in. Kept in ``~/.cxscale/progress/<set>/<scale>-<clearance>.json``.
"""

from __future__ import annotations

import hashlib
import json
import math
import zipfile
from pathlib import Path
from typing import cast

import trimesh
from pydantic import BaseModel, field_validator

from cxscale.core import settings as settings_mod
from cxscale.core.paths import home
from cxscale.core.scale import label
from cxscale.core.tolerance import Tolerance
from cxscale.outputs import estimate
from cxscale.outputs.threemf import Filament, Plate, mesh_block, part_file
from cxscale.sets import colors
from cxscale.sets.buildinfo import BuiltPart, PlateInfo, SetBuild, out_folder

REPRINT_FILE = "reprint.3mf"


class NotBuilt(LookupError):
    """No build of the set at that scale and clearance. ``command`` builds it."""

    def __init__(self, message: str, command: str = "") -> None:
        super().__init__(message)
        self.command = command


class Tracked(BaseModel):
    printed: dict[str, int] = {}        # "part|color" -> good pieces off the printer
    failed: dict[str, int] = {}         # "part|color" -> pieces to print again
    plates_done: list[int] = []         # plate numbers checked ...
    layout: str = ""                    # ... on this layout of the plates

    @field_validator("printed", "failed")
    @classmethod
    def _renamed(cls, v: dict[str, int]) -> dict[str, int]:
        """Pieces tracked before colors were spelled the American way ("3001|light-bluish-grey") under today's
        names, so they still match the plates."""
        out: dict[str, int] = {}
        for k, n in v.items():
            part, bar, rest = k.partition("|")
            color, bar2, piece = rest.partition("|")
            k = f"{part}{bar}{colors.renamed(color)}{bar2}{piece}"
            out[k] = out.get(k, 0) + n
        return out


class PlateState(BaseModel):
    number: int
    color: str
    pieces: int
    done: bool
    file: str
    file_plate: int
    parts: list[dict]                   # id, name, copies, piece, and its color on a plate of several
    colors: list[str] = []              # every color on it, when it has more than one (plates by step)
    steps: list[int] = []               # plates by step: the building steps it is for (1 is the first)
    step_labels: list[str] = []         # ... and what those steps are called ("Minifigure 1", "7")
    by_object: bool = False             # printed one piece at a time
    material: str = "PLA"               # "TPU": cloth parts, from a TPU spool


class ProgressView(BaseModel):
    set_id: str
    scale: float
    scale_label: str
    clearance: str
    plates: list[PlateState]
    plates_left: int
    pieces_printed: int
    pieces_on_plates: int
    pieces_left: int
    filament_g_left: float
    colors_left: list[dict]             # color, hex, grams, pieces, plates: what is still to print, by filament
    hours_left: float
    cost_left: float | None = None      # what the filament left costs, when a spool price is given
    currency: str = ""
    failed: list[dict]                  # id, name, color, count
    reprint_file: str | None = None     # when it is there for the pieces now on the list
    too_big: list[dict]                 # id, name, color, count, file: pieces with only their own file


def _stock(c: dict, st: settings_mod.Settings) -> dict:
    """What you have of a color (``filament_on_hand``), how much you are short, and the spools that makes:
    ``on_hand`` None when you don't keep count of that color."""
    have = st.filament_on_hand.get(c["color"]) if c.get("material", "PLA") == "PLA" else None   # (PLA is counted)
    if have is None:
        return {"on_hand": None, "short_g": 0.0, "spools_to_buy": 0}
    short = max(0.0, c["grams"] - have)
    return {"on_hand": round(have, 1), "short_g": round(short, 1), "spools_to_buy": math.ceil(short / st.spool_g) if short else 0}


def _key(part_id: str, color: str, piece: str = "") -> str:
    """"part|color", or "part|color|piece 2 of 3" for one piece of a part cut to fit the bed (or its "pin")."""
    return f"{part_id}|{color}" + (f"|{piece}" if piece else "")


def _whole(k: str) -> str:
    """The part a key is of: the key itself, or the part a piece was cut from."""
    return "|".join(k.split("|")[:2])


def _piece(k: str) -> str:
    return k.split("|")[2] if k.count("|") >= 2 else ""


def _share(k: str, part: BuiltPart) -> float:
    """How much of the whole part one of these is: 1, what "piece 1 of 3" is of it, nothing for a pin (it is tiny)."""
    piece = _piece(k)
    if not piece:
        return 1.0
    if piece == "pin":
        return 0.0
    try:
        _, n, _, of = piece.split(" ")
        if len(part.piece_shares) == int(of):
            return part.piece_shares[int(n) - 1]
        return 1.0 / int(of)                # (a build from before the pieces' sizes were kept: even ones)
    except (IndexError, ValueError):
        return 1.0


def _file(set_id: str, scale: float, tol: Tolerance) -> Path:
    return home() / "progress" / set_id / f"{label(scale)}-{tol.value}.json"


def build_of(set_id: str, scale: float, tol: Tolerance) -> SetBuild:
    """The last build of the set at this scale and clearance, from its manifest."""
    path = out_folder(set_id, scale, tol) / "manifest.json"
    try:
        return SetBuild.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise NotBuilt(f"{set_id} isn't built at {label(scale)} {tol.value} yet: build it first",
                       f"cxscale build {set_id} --scale {scale:g} --clearance {tol.value}") from None


def _layout(b: SetBuild) -> str:
    plan = [(p.number, p.color, [(x.id, x.copies) for x in p.parts]) for p in b.plates]
    return hashlib.sha1(json.dumps(plan).encode()).hexdigest()[:16]


def _read(set_id: str, scale: float, tol: Tolerance) -> Tracked:
    try:
        return Tracked.model_validate_json(_file(set_id, scale, tol).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Tracked()


def _write(set_id: str, scale: float, tol: Tolerance, t: Tracked) -> None:
    path = _file(set_id, scale, tol)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(t.model_dump_json(indent=1), encoding="utf-8")


def _needs(b: SetBuild) -> dict[int, dict[str, int]]:
    """Plate number -> part|color -> copies on it."""
    out: dict[int, dict[str, int]] = {}
    for p in b.plates:
        mine = out.setdefault(p.number, {})
        for x in p.parts:
            k = _key(x.id, x.color or p.color, x.piece)
            mine[k] = mine.get(k, 0) + x.copies
    return out


def _on_each(b: SetBuild) -> dict[str, int]:
    """part|color -> copies on all the plates."""
    out: dict[str, int] = {}
    for needs in _needs(b).values():
        for k, n in needs.items():
            out[k] = out.get(k, 0) + n
    return out


def _load(set_id: str, scale: float, tol: Tolerance) -> tuple[SetBuild, Tracked]:
    """The build and what is tracked for it, made to agree: a part the build no longer has is dropped, and no
    part counts more pieces off the printer (good or failed) than the plates hold."""
    b = build_of(set_id, scale, tol)
    t = _read(set_id, scale, tol)
    on = _on_each(b)
    printed = {k: min(n, on[k]) for k, n in t.printed.items() if k in on and n > 0}
    failed = {k: min(n, on[k] - printed.get(k, 0)) for k, n in t.failed.items() if k in on}
    t.printed, t.failed = printed, {k: n for k, n in failed.items() if n > 0}
    return b, t


def _done_plates(b: SetBuild, t: Tracked) -> set[int]:
    """The checked plates; on a new layout, the plates the pieces off the printer cover, first plate first."""
    numbers = {p.number for p in b.plates}
    if t.layout == _layout(b):
        return set(t.plates_done) & numbers
    left = {k: t.printed.get(k, 0) + t.failed.get(k, 0) for k in {*t.printed, *t.failed}}
    done = set()
    for number, needs in sorted(_needs(b).items()):
        if all(left.get(k, 0) >= n for k, n in needs.items()):
            for k, n in needs.items():
                left[k] -= n
            done.add(number)
    return done


def printing(set_id: str) -> dict | None:
    """The set's print under way, for the list of sets: the tracker touched last that has plates checked, as
    ``{"scale", "scale_label", "clearance", "done", "total"}`` (plates); None when nothing is checked."""
    folder = home() / "progress" / set_id
    try:
        kept = sorted(folder.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True)
    except OSError:
        return None
    for f in kept:
        name, _, clearance = f.stem.rpartition("-")
        try:
            scale, tol = float(name.removesuffix("x")), Tolerance(clearance)
            b, t = _load(set_id, scale, tol)
        except (ValueError, NotBuilt, OSError):
            continue
        done = len(_done_plates(b, t))
        if done and b.plates:
            return {"scale": scale, "scale_label": label(scale), "clearance": tol.value, "done": done, "total": len(b.plates)}
    return None


def printed_copies(set_id: str, scale: float, tol: Tolerance) -> tuple[dict[tuple[str, str], int], bool]:
    """(part, color) -> whole copies come off the printer good (a part cut to fit the bed: the copies of which
    every piece has come off), and whether anything is checked at all. Raises ``NotBuilt``."""
    b, t = _load(set_id, scale, tol)
    on = _on_each(b)
    out: dict[tuple[str, str], int] = {}
    for whole in {_whole(k) for k in on}:
        cut = [k for k in on if _whole(k) == whole and _piece(k) and _piece(k) != "pin"]
        n = min((t.printed.get(k, 0) for k in cut), default=0) if cut else t.printed.get(whole, 0)
        if n > 0:
            part, color = whole.split("|")
            out[(part, color)] = n
    return out, bool(t.printed or t.plates_done)


def view(set_id: str, scale: float, tol: Tolerance) -> ProgressView:
    b, t = _load(set_id, scale, tol)
    done = _done_plates(b, t)
    each = {_key(p.id, p.color): p for p in b.parts}
    names = {k: p.name for k, p in each.items()}
    names.update({k: f"{each[_whole(k)].name} ({_piece(k)})" for k in _on_each(b) if _piece(k) and _whole(k) in each})
    on_plates = sum(p.pieces for p in b.plates)
    on_each = _on_each(b)
    # what is left of each part is what the plates hold less the good pieces; a failed one is among those left
    left_pieces = {k: n - t.printed.get(k, 0) for k, n in on_each.items() if n > t.printed.get(k, 0)}
    grams = sum(each[_whole(k)].grams_each * _share(k, each[_whole(k)]) * n for k, n in left_pieces.items() if _whole(k) in each)
    minutes = sum(each[_whole(k)].minutes_each * _share(k, each[_whole(k)]) * n for k, n in left_pieces.items() if _whole(k) in each)
    reprint = out_folder(set_id, scale, tol) / REPRINT_FILE
    plates = [PlateState(number=p.number, color=p.color, pieces=p.pieces, done=p.number in done, file=p.file,
                         file_plate=p.file_plate,
                         parts=[{"id": x.id, "name": x.name, "copies": x.copies, "piece": x.piece, "color": x.color}
                                for x in p.parts],
                         colors=p.colors, steps=p.steps,
                         step_labels=getattr(p, "step_labels", None) or [], by_object=p.by_object, material=p.material)
              for p in b.plates]
    by_color: dict[tuple[str, str], dict] = {}          # each spool: a color, in PLA or (cloth) TPU
    for k, n in left_pieces.items():
        if _whole(k) in each:
            part = each[_whole(k)]
            c = by_color.setdefault((part.color, part.material), {
                "color": part.color, "material": part.material, "hex": colors.hex_of(part.color),
                "grams": 0.0, "pieces": 0, "plates": 0})
            c["grams"] += part.grams_each * _share(k, part) * n
            c["pieces"] += n
    for p, info in zip(plates, b.plates, strict=True):
        for col in info.all_colors:
            if not p.done and (col, info.material) in by_color:
                by_color[col, info.material]["plates"] += 1
    st = settings_mod.load()
    colors_left = [{**c, "grams": round(c["grams"], 1), "cost": estimate.cost(c["grams"], st), **_stock(c, st)}
                   for c in sorted(by_color.values(), key=lambda c: -c["grams"])]
    return ProgressView(
        set_id=set_id, scale=scale, scale_label=label(scale), clearance=tol.value, plates=plates,
        plates_left=sum(not p.done for p in plates),
        pieces_printed=sum(t.printed.values()),
        pieces_on_plates=on_plates, pieces_left=sum(left_pieces.values()),
        filament_g_left=round(grams, 1), colors_left=colors_left, hours_left=round(minutes / 60.0, 1),
        cost_left=estimate.cost(grams, st), currency=st.currency,
        failed=[{"id": k.split("|")[0], "color": k.split("|")[1], "piece": _piece(k), "name": names.get(k, ""),
                 "count": n}
                for k, n in sorted(t.failed.items())],
        reprint_file=str(reprint) if t.failed and reprint.is_file() else None,
        too_big=[{"id": p.id, "name": p.name, "color": p.color, "count": p.too_big, "file": p.file_3mf}
                 for p in b.parts if p.too_big])


def check_off(set_id: str, scale: float, tol: Tolerance, number: int, done: bool = True) -> ProgressView:
    """Plate ``number`` came off the printer (or, with ``done`` False, didn't after all)."""
    b, t = _load(set_id, scale, tol)
    needs = _needs(b)
    if number not in needs:
        raise ValueError(f"there is no plate {number}: the build has {len(needs)}")
    checked = _done_plates(b, t)
    on = _on_each(b)
    if (number in checked) != done:
        for k, n in needs[number].items():
            if done:
                t.printed[k] = min(on[k] - t.failed.get(k, 0), t.printed.get(k, 0) + n)
            else:               # the plate's pieces, good or failed, are not off the printer after all
                good = min(t.printed.get(k, 0), n)
                t.printed[k] = t.printed.get(k, 0) - good
                t.failed[k] = t.failed.get(k, 0) - min(t.failed.get(k, 0), n - good)
        t.failed = {k: n for k, n in t.failed.items() if n > 0}
        checked = checked | {number} if done else checked - {number}
    t.plates_done, t.layout = sorted(checked), _layout(b)
    _write(set_id, scale, tol, t)
    return view(set_id, scale, tol)


def fail(set_id: str, scale: float, tol: Tolerance, part_id: str, color: str, count: int = 1,
         piece: str = "") -> ProgressView:
    """``count`` pieces of a part that came off the printer came out wrong: off the count, onto the reprint list.
    ``piece`` is one piece of a part cut to fit the bed ("piece 2 of 3", "pin")."""
    b, t = _load(set_id, scale, tol)
    if count < 1:
        raise ValueError("count at least one piece")
    k = _key(part_id, colors.normalize(color), piece)
    if not any(_key(p.id, p.color) == k for p in b.parts) and k not in _on_each(b):
        raise ValueError(f"the set has no {part_id}{' ' + piece if piece else ''} in {color}")
    if t.printed.get(k, 0) < count:
        have = t.printed.get(k, 0)
        raise ValueError(f"only {have} of {part_id} in {color} have been printed (checked off), so {count} can't have "
                         "failed" if have else f"no {part_id} in {color} is checked off yet: check its plate first")
    t.printed[k] -= count
    t.failed[k] = t.failed.get(k, 0) + count
    t.layout = t.layout or _layout(b)
    _write(set_id, scale, tol, t)
    return view(set_id, scale, tol)


def _painted(path: Path) -> bool:
    """Does a part's 3MF carry a print (Bambu paint)? Reading it back would lose that."""
    try:
        with zipfile.ZipFile(path) as z:
            return any(b"paint_color" in z.read(n) for n in z.namelist() if n.endswith(".model"))
    except (OSError, zipfile.BadZipFile):
        return False


def reprint(set_id: str, scale: float, tol: Tolerance) -> tuple[Path | None, list[str]]:
    """Write ``reprint.3mf``: every piece on the reprint list, on plates of one color each. A printed part
    (with its print painted on) keeps its own file instead, which the second value lists, ``"2 x red/....3mf"``."""
    b, t = _load(set_id, scale, tol)        # (a part the build no longer has is off the list)
    if not t.failed:
        raise ValueError("nothing is on the reprint list")
    out = out_folder(set_id, scale, tol)
    each = {_key(p.id, p.color): p for p in b.parts}
    keys, own = [], []
    for k in sorted(t.failed, key=lambda k: (k.split("|")[1], k)):
        part = each[_whole(k)]
        if _piece(k):                   # a piece of a part cut to fit the bed: from the file of its pieces
            own.append(f"{t.failed[k]} x {part.id} {_piece(k)} from {part.pieces_file}")
            continue
        if not part.file_3mf:
            raise ValueError(f"{part.id} has no file to print")
        if _painted(out / part.file_3mf):
            own.append(f"{t.failed[k]} x {part.file_3mf}")
        else:
            keys.append(k)
    path = out / REPRINT_FILE
    n = 0
    while n == 0 or part_file(path, n).is_file():      # the last reprint, and its parts if it was in several
        part_file(path, n).unlink(missing_ok=True)
        n += 1
    if not keys:
        return None, own
    fils = [Filament(c, colors.hex_of(c), m) for c, m in dict.fromkeys((each[k].color, each[k].material) for k in keys)]
    with Plate(path, f"{b.set_name}: reprint", fils, {"Scale": b.scale_label, "Clearance": b.clearance,
                                                       "SetId": b.set_id}, gap_mm=b.plate_gap_mm,
                                                       bed_mm=b.bed_mm) as plate:
        for k in keys:
            part = each[k]
            assert part.file_3mf
            mesh = cast(trimesh.Trimesh, trimesh.load(out / part.file_3mf, force="mesh"))   # stood as the build stood it
            slot = next(i for i, f in enumerate(fils, start=1) if f.name == part.color and f.material == part.material)
            tpu = " (TPU)" if part.material == "TPU" else ""
            plate.add(mesh_block(mesh), f"{part.id} {part.name}{tpu}", slot, slot - 1, t.failed[k])
    return path, own


def reprinted(set_id: str, scale: float, tol: Tolerance) -> ProgressView:
    """The reprint came off the printer: its pieces count as printed."""
    _, t = _load(set_id, scale, tol)
    for k, n in t.failed.items():
        t.printed[k] = t.printed.get(k, 0) + n
    t.failed = {}
    _write(set_id, scale, tol, t)
    (out_folder(set_id, scale, tol) / REPRINT_FILE).unlink(missing_ok=True)
    return view(set_id, scale, tol)


def reset(set_id: str, scale: float, tol: Tolerance) -> None:
    _file(set_id, scale, tol).unlink(missing_ok=True)
    (out_folder(set_id, scale, tol) / REPRINT_FILE).unlink(missing_ok=True)


# -- sharing the plates between printers -------------------------------------------------------------------------
SWAP_MINUTES = 10.0     # a spool change, roughly: a printer is given a color it already has unless that costs more


class SharedPlate(BaseModel):
    number: int
    color: str
    file: str
    file_plate: int
    pieces: int
    hours: float


class PrinterShare(BaseModel):
    name: str
    plates: list[SharedPlate]
    hours: float
    grams: float
    colors: list[str]                   # the spools it needs, most used first ("black TPU" for a TPU one)


class ShareView(BaseModel):
    set_id: str
    scale_label: str
    clearance: str
    printers: list[PrinterShare]
    hours: float                        # when the last printer is done
    hours_alone: float                  # ... and on the printer the set was built for, by itself
    left_out: list[str]                 # printers that can't take these plates, and why


def _spool(p: PlateInfo) -> str:
    """The spool a plate prints from: its color, and "black TPU" for a TPU plate (cloth parts)."""
    return p.color + (" TPU" if p.material == "TPU" else "")


def _plate_minutes(b: SetBuild) -> dict[int, tuple[float, float]]:
    """Plate number -> (minutes, grams) to print it, from its parts' estimates and the printer's start."""
    each = {_key(p.id, p.color): p for p in b.parts}
    st = settings_mod.load()
    out = {}
    for number, needs in _needs(b).items():
        parts = [(each[_whole(k)], _share(k, each[_whole(k)]) * n) for k, n in needs.items() if _whole(k) in each]
        out[number] = (estimate.plate_minutes(sum(p.minutes_each * f for p, f in parts), 1, st),
                       sum(p.grams_each * f for p, f in parts))
    return out


def _takes(bed: tuple[float, float, float], packed: tuple[float, float, float]) -> bool:
    """Can a printer with this bed print plates packed for the ``packed`` bed? (Turned a quarter if need be.)"""
    return all(a >= b - 1e-6 for a, b in zip(sorted(bed[:2]), sorted(packed[:2]), strict=True)) \
        and bed[2] >= packed[2] - 1e-6


def _loads(where: dict[int, int], todo: list[PlateInfo], cost: dict[int, tuple[float, float]],
           speed: list[float]) -> list[float]:
    """Minutes each printer is busy: its plates at its speed, and a spool change for each color after its first."""
    busy = [0.0] * len(speed)
    spools: list[set[str]] = [set() for _ in speed]
    for p in todo:
        i = where[p.number]
        busy[i] += cost[p.number][0] * speed[i]
        spools[i].add(p.color)
    return [m + SWAP_MINUTES * max(0, len(c) - 1) for m, c in zip(busy, spools, strict=True)]


def _spools(where: dict[int, int], todo: list[PlateInfo]) -> int:
    return len({(where[p.number], p.color) for p in todo})


def _deal_by_plate(todo: list[PlateInfo], cost: dict[int, tuple[float, float]], speed: list[float]) -> dict[int, int]:
    """Longest plate first, each to the printer that would be done with it soonest (its color loaded counts)."""
    finish = [0.0] * len(speed)
    loaded: list[set[str]] = [set() for _ in speed]
    where = {}
    for p in sorted(todo, key=lambda p: (-cost[p.number][0], p.number)):
        m = cost[p.number][0]
        i = min(range(len(speed)), key=lambda i: (
            finish[i] + m * speed[i] + (0.0 if p.color in loaded[i] or not loaded[i] else SWAP_MINUTES), i))
        finish[i] += m * speed[i] + (0.0 if p.color in loaded[i] or not loaded[i] else SWAP_MINUTES)
        loaded[i].add(p.color)
        where[p.number] = i
    return where


def _deal_by_color(todo: list[PlateInfo], cost: dict[int, tuple[float, float]], speed: list[float]) -> dict[int, int]:
    """Whole colors to printers, biggest first, then plates moved off the busiest printer while that helps."""
    groups: dict[str, list[PlateInfo]] = {}
    for p in todo:
        groups.setdefault(p.color, []).append(p)
    total = {c: sum(cost[p.number][0] for p in ps) for c, ps in groups.items()}
    finish = [0.0] * len(speed)
    where: dict[int, int] = {}
    for c in sorted(groups, key=lambda c: (-total[c], c)):
        i = min(range(len(speed)), key=lambda i: (finish[i] + total[c] * speed[i]
                                                  + (SWAP_MINUTES if finish[i] else 0.0), i))
        finish[i] += total[c] * speed[i] + (SWAP_MINUTES if finish[i] else 0.0)
        for p in groups[c]:
            where[p.number] = i
    if len(speed) == 1:
        return where
    # then even them out: the move off the busiest printer that brings the later of the two soonest
    count: list[dict[str, int]] = [{} for _ in speed]
    for p in todo:
        count[where[p.number]][p.color] = count[where[p.number]].get(p.color, 0) + 1
    load = _loads(where, todo, cost, speed)
    for _ in range(4 * len(todo)):
        hi = max(range(len(speed)), key=lambda i: load[i])
        best: tuple[float, int, PlateInfo] | None = None
        for p in todo:
            if where[p.number] != hi:
                continue
            m = cost[p.number][0]
            off = load[hi] - m * speed[hi] - (SWAP_MINUTES if count[hi][p.color] == 1 and len(count[hi]) > 1 else 0.0)
            for j in range(len(speed)):
                if j == hi:
                    continue
                on = load[j] + m * speed[j] + (SWAP_MINUTES if count[j] and p.color not in count[j] else 0.0)
                worst = max(off, on)
                if worst < load[hi] - 1e-6 and (best is None or worst < best[0]):
                    best = (worst, j, p)
        if best is None:
            break
        _, j, p = best
        count[hi][p.color] -= 1
        if not count[hi][p.color]:
            del count[hi][p.color]
        count[j][p.color] = count[j].get(p.color, 0) + 1
        where[p.number] = j
        load = _loads(where, todo, cost, speed)
    return where


def share(set_id: str, scale: float, tol: Tolerance, printers: list[str] | None = None,
          count: int | None = None) -> ShareView:
    """Deal the plates not yet printed between printers so the last one finishes as soon as it can.

    ``printers`` names printers kept in the settings (each at its own speed; a printer whose bed is smaller than the
    one the plates were packed for is left out). ``count`` instead shares them between that many printers like the
    one in use. Each color goes whole to one printer where that keeps them even, and plates are then moved from
    the busiest printer to the others while that brings the end sooner; each spool after a printer's first counts
    as ``SWAP_MINUTES``. Dealing plate by plate, longest first, is tried too, and the sooner of the two is kept."""
    b, t = _load(set_id, scale, tol)
    st = settings_mod.load()
    base_flow = b.flow_mm3_per_s or st.flow_mm3_per_s
    left_out: list[str] = []
    if printers:
        known = {**st.printers, **({st.printer: st.current_printer()} if st.printer else {})}
        machines = []
        for name in dict.fromkeys(n.strip() for n in printers if n.strip()):
            if name not in known:
                raise ValueError(f"no printer {name!r}: add it under Printer first")
            pr = known[name]
            if not _takes(pr.bed_mm, b.bed_mm):
                w, d, h = (f"{v:g}" for v in pr.bed_mm)
                left_out.append(f"{name}: its bed ({w} x {d} x {h} mm) is smaller than the one the plates were "
                                "packed for")
                continue
            machines.append((name, base_flow / pr.flow_mm3_per_s))
    else:
        n = count or 1
        if not 1 <= n <= 50:
            raise ValueError("share between 1 and 50 printers")
        name = st.printer or "Printer"
        machines = [(f"{name} {i + 1}" if n > 1 else name, 1.0) for i in range(n)]
    if not machines:
        raise ValueError("none of those printers can take these plates")
    done = _done_plates(b, t)
    cost = _plate_minutes(b)
    # dealt by spool: a TPU plate's color is a spool of its own ("black TPU"), not the PLA of that color
    plain = {p.number: p for p in b.plates}
    todo = [p.model_copy(update={"color": _spool(p)}) for p in b.plates if p.number not in done]
    speed = [m[1] for m in machines]
    by_color = _deal_by_color(todo, cost, speed)
    by_plate = _deal_by_plate(todo, cost, speed)
    where = min((by_color, by_plate), key=lambda w: (max(_loads(w, todo, cost, speed)), _spools(w, todo)))
    finish = _loads(where, todo, cost, speed)
    given: list[list[tuple[SharedPlate, float]]] = [[] for _ in machines]
    for p in todo:
        i = where[p.number]
        minutes, grams = cost[p.number]
        given[i].append((SharedPlate(number=p.number, color=plain[p.number].color, file=p.file,
                                     file_plate=p.file_plate, pieces=p.pieces,
                                     hours=round(minutes * speed[i] / 60.0, 2)), grams))
    shares = []
    for (name, _), mine, f in zip(machines, given, finish, strict=True):
        grams_by: dict[str, float] = {}
        for sp, g in mine:
            grams_by[_spool(plain[sp.number])] = grams_by.get(_spool(plain[sp.number]), 0.0) + g
        order = sorted(grams_by, key=lambda c: -grams_by[c])
        plates = sorted((sp for sp, _ in mine), key=lambda sp: (order.index(_spool(plain[sp.number])), sp.number))
        shares.append(PrinterShare(name=name, plates=plates, hours=round(f / 60.0, 1),
                                   grams=round(sum(grams_by.values()), 1), colors=order))
    alone = sum(cost[p.number][0] for p in todo)
    return ShareView(set_id=set_id, scale_label=label(scale), clearance=tol.value, printers=shares,
                     hours=round(max(finish) / 60.0, 1), hours_alone=round(alone / 60.0, 1), left_out=left_out)
