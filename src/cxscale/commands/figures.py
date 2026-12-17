"""Mini figures: a custom one from its parts and pictures, and a photo's colours."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from cxscale.commands.common import _out
from cxscale.core.scale import label


def cmd_minifigure(args: argparse.Namespace) -> int:
    """A whole mini figure from a .json: parts, colours, and photos of its prints with their corners."""
    from cxscale.minifigure import figure

    path = Path(args.spec)
    try:
        spec = figure.MinifigureSpec.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"could not read {path}: {e}", file=sys.stderr)
        return 2
    base = path.resolve().parent          # photos and models named in the file are found next to it
    for ps in spec.prints.values():
        if not Path(ps.photo).is_absolute():
            ps.photo = str(base / ps.photo)
    for m in spec.models:
        if not Path(m.file).is_absolute():
            m.file = str(base / m.file)
    if args.scale is not None:
        spec.scale = args.scale
    if args.clearance is not None:
        spec.clearance = args.clearance.value

    def progress(done: int, total: int, msg: str) -> None:
        if not args.json:
            print(f"[{done}/{total}] {msg}", file=sys.stderr)

    try:
        r = figure.build_minifigure(spec, progress=progress)
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 2
    lines = [f"{r.name} at {label(r.scale)} ({r.clearance}) in {r.out_dir}"]
    for fp in r.parts:
        if fp.status != "ok":
            lines.append(f"  {fp.slot:<11} {fp.pid:<8} {fp.status} ({fp.error})")
            continue
        size = " x ".join(f"{d:g}" for d in fp.dims_mm or [])
        extra = (f", print in {', '.join(fp.print_colors)}" if fp.print_colors else "") + (
            f", room for {', '.join(fp.joints_cut)}" if fp.joints_cut else "")
        lines.append(f"  {fp.slot:<11} {fp.pid:<8} {fp.color}, {size} mm{extra}")
    t = r.totals
    lines.append(f"{r.file_3mf}: {t['filaments']:g} filaments ({', '.join(r.filaments)}), about {t['filament_g']:g} g and "
                 f"{t['hours']:g} h")
    lines += [f"preview of {k}: {v}" for k, v in r.previews.items()]
    lines += [f"warning: {w}" for w in r.warnings]
    _out(args, r.model_dump(), "\n".join(lines))
    return 0 if r.file_3mf and all(fp.status == "ok" for fp in r.parts) else 1


def cmd_photo_colors(args: argparse.Namespace) -> int:
    """The main colours of a print on a photo: the filaments it wants."""
    from cxscale.minifigure import figure, photo

    try:
        rows = figure.suggest_named(photo.load(args.photo), args.corners, args.k)
    except (OSError, ValueError) as e:
        print(str(e), file=sys.stderr)
        return 2
    _out(args, rows, "\n".join(f"{r['hex']}  {r['share'] * 100:5.1f}%  (nearest LDraw colour: {r['nearest']})"
                                for r in rows))
    return 0
