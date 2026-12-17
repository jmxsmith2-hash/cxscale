"""Each part of a set made ready for its files: stood the way it prints best, painted, cut to fit the bed (with pins),
its mesh kept beside it for the next build, and written into a part file or onto plates."""

from __future__ import annotations

import functools
import hashlib
import json
import os
import shutil
from collections.abc import Callable, Sequence
from concurrent.futures import Future
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np
import trimesh

from cxscale.core.scale import mm_per_ldu
from cxscale.core.settings import Settings
from cxscale.library import orient, overhang
from cxscale.library.build import STAND, PartBuilder, PartResult, part_paint
from cxscale.library.geometry import EXACT, load_mesh
from cxscale.library.ldraw import Library
from cxscale.minifigure import figure
from cxscale.outputs import bambu, packing, printcost
from cxscale.outputs.threemf import Filament, MeshBlock, Plate, mesh_block, write_3mf
from cxscale.sets import colors, minifigures
from cxscale.sets.buildinfo import (
    BuiltPart,
    PlateInfo,
    PlatePart,
    steps_text,
)
from cxscale.sets.model import SetDef

ORIENT = 2          # the orientation kept beside a cut part: bump it when ``orient.choose`` changes
PLATES = 6          # how big parts are cut, which have supports, what goes on which plate and how a figure's parts stand: bump it when that changes
CLOTH = 2           # how cloth is built (``flat_cloth``, in TPU, ``thicken_cloth``): bump it when that changes


def thicken_cloth(mesh: trimesh.Trimesh, least_mm: float) -> trimesh.Trimesh | None:
    """A flat cloth part ``mesh`` (mm) stretched through its thinnest side to ``least_mm``, or None when it is that
    thick already (or ``least_mm`` is 0). LDraw's cape is a sheet 0.12 mm thick at 1x: 0.39 mm at 3.24x, two layers
    of TPU that tear; stretched, the outline and the neck hole stay as they are."""
    axis = int(np.argmin(mesh.extents))
    thin = float(mesh.extents[axis])
    if least_mm <= 0 or thin <= 0 or thin >= least_mm - 1e-6:
        return None
    out = mesh.copy()
    v = out.vertices.copy()
    lo = float(mesh.bounds[0][axis])
    v[:, axis] = lo + (v[:, axis] - lo) * (least_mm / thin)
    out.vertices = v
    return out


def _orientation(r: PartResult, mesh: trimesh.Trimesh, painted: dict | None,
                 library: Library | None, scale: float | None = None) -> tuple[np.ndarray, str]:
    """How a part stands on the plate: the rotation (3x3, from LDraw's frame) and a word for it.

    A minifigure part prints as the minifigure maker prints it (``minifigure.figure``); any other part the way
    ``library.orient`` finds best, kept beside the cut part (``.orient.json``) so the next build of it needn't
    look again.
    """
    slots = minifigures.slots_of(r.name, r.ldraw_id or r.pid)
    if slots:
        turn, how = figure.standing(slots[0], mesh, painted)
        return np.asarray(turn)[:3, :3], how
    stl = Path(r.file or "")
    try:                                # the cut chose it already: its sideways holes have pointed tops for this way up
        stood = json.loads(stl.with_suffix(STAND).read_text(encoding="utf-8"))
        return np.asarray(stood["rotation"], dtype=float), str(stood["label"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    kept = stl.with_suffix(".orient.json")
    try:
        st = stl.stat()
        made: list[int] | None = [ORIENT, st.st_size, st.st_mtime_ns]
    except OSError:
        made = None
    try:
        old = json.loads(kept.read_text(encoding="utf-8"))
        if made is not None and old["made"] == made:
            return np.asarray(old["rotation"], dtype=float), str(old["label"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    try:                                # its studs, tubes and holes: kept by the cut, which read the part from LDraw
        found: list[dict] | None = list(json.loads(stl.with_suffix(".fits.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        found = orient.fits_of(library, r.ldraw_id or r.pid)
    try:                                # (and where its studs point, for a part cut before they were)
        studs = np.asarray(json.loads(stl.with_suffix(".studs.json").read_text(encoding="utf-8")), float).reshape(-1, 3)
    except (OSError, ValueError):
        studs = orient.stud_axes_of(library, r.ldraw_id or r.pid)
    # (the print on its faces from the cut itself: a build without the pattern stands the part the same way)
    print_on = part_paint(r)
    chosen = orient.choose(mesh, studs, found, None if scale is None else mm_per_ldu(scale),
                           list(print_on[1]) if print_on else None)
    if made is not None:
        try:
            kept.write_text(json.dumps({"made": made, "rotation": np.asarray(chosen.rotation).tolist(),
                                        "label": chosen.label}), encoding="utf-8")
        except OSError:
            pass
    return np.asarray(chosen.rotation, dtype=float), chosen.label


@dataclass
class Prepared:
    """A part made ready for the files: its mesh as written, how it stands, and what it needs there."""

    block: MeshBlock
    rotation: list[list[float]]
    how: str
    stance: orient.Stance
    changes: list[list[int]] | None = None     # a part with a print: its filament changes (``printcost``)


def prepare_part(r: PartResult, painted: dict | None, xml_to: str | None, scale: float | None,
                 library: Library | None) -> Prepared:
    """The slow part of writing a part's files, apart from writing them: loading it, choosing how it stands, and
    its mesh as the files have it. A worker process can do it (``library.cutpool``). With ``xml_to`` the mesh is
    kept in that file (``.xml`` added) rather than in memory, which a big set's thousands of parts need.

    A part with no print (most) is the same in every set, so with ``xml_to`` its mesh is also kept beside the cut
    part (``<part>.block.z``, compressed), with how it stands (``.block.json``), and the next build of it at that
    scale and clearance, in any set, takes them from there (``_kept_block``)."""
    assert r.file, "only a built part has files"
    mesh = load_mesh(r.file)
    rotation, how = _orientation(r, mesh, painted, library, scale)
    keep = painted is None and xml_to is not None
    made = _block_made(r, rotation, how) if keep else None
    if made is not None and (hit := _kept_block(r, made)) is not None:
        return hit
    stood = orient.oriented(mesh, rotation)             # the cached mesh itself is left alone
    block = mesh_block(stood, painted)
    changes = None
    if painted:                 # what its print costs, standing as it prints
        changes = printcost.as_list(printcost.changes(printcost.layer_colours(stood, painted, bambu.layer_mm())))
    ready = Prepared(block=block, rotation=rotation.tolist(), how=how, stance=replace(
        orient.stance(mesh, rotation), hangs=overhang.hanging(stood)), changes=changes)
    if made is not None and (kept := _keep_block(r, ready, made)) is not None:
        return kept
    if xml_to is not None:
        ready.block = block.saved(Path(xml_to).parent, Path(xml_to).name)
    return ready


BLOCK = 2           # a part's mesh kept beside it for the files (``prepare_part``): bump it when that changes (2: what hangs)


@functools.cache
def _block_code() -> str:
    """The code a part's mesh for the files comes from, so a new version of it makes every one again."""
    from cxscale.outputs import packing as packing_mod
    from cxscale.outputs import threemf as threemf_mod

    h = hashlib.sha256()
    for mod in (threemf_mod.__file__, orient.__file__, packing_mod.__file__):
        h.update(Path(mod).read_bytes())
    return h.hexdigest()[:16]


def _block_made(r: PartResult, rotation: np.ndarray, how: str) -> list | None:
    """What a kept mesh was made from: the cut part's files as they are now, how it stands, and the code."""
    stl = Path(r.file or "")
    try:
        st = stl.stat()
        ex = stl.with_suffix(EXACT).stat() if stl.with_suffix(EXACT).is_file() else None
    except OSError:
        return None
    return [BLOCK, _block_code(), st.st_size, st.st_mtime_ns, [ex.st_size, ex.st_mtime_ns] if ex else None,
            np.asarray(rotation, dtype=float).tolist(), how]


def _kept_block(r: PartResult, made: list) -> Prepared | None:
    stl = Path(r.file or "")
    z = stl.with_suffix(".block.z")
    try:
        kept = json.loads(stl.with_suffix(".block.json").read_text(encoding="utf-8"))
        if kept["made"] != made or not z.is_file():
            return None
        b, st = kept["block"], kept["stance"]
        block = MeshBlock(xml="", lo=tuple(b["lo"]), hi=tuple(b["hi"]), painted=frozenset(b["painted"]),
                          outline=None if b["outline"] is None else np.asarray(b["outline"], dtype=float),
                          xml_path=str(z))
        hangs = None if st.get("hangs") is None else overhang.Hanging(**st["hangs"])
        return Prepared(block=block, rotation=kept["rotation"], how=kept["how"],
                        stance=orient.Stance(st["support_mm2"], st["contact_mm2"], tuple(st["size"]), hangs))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _keep_block(r: PartResult, ready: Prepared, made: list) -> Prepared | None:
    """``ready`` with its mesh kept beside the cut part (and read from there); None when it can't be written."""
    stl = Path(r.file or "")
    b, st = ready.block, ready.stance
    try:
        tmp = stl.with_suffix(f".block.{os.getpid()}.z")
        block = b.kept(tmp)
        tmp.replace(stl.with_suffix(".block.z"))
        block = replace(block, xml_path=str(stl.with_suffix(".block.z")))
        stl.with_suffix(".block.json").write_text(json.dumps({
            "made": made, "rotation": ready.rotation, "how": ready.how,
            "block": {"lo": list(b.lo), "hi": list(b.hi), "painted": sorted(b.painted),
                      "outline": None if b.outline is None else np.asarray(b.outline).tolist()},
            "stance": {"support_mm2": st.support_mm2, "contact_mm2": st.contact_mm2, "size": list(st.size),
                       "hangs": None if st.hangs is None else asdict(st.hangs)}}),
            encoding="utf-8")
    except OSError:
        return None
    return Prepared(block=block, rotation=ready.rotation, how=ready.how, stance=ready.stance)


def _link_or_copy(src: Path, dst: Path) -> None:
    """``dst`` the same file as ``src``: a hard link (no copy, no disk) where the disk allows one, else a copy."""
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def _write_part(path: Path, block: MeshBlock, title: str, color: str, meta: dict[str, str],
                slots: list[Filament], own: dict[str, str], also: list[Path], material: str = "PLA") -> None:
    """A part's own file, and the same file again in ``also`` (all_parts, minifigures). Run in a thread."""
    write_3mf(path, block, title, color, colors.hex_of(color), meta, filaments=slots, settings=own, material=material)
    for dst in also:
        dst.parent.mkdir(exist_ok=True)
        _link_or_copy(path, dst)


def _prepare_all(units: dict[tuple[str, str], tuple[PartResult, dict | None]], builder: PartBuilder,
                 xml_dir: Path, each: Callable[[tuple[str, str]], None] | None = None, scale: float | None = None
                 ) -> dict[tuple[str, str], Prepared]:
    """``prepare_part`` for each (part, colour), side by side in the cut pool when there are enough of them, the
    meshes kept in ``xml_dir``. ``each`` is called with each (part, colour) as it is ready."""
    from concurrent.futures import as_completed

    from cxscale.library import cutpool

    out: dict[tuple[str, str], Prepared] = {}
    where = {key: str(xml_dir / str(i)) for i, key in enumerate(units)}
    n = cutpool.workers(len(units))
    if n > 1:
        try:
            executor = cutpool.pool(builder, n)
            # the biggest first, so no worker is left with one at the end
            order = sorted(units, key=lambda k: _size_of(units[k][0].file), reverse=True)
            futures = {cutpool.call(executor, prepare_part, units[k][0], units[k][1], where[k], scale): k for k in order}
            for fut in as_completed(futures):
                try:
                    out[futures[fut]] = fut.result()
                except RuntimeError:             # a worker died (BrokenProcessPool): what's left is done here
                    cutpool.close()
                    continue
                if each:
                    each(futures[fut])
        except (RuntimeError, OSError):          # no worker would start
            cutpool.close()
    for key, (r, painted) in units.items():
        if key not in out:
            out[key] = prepare_part(r, painted, where[key], scale, builder.library)
            if each:
                each(key)
    return out


def _size_of(file: str | None) -> int:
    try:
        return Path(file).stat().st_size if file else 0
    except OSError:
        return 0


def _fit(block: MeshBlock, size: tuple[float, float, float], room: tuple[float, float],
         pad: float) -> tuple[bool, float | None]:
    """Does a part (with ``pad`` of brim round it) go on the plates, and if only across them, at what angle
    (between 0 and 90 degrees either way)? Read from its outline seen from above, as the plates pack it."""
    if packing.fits((size[0] + 2 * pad, size[1] + 2 * pad), room):
        return True, None
    if block.outline is None:
        return False, None
    angle = packing.angle_to_fit(packing.grown(block.outline, pad), room)
    if angle is None:
        return False, None
    return True, round(min(angle, 180.0 - angle), 1)


def _fits_bed_across(block: MeshBlock, size: tuple[float, float, float], settings: Settings) -> bool:
    """Does a part too long for the bed straight fit it across, at an angle (and under its height)?"""
    bed = settings.bed_mm
    return (block.outline is not None and size[2] <= bed[2] + 1e-6
            and packing.fits_somehow(block.outline, (bed[0], bed[1]), margin=0.0))


def _notes(p: PlatePart | BuiltPart) -> str:
    """" (piece 1 of 3, across at 45°, supports, brim)" for a part with any of those, else nothing."""
    bits = ([p.piece] if isinstance(p, PlatePart) and p.piece else []) + ([f"across at {p.across_deg:g}°"] if p.across_deg is not None else []) + \
        (["supports"] if p.supports else []) + (["brim"] if p.brim else [])
    return f" ({', '.join(bits)})" if bits else ""


PIN = -1        # the piece number of a cut part's pins (outputs/split.py)


def _shares(pieces: list[trimesh.Trimesh]) -> list[float]:
    """How much of the part each piece is."""
    volumes = [abs(float(m.volume)) for m in pieces]
    return [round(v / sum(volumes), 4) for v in volumes]


def _piece_name(k: int, pieces: int) -> str:
    """What one piece of a part cut to fit the bed is called on a plate: "piece 2 of 3", "pin", or "" (whole)."""
    return "pin" if k == PIN else f"piece {k} of {pieces}" if k else ""


def _hangs(mesh: trimesh.Trimesh) -> bool:
    """Does some of this piece print in mid-air?"""
    h = overhang.hanging(mesh)
    return h is not None and h.needs_support


def _standing(block: MeshBlock, stance: orient.Stance, scale: float, room: tuple[float, float], how: str = ""
              ) -> tuple[tuple[float, float, float], bool, bool, bool, float | None]:
    """How a part goes on the plates: its size, whether it needs supports and a brim, whether it fits a plate
    (with its brim, else without one), and the angle when only across. ``how`` is how it stands (``_orientation``):
    a minifigure part standing on its end has supports (``figure.SUPPORTED``)."""
    size = (block.hi[0] - block.lo[0], block.hi[1] - block.lo[1], block.hi[2] - block.lo[2])
    supports = orient.needs_support(stance, scale) or how in figure.SUPPORTED
    brim = orient.needs_brim(stance)
    fit, across = _fit(block, size, room, bambu.BRIM_MM if brim else 0.0)
    if not fit and brim:                # no room for the brim's width round it: no brim, rather than no plate
        fit, across = _fit(block, size, room, 0.0)
        if fit:
            brim = False
    return size, supports, brim, fit, across


def _cut_pieces(r: PartResult, ready: Prepared, settings: Settings, pad: float, clearance_mm: float, gap: float,
                _library: Library | None = None) -> tuple[Any, list[MeshBlock], MeshBlock | None]:
    """``_cut_to_fit``, and the pieces' and pin's meshes for the files. A worker process can do it."""
    cut = _cut_to_fit(r, ready, settings, pad, clearance_mm, gap)
    if cut is None:
        return None, [], None
    return cut, [mesh_block(m) for m in cut.pieces], None if cut.pin is None else mesh_block(cut.pin)


def _cut_all(s: SetDef, results: dict[str, PartResult], prepared: dict[tuple[str, str], Prepared],
             builder: PartBuilder, settings: Settings, scale: float, room: tuple[float, float],
             clearance_mm: float, gap: float) -> dict[tuple[str, str, float], _Pieces]:
    """``_cut_pieces`` for each part and colour the files will cut, by (part, colour, brim), side by side in the
    cut pool when there are two or more (else here, as each is asked for)."""
    from cxscale.library import cutpool

    todo: dict[tuple[str, str, float], tuple[PartResult, Prepared, float]] = {}
    for p in s.parts:
        r = results[p.id]
        if not settings.split_big or r.status != "ok" or not r.file:
            continue
        ready = prepared[p.id, p.color]
        size, _, brim, fit, _ = _standing(ready.block, ready.stance, scale, room)
        if (fit and size[2] <= settings.bed_mm[2] + 1e-6) or minifigures.is_minifigure_part(r.name or p.id, p.id):
            continue
        pad = bambu.BRIM_MM if brim else 0.0
        todo.setdefault((p.id, p.color, pad), (r, ready, pad))
    out: dict[tuple[str, str, float], Future] = {}
    n = cutpool.workers(len(todo))
    if n > 1:
        try:
            executor = cutpool.pool(builder, n)
            order = sorted(todo, key=lambda k: _size_of(todo[k][0].file), reverse=True)     # the biggest first
            for k in order:
                r, ready, pad = todo[k]
                out[k] = cutpool.call(executor, _cut_pieces, r, ready, settings, pad, clearance_mm, gap)
        except (RuntimeError, OSError):         # no worker would start: each is cut here when asked for
            out = {}

    return {k: _Pieces(todo[k], out.get(k), settings, clearance_mm, gap) for k in todo}


class _Pieces:
    """A part's cut into pieces for the bed (``_cut_pieces``): from the cut pool, or made here when first asked
    for (with no pool, or when a worker died)."""

    def __init__(self, what: tuple[PartResult, Prepared, float], sent: Future | None, settings: Settings,
                 clearance_mm: float, gap: float) -> None:
        self.what, self.sent, self.settings, self.clearance_mm, self.gap = what, sent, settings, clearance_mm, gap
        self.got: tuple[Any, list[MeshBlock], MeshBlock | None] | None = None

    def result(self) -> tuple[Any, list[MeshBlock], MeshBlock | None]:
        from cxscale.library import cutpool

        if self.got is None and self.sent is not None:
            try:
                self.got = self.sent.result()
            except RuntimeError:            # a worker died (BrokenProcessPool): cut it here
                cutpool.close()
        if self.got is None:
            r, ready, pad = self.what
            self.got = _cut_pieces(r, ready, self.settings, pad, self.clearance_mm, self.gap)
        return self.got


def _pack_ahead(plates: list[Plate], builder: PartBuilder) -> None:
    """Pack the plates' parts side by side in the cut pool, so closing each file finds its layout worked out
    (``packing.remember``). Each different packing is done once: a colour's own plates and the same colour on the
    plates of every colour are the same."""
    from cxscale.library import cutpool

    asked: dict[bytes, tuple] = {}
    for plate in plates:
        for args in plate.packing_asked():
            asked.setdefault(packing.pack_key(*args), args)
    n = cutpool.workers(len(asked))
    if n <= 1:
        return
    try:
        executor = cutpool.pool(builder, n)
        sent = {k: cutpool.run(executor, packing.pack, *asked[k])
                for k in sorted(asked, key=lambda k: len(asked[k][0]), reverse=True)}      # the most copies first
        for k, fut in sent.items():
            packing.remember(k, fut.result())
    except (RuntimeError, OSError):         # a worker died, or none would start: each file packs its own
        cutpool.close()


def _cut_to_fit(r: PartResult, ready: Prepared, settings: Settings, pad: float, clearance_mm: float, gap: float):
    """A part too big for the bed cut into as few pieces as each fit a plate (and under the bed's height), standing
    as the part stands; None when it can't be (``split.split``)."""
    from cxscale.outputs import split

    assert r.file
    mesh = orient.oriented(load_mesh(r.file), np.asarray(ready.rotation))
    room = settings.bed_mm[:2]
    margin = packing.MARGIN_MM + 0.25           # (a cut lands right at what fits: a hair to spare)
    edge = 2 * (margin + pad)
    limit = (room[0] - edge, room[1] - edge, settings.bed_mm[2])

    def fits(outline: np.ndarray, height: float) -> bool:
        return height <= settings.bed_mm[2] + 1e-6 and packing.fits_somehow(packing.grown(outline, pad), room, margin)

    def plates(outlines: Sequence[np.ndarray]) -> int:
        return packing.plates_together([packing.grown(o, pad) for o in outlines], room, gap, margin)

    if min(limit) <= 0:
        return None
    return split.split(mesh, limit, fits, clearance_mm, plates)


def _write_pieces(path: Path, pieces: list[tuple[MeshBlock, str, int, int]], slot: int, slots: list[Filament],
                  about: dict[str, str], own: dict[str, str], gap: float, bed: tuple[float, float, float],
                  title: str, qty: int) -> None:
    """A part cut to fit the bed: the pieces and pins of its ``qty`` copies on plates of their own, ready to print.
    Run in a thread."""
    with Plate(path, title, slots, about, gap_mm=gap, bed_mm=bed) as plate:
        for block, label_, copies, _k in pieces:
            plate.add(block, label_, slot, 0, copies, own, cluster=title, each=copies // qty)


def _plate_lines(plates: list[PlateInfo], big: list[BuiltPart], bad: list[BuiltPart], closing: str) -> str:
    lines = []
    for pl in plates:
        what = ", ".join(f"{p.copies} x {p.id} {p.name}{f' ({p.color})' if p.color else ''}{_notes(p)}"
                         for p in pl.parts)
        steps = f", {steps_text(pl.step_labels or [str(n) for n in pl.steps])}" if pl.steps else ""
        how = ", printed by object" if pl.by_object else ""
        tpu = (", TPU" if pl.material == bambu.TPU else "") + (", mini figures" if pl.minifigure else "")
        lines.append(f"Plate {pl.number} ({', '.join(pl.all_colors)}{tpu}{steps}{how}) [{pl.file} plate {pl.file_plate}]: "
                     f"{what}")
    for title, group in (("Too big for the bed (their own files only)", big), ("Not printable", bad)):
        if group:
            lines.append(f"{title}: " + ", ".join(f"{p.qty} x {p.id} {p.name}" for p in group))
    return "\n".join([*lines, closing]) + "\n"
