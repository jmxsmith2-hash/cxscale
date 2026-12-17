"""A scale display: the same 2x4 brick at every whole scale, 1x to 10x, and at each extra scale (3.24x).

Each brick is built like any part (the clearance you pick, your stud emblem above its scale), turned studs up
to print, has its scale cut into its front side (library/lettering.py), and is written as its own 3MF. ``scale_display.3mf`` holds every brick that fits the bed, laid out on as
many plates as they need. A brick too long for the bed (a 2x4 brick is 32 mm x the scale long, so 9x and 10x on
a 256 mm bed) still gets its own file, with a warning, for a bigger printer.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import trimesh
from pydantic import BaseModel

from cxscale.core import settings as settings_mod
from cxscale.core.paths import builds_dir, clear_folder
from cxscale.core.scale import EXTRA_SCALES, SCALES, label
from cxscale.core.settings import Settings
from cxscale.core.tolerance import Tolerance
from cxscale.library import lettering
from cxscale.library.build import PartBuilder, Progress
from cxscale.library.geometry import load_mesh
from cxscale.outputs import estimate
from cxscale.outputs.threemf import MARGIN_MM, Filament, Plate, mesh_block, write_3mf
from cxscale.sets import colors
from cxscale.sets.buildinfo import OPEN_PART

PART = "3001"                   # Brick 2 x 4
PART_NAME = "2x4 brick"
FOLDER = "scale-display"
ALL_FILE = "scale_display.3mf"
DEFAULT_COLOR = "red"
STUDS_UP = trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0])    # LDraw's up is -y


def display_scales() -> list[float]:
    """1x, 2x, ... 10x and the extra scales, smallest first: the half steps are left out."""
    return [s for s in SCALES if float(s).is_integer() or s in EXTRA_SCALES]


class DisplayBrick(BaseModel):
    scale: float
    label: str
    status: str                         # ok | missing | failed
    file_3mf: str | None = None
    dims_mm: list[float] | None = None  # as printed: length, width, height
    fits_bed: bool | None = None
    on_plates: bool = False             # in scale_display.3mf
    studs_engraved: int = 0
    labelled: bool = False              # its scale is cut into its front side
    grams: float = 0.0
    minutes: float = 0.0
    error: str | None = None


class DisplayBuild(BaseModel):
    out_dir: str
    clearance: str
    clearance_mm: float
    color: str
    bed_mm: tuple[float, float, float]
    bricks: list[DisplayBrick]
    warnings: list[str]
    totals: dict[str, float]


def out_folder(tol: Tolerance, color: str) -> Path:
    return builds_dir() / FOLDER / f"{tol.value}-{color}"


def build_display(tol: Tolerance, color: str = DEFAULT_COLOR, builder: PartBuilder | None = None,
                  settings: Settings | None = None, progress: Progress | None = None,
                  labels: bool = True) -> DisplayBuild:
    """Build the display at clearance ``tol`` in ``color`` (a name from sets/colors.py). With ``labels`` each
    brick has its scale (``3.24x``) cut into its front side."""
    if color not in colors.HEX:
        raise ValueError(f"not a colour CXscale knows: {color!r} (try red, yellow, blue, light-grey, ...)")
    settings = settings or settings_mod.load()
    builder = builder or PartBuilder(settings.model_copy(update={"draft": False}))   # a shelf piece: never a draft
    scales = display_scales()
    out = out_folder(tol, color)
    clear_folder(out)
    fil = [Filament(color, colors.hex_of(color))]
    about = {"Clearance": f"{tol.value} ({tol.mm:g} mm per wall)", "PartId": PART}
    room = min(settings.bed_mm[:2]) - 2 * MARGIN_MM          # what a plate holds inside its margins
    bricks: list[DisplayBrick] = []
    warnings: list[str] = []
    blocks = []
    for i, scale in enumerate(scales):
        if progress:
            progress(i, len(scales), f"The {label(scale)} brick")
        r = builder.build([PART], scale, tol)[0]
        b = DisplayBrick(scale=scale, label=label(scale), status=r.status, error=r.error)
        if r.status != "ok" or not r.file:
            warnings.append(f"{label(scale)}: {r.status}" + (f" ({r.error})" if r.error else ""))
            bricks.append(b)
            continue
        mesh = load_mesh(r.file).copy()
        mesh.apply_transform(STUDS_UP)
        mesh.apply_translation(-mesh.bounds[0])
        if labels:
            mesh, labelled = lettering.engrave_front(mesh, label(scale))
            b = b.model_copy(update={"labelled": labelled})
            if not labelled:
                warnings.append(f"{label(scale)}: its scale could not be cut into its side, so it is plain")
        block = mesh_block(mesh)
        dims = [round(float(v), 2) for v in mesh.extents]
        title = f"{PART} {PART_NAME} {label(scale)}"
        fn = f"{PART}_2x4_brick_{label(scale)}.3mf"
        write_3mf(out / fn, block, title, color, colors.hex_of(color), {"Scale": label(scale), **about}, filaments=fil)
        fits = estimate.fits_bed(dims, settings.bed_mm)
        flat_fits = max(dims[:2]) <= room + 1e-6 and min(dims[:2]) <= room + 1e-6
        b = b.model_copy(update={
            "file_3mf": fn, "dims_mm": dims, "fits_bed": fits, "on_plates": flat_fits,
            "studs_engraved": r.studs_engraved,
            "grams": round(estimate.filament_g(r.volume_mm3, settings, r.area_mm2), 1),
            "minutes": round(estimate.minutes(r.volume_mm3, settings, r.area_mm2, float(dims[2])), 1)})
        if not fits:
            warnings.append(f"{label(scale)}: {' x '.join(f'{d:g}' for d in dims)} mm is bigger than the "
                            f"{' x '.join(f'{d:g}' for d in settings.bed_mm)} mm bed: its file is there for a "
                            f"bigger printer, and it is left off {ALL_FILE}")
        elif not flat_fits:
            warnings.append(f"{label(scale)}: {dims[0]:g} mm long needs the bed edge to edge with no margin, so it "
                            f"is left off {ALL_FILE}; its own file is there, but it may not print on this bed")
        if flat_fits:
            blocks.append((block, title))
        if not r.watertight:
            warnings.append(f"{label(scale)}: {OPEN_PART}")
        bricks.append(b)
    if blocks:
        with Plate(out / ALL_FILE, f"Scale display ({tol.value}, {color})", fil, about, bed_mm=settings.bed_mm) as plate:
            for block, title in sorted(blocks, key=lambda bt: -(bt[0].hi[0] - bt[0].lo[0])):   # biggest first packs best
                plate.add(block, title, 1)
    if progress:
        progress(len(scales), len(scales), "done")
    printed = [b for b in bricks if b.on_plates]
    totals = {"bricks": float(sum(b.status == "ok" for b in bricks)), "on_plates": float(len(printed)),
              "filament_g": round(sum(b.grams for b in printed), 1),
              "hours": round(sum(b.minutes for b in printed) / 60.0, 1)}
    report = DisplayBuild(out_dir=str(out), clearance=tol.value, clearance_mm=tol.mm, color=color,
                          bed_mm=settings.bed_mm, bricks=bricks, warnings=warnings, totals=totals)
    (out / "manifest.json").write_text(json.dumps(report.model_dump(), indent=1), encoding="utf-8")
    return report
