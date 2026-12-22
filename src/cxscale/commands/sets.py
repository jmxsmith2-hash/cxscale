"""Adding sets and changing them: fetch, import, official, copy, combine, and a set's parts, clearance,
colors, swaps, model, steps, name, deleting and undeleting it."""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from cxscale.commands.common import _n, _out
from cxscale.core import settings as settings_mod
from cxscale.core.scale import label
from cxscale.core.tolerance import JOINT_NAMES, check_fit, parse
from cxscale.sets import colors, store
from cxscale.sets.model import SET_ID

NO_SETS = """No sets yet. To add one:
  cxscale example            the example set (a Porsche 911 Turbo with its building steps), nothing to download
  cxscale fetch 42115-1      a set by its number, its parts list from Rebrickable (a free key)
  cxscale import FILE        a parts list (.csv, BrickLink .xml) or a model (.ldr, .mpd, Studio .io)
Or open the window (cxscale) and press Add."""


def cmd_sets(args: argparse.Namespace) -> int:
    sets = store.list_sets()
    data = [{"id": s.id, "name": s.name, "parts": len(s.parts), "clearance": s.tolerance.value,
             "clearance_by_scale": {k: v.value for k, v in s.tolerance_by_scale.items()}} for s in sets]
    lines = []
    for s in sets:
        own = ", ".join(f"{k}={v.value}" for k, v in s.tolerance_by_scale.items())
        lines.append(f"{s.id:<10} {s.name}  [{_n(len(s.parts), 'part')}, clearance {s.tolerance.value}"
                     + (f"; {own}" if own else "") + "]")
    _out(args, data, "\n".join(lines) or NO_SETS)
    return 0


def cmd_rename(args: argparse.Namespace) -> int:
    try:
        s = store.rename(args.set, args.name, args.notes)
    except store.UnknownSet:
        print(f"no set {args.set!r}", file=sys.stderr)
        return 2
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 2
    _out(args, {"set": s.id, "name": s.name, "notes": s.notes}, f"{s.id}: {s.name}" + (f" ({s.notes})" if s.notes else ""))
    return 0


def cmd_parts(args: argparse.Namespace) -> int:
    """A set's parts list: each part, its color, its count and its LDraw name; --csv writes the window's .csv."""
    try:
        s = store.get(args.set)
    except store.UnknownSet:
        print(f"no set {args.set!r}; see: cxscale sets", file=sys.stderr)
        return 2
    if args.csv:
        text = store.parts_csv(s)
        if args.csv == "-":
            sys.stdout.write(text)
        else:
            Path(args.csv).write_text(text, encoding="utf-8")
            print(f"wrote {args.csv}: {len(s.parts)} rows (it imports again: cxscale import {args.csv} --id ...)")
        return 0
    ldraw, rows = store.parts_list(s)
    if args.color:
        want = colors.normalize(args.color)
        rows = [r for r in rows if r["color"] == want]
    if args.missing:
        rows = [r for r in rows if r["in_ldraw"] is False]
    lines = [f"{s.id}: {len(rows)} part{'' if len(rows) == 1 else 's'}, {sum(r['qty'] for r in rows)} pieces"
             + ("" if ldraw else " (LDraw not found, so no names)")]
    for r in rows:
        flag = "  ! not in your LDraw library" if r["in_ldraw"] is False else ""
        lines.append(f"  {r['qty']:>5} x {r['id']:<14} {r['color']:<22} {r['name']}{flag}")
    if args.missing and not ldraw:
        lines.append("LDraw wasn't found: see cxscale doctor")
    _out(args, {"set": s.id, "ldraw": ldraw, "parts": rows}, "\n".join(lines))
    return 0 if ldraw or not args.missing else 2


def cmd_delete(args: argparse.Namespace) -> int:
    """Delete a set you added, or put a built-in one you changed back as it shipped (its builds stay)."""
    try:
        store.get(args.set)
    except store.UnknownSet:
        print(f"no set {args.set!r}; see: cxscale sets", file=sys.stderr)
        return 2
    kind = store.origin(args.set)
    if kind == "builtin":
        print(f"{args.set} is a built-in set as it shipped: there is nothing of yours to delete", file=sys.stderr)
        return 2
    store.delete(args.set)
    text = (f"{args.set}: put back as it shipped" if kind == "changed" else f"deleted {args.set}")
    text += " (its builds are kept: cxscale clean " + args.set + " --all frees their space;"
    text += " cxscale undelete " + args.set + " brings it back)"
    _out(args, {"set": args.set, "deleted": True, "was": kind}, text)
    return 0


def cmd_undo(args: argparse.Namespace) -> int:
    """Take back the last recolor or swap of a set."""
    try:
        s = store.undo_edit(args.set)
    except store.UnknownSet:
        print(f"no recolor or swap of {args.set!r} to take back", file=sys.stderr)
        return 2
    _out(args, {"set": s.id, "undone": True}, f"{s.id}: the last recolor or swap is taken back")
    return 0


def cmd_undelete(args: argparse.Namespace) -> int:
    """Bring back the set last deleted under a number, as it was."""
    try:
        s = store.undelete(args.set)
    except store.UnknownSet:
        print(f"no deleted set {args.set!r} to bring back", file=sys.stderr)
        return 2
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    _out(args, {"set": s.id, "undeleted": True}, f"{s.id} is back: {s.name}")
    return 0


def cmd_combine(args: argparse.Namespace) -> int:
    """Several sets as one, so they print on shared plates."""
    if args.id not in args.sets and _taken(args.id, args.replace):
        return 2
    try:
        s = store.combine(args.id, args.sets, args.name or "")
    except store.UnknownSet as e:
        print(f"no set {e.args[0]!r}; see: cxscale sets", file=sys.stderr)
        return 2
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 2
    _out(args, {"id": s.id, "name": s.name, "parts": len(s.parts), "pieces": sum(p.qty for p in s.parts)},
         f"added {s.id} {s.name}: {_sized(s)} "
         f"(build it: cxscale build {s.id} --scale 2)")
    return 0


def cmd_where(args: argparse.Namespace) -> int:
    """The sets that use a part, and in which colors."""
    found = store.where(args.part)
    lines = [f"{args.part}: in {len(found)} set{'' if len(found) == 1 else 's'}" if found else f"no set uses {args.part}"]
    for f in found:
        lines.append(f"  {f['set']:<12} {f['name']}: {f['pieces']} piece{'' if f['pieces'] == 1 else 's'} ("
                     + ", ".join(f"{n} {c}" for c, n in f["colors"].items()) + ")"
                     + (f" as {', '.join(f['ids'])}" if f["ids"] != [args.part.lower()] else ""))
    _out(args, found, "\n".join(lines))
    return 0


_T = TypeVar("_T")


def _edit(fn: Callable[..., _T], *a: Any) -> _T | None:
    try:
        return fn(*a)
    except store.UnknownSet:
        print(f"no set {a[0]!r}; see: cxscale sets", file=sys.stderr)
    except ValueError as e:
        print(str(e), file=sys.stderr)
    return None


def cmd_recolor(args: argparse.Namespace) -> int:
    """One color of a set in another (of one part, with --part): its plates are printed in the new color."""
    got = _edit(store.recolor, args.set, args.old, args.new, args.part)
    if got is None:
        return 2
    s, n = got
    what = f"{args.part} in " if args.part else ""
    was, now = colors.normalize(args.old).replace('-', ' '), colors.normalize(args.new).replace('-', ' ')
    _out(args, {"set": s.id, "pieces": n}, f"{s.id}: {_n(n, 'piece')} of {what}{was} now {now} (cxscale undo {s.id} takes it back)" if was != now
         else f"{s.id}: nothing changed ({what}{was} is {now} already)")
    return 0


def cmd_plain(args: argparse.Namespace) -> int:
    """A part of a set printed plain, in its own color (its print can cost hours of filament changes), or with
    its print again (--off). The next build makes its plates so."""
    s = _edit(store.set_plain, args.set, args.part, not args.off)
    if s is None:
        return 2
    _out(args, {"set": s.id, "plain": s.plain},
         f"{s.id}: {args.part} " + ("printed with its pattern again" if args.off else "printed plain, its pattern left off")
         + " at the next build")
    return 0


def cmd_any_color(args: argparse.Namespace) -> int:
    """A set printed in any color (every piece on one filament, plates packed by size alone: a build to use up old
    spools), or in its own colors again (--off). The next build makes its plates so."""
    s = _edit(store.set_any_color, args.set, not args.off)
    if s is None:
        return 2
    _out(args, {"set": s.id, "any_color": s.any_color},
         f"{s.id}: " + ("printed in its own colors again" if args.off else
                        "printed in any color, its plates packed by size alone and its prints left off; the "
                        "instructions keep its colors") + " at the next build")
    return 0


def cmd_swap(args: argparse.Namespace) -> int:
    """A part of a set replaced by another, in every color (one LDraw doesn't have, by one it does)."""
    got = _edit(store.swap_part, args.set, args.old, args.new)
    if got is None:
        return 2
    s, n = got
    _out(args, {"set": s.id, "pieces": n}, f"{s.id}: {n} piece{'' if n == 1 else 's'} of {args.old} now {args.new.lower()} (cxscale undo {s.id} takes it back)")
    return 0


def _official(number: str):
    """The set's official model from the LDraw library: (its entry, the file's name, its text), or None (said why)."""
    from cxscale.sets import omr

    try:
        return omr.fetch(number)
    except LookupError as e:
        print(f"{e.args[0]}: get one from BrickLink Studio's gallery, or build it in Studio, and give the file",
              file=sys.stderr)
    except (omr.OmrError, ValueError) as e:
        print(str(e), file=sys.stderr)
    return None


def cmd_official(args: argparse.Namespace) -> int:
    """A set from its official model in the LDraw library: parts, colors and building steps."""
    from cxscale.sets import importers

    got = _official(args.number)
    if got is None:
        return 2
    found, name, text = got
    report = importers.ImportReport()
    try:
        s = importers.from_ldr(text, args.id or found.number, args.name or found.name, report, fallback=name)
    except (importers.ImportError_, ValueError) as e:
        print(f"could not import {found.number}: {e}", file=sys.stderr)
        return 2
    if _taken(s.id, args.replace):
        return 2
    replaced = any(x.id == s.id for x in store.list_sets())
    store.save(s)
    _out(args, {"id": s.id, "name": s.name, "parts": len(s.parts), "steps": len(s.steps), "page": found.page,
                "replaced": replaced},
         f"added {s.id} {s.name}: {_sized(s)}, {_n(len(s.steps), 'step')}, "
         f"from {found.page}" + (f" (in place of the set {s.id} there was)" if replaced else "") + _report_lines(report))
    return 0


def cmd_place(args: argparse.Namespace) -> int:
    """A set's model file put with it (a parts list, say from Rebrickable), so the window's 3D model has each piece
    where the model has it; --forget takes it off again."""
    from cxscale.sets import importers

    if args.forget:
        if _edit(store.unplace, args.set) is None:
            return 2
        _out(args, {"set": args.set, "placed": False}, f"{args.set}: the model file is forgotten")
        return 0
    if args.find is not None:               # the set's official model, from the LDraw library
        from cxscale.sets import omr

        try:
            s0 = store.get(args.set)
        except store.UnknownSet:
            print(f"no set {args.set!r}; see: cxscale sets", file=sys.stderr)
            return 2
        number = args.find or omr.guess(s0.id, s0.name)
        if not number:
            print("give the set's number: --find 10019-1", file=sys.stderr)
            return 2
        got = _official(number)
        if got is None:
            return 2
        found, name, text = got
        try:
            steps = importers.model_steps(name, text)
        except importers.ImportError_ as e:
            print(f"the LDraw library's model of {found.number} can't be read: {e}", file=sys.stderr)
            return 2
    elif not args.file:
        print("give the model file (.ldr, .mpd or .io), --find, or --forget", file=sys.stderr)
        return 2
    else:
        path = Path(args.file)
        try:
            raw = path.read_bytes()
            steps = importers.model_steps(path.name, raw.decode("utf-8-sig", errors="replace"), raw)
        except OSError as e:
            print(f"can't read {path}: {e.strerror}", file=sys.stderr)
            return 2
        except importers.ImportError_ as e:
            print(str(e), file=sys.stderr)
            return 2
    try:
        s, done = store.place(args.set, steps)
    except store.UnknownSet:
        print(f"no set {args.set!r}; see: cxscale sets", file=sys.stderr)
        return 2
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 2
    text = f"{s.id}: {done.pieces} piece{'' if done.pieces == 1 else 's'} put where the model has them"
    text += f"; {done.left} it doesn't have go beside it" if done.left else ""
    text += f"; {done.dropped} of the model aren't in the set (left out)" if done.dropped else ""
    text += f"; its {done.stickers} sticker{'' if done.stickers == 1 else 's'} printed on the pieces they're stuck to" \
        if done.stickers else ""
    _out(args, {"set": s.id, **done.model_dump()}, text)
    return 0


def cmd_copy(args: argparse.Namespace) -> int:
    """A copy of a set under another number, to change without touching the first."""
    try:
        s = store.copy_set(args.set, args.new_id, args.name or "")
    except store.UnknownSet:
        print(f"no set {args.set!r}; see: cxscale sets", file=sys.stderr)
        return 2
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 2
    _out(args, {"id": s.id, "name": s.name}, f"added {s.id} {s.name}: a copy of {args.set}")
    return 0


def _is_number(text: str) -> bool:
    try:
        float(str(text).strip().lower().removesuffix("mm"))
    except ValueError:
        return False
    return True


def cmd_clearance(args: argparse.Namespace) -> int:
    where = f"at {label(args.scale)}" if args.scale else "for every scale without its own"
    try:
        if args.part:
            mm = None if args.to == "clear" else check_fit(args.to)
            s = store.set_fit(args.set, args.part, mm, args.scale)
            _out(args, {"set": s.id, "part": args.part, "mm": mm, "scale": args.scale},
                 f"{s.id}: {JOINT_NAMES[args.part].lower()} "
                 + ("take the printer's clearance again" if mm is None else f"get {mm:g} mm a wall") + f" {where}")
            return 0
        try:
            tol = parse(args.to)
        except ValueError as e:
            if _is_number(args.to):      # any mm is for one part: the set's clearance for all is one of the presets
                raise ValueError(f"{e}. For any number of mm, give it to one part of a brick: "
                                 f"cxscale clearance {args.set} {args.to} --part tubes (or studs, walls, pin ...)") from None
            raise
        s = store.set_tolerance(args.set, tol, args.scale)
    except store.UnknownSet:
        print(f"no set {args.set!r}", file=sys.stderr)
        return 2
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    _out(args, {"set": s.id, "clearance": tol.value, "scale": args.scale},
         f"{s.id}: clearance {tol.value} ({tol.mm:g} mm) {where}")
    return 0


def cmd_steps(args: argparse.Namespace) -> int:
    """A set's building steps from its printed instructions: read from LEGO's PDFs, or a step list (CSV)."""
    from cxscale.sets import booklet

    try:
        s = store.get(args.set)
    except store.UnknownSet:
        print(f"no set {args.set!r}; see: cxscale sets", file=sys.stderr)
        return 2
    try:
        if args.clear:
            s = store.set_booklet(s.id, [])
            _out(args, {"set": s.id, "steps": 0}, f"{s.id}: steps from the instructions taken off")
            return 0
        if args.pdfs:
            def progress(done: int, total: int, msg: str) -> None:
                if not args.json:
                    print(f"  {msg}", file=sys.stderr)
            s, reading, review = booklet.read_set(s.id, [Path(f).read_bytes() for f in args.pdfs], progress)
            problems = [*reading.check.lines(), *reading.notes]
            _out(args, {"set": s.id, "steps": len(s.booklet), "summary": reading.summary(), "problems": problems,
                        "review": str(review)},
                 "\n".join([f"{s.id}: {reading.summary()}", *(f"  - {x}" for x in problems), f"review: {review}"]))
        elif args.list:
            s, found = booklet.load_list(s.id, Path(args.list).read_text(encoding="utf-8-sig"))
            _out(args, {"set": s.id, "steps": len(s.booklet), "problems": found.lines()},
                 "\n".join([f"{s.id}: {len(s.booklet)} steps from {args.list}", *(f"  - {x}" for x in found.lines())]))
        if args.export:
            Path(args.export).write_text(booklet.to_csv(s), encoding="utf-8")
            if not args.json:
                print(f"step list written to {args.export}")
        if not (args.pdfs or args.list or args.export):
            found = booklet.check(s, s.booklet)
            _out(args, {"set": s.id, "steps": len(s.booklet), "problems": found.lines()},
                 "\n".join([f"{s.id}: {len(s.booklet)} steps from its instructions",
                            *(f"  - {x}" for x in found.lines())]))
    except (OSError, ValueError) as e:
        print(f"steps: {e}", file=sys.stderr)
        return 2
    return 0


def _sized(s: Any) -> str:
    """A set's parts and pieces: ``3 parts, 9 pieces``."""
    return f"{_n(len(s.parts), 'part')}, {_n(sum(p.qty for p in s.parts), 'piece')}"


def _taken(set_id: str, replace: bool) -> bool:
    """Would a new set take the place of one with this id (and wasn't that asked for)? Then it says so."""
    if replace:
        return False
    try:
        there = store.get(set_id)
    except store.UnknownSet:
        return False
    print(f"there is a set {there.id} already ({there.name}, {_n(len(there.parts), 'part')}): give --replace to put "
          f"this one in its place (its builds stay), or --id for another id", file=sys.stderr)
    return True


def _id_from(stem: str) -> str:
    """A set id from a file's name: ``My Castle (v2).ldr`` is ``My-Castle-v2``."""
    s = re.sub(r"[^A-Za-z0-9_.-]+", "-", stem).strip("-._")[:41].rstrip("-._")
    if s and not SET_ID.match(s):          # a name Windows keeps for a device, like nul
        s += "-set"
    return s or "imported"


def _report_lines(report: Any) -> str:
    """An import's notes (what could not be matched) as lines under the 'added' line."""
    return "".join(f"\n  {line}" for line in report.lines())


def cmd_import(args: argparse.Namespace) -> int:
    from cxscale.sets import importers

    path = Path(args.file)
    report = importers.ImportReport()
    set_id = args.id or _id_from(path.stem)
    try:
        if path.suffix.lower() == ".io":
            s = importers.from_io(path.read_bytes(), set_id, args.name, report, fallback=path.stem)
        else:
            s = importers.from_text(path.read_text(encoding="utf-8", errors="replace"), set_id,
                                    args.name, path.name, report)
    except (OSError, ValueError) as e:
        print(f"could not import: {e}", file=sys.stderr)
        return 2
    if _taken(s.id, args.replace):
        return 2
    replaced = any(x.id == s.id for x in store.list_sets())
    store.save(s)
    _out(args, {"id": s.id, "parts": len(s.parts), "replaced": replaced, "report": report.model_dump()["notes"]},
         f"added {s.id}: {_sized(s)}"
         + (f" (in place of the set {s.id} there was)" if replaced else "") + _report_lines(report))
    return 0


def cmd_example(args: argparse.Namespace) -> int:
    """Add the example set CXscale ships: a 1974 Porsche 911 Turbo, with its building steps."""
    from cxscale.sets import example

    try:
        s, report, added = example.add_example(replace=args.replace)
    except (OSError, ValueError) as e:
        print(f"could not add the example: {e}", file=sys.stderr)
        return 2
    text = (f"added {s.id}: {s.name}, {_sized(s)}, {_n(len(s.steps), 'building step')}" if added
            else f"{s.id} ({s.name}) is already one of your sets; --replace puts it back as it ships")
    _out(args, {"id": s.id, "name": s.name, "parts": len(s.parts), "added": added},
         text + (_report_lines(report) if added else "")
         + f"\nnext: cxscale build {s.id} --scale 2")
    return 0


def cmd_fetch(args: argparse.Namespace) -> int:
    """A set's parts list from Rebrickable, by its number."""
    from cxscale.sets import importers

    st = settings_mod.load()
    key = (args.key or "").strip() or settings_mod.rebrickable_key(st)
    if not key:
        print("this needs a Rebrickable API key (free: rebrickable.com, Settings, API). Give it once with --key; "
              "it is kept in settings.json", file=sys.stderr)
        return 2
    report = importers.ImportReport()
    try:
        s = importers.from_rebrickable(args.number, key, args.id, report)
    except ValueError as e:
        print(f"could not fetch it: {e}", file=sys.stderr)
        return 2
    if args.key:                        # kept only once it has worked
        st.rebrickable_api_key = args.key.strip()
        settings_mod.save(st)
    if _taken(s.id, args.replace):
        return 2
    store.save(s)
    _out(args, {"id": s.id, "name": s.name, "parts": len(s.parts), "report": report.model_dump()["notes"]},
         f"added {s.id} {s.name}: {_sized(s)}"
         + _report_lines(report))
    return 0
