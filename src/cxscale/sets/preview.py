"""Before building: which parts are too big for the bed at a scale, and how big the finished model is.

A part's size comes from the set's newest build that has it, as that build stood it up to print, scaled to the new
scale; or, for a part never built, from LDraw's own box of it (curves as LDraw draws them: within a tenth of an LDU
of the rounded part), any way up. LDraw's boxes are kept in the cache, so a set is looked at in a moment.

A part fits when it fits the bed straight (any way around), or across at an angle under the bed's height, as the
build places it; else the build cuts it into pieces that fit (``split_big``), or gives it a file of its own.
The model's size is that of every piece where the model file puts it (a set from a model file only). As it grows
with the scale, ``scale_for`` turns a size you want (a helmet as big as a real one) into the scales nearest it.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from pydantic import BaseModel

from cxscale.core import settings as settings_mod
from cxscale.core.paths import cache_dir
from cxscale.core.scale import SCALES, label, mm_per_ldu
from cxscale.core.settings import Settings
from cxscale.outputs import estimate, packing
from cxscale.sets.model import SetDef

BOXES_FILE = "part_boxes.json"


class Oversize(BaseModel):
    id: str
    name: str = ""
    copies: int
    dims_mm: list[float]
    how: str                    # across (fits at an angle) | cut (cut into pieces to fit) | own (too big: its own file)


class FitPreview(BaseModel):
    scale: float
    scale_label: str
    bed_mm: list[float]
    parts: int                  # parts looked at (those with a size)
    oversize: list[Oversize] = []
    unknown: list[str] = []     # parts with no size (not in LDraw, never built)
    model_mm: list[float] | None = None     # width, depth, height of the finished model
    from_build: str = ""        # the build the sizes came from, when one did


AXES = {"width": 0, "depth": 1, "height": 2}       # model_mm's order: wide, deep, tall


class ScaleOption(BaseModel):
    scale: float
    label: str
    model_mm: list[float]                   # width, depth, height at this scale
    off_by: float                           # how far the size you want is off, as a fraction (+: bigger than wanted)


class ScaleFor(BaseModel):
    axis: str                               # width, depth or height
    want_mm: float
    exact: float                            # the scale that makes it just that size (not always one CXscale builds)
    options: list[ScaleOption]              # the scales CXscale builds nearest it, the closest first
    note: str = ""                          # the size wanted is past the smallest or biggest scale


def scale_for(model_mm_1x: list[float], axis: str, want_mm: float) -> ScaleFor:
    """The scales nearest to making the model ``want_mm`` along ``axis``, from its size at 1x: the one just under and
    the one just over (one alone when a scale is exactly right, or the size is past the ends), the closer first."""
    if axis not in AXES:
        raise ValueError(f"the size is a width, depth or height, not {axis!r}")
    if not want_mm > 0:
        raise ValueError("the size you want must be more than 0")
    along = model_mm_1x[AXES[axis]]
    if not along > 0:
        raise ValueError(f"the model has no {axis} to scale (it is flat that way)")
    exact = want_mm / along
    near = [sc for sc in SCALES if abs(sc - exact) < 1e-9]
    under = [sc for sc in SCALES if sc < exact]
    over = [sc for sc in SCALES if sc > exact]
    picks = near or [*under[-1:], *over[:1]]
    note = ""
    if not under and not near:
        note = f"smaller than CXscale builds: {label(SCALES[0])} is the smallest scale"
    elif not over and not near:
        note = f"bigger than CXscale builds: {label(SCALES[-1])} is the biggest scale"
    options = [ScaleOption(scale=sc, label=label(sc), model_mm=[round(v * sc, 1) for v in model_mm_1x],
                           off_by=round(sc / exact - 1, 4)) for sc in picks]
    options.sort(key=lambda o: (abs(o.off_by), o.scale))
    return ScaleFor(axis=axis, want_mm=want_mm, exact=round(exact, 3), options=options, note=note)


def _boxes(library, pids: list[str]) -> dict[str, tuple[list[float], list[float]]]:
    """Each part's box in LDraw units (low corner, high corner), kept in the cache by its file's time."""
    path = cache_dir() / BOXES_FILE
    try:
        kept = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        kept = {}
    out: dict[str, tuple[list[float], list[float]]] = {}
    changed = False
    for pid in pids:
        real = library.resolve_part(pid)
        file = library.part_path(real) if real else None
        if file is None:
            continue
        stamp = Path(file).stat().st_mtime_ns
        got = kept.get(pid)
        if got and got.get("t") == stamp:
            out[pid] = (got["lo"], got["hi"])
            continue
        loaded = library.load_part(real)
        if loaded is None or not len(loaded[0]):
            continue
        pts = np.asarray(loaded[0]).reshape(-1, 3)
        lo, hi = [round(float(v), 3) for v in pts.min(axis=0)], [round(float(v), 3) for v in pts.max(axis=0)]
        kept[pid] = {"t": stamp, "lo": lo, "hi": hi}
        out[pid] = (lo, hi)
        changed = True
    if changed:
        try:
            path.write_text(json.dumps(kept), encoding="utf-8")
        except OSError:
            pass
    return out


def _built_dims(set_id: str) -> tuple[dict[str, tuple[float, list[float]]], str]:
    """part id -> (the scale it was built at, its size as that build stood it), from the set's newest builds."""
    from cxscale.sets import history

    out: dict[str, tuple[float, list[float]]] = {}
    newest = ""
    for b in history.past_builds(set_id):
        full = history.past_build(set_id, b.folder)
        if full is None:
            continue
        for p in full.parts:
            if p.status == "ok" and p.dims_mm and p.id not in out:
                out[p.id] = (full.scale, list(p.dims_mm))
                newest = newest or b.folder
    return out, newest


def _how(dims: list[float], bed: tuple[float, float, float], stood: bool, split: bool) -> str | None:
    """None when it fits the bed straight; else how the build would place it."""
    if estimate.fits_bed(dims, bed):
        return None
    w, d, h = dims if stood else sorted(dims, reverse=True)     # never stood up: laid on its smallest side
    box = np.array([[0, 0], [w, 0], [w, d], [0, d]], dtype=float)
    if h <= bed[2] + 1e-6 and packing.fits_somehow(box, (bed[0], bed[1]), margin=0.0):
        return "across"
    return "cut" if split else "own"


def preview(s: SetDef, scale: float, settings: Settings | None = None, library=None) -> FitPreview:
    """What a build of ``s`` at ``scale`` would put on the bed, and how big the model would be."""
    from cxscale.library.ldraw import Library

    st = settings or settings_mod.load()
    bx, by, bz = (float(v) for v in st.bed_mm)
    bed = (bx, by, bz)
    if library is None:
        root = settings_mod.ldraw_dir(st)
        library = Library(root, round_curves=False) if root else None
    built, from_build = _built_dims(s.id)
    need_box = [p for p in s.part_ids() if p not in built]
    if s.steps:
        need_box = list(dict.fromkeys(need_box + [pc.id for step in s.steps for pc in step.pieces]))
    boxes = _boxes(library, need_box) if library is not None else {}
    mm = mm_per_ldu(scale)
    names = {}
    if library is not None:
        for pid in s.part_ids():
            real = library.resolve_part(pid)
            names[pid] = library.name(real) if real else ""
    copies: dict[str, int] = {}
    for p in s.parts:
        copies[p.id] = copies.get(p.id, 0) + p.qty
    over, unknown, seen = [], [], 0
    for pid, n in copies.items():
        if pid in built:
            at, dims = built[pid]
            size, stood = [round(v * scale / at, 1) for v in dims], True
        elif pid in boxes:
            lo, hi = boxes[pid]
            size, stood = [round((b - a) * mm, 1) for a, b in zip(lo, hi, strict=True)], False
        else:
            unknown.append(pid)
            continue
        seen += 1
        how = _how(size, bed, stood, st.split_big)
        if how:
            over.append(Oversize(id=pid, name=names.get(pid, ""), copies=n, dims_mm=size, how=how))
    order = {"own": 0, "cut": 1, "across": 2}
    over.sort(key=lambda o: (order[o.how], -max(o.dims_mm), o.id))
    return FitPreview(scale=scale, scale_label=label(scale), bed_mm=list(bed), parts=seen, oversize=over,
                      unknown=sorted(unknown), model_mm=_model_mm(s, boxes, mm), from_build=from_build)


def _model_mm(s: SetDef, boxes: dict[str, tuple[list[float], list[float]]], mm: float) -> list[float] | None:
    """Width, depth and height of the model as its file puts its pieces together (LDraw's y is down)."""
    if not s.steps:
        return None
    corners = []
    for step in s.steps:
        for pc in step.pieces:
            if pc.id not in boxes:
                continue
            lo, hi = boxes[pc.id]
            cube = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
            m = np.asarray(pc.matrix, dtype=float).reshape(4, 4)
            corners.append(cube @ m[:3, :3].T + m[:3, 3])
    if not corners:
        return None
    ext = np.ptp(np.concatenate(corners), axis=0) * mm
    return [round(float(ext[0]), 1), round(float(ext[2]), 1), round(float(ext[1]), 1)]
