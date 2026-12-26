"""``cxscale``: the one command.

    cxscale                          open the window
    cxscale app                      run the window's server in this terminal until Ctrl+C
    cxscale scales                   the scales (1x to 10x, every 0.5, and 3.24x) and the clearance presets
    cxscale sets                     the sets, with the clearance chosen for each scale
    cxscale build SET --scale 3.5    build a set (--clearance jam|wedge|grip|firm|press|zero|snug|tight|easy|normal|loose; --gap MM; --cloth MM; --no-merge; --no-plates; --no-instructions; --force; --timings; --json)
    cxscale clearance SET loose      choose a set's clearance (--scale 3.5 for just that scale)
    cxscale builds SET               the builds a set already has (--at 4: about what a build at 4x would take)
    cxscale rename SET "New name"    give a set a new name (--notes "..." for its notes)
    cxscale parts SET                a set's parts list with LDraw's names (--csv FILE to save it, --missing)
    cxscale delete SET               delete a set you added (a built-in one goes back as it shipped)
    cxscale undelete SET             bring back the set last deleted under that number, as it was
    cxscale undo SET                 take back a set's last recolor or swap
    cxscale clean                    the space builds take (--drafts, --keep N, --orphans, --all to free it)
    cxscale combine NEW SET SET ...  several sets as one, printed on shared plates
    cxscale export SET [BUILD]       a build as one .zip, to move it or send it to someone with a printer
    cxscale backup [FILE]            your sets, settings, printers and tracker progress in one .zip
    cxscale restore FILE             put a backup back (--dry-run to see what it holds first)
    cxscale where PART               the sets that use a part, and in which colors
    cxscale recolor SET OLD NEW      print one of a set's colors in another (--part ID: of one part)
    cxscale plain SET PART           print a part plain, its printed pattern left off (--off: with it again)
    cxscale any-color SET           print a set in any color: plates packed by size, to use up old spools (--off)
    cxscale swap SET OLD NEW         replace a part by another (one LDraw doesn't have, by one it does)
    cxscale copy SET NEW_ID          a copy of a set, to change without touching the first
    cxscale filament red 1000        the filament you have (+1000 adds a spool); the tracker says what to buy
    cxscale fit SET --scale 7        before building: the parts too big for the bed, and the model's size
    cxscale example                  add the example set (a Porsche 911 Turbo with its building steps) to try things on
    cxscale import FILE --id ID      make a set from a .csv parts list, a BrickLink .xml, an .ldr/.mpd model or a Studio .io
    cxscale part ID --scale 2        build one LDraw part and say where the STL is (--again: make its solid afresh)
    cxscale phone URL                a phone alert when a long build ends, through ntfy (--test sends one, --off)
    cxscale solids                   the big parts' solids made before Blender's step was improved (--again: make them afresh)
    cxscale prebuild --scale 2       build the whole parts library at one scale (--plan to see the cost first)
    cxscale coupon --scale 2         a test-fit print: a pin and an axle with a block each
    cxscale setup                    download the LDraw library if it is missing, find Blender (--solids: then make the solids)
    cxscale doctor                   check LDraw and Blender are found
    cxscale stop                     stop the app, its pre-build, a pre-build in another terminal, and Blender
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import signal
import socket
import sys
import textwrap
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

from cxscale import __version__
from cxscale.commands.common import _mb, _n, _out
from cxscale.commands.figures import cmd_minifigure, cmd_photo_colors
from cxscale.commands.printer import (
    cmd_coupon,
    cmd_display,
    cmd_emblem,
    cmd_filament,
    cmd_fit_test,
    cmd_phone,
    cmd_printer,
)
from cxscale.commands.printing import (
    cmd_build,
    cmd_builds,
    cmd_clean,
    cmd_export,
    cmd_fit,
    cmd_progress,
    cmd_scales,
    cmd_share,
)
from cxscale.commands.sets import (
    cmd_any_color,
    cmd_clearance,
    cmd_combine,
    cmd_copy,
    cmd_delete,
    cmd_example,
    cmd_fetch,
    cmd_import,
    cmd_official,
    cmd_parts,
    cmd_place,
    cmd_plain,
    cmd_recolor,
    cmd_rename,
    cmd_sets,
    cmd_steps,
    cmd_swap,
    cmd_undelete,
    cmd_undo,
    cmd_where,
)
from cxscale.commands.tour import cmd_tour
from cxscale.core import firstrun, report
from cxscale.core import settings as settings_mod
from cxscale.core.paths import home
from cxscale.core.scale import check_scale, label
from cxscale.core.tolerance import FIT_RANGE, JOINTS, TESTED_JOINTS, Tolerance, choices, parse

DEFAULT_PORT = 8765
POLL = 1.0              # seconds between looks at a running pre-build and the stop flag


def _scale(text: str) -> float:
    try:
        return check_scale(float(text.rstrip("xX")))
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from None


def _cm(text: str) -> float:
    """A size in cm, like 30 or 30cm (a fit's --height)."""
    try:
        v = float(text.lower().removesuffix("cm").strip())
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number of cm") from None
    if not v > 0:
        raise argparse.ArgumentTypeError("the size must be more than 0 cm")
    return v


def _gap(text: str) -> float:
    lo, hi = settings_mod.PLATE_GAP_RANGE
    try:
        v = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number of mm") from None
    if not lo <= v <= hi:
        raise argparse.ArgumentTypeError(f"the space between parts is {lo:g} to {hi:g} mm")
    return v


def _cloth(text: str) -> float:
    lo, hi = settings_mod.CLOTH_RANGE
    try:
        v = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number of mm") from None
    if not lo <= v <= hi:
        raise argparse.ArgumentTypeError(f"cloth is made {lo:g} to {hi:g} mm thick (0: as drawn)")
    return v


def _bed(text: str) -> tuple[float, float, float]:
    try:
        w, d, h = (float(v) for v in text.lower().split("x"))
    except ValueError:
        raise argparse.ArgumentTypeError("the bed is width x depth x height in mm, like 256x256x256") from None
    try:
        return settings_mod.check_bed((w, d, h))
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from None


def _currency(text: str) -> str:
    if len(text.strip()) > 4:
        raise argparse.ArgumentTypeError("a currency sign is at most 4 characters, like $ or EUR")
    return text.strip()


def _slots(text: str) -> int:
    if not text.isdigit() or int(text) < 1:
        raise argparse.ArgumentTypeError("the AMS holds 1 or more filaments")
    return int(text)


def _plates(text: str) -> list[int]:
    """A plate's number, or a run of them: ``5``, ``1-5`` (and ``1-5,8``)."""
    out: list[int] = []
    for bit in text.split(","):
        m = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", bit)
        if not m or int(m[1]) < 1:
            raise argparse.ArgumentTypeError(f"{bit.strip()!r} isn't a plate's number or a run of them like 1-5")
        lo, hi = int(m[1]), int(m[2] or m[1])
        out.extend(range(min(lo, hi), max(lo, hi) + 1))
    return out


def _pieces(text: str) -> int:
    if not text.isdigit() or int(text) < 1:
        raise argparse.ArgumentTypeError("count at least one piece")
    return int(text)


def _count(text: str) -> int:
    if not text.isdigit() or not 1 <= int(text) <= 50:
        raise argparse.ArgumentTypeError("1 to 50 printers")
    return int(text)


def _price(text: str) -> float:
    try:
        v = float(text.lstrip("$€£¥"))
    except ValueError:
        raise argparse.ArgumentTypeError("a price, like 19.99") from None
    if v < 0:
        raise argparse.ArgumentTypeError("a price is 0 or more")
    return v


def _grams(text: str) -> float:
    try:
        v = float(text.rstrip("gG"))
    except ValueError:
        raise argparse.ArgumentTypeError("grams, like 1000") from None
    if v <= 0:
        raise argparse.ArgumentTypeError("a spool holds more than 0 g")
    return v


def _keep(text: str) -> int:
    if not text.isdigit():
        raise argparse.ArgumentTypeError("how many builds to keep: 0 or more")
    return int(text)


def _tol(text: str) -> Tolerance:
    try:
        return parse(text)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from None


def cmd_backup(args: argparse.Namespace) -> int:
    """Your sets, settings, printers, tracker progress and the rest in one .zip (not the builds: they are remade)."""
    from cxscale.core import backup

    dest = Path(args.file or f"cxscale-backup-{time.strftime('%Y-%m-%d')}.zip")
    backup.write(dest, with_key=args.with_key)
    _out(args, {"file": str(dest), "bytes": dest.stat().st_size},
         f"wrote {dest} ({_mb(dest.stat().st_size)})" + ("" if args.with_key else "; the Rebrickable key isn't in it "
                                                         "(--with-key puts it in)"))
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    """Put a backup back: sets, settings, progress and the rest. This computer's LDraw and Blender stay as they are."""
    from cxscale.core import backup

    try:
        done = backup.restore(Path(args.file).read_bytes(), dry_run=args.dry_run)
    except (OSError, backup.BackupError) as e:
        print(f"could not restore: {e}", file=sys.stderr)
        return 2
    what = "would put back" if args.dry_run else "put back"
    lines = [f"{what}: {len(done.sets)} set{'' if len(done.sets) == 1 else 's'}"
             + (f" ({', '.join(done.sets)})" if done.sets else "")
             + f", {done.progress} tracker file{'' if done.progress == 1 else 's'}"
             + (", the settings and printers" if done.settings else "")
             + (f", {len(done.other)} other file{'' if len(done.other) == 1 else 's'}" if done.other else ""),
             f"from a backup made {done.made_at or 'at an unknown time'} by CXscale {done.made_by or '?'}"]
    lines += [f"  left out (it can't be read): {name}" for name in done.skipped]
    _out(args, done.model_dump(), "\n".join(lines))
    return 0


def cmd_prebuild(args: argparse.Namespace) -> int:
    from cxscale.library import cutpool, prebuild, remesh
    from cxscale.library.build import PartBuilder

    builder = PartBuilder()
    if builder.library is None:
        print("the LDraw library wasn't found; see: cxscale doctor", file=sys.stderr)
        return 2
    p = prebuild.plan(builder, args.scale, args.clearance, solids=args.solids, fine=args.fine)
    what = "solids for every scale" if args.solids else f"{label(args.scale)} at {args.clearance.value}"
    if args.fine:
        what += f", solids at {label(prebuild.FINE_SCALE)} detail"
    finer = "for every scale" if args.fine else "for this scale"
    again = f" ({p['remade']} made again, finer {finer})" if p.get("remade") else ""
    text = f"{what}: {p['left']} of {p['parts']} parts still to build{again}, about {p['gb']:g} GB and {p['hours']:g} h"
    if args.plan:
        _out(args, p, text)
        return 0
    print(text + "  (Ctrl+C stops; run it again to carry on)", file=sys.stderr)
    prebuild.clear_stop()                       # a flag left from an earlier stop must not end this run
    prebuild.mark_running()
    prebuild.save_choice(True, args.scale, args.clearance, args.solids, args.fine)   # like the window's switch: the app carries on if this is cut off
    run = prebuild.Prebuild(make_builder=lambda: builder)
    run.start(args.scale, args.clearance, solids=args.solids, fine=args.fine)
    try:
        last = time.time()
        while run.running():
            time.sleep(POLL)
            if prebuild.stop_requested():
                run.stop()
                print("stop asked for: finishing this part...", file=sys.stderr)
                break
            if time.time() - last >= 5:
                last = time.time()
                v = run.view()
                print(f"  {v['done']}/{v['total']} {v['current']}", file=sys.stderr)
        while run.running():
            time.sleep(POLL)
    except KeyboardInterrupt:
        run.stop()
        remesh.stop_all()                       # don't leave a Blender working on a part nobody is waiting for
        cutpool.close()
        print("stopping...", file=sys.stderr)
        while run.running():
            time.sleep(POLL)
    finally:
        prebuild.unmark_running()
        prebuild.save_choice(False, args.scale, args.clearance, args.solids, args.fine)   # ended, so it is off, as in the window
    v = run.view()
    if v["state"] != "stopped":         # (not one you stopped yourself)
        from cxscale.core import phone

        phone.build_ended(f"The pre-build at {label(args.scale)}", v["state"] == "done", time.time() - run.began,
                          v["error"] or "", wait=True)
    _out(args, v, f"{v['state']}: {v['done']}/{v['total']} parts, {v['failed']} failed" + (f" ({v['error']})" if v["error"] else ""))
    return 0 if v["state"] in ("done", "stopped") else 1


def cmd_part(args: argparse.Namespace) -> int:
    from cxscale.library.build import PartBuilder
    from cxscale.sets.buildinfo import OPEN_PART

    builder = PartBuilder()
    if args.again:
        builder.forget(args.id)
    res = builder.build([args.id], args.scale, args.clearance)[0]
    _out(args, res.model_dump(), f"{' '.join(filter(None, (res.pid, res.name)))}: {res.status}"
         + (f", {' x '.join(str(d) for d in res.dims_mm or [])} mm, {res.holes_cleared} holes widened, "
            f"{res.studs_eased} studs, {res.tubes_eased} tubes, {res.teeth_eased} gear teeth, "
            f"{res.sockets_eased} ball sockets and {res.clips_eased} clips eased"
            + "".join(f", {n} {what}" for n, what in ((res.tubeholes_eased, "tube holes"),
                                                      (res.walls_eased, "places on the inside walls"),
                                                      (res.bars_eased, "bars"), (res.barholes_eased, "bar holes"),
                                                      (res.wheelpins_eased, "wheel pins"),
                                                      (res.grips_eased, "hand grips")) if n)
            + (f", emblem on {res.studs_engraved} studs" if res.studs_engraved else "") + f"\n{res.file}"
            + ("" if res.watertight else f"\n  ! {OPEN_PART}")
            if res.status == "ok" else f" ({res.error})"))
    return 0 if res.status == "ok" else 1


def cmd_solids(args: argparse.Namespace) -> int:
    """The big parts whose solid Blender made before its step was last improved (``PartBuilder.stale``), and with
    --again those made afresh, each at the scale it was made at (their finished parts follow at the next build)."""
    from cxscale.library.build import PartBuilder

    builder = PartBuilder()
    quiet = getattr(args, "json", False)

    def checking(done: int, total: int) -> None:
        if not quiet and total > 500:
            print(f"\rchecking the solids: {done:,}/{total:,}", end="\n" if done == total else "", flush=True)

    old = builder.stale(checking)
    if not old:
        _out(args, {"made": [], "failed": []} if args.again else {"stale": []},
             "Every big part's solid is up to date: nothing to make again.")
        return 0
    if not args.again:
        lines = [f"{_n(len(old), 'big part')} with a solid made before Blender's step was improved"
                 + (" (cxscale solids --again makes them afresh, closer to LDraw's shape)" if old else "")]
        lines += [f"  {pid}  (made at {label(sc)})" for pid, sc in old[:args.show]]
        if len(old) > args.show:
            lines.append(f"  ... and {len(old) - args.show:,} more (--show N)")
        _out(args, {"stale": [{"part": p, "scale": sc} for p, sc in old]}, "\n".join(lines))
        return 0
    from cxscale.library.oldsolids import remake

    if not quiet:
        print(f"making {_n(len(old), 'solid')} afresh, each at the scale it was made at, smallest scale first (Ctrl+C "
              f"stops it: the rest keep their old solid, and the few it was making are made at their next build)",
              flush=True)

    def said(done: int, total: int, sc: float, bad: list[str]) -> None:
        if not quiet:
            for b in bad:
                print(f"  ! {b}", flush=True)
            print(f"  {done:,}/{total:,} (now at {label(sc)})", flush=True)

    made, failed = remake(builder, old, said=said)
    _out(args, {"made": made, "failed": failed},
         f"made {_n(len(made), 'solid')} afresh" + (f", {len(failed)} failed" if failed else "")
         + ("; their parts are cut again at each set's next build" if made else ""))
    return 1 if failed else 0


def _bambu_models() -> list[str]:
    from cxscale.outputs import bambu

    return list(bambu.models())


def _corners(text: str) -> list[tuple[float, float]]:
    pts = [tuple(float(v) for v in pair.split(",")) for pair in text.replace(";", " ").split()]
    if len(pts) != 4 or any(len(p) != 2 for p in pts):
        raise argparse.ArgumentTypeError("four corners: \"x,y x,y x,y x,y\" (top left, top right, bottom right, bottom left)")
    return [(p[0], p[1]) for p in pts]


def cmd_doctor(args: argparse.Namespace) -> int:
    st = settings_mod.load()
    ld, bl = settings_mod.ldraw_dir(st), settings_mod.blender_path(st)
    data = report.facts(st)             # for a problem report: the home folder is written ~
    _out(args, data, "\n".join([
        f"CXscale {__version__}, data in {home()}",
        f"LDraw:   {ld or 'NOT FOUND (set LDRAW_DIR, or ldraw_dir in settings.json)'}",
        f"Blender: {bl or 'NOT FOUND (set BLENDER, or blender_path in settings.json)'}",
        f"Bed:     {' x '.join(f'{v:g}' for v in st.bed_mm)} mm"]))
    if not (ld and bl):
        print("To fix it:", file=sys.stderr)
        if not ld:
            print("  LDraw, the shapes of every part: `cxscale setup` downloads it.", file=sys.stderr)
        if not bl:
            print("  Blender, which repairs each part's shape once: "
                  + ("`cxscale setup --blender` downloads it." if firstrun.portable_blender()
                     else "install it from https://www.blender.org/download/"
                     + (" (or: brew install --cask blender)" if sys.platform == "darwin" else "")
                     + ", then `cxscale setup` finds it."), file=sys.stderr)
    return 0 if ld and bl else 1


def cmd_setup(args: argparse.Namespace) -> int:
    """First-time setup: download LDraw if it is missing, find Blender (--blender: download it, alongside LDraw when
    both are missing), and (--solids) start the solids pre-build."""
    log = (lambda _t: None) if args.json else (lambda t: print(t, file=sys.stderr))
    ld = settings_mod.ldraw_dir()
    downloaded = False
    bl = firstrun.find_blender()
    release = firstrun.portable_blender() if bl is None and getattr(args, "blender", False) else None
    both = ld is None and release is not None
    got: dict[str, Any] = {"blender": bl, "downloaded": False}

    def get_blender() -> None:
        """Download Blender: on its own thread while LDraw downloads when both are missing (the network and
        unpacking overlap, so the two take about as long as the longer one)."""
        say = (lambda t: log(f"Blender: {t.strip()}")) if both else log
        seen: list[str] = []

        def said(done: int, total: int, msg: str) -> None:
            step = f"{msg} {int(10 * done / total) if total else 0}"
            if step not in seen:
                seen.append(step)
                say(f"  {msg}: {done / 1e6:.0f} of {total / 1e6:.0f} MB" if msg.startswith("Download") and total
                    else f"  {msg}: {100 * done // total}%" if total else f"  {msg}...")

        try:
            got["blender"], got["downloaded"] = firstrun.install_blender(progress=said), True
        except (firstrun.SetupError, OSError) as e:
            log(f"Blender: failed: {e}")

    if bl is None and getattr(args, "blender", False) and release is None:
        log(f"CXscale can't download Blender for this computer (it can on Windows and Linux, 64-bit). "
            f"Get Blender {firstrun.BLENDER_MIN} or later from {firstrun.BLENDER_URL}.")
    blender_thread = None
    if both and release is not None:
        log(f"Downloading the LDraw parts library and Blender {firstrun.BLENDER_PORTABLE} side by side, into {home()}")
        blender_thread = threading.Thread(target=get_blender, name="blender-download", daemon=True)
        blender_thread.start()
    if ld is None:
        last = [-1.0]
        tag = "LDraw: " if both else ""

        def progress(done: int, total: int, msg: str) -> None:
            if msg.startswith("Download") and total and done / total - last[0] >= 0.1:
                last[0] = done / total
                log(f"{tag or '  '}{msg}: {done / 1e6:.0f} of {total / 1e6:.0f} MB")
            elif not msg.startswith("Download") and done == 0:
                log(f"{tag or '  '}{msg}...")

        kept, whole = firstrun.download_kept()
        log(tag + ("Unpacking the LDraw parts library (it's downloaded already)" if whole
            else f"Carrying on with the LDraw download ({kept / 1e6:.0f} MB done) from {firstrun.LDRAW_URL}" if kept >= 1e6
            else f"Downloading the LDraw parts library from {firstrun.LDRAW_URL}"))
        try:
            ld, downloaded = firstrun.install_ldraw(progress=progress), True
        except (firstrun.SetupError, OSError) as e:
            log(f"LDraw: failed: {e}")
            if blender_thread is not None:
                blender_thread.join()          # let it finish: a Blender cut off now would only start again
            if args.json:
                print(json.dumps({"ldraw": None, "blender": str(got["blender"]) if got["blender"] else None,
                                  "error": str(e)}, indent=1))
            return 1
    if blender_thread is not None:
        blender_thread.join()
    elif release is not None:
        log(f"Downloading Blender {firstrun.BLENDER_PORTABLE} from {release[0]} into {home()}")
        get_blender()
    bl, bl_downloaded = got["blender"], got["downloaded"]
    data = {"ldraw": str(ld), "ldraw_downloaded": downloaded, "blender": str(bl) if bl else None,
            "blender_downloaded": bl_downloaded}
    get = (f"Get Blender {firstrun.BLENDER_MIN} or later free from {firstrun.BLENDER_URL}, install it, then run "
           "`cxscale setup` again.")
    if firstrun.portable_blender() and not getattr(args, "blender", False):
        get = f"`cxscale setup --blender` downloads it into CXscale's folder. Or: {get[0].lower()}{get[1:]}"
    lines = [f"LDraw:   {ld}" + (" (downloaded)" if downloaded else ""),
             f"Blender: {bl}" + (" (downloaded)" if bl_downloaded else "") if bl else f"Blender: NOT FOUND. {get}"]
    if bl and not args.solids:
        lines.append("Ready to build. (Optional: a set repairs only the parts it uses, the first time. To do every part "
                     "ahead of time, two to four days and about 40 GB: cxscale setup --solids)")
    _out(args, data, "\n".join(lines))
    if bl is None:
        return 1
    if args.solids:
        return cmd_prebuild(argparse.Namespace(scale=2.0, clearance=Tolerance.NORMAL, plan=False, solids=True, json=False))
    return 0


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def cmd_app(args: argparse.Namespace, open_it: bool = False) -> int:
    import uvicorn

    from cxscale.app.server import create_app
    from cxscale.app.window import open_window
    from cxscale.library import cutpool, remesh

    port = args.port
    if not _port_free(port):                    # already running: just show it
        if open_it:
            open_window(f"http://127.0.0.1:{port}/", home() / "browser")
            return 0
        print(f"port {port} is busy: is CXscale already running?", file=sys.stderr)
        return 1
    running: list[Any] = []                     # the server, once made: the window opens as soon as it answers
    if open_it:
        def show() -> None:
            until = time.monotonic() + 15
            while time.monotonic() < until and not (running and running[0].started):
                time.sleep(0.05)
            open_window(f"http://127.0.0.1:{port}/", home() / "browser")

        threading.Thread(target=show, daemon=True).start()
    print(f"CXscale on http://127.0.0.1:{port}/ (Ctrl+C to stop)")
    if sys.stdout is not None and sys.stdout.isatty():      # someone at a terminal: say where to start
        print(("It opens in a window. " if open_it else "Open that address in your browser. ")
              + "New to CXscale? Learn, in its sidebar, has a tour (cxscale tour: one here); cxscale help lists the commands.")
    log: dict[str, Any] = {"log_level": "warning"}
    if sys.stderr is None:      # started by the shortcut (pythonw): no console, so log to a file instead
        import logging

        logging.basicConfig(filename=home() / "cxscale.log", level=logging.WARNING)
        log = {"log_config": None}
    app = create_app(apart=True)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, **log))
    running.append(server)
    app.state.server = server           # lets POST /api/shutdown end the loop
    _server_file().write_text(json.dumps({"pid": os.getpid(), "port": port}), encoding="utf-8")
    try:
        server.run()
    finally:
        _server_file().unlink(missing_ok=True)
        app.state.prebuild.close()
        remesh.stop_all()
        cutpool.close()
    return 0


def _server_file() -> Path:
    return home() / "server.json"


def _http(port: int, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Ask the local server something. None if it doesn't answer (or answers with an error)."""
    if _port_free(port):                # nothing is listening: skip the slow refused connection on Windows
        return None
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method, headers={"X-CXscale": "1"},
                                 data=json.dumps(body).encode() if body is not None else None)
    if body is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            data = json.loads(r.read())
    except (OSError, ValueError):       # URLError and HTTPError are OSErrors
        return None
    return data if isinstance(data, dict) else None


def _gone(port: int, seconds: float = 15) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        if _http(port, "GET", "/cxscale/ping") is None:
            return True
        time.sleep(0.2)
    return False


def cmd_stop(args: argparse.Namespace) -> int:
    """Stop everything CXscale has running. Always exits 0 unless the app would not stop."""
    from cxscale.library import prebuild

    stopped: list[str] = []
    code = 0
    try:
        info = json.loads(_server_file().read_text(encoding="utf-8"))
        port, pid = int(info["port"]), int(info["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        port, pid = args.port, 0
    if port != args.port and _http(port, "GET", "/cxscale/ping") is None:
        port, pid = args.port, 0        # the file is stale (its app was killed): look on the usual port as well
    if _http(port, "GET", "/cxscale/ping") is not None:       # a CXscale answers there, so the file isn't stale
        view = _http(port, "GET", "/api/prebuild")
        if view and view.get("on"):             # switched off first, so it is saved as off and the app doesn't resume it
            ch = view["choice"]
            _http(port, "PUT", "/api/prebuild", {"on": False, "scale": ch["scale"], "clearance": ch["clearance"],
                                                  "solids": bool(ch.get("solids", False)),
                                                  "fine": bool(ch.get("fine", False))})
            stopped.append("the window's pre-build")
        if _http(port, "POST", "/api/shutdown") is None and pid and prebuild.pid_alive(pid):
            os.kill(pid, signal.SIGTERM)        # an older app without the route; only after it proved to be CXscale
        if _gone(port):
            stopped.append(f"the app (port {port})")
        else:
            print(f"the app on port {port} did not stop", file=sys.stderr)
            code = 1
    _server_file().unlink(missing_ok=True)      # whatever is left of it is stale now
    if prebuild.cli_running():
        prebuild.request_stop()
        stopped.append("a pre-build in another terminal (it finishes its current part first)")
    else:
        prebuild.unmark_running()
        prebuild.clear_stop()
    _out(args, {"stopped": stopped}, "stopped: " + "; ".join(stopped) if stopped else "nothing running")
    return code


# The commands as ``cxscale -h`` lists them: by what they are for, in the order you'd reach for them
COMMAND_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Add a set", ("example", "fetch", "import", "official", "copy", "combine")),
    ("Your sets", ("sets", "parts", "where", "rename", "clearance", "swap", "recolor", "undo", "plain", "any-color", "place", "steps",
                   "delete", "undelete")),
    ("Build and print", ("build", "scales", "fit", "builds", "progress", "share", "export", "clean")),
    ("Your printer", ("printer", "fit-test", "coupon", "display", "filament", "emblem", "phone")),
    ("Mini figures", ("minifigure", "photo-colors")),
    ("The parts library", ("setup", "doctor", "prebuild", "solids", "part")),
    ("The window and your data", ("app", "tour", "stop", "backup", "restore")),
)


class _Help(argparse.RawDescriptionHelpFormatter):
    """The commands in their groups, each with its line of help, instead of argparse's one long brace list."""

    def _format_action(self, action: argparse.Action) -> str:
        if not isinstance(action, argparse._SubParsersAction):
            return super()._format_action(action)
        helps = {a.dest: a.help or "" for a in action._choices_actions}
        pad = max(map(len, helps)) + 6         # the indent, the longest name, and two spaces
        width = max(self._width - pad, 30)
        out = []
        for title, names in COMMAND_GROUPS:
            out.append(f"\n  {title}\n")
            for name in names:
                lines = textwrap.wrap(helps.pop(name), width) or [""]
                out.append(f"    {name:<{pad - 4}}{lines[0]}\n")
                out.extend(" " * pad + line + "\n" for line in lines[1:])
        assert not helps, f"commands in no group: {sorted(helps)}"
        return "".join(out)


class _Parser(argparse.ArgumentParser):
    """A mistyped command gets the nearest real one, not all of them."""

    def error(self, message: str) -> Any:
        m = re.match(r"argument <command>: invalid choice: '([^']*)'", message)
        if m:
            word = m.group(1).lower()
            near = [ALIASES[word]] if word in ALIASES else difflib.get_close_matches(word, COMMANDS, n=1, cutoff=0.6)
            hint = f" Did you mean cxscale {near[0]}?" if near else ""
            self.exit(2, f"cxscale: there's no command '{m.group(1)}'.{hint} cxscale -h lists them.\n")
        super().error(message)


COMMANDS = tuple(name for _, names in COMMAND_GROUPS for name in names)
# words people try for a command, and the command they mean
ALIASES = {"check": "doctor", "status": "doctor", "install": "setup", "init": "setup", "list": "sets", "ls": "sets",
           "add": "fetch", "get": "fetch", "remove": "delete", "rm": "delete", "start": "app", "open": "app",
           "serve": "app", "server": "app", "window": "app", "gui": "app", "make": "build", "print": "build",
           "quit": "stop", "kill": "stop", "save": "backup", "track": "progress", "printers": "printer",
           "colors": "recolor", "colours": "recolor", "recolour": "recolor", "figure": "minifigure", "minifig": "minifigure",
           "tutorial": "tour", "learn": "tour", "guide": "tour", "lesson": "tour", "lessons": "tour", "intro": "tour",
           "walkthrough": "tour", "any-colour": "any-color", "anycolor": "any-color", "anycolour": "any-color",
           "random-color": "any-color", "random-colors": "any-color", "random-colour": "any-color", "random-colours": "any-color",
           "mixed": "any-color"}


def parser() -> argparse.ArgumentParser:
    p = _Parser(
        prog="cxscale", formatter_class=_Help,
        description="Print any brick set at 1x to 10x, with the clearance your printer needs.",
        epilog="With no command, cxscale opens its window (and starts it, when it isn't running).\n"
               "cxscale <command> -h tells you a command's options.")
    p.add_argument("--version", action="version", version=f"cxscale {__version__}")
    p.add_argument("--port", type=int, default=DEFAULT_PORT, help=argparse.SUPPRESS)
    sub = p.add_subparsers(dest="cmd", title="commands", metavar="<command>")

    def add(name: str, fn, help_: str, json_flag: bool = True) -> argparse.ArgumentParser:
        sp = sub.add_parser(name, help=help_)
        sp.set_defaults(fn=fn)
        if json_flag:
            sp.add_argument("--json", action="store_true", help="machine-readable output")
        return sp

    add("scales", cmd_scales, "the scales and clearance presets")
    add("sets", cmd_sets, "list the sets")
    sp = add("build", cmd_build, "build a set at a scale and clearance: its parts, plates and instructions")
    sp.add_argument("set")
    sp.add_argument("--scale", type=_scale, default=2.0, help="1 to 10 in steps of 0.5, or 3.24 (default 2)")
    sp.add_argument("--clearance", type=_tol, default=None, help=f"{choices()} (default: the set's)")
    sp.add_argument("--gap", type=_gap, default=None, metavar="MM", help="space between parts on a plate, 2 to 30 mm (default: the saved setting, 6). Smaller gaps fit more per plate; brims and supports need more room")
    sp.add_argument("--merge", action=argparse.BooleanOptionalAction, default=None, help="merge a print's closest colors until it fits the AMS (default: the saved setting, on); --no-merge keeps every color and Bambu Studio asks for a spool swap")
    sp.add_argument("--draft", action=argparse.BooleanOptionalAction, default=None, help="draft parts: quicker first builds and smaller files, curves a little less round and not refined onto LDraw's shape, the same clearance; their own folder (default: the saved setting, off)")
    sp.add_argument("--cloth", type=_cloth, default=None, metavar="MM", help="make a cloth part (a cape, a skirt) at least this thick, 0 to 3 mm, so it prints in enough layers of TPU not to tear; 0 leaves it as drawn (default: the saved setting, 0.8)")
    sp.add_argument("--no-plates", action="store_true", help="skip the plates folder (every piece of the set on plates, one color to a plate, and plates.txt)")
    sp.add_argument("--force", action="store_true", help="build again even when nothing changed since the last build")
    sp.add_argument("--timings", action="store_true", help="say how long each stage took")
    sp.add_argument("--by-step", action=argparse.BooleanOptionalAction, default=None,
                    help="a model with building steps: plates in step order, so you can build while the rest prints "
                         "(default: the saved setting, off)")
    sp.add_argument("--step-files", action=argparse.BooleanOptionalAction, default=None,
                    help="plates by step with a 3MF for each step, as many plates as the step needs "
                         "(plates/steps/step-001.3mf ...); turns --by-step on (default: the saved setting, off)")
    sp.add_argument("--any-color", action=argparse.BooleanOptionalAction, default=None,
                    help="every piece in one filament, whatever is loaded: plates packed by size alone, prints left "
                         "off, to use up old spools (default: the set's choice, cxscale any-color SET)")
    sp.add_argument("--no-instructions", action="store_true", help="skip the building instructions (a picture per step of a model file's steps, and a page showing them)")
    sp = add("steps", cmd_steps, "a set's building steps from its printed instructions (LEGO's PDFs, or a step list)")
    sp.add_argument("set")
    sp.add_argument("pdfs", nargs="*", metavar="PDF", help="the instruction PDFs from lego.com, book 1 first")
    sp.add_argument("--list", metavar="CSV", help="load a step list instead (step,part,color,qty[,bag,book,page])")
    sp.add_argument("--export", metavar="CSV", help="write the set's steps as a step list, to fix by hand")
    sp.add_argument("--clear", action="store_true", help="take the steps off the set")
    sp = add("clearance", cmd_clearance, "choose a set's clearance, or one part of a brick's")
    sp.add_argument("set")
    sp.add_argument("to", help=f"{choices()}; with --part also any mm from {FIT_RANGE[0]:g} to {FIT_RANGE[1]:g}, or "
                    "'clear' (the printer's again)")
    sp.add_argument("--scale", type=_scale, default=None, help="only at this scale")
    sp.add_argument("--part", choices=JOINTS, default=None,
                    help="for this part of a brick alone, before the printer's number for it")
    sp = add("builds", cmd_builds, "the builds a set already has, and about what another scale would take")
    sp.add_argument("set")
    sp.add_argument("--at", type=_scale, default=None, metavar="SCALE",
                    help="about how much filament and time a build at this scale would take, from the builds there are")
    sp = add("rename", cmd_rename, "give a set a new name or notes")
    sp.add_argument("set")
    sp.add_argument("name", nargs="?", default=None)
    sp.add_argument("--notes", default=None, help="the set's notes (\"\" to clear them)")
    sp = add("parts", cmd_parts, "a set's parts list, with each part's LDraw name; --csv to save it")
    sp.add_argument("set")
    sp.add_argument("--csv", default=None, metavar="FILE", help="write Part, Color, Quantity to FILE (- for the terminal); it imports again as a set")
    sp.add_argument("--color", default=None, help="only parts in this color")
    sp.add_argument("--missing", action="store_true", help="only parts your LDraw library doesn't have")
    sp = add("delete", cmd_delete, "delete a set you added, or put a built-in one back as it shipped")
    sp.add_argument("set")
    sp = add("example", cmd_example, "add the example set, a Porsche 911 Turbo with its building steps, to try CXscale on")
    sp.add_argument("--replace", action="store_true", help="put it back as it ships, in place of the one you have")
    sp = add("undelete", cmd_undelete, "bring back the set last deleted under a number, as it was")
    sp.add_argument("set")
    sp = add("undo", cmd_undo, "take back a set's last recolor or swap")
    sp.add_argument("set")
    sp = add("clean", cmd_clean, "how much space builds take, and delete the ones you don't need")
    sp.add_argument("set", nargs="?", default=None, help="only this set's builds (default: every set's)")
    sp.add_argument("--build", nargs="+", metavar="NAME", help="these builds, like 3x-normal 2x-tight-draft")
    sp.add_argument("--drafts", action="store_true", help="every draft build")
    sp.add_argument("--keep", type=_keep, default=None, metavar="N", help="keep each set's newest N builds, delete the rest")
    sp.add_argument("--orphans", action="store_true", help="the builds of sets that have been deleted")
    sp.add_argument("--all", action="store_true", help="every build (of the set, when one is given)")
    sp.add_argument("--dry-run", action="store_true", help="only say what would be deleted")
    sp = add("combine", cmd_combine, "several sets as one, to print them on shared plates")
    sp.add_argument("id", help="the new set's id")
    sp.add_argument("sets", nargs="+", metavar="SET", help="two or more sets")
    sp.add_argument("--name", default=None, help="its name (default: the sets' names)")
    sp.add_argument("--replace", action="store_true", help="put it in place of a set with the same id")
    sp = add("export", cmd_export, "one of a set's builds as a .zip, to move or send it")
    sp.add_argument("set")
    sp.add_argument("build", nargs="?", default=None, help="like 3x-normal (default: the newest; see cxscale builds SET)")
    sp.add_argument("--out", default=None, metavar="FILE", help="where to write it (default SET-BUILD.zip here)")
    sp = add("backup", cmd_backup, "your sets, settings, printers and tracker progress in one .zip")
    sp.add_argument("file", nargs="?", default=None, help="where to write it (default cxscale-backup-DATE.zip here)")
    sp.add_argument("--with-key", action="store_true", help="put your Rebrickable key in it too")
    sp = add("restore", cmd_restore, "put a backup back (this computer's LDraw and Blender stay as they are)")
    sp.add_argument("file")
    sp.add_argument("--dry-run", action="store_true", help="only say what it would put back")
    sp = add("fit", cmd_fit, "before building: the parts too big for the bed at a scale, and the model's size; "
             "or the scale for a size you want, like --height 30")
    sp.add_argument("set")
    size = sp.add_mutually_exclusive_group()
    size.add_argument("--scale", type=_scale, default=None, help="the scale to look at (default 2)")
    for axis, word in (("width", "wide"), ("depth", "deep"), ("height", "tall")):
        size.add_argument(f"--{axis}", type=_cm, default=None, metavar="CM",
                          help=f"the scales that make the model about this many cm {word}")
    sp = add("filament", cmd_filament, "the filament you have, by color, so the tracker says what to buy")
    sp.add_argument("color", nargs="?", default=None, help="a color, like red or light-bluish-gray")
    sp.add_argument("grams", nargs="?", default=None, help="what you have, like 1000; +1000 adds a spool, -250 takes some off, 0 stops counting it")
    sp = add("recolor", cmd_recolor, "print one of a set's colors in another (of one part, with --part)")
    sp.add_argument("set")
    sp.add_argument("old", help="the color now, like unknown or red")
    sp.add_argument("new", help="the color to print it in, like light-bluish-gray")
    sp.add_argument("--part", default=None, help="only this part")
    sp = add("plain", cmd_plain, "print one of a set's parts plain, its printed pattern left off (it can cost hours of filament changes)")
    sp.add_argument("set")
    sp.add_argument("part")
    sp.add_argument("--off", action="store_true", help="print it with its pattern again")
    sp = add("any-color", cmd_any_color, "print a set in any color: every piece on one filament, plates packed by "
             "size alone, to use up old spools")
    sp.add_argument("set")
    sp.add_argument("--off", action="store_true", help="print it in its own colors again")
    sp = add("swap", cmd_swap, "replace a part of a set by another, in every color")
    sp.add_argument("set")
    sp.add_argument("old")
    sp.add_argument("new")
    sp = add("place", cmd_place, "put a set's model file with it (a parts list), for the window's 3D model")
    sp.add_argument("set")
    sp.add_argument("file", nargs="?", default=None, help="the set's model: .ldr, .mpd or Studio .io")
    sp.add_argument("--find", nargs="?", const="", default=None, metavar="NUMBER",
                    help="the set's official model from the LDraw library (by the number in its id or name, or NUMBER)")
    sp.add_argument("--forget", action="store_true", help="take the model file off again")
    sp = add("official", cmd_official, "add a set from its official model in the LDraw library (steps and all)")
    sp.add_argument("number", help="the set's number, like 10019-1, or a link to its page")
    sp.add_argument("--id", default=None, help="the new set's id (default: its number)")
    sp.add_argument("--name", default="")
    sp.add_argument("--replace", action="store_true", help="put it in place of a set with the same id")
    sp = add("copy", cmd_copy, "a copy of a set under another number, to change without touching the first")
    sp.add_argument("set")
    sp.add_argument("new_id")
    sp.add_argument("--name", default=None)
    sp = add("where", cmd_where, "the sets that use a part, and in which colors")
    sp.add_argument("part")
    sp = add("part", cmd_part, "build one LDraw part")
    sp.add_argument("id")
    sp.add_argument("--again", action="store_true", help="make its solid afresh from LDraw, and its finished parts at every scale")
    sp.add_argument("--scale", type=_scale, default=2.0)
    sp.add_argument("--clearance", type=_tol, default=Tolerance.NORMAL)
    sp = add("phone", cmd_phone, "a phone alert when a long build finishes or stops, through ntfy (ntfy.sh)")
    sp.add_argument("url", nargs="?", default=None, help="your ntfy topic's address, like https://ntfy.sh/a-long-name-of-your-own")
    sp.add_argument("--minutes", type=float, default=None, help="only builds that take at least this long (default 5)")
    sp.add_argument("--test", action="store_true", help="send a test alert")
    sp.add_argument("--off", action="store_true", help="no more alerts")
    sp = add("solids", cmd_solids, "the big parts' solids made before Blender's step was improved; --again makes them afresh")
    sp.add_argument("--again", action="store_true", help="make them afresh, each at the scale it was made at")
    sp.add_argument("--show", type=int, default=20, metavar="N", help="list up to N of them (default 20)")
    sp = add("prebuild", cmd_prebuild, "build the whole parts library at one scale and clearance")
    sp.add_argument("--scale", type=_scale, default=2.0)
    sp.add_argument("--clearance", type=_tol, default=Tolerance.NORMAL)
    sp.add_argument("--plan", action="store_true", help="only say what is left and what it costs")
    sp.add_argument("--solids", action="store_true", help="only the solids (the slow Blender step), which serve every scale and clearance: a set then builds in seconds at any of them")
    sp.add_argument("--fine", action="store_true", help="make the solids at 6x detail, which serves every scale up to 10x: a big build never stops to make a part again, for about three times Blender's time now (the files are no bigger)")
    sp = add("fetch", cmd_fetch, "add a set by its number, with its parts list from Rebrickable (no key needed)")
    sp.add_argument("number", help="the set number, like 42115-1 (-1 is added when left out), or a link to its page (Rebrickable, BrickLink, lego.com)")
    sp.add_argument("--id", default=None, help="keep it under another id")
    sp.add_argument("--key", default=None, help="ask Rebrickable's API with your own key instead of its published lists; kept for next time")
    sp.add_argument("--replace", action="store_true", help="put it in place of a set with the same id")
    sp = add("import", cmd_import, "make a set from a .csv, a BrickLink wanted list .xml, .ldr, .mpd or Studio .io")
    sp.add_argument("file")
    sp.add_argument("--id", default=None, help="the set's id (default: from the file's name)")
    sp.add_argument("--name", default="")
    sp.add_argument("--replace", action="store_true", help="put it in place of a set with the same id")
    sp = add("coupon", cmd_coupon, "a small test-fit print: a pin, an axle, studs, a tube, a clip and a ball")
    sp.add_argument("--scale", type=_scale, default=2.0)
    sp.add_argument("--clearance", type=_tol, default=Tolerance.NORMAL)
    sp = add("fit-test", cmd_fit_test, "the joints at several clearances, numbered, to find the one your printer fits")
    sp.add_argument("--scale", type=_scale, default=2.0)
    sp.add_argument("--clearances", type=lambda t: [_tol(c) for c in t.split(",")], default=None,
                    help="the clearances to try, like tight,easy,normal (default snug,tight,easy,normal,loose)")
    sp.add_argument("--joints", type=lambda t: [j.strip() for j in t.split(",")], default=None,
                    help=f"only these: {', '.join(TESTED_JOINTS)}, hold (default all but tubes, walls, teeth, barhole and grip; "
                         "at big scales each is a lot of filament)")
    sp.add_argument("--plan", action="store_true", help="only say what it would take")
    sp.add_argument("--pick", type=int, default=None, metavar="N",
                    help="keep number N of the last fit test at this scale for the printer in use")
    sp.add_argument("--joint", choices=(*TESTED_JOINTS, "hold"), default=None,
                    help="with --pick: for this joint alone (it is then cut with its own clearance); hold: the pin "
                         "hold row's number")
    sp = add("printer", cmd_printer, "your printers: each has its bed, AMS and fit-tested clearances")
    sp.add_argument("action", nargs="?", choices=("list", "use", "remove", "clearance", "pin-hold"), default="list")
    sp.add_argument("name", nargs="?", help="with use or remove: the printer's name; with clearance: a clearance or "
                    "'clear'; with pin-hold: light, normal, strong, mm (0 to 0.4) or 'clear'")
    sp.add_argument("--scale", type=_scale, default=None,
                    help="with clearance: the scale; with pin-hold: only at this scale, on the printer in use")
    sp.add_argument("--joint", choices=(*JOINTS, "technic"), default=None,
                    help="with clearance: for this part of a brick alone, which then also takes any mm from "
                         f"{FIT_RANGE[0]:g} to {FIT_RANGE[1]:g} (technic: pins and axles, apart from the studs)")
    sp.add_argument("--model", choices=(*_bambu_models(), "none"), default=None, metavar="MODEL",
                    help="the Bambu Lab printer in use, so its projects open with its own presets and bed: "
                         f"{', '.join(_bambu_models())} (none: the one the bed says, else the P2S)")
    sp.add_argument("--nozzle", type=float, choices=settings_mod.NOZZLES, default=None, metavar="MM",
                    help="its nozzle, mm: 0.2, 0.4 (the default), 0.6 or 0.8; projects get that nozzle's presets")
    sp.add_argument("--bed", type=_bed, default=None, metavar="WxDxH", help="the bed of the printer in use, mm (256x256x256)")
    sp.add_argument("--ams", type=_slots, default=None, metavar="N", help="filaments it can change between in one print")
    sp.add_argument("--spool-price", type=_price, default=None, metavar="PRICE",
                    help="what a spool of its filament costs (0: don't show costs)")
    sp.add_argument("--spool-g", type=_grams, default=None, metavar="G", help="the filament on a spool, g (1000)")
    sp.add_argument("--currency", type=_currency, default=None, help='put before a cost: "$" (the default), "€", "£" ...')
    sp = add("progress", cmd_progress, "check off plates as they print, see what is left, reprint failed pieces")
    sp.add_argument("set")
    sp.add_argument("--scale", type=_scale, default=2.0)
    sp.add_argument("--clearance", type=_tol, default=None, help="the build's clearance (default: the one a build would use)")
    sp.add_argument("--done", type=_plates, nargs="+", metavar="N", help="these plates came off the printer (1-5 for a run)")
    sp.add_argument("--undo", type=_plates, nargs="+", metavar="N", help="uncheck these plates (1-5 for a run)")
    sp.add_argument("--failed", metavar="PART", help="a piece of this part came out wrong (its plate is checked)")
    sp.add_argument("--color", help="with --failed: its color")
    sp.add_argument("--count", type=_pieces, default=1, help="with --failed: how many (default 1)")
    sp.add_argument("--reprint", action="store_true", help="write reprint.3mf with every failed piece")
    sp.add_argument("--reprinted", action="store_true", help="the reprint came off the printer")
    sp.add_argument("--reset", action="store_true", help="forget it all and start again")
    sp = add("share", cmd_share, "share the plates still to print between several printers, to finish sooner")
    sp.add_argument("set")
    sp.add_argument("--scale", type=_scale, default=2.0)
    sp.add_argument("--clearance", type=_tol, default=None, help="the build's clearance (default: the one a build would use)")
    sp.add_argument("--printers", nargs="+", metavar="NAME", help="these printers (see: cxscale printer)")
    sp.add_argument("--count", type=_count, default=None, metavar="N", help="or N printers like the one in use")
    sp = add("display", cmd_display, "a 2x4 brick at every whole scale (1x to 10x) and 3.24x, for a shelf")
    sp.add_argument("--clearance", type=_tol, default=Tolerance.NORMAL)
    sp.add_argument("--color", default="red", help="a color name, like red, yellow, blue or light-gray (default red)")
    sp.add_argument("--no-labels", action="store_true", help="leave the sides plain (by default each brick's scale is cut into its side)")
    sp = add("emblem", cmd_emblem, "the emblem engraved in every stud top")
    sp.add_argument("action", nargs="?", choices=("show", "set", "off"), default="show")
    sp.add_argument("file", nargs="?", help="with set: an SVG of closed, filled shapes; its viewBox is the stud top")
    sp.add_argument("--from", dest="from_scale", default=None, help="only parts scaled this much or more get it (default 1: every stud)")
    sp.add_argument("--depth", type=float, default=None, help="how deep it is cut, mm (default 0.6)")
    sp = add("minifigure", cmd_minifigure, "build a mini figure from a .json: parts, colors, and photos of its prints")
    sp.add_argument("spec", help="the mini figure's .json (see docs/minifigures.md)")
    sp.add_argument("--scale", type=_scale, default=None, help="over the file's scale")
    sp.add_argument("--clearance", type=_tol, default=None, help="over the file's clearance")
    sp = add("photo-colors", cmd_photo_colors, "the main colors of a print on a photo: what filaments it wants")
    sp.add_argument("photo")
    sp.add_argument("--corners", type=_corners, required=True, help='"x,y x,y x,y x,y": top left, top right, bottom right, bottom left')
    sp.add_argument("-k", type=int, default=6, help="how many colors (default 6)")
    add("doctor", cmd_doctor, "check the setup: where LDraw, Blender and your data are, and the bed")
    sp = add("setup", cmd_setup, "first-time setup: download the LDraw library if missing, find Blender")
    sp.add_argument("--solids", action="store_true", help="then make the solids of the whole library (the slow Blender step, once, for every scale)")
    sp.add_argument("--blender", action="store_true", help="Blender not found: download it from blender.org into CXscale's folder (Windows and Linux; about 350 MB, nothing installed on the system)")
    sp = add("tour", cmd_tour, "a walk through CXscale here in the terminal, a step at a time (the window's is on Learn)",
             json_flag=False)
    sp.add_argument("step", nargs="?", type=int, default=1, help="the step to start at (default 1)")
    add("stop", cmd_stop, "stop the app and any pre-build")
    add("app", cmd_app, "run the window's server in this terminal", json_flag=False)
    return p


def main(argv: list[str] | None = None) -> None:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["help"]:                 # cxscale help, cxscale help build: as -h
        argv = [*argv[1:2], "-h"]
    args = parser().parse_args(argv)
    if not args.cmd:
        sys.exit(cmd_app(args, open_it=True))
    sys.exit(args.fn(args))
