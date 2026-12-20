"""Your printer: the printers kept, fit tests and coupons, the scale display, filament on hand, the stud
emblem and the phone alert."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from cxscale.commands.common import _money, _out
from cxscale.core import settings as settings_mod
from cxscale.core.paths import builds_dir, home
from cxscale.core.scale import label
from cxscale.core.tolerance import GRIPS, check_grip, parse
from cxscale.sets import colors


def cmd_filament(args: argparse.Namespace) -> int:
    """The filament you have, by color: cxscale filament red 1000 (or +1000 for a new spool, 0 to stop counting)."""
    st = settings_mod.load()
    if args.color is not None:
        name = colors.normalize(args.color)
        if name == colors.UNKNOWN:
            print(f"{args.color!r} isn't a color CXscale knows (see a set's parts list for the names)", file=sys.stderr)
            return 2
        if args.grams is None:
            print("say how many grams: cxscale filament red 1000 (+1000 adds a spool, 0 stops counting it)",
                  file=sys.stderr)
            return 2
        text = args.grams.strip().lower().rstrip("g")
        try:
            grams = float(text.lstrip("+-"))
        except ValueError:
            print(f"{args.grams!r} isn't grams, like 1000 or +1000", file=sys.stderr)
            return 2
        have = st.filament_on_hand.get(name, 0.0)
        if text.startswith("+"):
            st.filament_on_hand[name] = round(have + grams, 1)
        elif text.startswith("-"):
            st.filament_on_hand[name] = round(max(0.0, have - grams), 1)
        elif grams == 0:
            st.filament_on_hand.pop(name, None)             # 0: stop counting it
        else:
            st.filament_on_hand[name] = round(grams, 1)
        settings_mod.save(st)
    stock = dict(sorted(st.filament_on_hand.items()))
    lines = [f"  {c:<24} {g:>8g} g" for c, g in stock.items()] or ["no filament counted yet: cxscale filament red 1000"]
    _out(args, stock, "\n".join(lines))
    return 0


def cmd_phone(args: argparse.Namespace) -> int:
    """The phone alert: an ntfy topic's address a long build that finishes or stops says so at (core/phone.py)."""
    from cxscale.core import phone

    if args.minutes is not None and args.minutes < 0:
        print("--minutes is 0 or more", file=sys.stderr)
        return 2
    st = settings_mod.load()
    try:
        if args.off:
            st.phone_alert_url = ""
        elif args.url:
            st.phone_alert_url = phone.check_url(args.url)
        if args.minutes is not None:
            st.phone_alert_minutes = args.minutes
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 2
    if args.off or args.url or args.minutes is not None:
        settings_mod.save(st)
    if args.test:
        if not st.phone_alert_url:
            print("no alert address yet: cxscale phone https://ntfy.sh/your-own-topic", file=sys.stderr)
            return 2
        try:
            phone.send(st.phone_alert_url, "CXscale", "A test: build alerts will come here.", "bell")
        except OSError as e:
            print(f"it could not be sent: {e}", file=sys.stderr)
            return 1
    on = bool(st.phone_alert_url)
    _out(args, {"url": st.phone_alert_url, "minutes": st.phone_alert_minutes},
         (f"builds that take {st.phone_alert_minutes:g} min or more say when they end at {st.phone_alert_url}"
          if on else "no phone alert (cxscale phone https://ntfy.sh/your-own-topic sets one: see ntfy.sh)")
         + ("; a test was sent" if args.test else ""))
    return 0


def cmd_coupon(args: argparse.Namespace) -> int:
    from cxscale.outputs import coupon
    from cxscale.outputs.threemf import write_3mf

    mesh = coupon.make(args.scale, args.clearance.mm)
    path = builds_dir() / f"test-fit-{label(args.scale)}-{args.clearance.value}.3mf"
    write_3mf(path, mesh, f"Test fit {label(args.scale)} {args.clearance.value}", "unknown", "#9BA19D",
              {"Scale": label(args.scale), "Clearance": f"{args.clearance.value} ({args.clearance.mm:g} mm per wall)"})
    _out(args, {"file": str(path)}, str(path))
    return 0


def cmd_fit_test(args: argparse.Namespace) -> int:
    """Make a fit test at one scale, or keep the number that fit best for the printer in use."""
    from cxscale.outputs import fittest

    if args.pick is not None and args.joint == fittest.HOLD:
        try:
            hold = fittest.pick_hold(args.scale, args.pick)
        except (LookupError, ValueError) as e:
            print(e.args[0] if isinstance(e, LookupError) else e, file=sys.stderr)
            return 2
        who = settings_mod.load().printer or "this printer"
        _out(args, {"scale": args.scale, "hold_mm": hold, "joint": args.joint, "printer": who},
             f"{who} at {label(args.scale)}: pins hold {hold:g} mm proud of their holes, in every build")
        return 0
    if args.pick is not None:
        try:
            tol = fittest.pick(args.scale, args.pick, args.joint)
        except (LookupError, ValueError) as e:
            print(e.args[0] if isinstance(e, LookupError) else e, file=sys.stderr)
            return 2
        who = settings_mod.load().printer or "this printer"
        what = f"the {args.joint} joint" if args.joint else "every joint"
        _out(args, {"scale": args.scale, "clearance": tol.value, "joint": args.joint, "printer": who},
             f"{who} at {label(args.scale)}: {tol.value} ({tol.mm:g} mm) for {what}, in every build without its "
             "own choice")
        return 0
    if args.joint:
        print("--joint goes with --pick N", file=sys.stderr)
        return 2
    try:
        if args.plan:
            p = fittest.plan(args.scale, args.clearances, args.joints)
            _out(args, p, f"{int(p['pieces'])} pieces, about {p['filament_g']:g} g{_money(p['filament_g'])} and "
                         f"{p['hours']:g} h")
            return 0
        r = fittest.make(args.scale, args.clearances, chosen=args.joints)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    text = fittest.guide(r) + f"\nfiles: {r.out_dir}" + "".join(f"\n  ! {w}" for w in r.warnings)
    _out(args, r.model_dump(), text)
    return 0


def cmd_printer(args: argparse.Namespace) -> int:
    """List the printers, switch to one (a new name copies the one in use), forget one, or set a clearance."""
    try:
        if args.action == "use":
            st = settings_mod.use_printer(args.name or "")
        elif args.action == "remove":
            st = settings_mod.remove_printer(args.name or "")
        elif args.action == "clearance":
            if args.scale is None or not args.name:
                print("give a scale and a clearance (or 'clear'): cxscale printer clearance tight --scale 3.24",
                      file=sys.stderr)
                return 2
            if args.joint in (None, "technic"):
                tol = None if args.name == "clear" else parse(args.name)
                st = (settings_mod.set_technic([args.scale], tol) if args.joint == "technic"
                      else settings_mod.set_clearance(args.scale, tol))
            else:
                st = settings_mod.set_fit([args.scale], args.joint, None if args.name == "clear" else args.name)
        elif args.action == "pin-hold":
            if not args.name:
                print("give a pin hold: light, normal, strong, a number of mm (0 to 0.4) or 'clear': "
                      "cxscale printer pin-hold strong", file=sys.stderr)
                return 2
            grip = None if args.name == "clear" else GRIPS.get(args.name.lower())
            if grip is None and args.name != "clear":
                grip = check_grip(float(args.name))
            # with --scale: the printer in use at that scale (as a fit test keeps it); else every scale
            st = (settings_mod.set_pin_grip([args.scale], grip, tested=True) if args.scale is not None
                  else settings_mod.set_pin_grip([], grip))
        else:
            st = settings_mod.load()
        if any(v is not None for v in (args.model, args.nozzle, args.bed, args.ams, args.spool_price, args.spool_g,
                                       args.currency)):
            if args.model is not None:
                from cxscale.outputs import bambu

                st.bambu_model = "" if args.model == "none" else args.model
                if args.bed is None and st.bambu_model:         # its own bed, unless --bed says otherwise
                    st.bed_mm = bambu.models()[st.bambu_model]
            if args.nozzle is not None:
                st.nozzle_mm = settings_mod.check_nozzle(args.nozzle)
            if args.bed is not None:
                st.bed_mm = args.bed
            if args.ams is not None:
                st.ams_slots = args.ams
            if args.spool_price is not None:
                st.spool_price = args.spool_price
            if args.spool_g is not None:
                st.spool_g = args.spool_g
            if args.currency is not None:
                st.currency = args.currency
            st = settings_mod.Settings.model_validate(st.model_dump())
            settings_mod.save(st)
    except KeyError as e:
        print(f"no printer {e.args[0]!r}", file=sys.stderr)
        return 2
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    names = sorted({*st.printers, *([st.printer] if st.printer else [])})
    data = {"printer": st.printer, "printers": {n: (st.current_printer() if n == st.printer else st.printers[n])
                                                .model_dump(mode="json") for n in names}}
    lines = []
    for n in names or [""]:
        pr = st.current_printer() if n == st.printer else st.printers[n]
        scales = sorted({*pr.clearance_by_scale, *pr.joint_clearance_by_scale}, key=lambda k: float(k[:-1]))
        tested = ", ".join(
            " ".join([k] + ([pr.clearance_by_scale[k].value] if k in pr.clearance_by_scale else [])
                     + [f"{j} {mm:g} mm" for j, mm in pr.joint_clearance_by_scale.get(k, {}).items()])
            for k in scales)
        lines.append(f"{'*' if n == st.printer else ' '} {n or '(unnamed)'}: "
                     + (f"Bambu Lab {pr.bambu_model}, " if pr.bambu_model else "")
                     + (f"{pr.nozzle_mm:g} mm nozzle, " if pr.nozzle_mm != 0.4 else "") + "bed "
                     f"{' x '.join(f'{v:g}' for v in pr.bed_mm)} mm, {pr.ams_slots} AMS slots"
                     + (f", {st.currency}{pr.spool_price:.2f} a {pr.spool_g:g} g spool" if pr.spool_price else "")
                     + (f"; fit tested: {tested}" if tested else "")
                     + (f"; pin hold {', '.join(f'{k} {g:g} mm' for k, g in sorted(pr.pin_grip_by_scale.items()))}"
                        if pr.pin_grip_by_scale else ""))
    lines.append(f"pin hold everywhere else: {st.pin_grip_mm:g} mm past the hole")
    _out(args, data, "\n".join(lines))
    return 0


def cmd_display(args: argparse.Namespace) -> int:
    """The same 2x4 brick at 1x to 10x and 3.24x, for a shelf."""
    from cxscale.outputs import display

    def progress(done: int, total: int, msg: str) -> None:
        if not args.json:
            print(f"[{done}/{total}] {msg}", file=sys.stderr)

    try:
        r = display.build_display(args.clearance, args.color, progress=progress, labels=not args.no_labels)
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 2
    lines = [f"Scale display ({r.clearance}, {r.color}) in {r.out_dir}"]
    for b in r.bricks:
        if b.status != "ok":
            lines.append(f"  {b.label:>6}  {b.status}")
            continue
        size = " x ".join(f"{d:g}" for d in b.dims_mm or [])
        where = "" if b.on_plates else "  (own file only)"
        logo = f", emblem on {b.studs_engraved} studs" if b.studs_engraved else ""
        lines.append(f"  {b.label:>6}  {size} mm{logo}{where}")
    t = r.totals
    lines.append(f"{display.ALL_FILE}: {t['on_plates']:g} bricks, about {t['filament_g']:g} g{_money(t['filament_g'])} and "
                 f"{t['hours']:g} h")
    lines += [f"warning: {w}" for w in r.warnings]
    _out(args, r.model_dump(), "\n".join(lines))
    return 0 if all(b.status == "ok" for b in r.bricks) else 1


def _emblem_view(st: settings_mod.Settings) -> dict[str, Any]:
    return {"svg": st.emblem_svg or None, "from_scale": st.emblem_min_scale, "depth_mm": st.emblem_depth_mm}


def cmd_emblem(args: argparse.Namespace) -> int:
    """Show, set or turn off the emblem engraved in every stud top (from a scale up)."""
    import shutil

    from cxscale.library import emblem

    st = settings_mod.load()
    if args.action == "set":
        if not args.file:
            print("give the SVG: cxscale emblem set logo.svg", file=sys.stderr)
            return 2
        src = Path(args.file)
        try:
            emblem.load_outline(src)            # refuse a file that can't be engraved before it is kept
            dst = home() / "emblem.svg"         # a copy, so moving or renaming the original changes nothing
            shutil.copyfile(src, dst)
        except (OSError, emblem.EmblemError) as e:
            print(f"could not use it: {e}", file=sys.stderr)
            return 2
        st.emblem_svg = str(dst)
    elif args.action == "off":
        st.emblem_svg = ""
    if args.from_scale is not None:
        try:
            st.emblem_min_scale = float(args.from_scale)
        except ValueError:
            print("--from is a scale, like 3", file=sys.stderr)
            return 2
    if args.depth is not None:
        st.emblem_depth_mm = args.depth
    if args.action != "show" or args.from_scale is not None or args.depth is not None:
        try:
            st = settings_mod.Settings.model_validate(st.model_dump())
        except ValueError as e:
            print(f"not saved: {e}", file=sys.stderr)
            return 2
        settings_mod.save(st)
    v = _emblem_view(st)
    where = "every stud" if v["from_scale"] <= 1 else f"parts scaled {v['from_scale']:g}x and up"
    _out(args, v, f"emblem: {v['svg']}, {v['depth_mm']:g} mm deep, on {where}" if v["svg"] else "emblem: off (plain studs)")
    return 0
