"""Where sets live: built-in ones ship with CXscale; yours are JSON files in ``~/.cxscale/sets``."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from pydantic import BaseModel, ValidationError

from cxscale.core.paths import DATA, sets_dir
from cxscale.core.scale import check_scale, label
from cxscale.core.tolerance import Tolerance, check_fit, check_joint
from cxscale.sets.model import SET_ID, SET_ID_RULE, BookletStep, SetDef, Step

BUILTIN = DATA / "sets"     # the sets CXscale ships (none for now; the tests put one here)


class UnknownSet(KeyError):
    pass


# what a set file may lose to be read when one of them can't be used (a number typed in by hand out of range): the
# choices made for it, never its parts, steps or layout, which are work; a set wrong in those is skipped, and said so
LOSABLE = ("tolerance", "tolerance_by_scale", "fits", "fits_by_scale", "notes", "plain", "any_color")
_TOLD: set[tuple[str, int]] = set()


def _read(path: Path) -> SetDef | None:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return None
    try:
        data = json.loads(text)
    except ValueError:
        _tell(path, text, "it isn't JSON, so it is left out")
        return None
    dropped: list[str] = []
    while True:
        try:
            s = SetDef.model_validate(data)
        except ValidationError as e:
            bad = {str(err["loc"][0]) for err in e.errors() if err["loc"]}
            if not isinstance(data, dict) or not bad or not bad <= set(LOSABLE) & set(data):
                _tell(path, text, "it can't be read (" + ", ".join(sorted(bad)) + "), so it is left out")
                return None
            data = {k: v for k, v in data.items() if k not in bad}
            dropped += sorted(bad)
            continue
        if dropped:
            _tell(path, text, "left out what CXscale can't use: " + ", ".join(dropped))
        return s


def _tell(path: Path, text: str, why: str) -> None:
    """Say once what was wrong with a set file, and keep it as it was beside it (``<id>.json.bad``, which no list
    reads as a set): a save of the set after writes only what could be read."""
    key = (str(path), hash(text))
    if key in _TOLD:
        return
    _TOLD.add(key)
    bad = Path(path).with_name(Path(path).name + ".bad")
    kept = ""
    if Path(path).parent == sets_dir():
        try:
            bad.write_text(text, encoding="utf-8")
            kept = f"; the file as it was is kept as {bad}"
        except OSError:
            pass
    print(f"{path}: {why}{kept}", file=sys.stderr)


def list_sets() -> list[SetDef]:
    """Built-in sets, then yours; a set of yours replaces a built-in one with the same id."""
    found: dict[str, SetDef] = {}
    for folder in (BUILTIN, sets_dir()):
        for path in sorted(folder.glob("*.json")):
            s = _read(path)
            if s:
                found[s.id] = s
    return sorted(found.values(), key=lambda s: s.id)


def get(set_id: str) -> SetDef:
    if not SET_ID.match(set_id):
        raise UnknownSet(set_id)
    sets = list_sets()
    for s in sets:
        if s.id == set_id:
            return s
    for s in sets:              # Windows and macOS don't tell abc.json from ABC.json: one id whatever its case
        if s.id.lower() == set_id.lower():
            return s
    raise UnknownSet(set_id)


def save(s: SetDef) -> None:
    """Write the set, whole or not at all (a crash part way leaves the old file, not half a new one)."""
    path = sets_dir() / f"{s.id}.json"
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(SetDef.model_validate(s.model_dump()).model_dump_json(indent=2), encoding="utf-8")
    tmp.replace(path)


def booklet_dir(set_id: str) -> Path:
    """Where a set's instruction PDFs and the review of reading them are kept."""
    return sets_dir().parent / "booklets" / set_id


def set_booklet(set_id: str, booklet: list[BookletStep]) -> SetDef:
    """Give a set the steps of its printed instructions (none: take them off). Your own copy of a built-in set."""
    s = get(set_id).model_copy(update={"booklet": booklet})
    save(s)
    return s


def _deleted_dir() -> Path:
    return sets_dir() / ".deleted"


def delete(set_id: str) -> bool:
    """Remove your copy of a set. A built-in set comes back as it shipped. The copy is kept aside (the last one
    deleted under that number) so :func:`undelete` can bring it back."""
    if not SET_ID.match(set_id):
        return False
    path = sets_dir() / f"{set_id}.json"
    _before_path(set_id).unlink(missing_ok=True)       # (an edit's undo mustn't bring a deleted set back)
    if path.is_file():
        aside = _deleted_dir()
        aside.mkdir(exist_ok=True)
        path.replace(aside / path.name)
        return True
    return False


def undelete(set_id: str) -> SetDef:
    """Bring back the set last deleted under this number, as it was. Refused if a set of yours has the number
    again since (a built-in one is fine: yours goes over it, as before)."""
    kept = _deleted_dir() / f"{set_id}.json" if SET_ID.match(set_id) else None
    s = _read(kept) if kept and kept.is_file() else None
    if kept is None or s is None:
        raise UnknownSet(set_id)
    path = sets_dir() / f"{set_id}.json"
    if path.is_file():
        raise ValueError(f"there is a set {set_id} again: delete it or give the old one another number first")
    kept.replace(path)
    return s


def _before_path(set_id: str) -> Path:
    return sets_dir() / ".before" / f"{set_id}.json"


def _keep_before(s: SetDef) -> None:
    """Keep the set as it is before a change to its parts (one change back), so :func:`undo_edit` can put it back.
    A built-in set with no copy of yours yet is kept as that: undoing then removes the copy the change made."""
    path = _before_path(s.id)
    path.parent.mkdir(exist_ok=True)
    own = (sets_dir() / f"{s.id}.json").is_file()
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps({"own": own, "set": s.model_dump(mode="json")}), encoding="utf-8")
    tmp.replace(path)


def can_undo(set_id: str) -> bool:
    return SET_ID.match(set_id) is not None and _before_path(set_id).is_file()


def undo_edit(set_id: str) -> SetDef:
    """Take back the last recolor or swap of a set: the set as it was before it. Once only (it isn't kept again)."""
    path = _before_path(set_id) if SET_ID.match(set_id) else None
    kept: dict | None = None
    try:
        kept = json.loads(path.read_text(encoding="utf-8")) if path else None
        before = SetDef.model_validate(kept["set"]) if kept else None
    except (OSError, ValueError, KeyError, TypeError):
        before = None
    if path is None or kept is None or before is None:
        raise UnknownSet(set_id)
    if kept.get("own", True):
        save(before)
    else:
        (sets_dir() / f"{set_id}.json").unlink(missing_ok=True)
    path.unlink(missing_ok=True)
    return get(set_id)


def origin(set_id: str) -> str:
    """Where a set comes from: ``builtin`` (as CXscale ships it), ``changed`` (your copy of a built-in set, which
    deleting puts back as shipped) or ``own`` (one you added, which deleting removes)."""
    mine = SET_ID.match(set_id) is not None and (sets_dir() / f"{set_id}.json").is_file()
    shipped = SET_ID.match(set_id) is not None and (BUILTIN / f"{set_id}.json").is_file()
    return ("changed" if shipped else "own") if mine else "builtin"


NAME_MAX = 80
NOTES_MAX = 500


def rename(set_id: str, name: str | None = None, notes: str | None = None) -> SetDef:
    """Give a set a new name, or new notes (None: keep them). A built-in set gets your own copy."""
    s = get(set_id)
    if name is not None:
        name = " ".join(name.split())
        if not name:
            raise ValueError("a set needs a name")
        if len(name) > NAME_MAX:
            raise ValueError(f"a set's name is at most {NAME_MAX} characters")
        s.name = name
    if notes is not None:
        notes = notes.strip()
        if len(notes) > NOTES_MAX:
            raise ValueError(f"a set's notes are at most {NOTES_MAX} characters")
        s.notes = notes
    save(s)
    return s


def set_tolerance(set_id: str, tol: Tolerance, scale: float | None = None) -> SetDef:
    """Choose the clearance for a set at one scale, or (no scale) for every scale without its own."""
    s = get(set_id)
    if scale is None:
        s.tolerance = tol
    else:
        s.tolerance_by_scale[label(check_scale(scale))] = tol
    save(s)
    return s


def set_fit(set_id: str, joint: str, mm: float | str | None, scale: float | None = None) -> SetDef:
    """Give part ``joint`` of a brick its own clearance in a set (mm a wall, or a preset's name) at one scale, or (no
    scale) at every scale without its own; None: it takes the printer's again (or what it gets by default)."""
    check_joint(joint)
    value = None if mm is None else check_fit(mm)
    s = get(set_id)
    each = s.fits if scale is None else s.fits_by_scale.setdefault(label(check_scale(scale)), {})
    if value is None:
        each.pop(joint, None)
    else:
        each[joint] = value
    s.fits_by_scale = {k: v for k, v in s.fits_by_scale.items() if v}
    save(s)
    return s


def set_plain(set_id: str, part: str, plain: bool = True) -> SetDef:
    """Print one of a set's parts plain (its printed pattern left off), or with its pattern again."""
    s = get(set_id)
    if part not in s.part_ids():
        raise ValueError(f"{set_id} has no part {part}")
    keep = [p for p in s.plain if p != part]
    s.plain = sorted([*keep, part]) if plain else keep
    save(s)
    return s


def set_any_color(set_id: str, on: bool = True) -> SetDef:
    """Print a set in any color (its plates packed by size alone, whatever filament is loaded), or in its own
    colors again."""
    s = get(set_id)
    s.any_color = on
    save(s)
    return s


GAP_LDU = 160.0         # combined models stand this far apart (part origins; 8 studs), so their pictures don't overlap


def _side_by_side(sets: list[SetDef]) -> list[Step]:
    """The building steps of the sets that have them, one model after another, each moved along x to stand
    beside the one before (in a matrix the x translation is its 4th number)."""
    out: list[Step] = []
    edge: float | None = None
    for s in sets:
        xs = [p.matrix[3] for st in s.steps for p in st.pieces]
        if not xs:
            continue
        shift = 0.0 if edge is None else edge - min(xs)
        edge = max(xs) + shift + GAP_LDU
        out += [Step(pieces=[p.model_copy(update={"matrix": [*p.matrix[:3], p.matrix[3] + shift, *p.matrix[4:]]})
                             for p in st.pieces]) for st in s.steps]
    return out


def combine(new_id: str, set_ids: list[str], name: str = "") -> SetDef:
    """One set with every part of ``set_ids`` (the same part in the same color counted together), so several
    sets print on shared plates. The building steps of the sets that have them are kept, one model's after
    another and each model beside the last; the parts of a set without steps come after the last step. The first
    set's clearance (and its parts' own) is kept, and each scale's own clearance (and parts' own) where every set
    agrees on it."""
    if not SET_ID.match(new_id):
        raise ValueError(SET_ID_RULE)
    ids = list(dict.fromkeys(set_ids))
    if len(ids) < 2:
        raise ValueError("combine two or more sets")
    if new_id.lower() in {i.lower() for i in ids}:
        raise ValueError(f"{new_id!r} is one of the sets being combined: give the new set another id")
    sets = [get(i) for i in ids]
    by_scale = {k: v for k, v in sets[0].tolerance_by_scale.items()
                if all(s.tolerance_by_scale.get(k) == v for s in sets[1:])}
    fits_by_scale = {k: dict(v) for k, v in sets[0].fits_by_scale.items()
                     if all(s.fits_by_scale.get(k) == v for s in sets[1:])}
    name = " ".join(name.split()) or " + ".join(s.name for s in sets)
    if len(name) > NAME_MAX:
        name = name[:NAME_MAX - 1].rstrip() + "…"
    missing = {m.id: m for s in sets for m in s.missing}
    out = SetDef(id=new_id, name=name, notes=f"Combined from {', '.join(ids)}."[:NOTES_MAX],
                 parts=[p for s in sets for p in s.parts], missing=list(missing.values()),
                 tolerance=sets[0].tolerance, tolerance_by_scale=by_scale, fits=dict(sets[0].fits),
                 fits_by_scale=fits_by_scale,
                 steps=_side_by_side(sets))
    save(out)
    return out


def parts_list(s: SetDef) -> tuple[bool, list[dict]]:
    """The set's parts, each with its color, count and name from LDraw: (whether LDraw is there, the rows).
    ``in_ldraw`` is None without LDraw, else whether the library has the part."""
    from cxscale.core import settings as settings_mod
    from cxscale.library.ldraw import Library

    root = settings_mod.ldraw_dir(settings_mod.load())
    lib = Library(root) if root else None

    def name(pid: str) -> str:
        if lib is None:
            return ""
        found = lib.resolve_part(pid)
        return lib.name(found) if found else ""
    names = {pid: name(pid) for pid in s.part_ids()}
    return lib is not None, [{"id": p.id, "name": names[p.id], "color": p.color, "qty": p.qty,
                              "in_ldraw": None if lib is None else bool(names[p.id])} for p in s.parts]


def parts_csv(s: SetDef) -> str:
    """The set's parts list as the window's **Download .csv** writes it: Part, Color, Quantity (it imports again)."""
    import csv
    import io

    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["Part", "Color", "Quantity"])
    for p in s.parts:
        w.writerow([p.id, p.color, p.qty])
    return out.getvalue()


def where(pid: str) -> list[dict]:
    """The sets that use part ``pid``, with how many of it each needs in each color. A printed or versioned part
    counts for its plain one and the other way around (3626bpb0001 and 3626b), as the build matches them."""
    from cxscale.library.ldraw import part_candidates

    want = set(part_candidates(pid.strip().lower()))
    out = []
    for s in list_sets():
        colors: dict[str, int] = {}
        ids: set[str] = set()
        for p in s.parts:
            if p.id in want or pid.strip().lower() in part_candidates(p.id):
                colors[p.color] = colors.get(p.color, 0) + p.qty
                ids.add(p.id)
        if colors:
            out.append({"set": s.id, "name": s.name, "ids": sorted(ids), "pieces": sum(colors.values()),
                        "colors": dict(sorted(colors.items(), key=lambda kv: (-kv[1], kv[0])))})
    return out


def recolor(set_id: str, from_color: str, to_color: str, part: str | None = None) -> tuple[SetDef, int]:
    """Every piece of ``from_color`` (only of ``part``, when given) in ``to_color``, in the parts list and the
    building steps; the same part in the same color is then counted together. Returns the set and the pieces
    changed. A built-in set gets your own copy."""
    from cxscale.sets import colors

    s = get(set_id)
    old, new = colors.normalize(from_color), colors.normalize(to_color)
    if new == colors.UNKNOWN and to_color.strip().lower() != colors.UNKNOWN:
        raise ValueError(f"{to_color!r} isn't a color CXscale knows")
    pid = part.strip().lower() if part else None
    hit = [p for p in s.parts if p.color == old and (pid is None or p.id == pid)]
    if not hit:
        raise ValueError(f"{set_id} has no {('part ' + pid + ' in ') if pid else ''}{old.replace('-', ' ')}")
    if old == new:
        return s, 0
    changed = sum(p.qty for p in hit)
    _keep_before(s)
    parts = [p.model_copy(update={"color": new}) if p in hit else p for p in s.parts]
    def recolored(steps: list[Step]) -> list[dict]:
        return [{"pieces": [pc.model_copy(update={"color": new}).model_dump()
                            if pc.color == old and (pid is None or pc.id == pid) else pc.model_dump()
                            for pc in st.pieces]} for st in steps]
    s = SetDef.model_validate({**s.model_dump(), "parts": [p.model_dump() for p in parts],
                               "steps": recolored(s.steps), "placed": recolored(s.placed)})
    save(s)
    return s, changed


def swap_part(set_id: str, old: str, new: str) -> tuple[SetDef, int]:
    """Part ``old`` replaced by ``new`` in every color, in the parts list and the building steps (a part LDraw
    doesn't have, by one it does). Returns the set and the pieces changed. A built-in set gets your own copy."""
    from cxscale.core.partid import valid_pid

    s = get(set_id)
    a, b = old.strip().lower(), new.strip().lower()
    if not valid_pid(b):
        raise ValueError(f"{new!r} is not a part number")
    hit = [p for p in s.parts if p.id == a]
    if not hit:
        raise ValueError(f"{set_id} has no part {a}")
    if a == b:
        raise ValueError(f"that's the same part ({a})")
    from cxscale.sets.model3d import _library

    library = _library()
    if library is not None and library.resolve_part(b) is None:     # it would only be missing from every build
        raise ValueError(f"your LDraw library has no part {b}: check the number (LDraw's, like 3001 or 3626cpr0001)")
    changed = sum(p.qty for p in hit)
    _keep_before(s)
    data = s.model_dump()
    data["parts"] = [{**p, "id": b} if p["id"] == a else p for p in data["parts"]]
    for key in ("steps", "placed"):
        data[key] = [{"pieces": [{**pc, "id": b} if pc["id"] == a else pc for pc in st["pieces"]]} for st in data[key]]
    data["missing"] = [m for m in data["missing"] if m["id"] != a]
    s = SetDef.model_validate(data)
    save(s)
    return s, changed


def copy_set(set_id: str, new_id: str, name: str = "") -> SetDef:
    """A copy of a set under another number (its parts, steps, notes and clearances; not its builds)."""
    if not SET_ID.match(new_id):
        raise ValueError(SET_ID_RULE)
    s = get(set_id)
    if any(x.id.lower() == new_id.lower() for x in list_sets()):
        raise ValueError(f"there is a set {new_id} already")
    name = " ".join(name.split()) or f"{s.name} (copy)"
    out = s.model_copy(update={"id": new_id, "name": name[:NAME_MAX]})
    save(out)
    return out


class Placed(BaseModel):
    """What putting a model file with a set did."""
    pieces: int = 0             # pieces of the set the model puts somewhere
    recolored: int = 0         # ... of them in another color than the model's (the set's own color kept)
    left: int = 0               # pieces of the set the model doesn't have (beside it, in the 3D model)
    dropped: int = 0            # pieces of the model the set doesn't have (left out)
    stickers: int = 0           # the model's stickers, kept to print on the pieces they're stuck to


def place(set_id: str, steps: list[Step], is_sticker=None) -> tuple[SetDef, Placed]:
    """Put a model file's places with a set that has no steps of its own (a parts list, say from Rebrickable), for
    the 3D model: each of the set's pieces goes where the model puts one of the same part, in the same color where
    it can be, else in the set's color (a set recolored since). The set's parts list is what counts: a piece the
    model has and the set doesn't is left out, but for its stickers (a parts list has the sheet, not each sticker),
    kept where they are to be printed on the pieces they're stuck to (``stickers.stick``). ``is_sticker``: whether
    a part is a sticker (by default, as the LDraw library says). A built-in set gets your own copy."""
    s = get(set_id)
    if s.steps or s.placed_own:
        raise ValueError(f"{s.name} came from a model file: its pieces have places already")
    if is_sticker is None:
        from cxscale.sets import stickers

        is_sticker = stickers.test()
    left: dict[tuple[str, str], int] = {}
    for p in s.parts:
        left[(p.id, p.color)] = left.get((p.id, p.color), 0) + p.qty
    by_part: dict[str, list[str]] = {}
    for pid, color in left:
        by_part.setdefault(pid, []).append(color)
    out = Placed()
    kept: list[Step] = []
    for st in steps:
        pieces = []
        for pc in st.pieces:
            use = pc.color if left.get((pc.id, pc.color), 0) > 0 else \
                next((c for c in by_part.get(pc.id, []) if left[(pc.id, c)] > 0), None)
            if use is None:
                if is_sticker(pc.id):
                    out.stickers += 1
                    pieces.append(pc)
                else:
                    out.dropped += 1
                continue
            left[(pc.id, use)] -= 1
            out.recolored += use != pc.color
            pieces.append(pc.model_copy(update={"color": use}))
        if pieces:
            kept.append(Step(pieces=pieces))
    out.pieces = sum(len(st.pieces) for st in kept) - out.stickers
    if not out.pieces:
        raise ValueError(f"none of that model's pieces are in {s.name}: is it the right model?")
    out.left = sum(left.values())
    s = s.model_copy(update={"placed": kept})
    save(s)
    return s, out


def unplace(set_id: str) -> SetDef:
    """Forget the model file put with a set."""
    s = get(set_id)
    if s.placed_own:
        raise ValueError(f"{s.name}'s places are from its own model file, not one put with it")
    s = s.model_copy(update={"placed": []})
    save(s)
    return s
