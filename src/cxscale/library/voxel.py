"""A part's remesh voxel: how fine Blender's voxel remesh is for a part at a scale, and when a solid made at one
scale is fine enough for another.

Up to 3x a part's voxel is ``voxel_mm_per_scale`` x scale, never finer than ``max_voxels_across`` along its longest
side (``part_voxel``). Above 3x it is finer (``finer``), held back by the part's surface (``MOST_SURFACE``) so Blender
stays within memory, and never coarser than it was. A part may have its own voxel, in LDU (``voxel_overrides``).
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from cxscale.core.paths import DATA, home
from cxscale.core.settings import Settings


def part_voxel(longest_mm: float, voxel_mm: float, most_across: int) -> float:
    """The remesh voxel for a part: the usual one, but never finer than ``most_across`` voxels along its longest side.

    Remeshing cost and memory grow with the square of the voxels across, so a baseplate or a door at the usual
    voxel takes minutes and tens of gigabytes. Walls in big parts are thick, so the coarser voxel keeps them.
    """
    return max(voxel_mm, longest_mm / most_across)


FINER_FROM = 3.0    # above this scale a part is remeshed finer than ``voxel_mm_per_scale`` x scale ...
FINER_MOST = 2.0    # ... by up to this much (from 6x): its voxel stays at its 3x size in mm to 6x, then grows at half
                    # the rate. At 6x the worst spots of 8 curved parts went from 0.68 mm off LDraw's surface to 0.16
                    # (on average), for 17% more of Blender's time; at 10x from 0.69 mm to 0.28, for 3%.
MOST_SURFACE = 4.0e6        # above 3x, a part is never finer than this many voxels over its surface (area / voxel^2)
MOST_SURFACE_GEARED = 2.0e6 # ... or this many for one with teeth. Blender's memory follows the faces of the remesh:
                            # an adaptive one used about 0.3 GB a million (32526 at 6x: 3.2 million, 0.9 GB), a gear's,
                            # which has no adaptivity, 1.5 GB a million (3649 at 6x would be 6.7 million: 7 GB, killed
                            # for want of memory; 32269 at 2.6 million took 4.1 GB and 98 s). 3649 is 1.7 million at 3x
VISIBLE_MM = 0.1    # a part made again for a bigger scale is kept only if no more of its surface is this far off
                    # LDraw's than of the old solid's, stretched (``_finer_wins``)
REMAKE = 1.25       # a part's solid is made again for a bigger scale when, stretched to it, its voxel would be this
                    # many times the voxel it would be made with there (``PartBuilder.fine_enough``)


def finer(scale: float) -> float:
    """How many times finer than ``voxel_mm_per_scale`` x scale a part is remeshed at ``scale``: 1 up to 3x, so
    the usual scales are as they were; above, the voxel would grow past what a print shows."""
    return min(max(scale / FINER_FROM, 1.0), FINER_MOST)


def base_voxel(settings: Settings, scale: float) -> float:
    """The remesh voxel at ``scale``, in mm, for a part not too big for it (``part_voxel``)."""
    return settings.voxel_mm_per_scale * scale / finer(scale)


def max_across(settings: Settings, scale: float) -> int:
    """The most voxels along a part's longest side at ``scale`` (``part_voxel``): finer above 3x as the voxel is."""
    return round(settings.max_voxels_across * finer(scale))


def fine_voxel(settings: Settings, scale: float, longest_mm: float, area_mm2: float, geared: bool) -> float:
    """A part's remesh voxel at ``scale``: ``part_voxel`` with the usual voxel at 3x and below. Above, it is finer
    (``base_voxel``, ``max_across``), but no finer than its surface allows (``MOST_SURFACE``), and never coarser
    than it was before (``voxel_mm_per_scale`` x scale, 700 across)."""
    was = part_voxel(longest_mm, settings.voxel_mm_per_scale * scale, settings.max_voxels_across)
    if finer(scale) <= 1:
        return was
    now = part_voxel(longest_mm, base_voxel(settings, scale), max_across(settings, scale))
    most = MOST_SURFACE_GEARED if geared else MOST_SURFACE
    return min(was, max(now, math.sqrt(max(area_mm2, 0.0) / most)))


def voxel_overrides() -> dict[str, dict]:
    """The parts with a remesh voxel of their own: ``voxels`` in the built-in fit_overrides.json, with yours
    (``~/.cxscale/fit_overrides.json``) merged over it, part by part. {ldraw id: {"voxel_ldu": ..., "why": ...}}"""
    merged: dict[str, dict] = {}
    for path in (DATA / "fit_overrides.json", home() / "fit_overrides.json"):
        try:
            merged.update(json.loads(Path(path).read_text(encoding="utf-8")).get("voxels", {}))
        except (OSError, ValueError, AttributeError):
            continue
    return merged
