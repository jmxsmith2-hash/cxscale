"""What the window's routes share: a set's summary, the printer as the window shows it, the import report."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from cxscale.core import settings as settings_mod
from cxscale.core.scale import SCALES, label
from cxscale.core.tolerance import Tolerance, source
from cxscale.outputs import bambu
from cxscale.sets import history, importers, progress, store
from cxscale.sets.model import SetDef

PLATE_FILE = re.compile(r"^(plates/[a-z0-9_]{1,80}|plates/steps/(step-[0-9]{3,5}|minifigure-[0-9]{1,3}|not_in_a_step)(_[0-9]{1,3})?"
                        r"|minifigures/minifigures(_[0-9]{1,3})?|reprint(_[0-9]{1,3})?)\.3mf$")    # what run.py names them, and nothing else


def _emblem_view(st: settings_mod.Settings) -> dict[str, Any]:
    on = bool(st.emblem_svg) and Path(st.emblem_svg).is_file()
    return {"on": on, "name": Path(st.emblem_svg).name if on else None, "from_scale": st.emblem_min_scale,
            "depth_mm": st.emblem_depth_mm}


def _report(r: importers.ImportReport) -> list[dict[str, Any]]:
    """What an import could not match: each note with a plain line for the window."""
    return [{**n.model_dump(), "line": line} for n, line in zip(r.notes, r.lines(), strict=True)]


def _step_counts(s: SetDef) -> dict[str, int]:
    """For the building order card: the steps that add pieces (each gets a file of its own when every step has
    one) and the pieces no step adds (they go last, in ``not_in_a_step.3mf``)."""
    per = s.step_pieces()
    if not per:
        return {"step_files": 0, "unstepped": 0}
    return {"step_files": sum(1 for p in per if p),
            "unstepped": max(0, sum(p.qty for p in s.parts) - sum(len(p) for p in per))}


def _summary(s: SetDef, printer: dict[str, Tolerance] | None = None) -> dict[str, Any]:
    """A set for the window. ``grid`` is the clearance each scale will use and ``grid_from`` why: ``set`` (its
    own choice there), ``printer`` (the printer's fit test) or ``default`` (the set's clearance for every scale)."""
    if printer is None:
        printer = settings_mod.load().clearance_by_scale
    return {"id": s.id, "name": s.name, "notes": s.notes, "parts": len(s.parts),
            "pieces": sum(p.qty for p in s.parts), "missing": [m.model_dump() for m in s.missing],
            "steps": len(s.steps) or len(s.booklet), "booklet": len(s.booklet), **_step_counts(s), "placed": bool(s.placed), "origin": store.origin(s.id), "builds": history.built_count(s.id),
            "printing": progress.printing(s.id), "any_color": s.any_color,
            "clearance": s.tolerance.value,
            "clearance_by_scale": {k: v.value for k, v in s.tolerance_by_scale.items()},
            "grid": {label(sc): s.tolerance_for(sc, printer).value for sc in SCALES},
            "grid_from": {label(sc): source(s.tolerance_by_scale, sc, printer) for sc in SCALES},
            "fits": dict(s.fits), "fits_by_scale": {k: dict(v) for k, v in s.fits_by_scale.items()}}


def _bambu_model(name: str) -> str:
    """A Bambu Lab printer CXscale writes projects for, or "" for none."""
    name = name.strip()
    if name and name not in bambu.models():
        raise ValueError(f"CXscale writes projects for {', '.join(bambu.models())}, not {name!r}")
    return name


def _printer_view(st: settings_mod.Settings) -> dict[str, Any]:
    return {"name": st.printer, "names": sorted({*st.printers, *([st.printer] if st.printer else [])}),
            "bambu_model": st.bambu_model,
            "bambu_model_used": bambu.printer_model(st.bambu_model or bambu.model_for_bed(st.bed_mm)),
            "bambu_models": {m: list(b) for m, b in bambu.models().items()},
            "nozzle_mm": st.nozzle_mm, "nozzles": {m: bambu.nozzles(m) for m in bambu.models()},
            "bed_mm": list(st.bed_mm), "ams_slots": st.ams_slots,
            "spool_price": st.spool_price, "spool_g": st.spool_g, "currency": st.currency,
            "filament_on_hand": dict(sorted(st.filament_on_hand.items())),
            "phone_alert_url": st.phone_alert_url, "phone_alert_minutes": st.phone_alert_minutes,
            "clearance_by_scale": {k: v.value for k, v in st.clearance_by_scale.items()},
            "joint_clearance_by_scale": {k: dict(each) for k, each in st.joint_clearance_by_scale.items()},
            "pin_grip_by_scale": dict(st.pin_grip_by_scale), "pin_grip_mm": st.pin_grip_mm}


def _not_over(set_id: str, replace: bool) -> None:
    """A new set must not take the place of one with the same id unless the window asked (``replace``): 409 then,
    naming the set that is there, so the window can ask first."""
    if replace:
        return
    try:
        there = store.get(set_id)
    except store.UnknownSet:
        return
    raise HTTPException(409, f"There is a set {there.id} already ({there.name}, {len(there.parts)} parts). "
                             "Replace it with this one? Its builds stay.")
