"""The arm's shoulder pin, made so that it can be pushed into a printed torso.

LDraw draws the pin as it is molded (``knob1.dat``, in LDU from the arm's inner face): 5 round for the 2 that are in
the torso's wall, then a barb 5.5 round, with a bore and a quarter left out. A thin ABS pin gives way and springs back
behind the wall. A printed one doesn't: at 3.24x the barb is 0.65 mm wider all around than its hole, and even with 0.3 mm
of clearance 0.35 mm, on fingers as thick as they are long.

So the barb is brought down to ``SNAP_MM`` over the hole (never above what LDraw draws), it starts with a long taper, and
a wider bore and slots from the arm's face on leave three thin fingers that bend (at 3.24x, 2.6 mm thick and 8.6 long:
0.3 mm of give is 1.6% of strain, which PLA takes). A click, and the arm still turns and stays in.
"""

from __future__ import annotations

import manifold3d
import numpy as np
import trimesh

from cxscale.library.geometry import is_solid, manifold, mesh_of, nonzero_section

HOLE_R = 5.0            # LDU: the torso's hole, and the pin in it
BARB_R = 5.5            # as LDraw draws it ...
WALL = 2.0              # ... behind the torso's wall, up to ...
END = 7.0               # ... the pin's end
SNAP_MM = 0.1           # how far the barb stands out over the hole, each side
SLOT_FROM = 0.4         # how far from the arm's face the slots start
SLOT, SLOT_LEAST_MM = 0.9, 0.6      # their width
BORE_R = 3.0            # the bore (LDraw's is 2)
OUT_R = 8.0             # further out than any of the pin


def barb_radius(mm: float, gap_mm: float) -> float:
    """The barb's radius (LDU) for a hole with ``gap_mm`` of clearance, ``mm`` a LDU."""
    return float(min(BARB_R, HOLE_R + (max(gap_mm, 0.0) + SNAP_MM) / mm))


def printable(mesh: trimesh.Trimesh, corner_mm: np.ndarray | list[float], mm: float, gap_mm: float, left: bool
              ) -> trimesh.Trimesh | None:
    """The arm with its pin made printable; None when it has no such pin (another kind of arm) or is no solid.

    ``mesh`` is in LDraw's frame, moved so that its low corner, ``corner_mm``, is the origin. A left arm's pin points
    the other way."""
    if not is_solid(mesh):
        return None
    arm = manifold(mesh).translate(tuple(float(c) for c in corner_mm))
    out = _along_x(_revolved([(HOLE_R + 0.15, 3.6), (OUT_R, 3.6), (OUT_R, 4.9), (HOLE_R + 0.15, 4.9)], mm), left)
    if (arm ^ out).volume() < 0.1 * np.pi * (BARB_R ** 2 - (HOLE_R + 0.15) ** 2) * 1.3 * mm ** 3:
        return None                                     # no barb there
    beside = _revolved([(BARB_R + 0.5, WALL), (OUT_R, WALL), (OUT_R, END), (BARB_R + 0.5, END)], mm)
    if (arm ^ _along_x(beside, left)).volume() > 1e-3 * mm ** 3:
        return None                                     # not a pin: there is more of the arm around it
    r = barb_radius(mm, gap_mm)
    waste = _revolved([(HOLE_R, WALL), (r, WALL + 1.0), (r, WALL + 1.6), (HOLE_R - 1.5, END), (HOLE_R - 1.5, END + 1),
                       (OUT_R, END + 1), (OUT_R, WALL)], mm)
    width = max(SLOT * mm, SLOT_LEAST_MM)
    length = (END + 1 - SLOT_FROM) * mm
    slots = [manifold3d.Manifold.cube(size, True).translate((0.0, 0.0, SLOT_FROM * mm + length / 2))
             for size in ((width, 2 * OUT_R * mm, length), (2 * OUT_R * mm, width, length))]
    made = arm
    bore = manifold3d.Manifold.cylinder(length, BORE_R * mm, -1.0, 96).translate((0.0, 0.0, SLOT_FROM * mm))
    for tool in (waste, bore, *slots):
        made = made - _along_x(tool, left)
    if made.status() != manifold3d.Error.NoError or made.volume() <= 0:
        return None
    whole = max(made.decompose(), key=lambda p: p.volume())          # (no crumbs of a thin edge)
    return mesh_of(whole.translate(tuple(-float(c) for c in corner_mm)))


def _revolved(points: list[tuple[float, float]], mm: float) -> manifold3d.Manifold:
    """(radius, height) points in LDU, turned around z."""
    ring = nonzero_section([np.asarray(points, dtype=float) * mm])
    if ring.is_empty() or ring.area() <= 0:
        ring = nonzero_section([np.asarray(points[::-1], dtype=float) * mm])
    return ring.revolve(96)


def _along_x(tool: manifold3d.Manifold, left: bool) -> manifold3d.Manifold:
    """``tool``, drawn up z, along the arm's pin: +x, or -x on a left arm."""
    turned = tool.rotate((0.0, 90.0, 0.0))
    return turned.mirror((1.0, 0.0, 0.0)) if left else turned
