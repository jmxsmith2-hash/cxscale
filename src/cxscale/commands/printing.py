"""Building a set and printing it: build, the scales, fit, a set's builds, the tracker, sharing plates
between printers, exporting a build and freeing the space builds take."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Any

from cxscale.commands.common import _mb, _money, _n, _out
from cxscale.core import settings as settings_mod
from cxscale.core.paths import builds_dir
from cxscale.core.scale import SCALES, label
from cxscale.core.tolerance import PRESET_MM
from cxscale.sets import store


def cmd_scales(args: argparse.Namespace) -> int:
    scales = [label(s) for s in SCALES]
    clearance = {t.value: mm for t, mm in PRESET_MM.items()}
    _out(args, {"scales": scales, "clearance_mm_per_wall": clearance}, "scales: " + " ".join(scales)
         + "\nclearance: " + ", ".join(f"{k} {v:g} mm" for k, v in clearance.items()))
    return 0


def cmd_builds(args: argparse.Namespace) -> int:
    from cxscale.sets import history

    try:
        s = store.get(args.set)
    except store.UnknownSet:
        print(f"no set {args.set!r}", file=sys.stderr)
        return 2
    builds = history.past_builds(s.id)
    lines = [f"{s.id}: {len(builds)} build{'' if len(builds) == 1 else 's'}" if builds
             else f"{s.id}: not built yet. To build it: cxscale build {s.id} --scale 2"]
    sizes = {b.folder: history.size_on_disk(builds_dir() / s.id / b.folder) for b in builds}
    for b in builds:
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(b.built_at))
        lines.append(f"  {b.scale_label:<6} {b.clearance:<7}{' draft' if b.draft else '      '}  {when}  "
                     f"{b.parts}/{b.parts_total} parts, {b.pieces} pieces, {b.plates} plates, "
                     f"about {b.filament_g:g} g{_money(b.filament_g)} and {b.hours:g} h, {_mb(sizes[b.folder])}"
                     + (f"  ({b.failed} failed)" if b.failed else ""))
    data: dict[str, Any] = {"set": s.id, "builds": [{**b.model_dump(), "bytes": sizes[b.folder]} for b in builds]}
    if args.at is not None:
        est = history.estimate(s.id, args.at, settings_mod.load().draft)
        data["estimate"] = est.model_dump() if est else None
        if est is None:
            lines.append(f"no build with every part made to work out {label(args.at)} from")
        elif est.exact:
            lines.append(f"at {label(args.at)}: about {est.filament_g:g} g{_money(est.filament_g)} and {est.hours:g} h "
                         f"(the {est.from_folder} build)")
        elif est.also_from:
            lines.append(f"at {label(args.at)}: about {est.filament_g:g} g{_money(est.filament_g)} and {est.hours:g} h, "
                         f"worked out from the {est.from_folder} and {est.also_from} builds (filament grows as "
                         f"scale^{est.power_g:g} between them, time as scale^{est.power_h:g})")
        else:
            lines.append(f"at {label(args.at)}: about {est.filament_g:g} g{_money(est.filament_g)} and {est.hours:g} h, "
                         f"scaled from the {est.from_folder} build (rough: by the cube of the scale; a build at a "
                         f"second scale makes it closer)")
    _out(args, data, "\n".join(lines))
    return 0


def cmd_clean(args: argparse.Namespace) -> int:
    """How much space builds take, and deleting the ones you no longer need."""
    from cxscale.core.paths import FolderBusy
    from cxscale.sets import history

    known = {s.id for s in store.list_sets()}
    if args.set and not history.build_folders(args.set):
        print(f"{args.set} has no builds" if args.set in known else f"no builds of {args.set!r}", file=sys.stderr)
        return 2
    sets = [args.set] if args.set else history.built_sets()
    chosen: list[tuple[str, str]] = []
    rows: list[dict[str, Any]] = []
    for sid in sets:
        folders = [p.name for p in history.build_folders(sid)]
        newest = {b.folder: i for i, b in enumerate(history.past_builds(sid))}
        gone = sid not in known
        for f in folders:
            take = (args.all or (args.orphans and gone) or (args.drafts and f.endswith("-draft"))
                    or f in (args.build or []) or (args.keep is not None and newest.get(f, 0) >= args.keep))
            size = history.size_on_disk(builds_dir() / sid / f)
            rows.append({"set": sid, "build": f, "bytes": size, "set_deleted": gone, "remove": bool(take)})
            if take:
                chosen.append((sid, f))
    for b in args.build or []:
        if args.set and not any(r["build"] == b for r in rows):
            print(f"{args.set} has no build {b!r}; see: cxscale builds {args.set}", file=sys.stderr)
            return 2
    picking = args.all or args.orphans or args.drafts or args.build or args.keep is not None
    if not picking:
        total = sum(r["bytes"] for r in rows)
        lines = [f"builds: {_mb(total)} in {len(rows)} build{'' if len(rows) == 1 else 's'}"]
        for r in sorted(rows, key=lambda r: -r["bytes"]):
            lines.append(f"  {_mb(r['bytes']):>10}  {r['set']}/{r['build']}"
                         + ("  (the set is deleted)" if r["set_deleted"] else ""))
        if rows:
            lines.append("free space with --build NAME, --drafts, --keep N (the newest N of each set), --orphans "
                         "(sets that are deleted) or --all; --dry-run to see first")
        _out(args, {"builds": rows, "bytes": total}, "\n".join(lines))
        return 0
    if args.dry_run:
        size = sum(r["bytes"] for r in rows if r["remove"])
        lines = [f"would delete {len(chosen)} build{'' if len(chosen) == 1 else 's'}, {_mb(size)}"]
        lines += [f"  {sid}/{f}" for sid, f in chosen]
        _out(args, {"would_remove": [f"{a}/{b}" for a, b in chosen], "bytes": size}, "\n".join(lines))
        return 0
    freed, done, busy = 0, [], []
    for sid, f in chosen:
        try:
            freed += history.remove_build(sid, f)
            done.append(f"{sid}/{f}")
        except FolderBusy as e:
            busy.append(str(e))
    lines = [f"deleted {len(done)} build{'' if len(done) == 1 else 's'}, freed {_mb(freed)}"
             + (" (what you checked on the tracker is kept)" if done else "")] + [f"  {d}" for d in done]
    lines += [f"  ! {b}" for b in busy]
    _out(args, {"removed": done, "bytes": freed, "busy": busy}, "\n".join(lines))
    return 1 if busy else 0


def cmd_export(args: argparse.Namespace) -> int:
    """One of a set's builds as a .zip: to move it to another computer, or send it to someone with a printer."""
    from cxscale.sets import history

    folder = args.build or next((b.folder for b in history.past_builds(args.set)), None)
    if folder is None:
        print(f"{args.set} has no builds (see: cxscale builds {args.set})", file=sys.stderr)
        return 2
    dest = Path(args.out or f"{args.set}-{folder}.zip")
    try:
        history.zip_build(args.set, folder, dest)
    except ValueError as e:
        print(f"{e} (see: cxscale builds {args.set})", file=sys.stderr)
        return 2
    _out(args, {"file": str(dest), "bytes": dest.stat().st_size}, f"wrote {dest} ({_mb(dest.stat().st_size)})")
    return 0


def cmd_fit(args: argparse.Namespace) -> int:
    """Before building: which parts are too big for the bed at a scale, and how big the model comes out."""
    from cxscale.sets import preview

    try:
        s = store.get(args.set)
    except store.UnknownSet:
        print(f"no set {args.set!r}; see: cxscale sets", file=sys.stderr)
        return 2
    want = next(((axis, cm) for axis in preview.AXES if (cm := getattr(args, axis, None)) is not None), None)
    sized = None
    if want is not None and settings_mod.ldraw_dir() is None:
        print("a size needs the LDraw library, which has each part's shape: cxscale setup downloads it",
              file=sys.stderr)
        return 2
    if want is not None:
        axis, cm = want
        at_1x = preview.preview(s, 1).model_mm
        if at_1x is None:
            print(f"{s.id} has no model to size: a size works for a set from a model file (.ldr, .mpd, .io), "
                  "where CXscale can see how its pieces go together", file=sys.stderr)
            return 2
        try:
            sized = preview.scale_for(at_1x, axis, cm * 10)
        except ValueError as e:
            print(e, file=sys.stderr)
            return 2
    scale = sized.options[0].scale if sized else (args.scale if args.scale is not None else 2.0)
    p = preview.preview(s, scale)
    bed = " x ".join(f"{v:g}" for v in p.bed_mm)
    if p.unknown and not p.from_build and settings_mod.ldraw_dir() is None:
        # nothing to size the parts from: say so, rather than "every part fits" over a list of every part
        _out(args, p.model_dump(), f"{s.id} at {p.scale_label}: no part could be sized, as the LDraw library isn't "
                                   "set up (it has each part's shape). cxscale setup downloads it.")
        return 0
    fits = "every part fits" if not p.unknown else "every part it could size fits"
    lines = [f"{s.id} at {p.scale_label} on a {bed} mm bed: "
             + (fits if not p.oversize else f"{len(p.oversize)} part{'' if len(p.oversize) == 1 else 's'} too big to lie straight")
             + (f" (sizes from the {p.from_build} build, scaled)" if p.from_build else " (sizes from LDraw's boxes)")]
    words = {"across": "fits across the bed at an angle", "cut": "cut into pieces that fit",
             "own": "too big: its own file, not on the plates (split_big is off)"}
    for o in p.oversize:
        lines.append(f"  {o.copies} x {o.id:<10} {' x '.join(f'{d:g}' for d in o.dims_mm)} mm: {words[o.how]}  {o.name}")
    if p.model_mm:
        lines.append("the model: about " + " x ".join(f"{d / 10:.1f}" for d in p.model_mm) + " cm (wide, deep, tall)")
    if p.unknown:
        lines.append(f"no size for {', '.join(p.unknown)} (not in LDraw)")
    if sized:
        lines[:0] = _sized_lines(sized)
    _out(args, {**p.model_dump(), **({"scale_for": sized.model_dump()} if sized else {})}, "\n".join(lines))
    return 0


def _sized_lines(sized: Any) -> list[str]:
    """"for 30 cm tall: 2.5x makes it 29.6 cm (1% under); 3x makes it 35.5 cm (18% over)", and what follows."""
    words = {"width": "wide", "depth": "deep", "height": "tall"}
    i = ("width", "depth", "height").index(sized.axis)

    def one(o: Any) -> str:
        off = round(abs(o.off_by) * 100)
        how = "exactly right" if off == 0 else f"{off}% {'over' if o.off_by > 0 else 'under'}"
        return f"{o.label} makes it {o.model_mm[i] / 10:.1f} cm ({how})"

    lines = [f"for {sized.want_mm / 10:g} cm {words[sized.axis]}: " + "; ".join(one(o) for o in sized.options)]
    if sized.note:
        lines.append(f"  that size is {sized.note}")
    return lines


def _not_built(e: Any) -> str:
    """A ``progress.NotBuilt``'s message, with the command that builds it."""
    return e.args[0] + (f"\n  {e.command}" if getattr(e, "command", "") else "")


def _stock_note(c: dict) -> str:
    """"; you have 400 g: short 120 g, buy 1 spool" when you keep count of that color."""
    if c.get("on_hand") is None:
        return ""
    if not c.get("short_g"):
        return f"; you have {c['on_hand']:g} g, enough"
    n = c["spools_to_buy"]
    return f"; you have {c['on_hand']:g} g: short {c['short_g']:g} g, buy {n} spool{'' if n == 1 else 's'}"


def _duration(sec: float) -> str:
    sec = max(0, round(sec))
    h, m, s = sec // 3600, sec // 60 % 60, sec % 60
    return f"{h} h {m} min" if h else f"{m} min {s:02d} s" if m else f"{s} s"


def cmd_build(args: argparse.Namespace) -> int:
    from cxscale.sets.run import build_set

    try:
        s = store.get(args.set)
    except store.UnknownSet:
        print(f"no set {args.set!r}; see: cxscale sets", file=sys.stderr)
        return 2

    from cxscale.core.eta import BuildClock

    clock = BuildClock()

    def progress(done: int, total: int, msg: str) -> None:
        if not args.json:
            left = clock.left()
            about = f"  (about {_duration(left)} left)" if left is not None else ""
            print(f"  {done}/{total} {msg}{about}", file=sys.stderr)

    settings = settings_mod.load()
    if args.draft is not None:          # for this build only: the saved setting stays as it is
        settings = settings.model_copy(update={"draft": args.draft})
    if args.cloth is not None:          # (and the same for the cloth thickness)
        settings = settings.model_copy(update={"cloth_min_mm": args.cloth})
    r = build_set(s, args.scale, args.clearance, settings=settings, progress=progress, plates=not args.no_plates,
                  gap_mm=args.gap, merge_prints=args.merge, force=args.force, instructions=not args.no_instructions,
                  by_step=True if args.step_files else args.by_step, step_files=args.step_files, clock=clock,
                  any_color=args.any_color)
    ok = [p for p in r.parts if p.status == "ok"]
    if not r.unchanged:
        from cxscale.core import phone

        phone.build_ended(f"{s.name} at {r.scale_label}", True, clock.elapsed(), wait=True)
    own = "".join(f", {j} {c:g} mm" for j, c in r.joint_clearances.items())
    text = ([f"{r.set_id} at {r.scale_label}, clearance {r.clearance} ({r.clearance_mm:g} mm{own}): "
            f"{len(ok)}/{len(r.parts)} parts, {int(r.totals['pieces'])} pieces, "
            f"about {r.totals['filament_g']:g} g{_money(r.totals['filament_g'])} and {r.totals['hours']:g} h",
            f"files: {r.out_dir}"] + ([r.plate_summary] if r.plate_summary else [])
            + ([f"building instructions: {Path(r.out_dir) / r.instructions}"] if r.instructions else [])
            + [f"  ! {w}" for w in r.warnings])
    if r.unchanged:
        text.insert(1, "already built, nothing changed (--force builds it again)")
    elif r.built_again_for:
        text.insert(1, "built again because of " + ", ".join(r.built_again_for))
    if args.timings:
        text.append("timings: " + ", ".join(f"{k} {v:g} s" for k, v in r.timings.items()))
    _out(args, r.model_dump(), "\n".join(text))
    return 0 if len(ok) == len(r.parts) else 1


def cmd_share(args: argparse.Namespace) -> int:
    """Share the plates still to print between printers: which plates go on which, and when each is done."""
    from cxscale.sets import progress

    if not args.printers and not args.count:
        print("name the printers (--printers A B) or say how many like this one (--count 2)", file=sys.stderr)
        return 2
    try:
        s = store.get(args.set)
        tol = args.clearance or s.tolerance_for(args.scale, settings_mod.load().clearance_by_scale)
        v = progress.share(s.id, args.scale, tol, args.printers, args.count)
    except store.UnknownSet:
        print(f"no set {args.set!r}; see: cxscale sets", file=sys.stderr)
        return 2
    except (progress.NotBuilt, ValueError) as e:
        print(_not_built(e) if isinstance(e, progress.NotBuilt) else e, file=sys.stderr)
        return 2
    if not any(p.plates for p in v.printers):
        _out(args, v.model_dump(), f"{v.set_id} at {v.scale_label}, {v.clearance}: nothing left to print, every plate "
             "is checked off" + ("; see what's left out below" if v.left_out else "")
             + "".join(f"\n  left out: {why}" for why in v.left_out))
        return 0
    lines = [f"{v.set_id} at {v.scale_label}, {v.clearance}: done in about {v.hours:g} h on "
             f"{_n(len(v.printers), 'printer')} (about {v.hours_alone:g} h on one)"]
    for p in v.printers:
        if not p.plates:
            lines.append(f"{p.name}: nothing to print (fewer plates than printers)")
            continue
        lines.append(f"{p.name}: {_n(len(p.plates), 'plate')}, about {p.hours:g} h and {p.grams:g} g; spools: "
                     f"{', '.join(p.colors) or 'none'}")
        lines += [f"  plate {sp.number} ({sp.color}): {sp.file} plate {sp.file_plate}, {sp.hours:g} h"
                  for sp in p.plates]
    lines += [f"  left out: {why}" for why in v.left_out]
    _out(args, v.model_dump(), "\n".join(lines))
    return 0


def cmd_progress(args: argparse.Namespace) -> int:
    """Check off plates as they come off the printer, see what is left, and reprint just the pieces that failed."""
    from cxscale.sets import progress

    try:
        s = store.get(args.set)
        tol = args.clearance or s.tolerance_for(args.scale, settings_mod.load().clearance_by_scale)
        ref = (s.id, args.scale, tol)
        if args.reset:
            progress.reset(*ref)
        for n in dict.fromkeys(n for run in args.done or [] for n in run):
            progress.check_off(*ref, n)
        for n in dict.fromkeys(n for run in args.undo or [] for n in run):
            progress.check_off(*ref, n, done=False)
        if args.failed:
            color = args.color
            if not color:                   # the part's one color in the set, or say which there are
                pid = args.failed.strip().lower()
                there = list(dict.fromkeys(p.color for p in s.parts if p.id == pid))
                if not there:
                    print(f"the set has no part {args.failed} (see: cxscale parts {s.id})", file=sys.stderr)
                    return 2
                if len(there) > 1:
                    print(f"{pid} is in {len(there)} colors: say which, " + " or ".join(f"--color {c}" for c in there),
                          file=sys.stderr)
                    return 2
                color = there[0]
            progress.fail(*ref, args.failed, color, args.count)
        made = None
        if args.reprint:
            made = progress.reprint(*ref)
        if args.reprinted:
            progress.reprinted(*ref)
        v = progress.view(*ref)
    except store.UnknownSet:
        print(f"no set {args.set!r}; see: cxscale sets", file=sys.stderr)
        return 2
    except (progress.NotBuilt, ValueError) as e:
        print(_not_built(e) if isinstance(e, progress.NotBuilt) else e, file=sys.stderr)
        return 2
    lines = [f"{v.set_id} at {v.scale_label}, {v.clearance}: {len(v.plates) - v.plates_left} of {len(v.plates)} plates "
             f"done, {v.pieces_printed} of {_n(v.pieces_on_plates, 'piece')}; left: {_n(v.pieces_left, 'piece')}, about "
             f"{v.filament_g_left:g} g{_money(v.filament_g_left)} and {v.hours_left:g} h"]
    lines += [f"  still to load: {c['color']} {c['grams']:g} g{_money(c['grams'])}, {_n(c['pieces'], 'piece')} "
              + (f"on {_n(c['plates'], 'plate')}" if c['plates'] else "to reprint") + _stock_note(c)
              for c in v.colors_left]
    lines += [f"  [{'x' if p.done else ' '}] plate {p.number} ({p.color}): {_n(p.pieces, 'piece')}" for p in v.plates]
    lines += [f"  to reprint: {f['count']} x {f['id']} {f['name']} ({f['color']})" for f in v.failed]
    lines += [f"  too big for the plates: {t['count']} x {t['file']}" for t in v.too_big]
    if made:
        path, own = made
        lines += ([f"reprint: {path}"] if path else []) + [f"  print its own file (it has a print): {o}" for o in own]
    _out(args, v.model_dump(), "\n".join(lines))
    return 0
