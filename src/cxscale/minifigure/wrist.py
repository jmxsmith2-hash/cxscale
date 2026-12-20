"""The hand's wrist post, made so that it clicks into a printed arm and turns there without falling out.

LDraw draws the post as a plain cylinder (``3820.dat``: 2.5 round and 13 long, up the hand's z from its cuff) in a
bore of the same size in the arm (``3818s01``: 2.5 round and 15 deep). A molded hand holds by friction; a printed one
with clearance around it slides out.

So the post gets a barb near its end, as the arm's shoulder pin has (``knob.py``): it stands ``SNAP_MM`` over the bore
the arm gets, after a long taper from the tip, and a bore and two crossed slots from near the cuff on leave four
fingers that bend while it goes in (at 3.24x, 1.9 mm thick and 14 long: a tenth of a millimeter of give is under
0.2% of strain). The arm's bore is then cut for the post as it prints (``figure.make_room``), which leaves a groove
where the barb sits: a click, and the hand turns in it and stays in.

Below ``MIN_SCALE_MM`` of post radius (2x) the fingers would be thinner than a nozzle, and the post is left plain.
"""

from __future__ import annotations

import manifold3d
import numpy as np
import trimesh

from cxscale.library.geometry import is_solid, manifold, mesh_of, nonzero_section

POST_R = 2.5            # LDU: the post, and the arm's bore
POST_END = 13.0         # the post's end, from the cuff (z 0)
BARB_AT = 8.0           # where the barb starts to rise ...
BARB_RISE = 1.0         # ... over this ...
BARB_FLAT = 0.8         # ... then stays this long, then tapers to the tip
TIP_R = 1.9             # the post's radius at its tip (a lead-in)
SNAP_MM = 0.1           # how far the barb stands out over the arm's bore, each side
MOST_OVER = 0.8         # and never more than this (LDU) over the post
SLOT_FROM = 2.0         # how far from the cuff the slots and the bore start (inside the arm's bore)
SLOT, SLOT_LEAST_MM = 0.7, 0.5      # the slots' width
BORE_R = 1.0            # the bore in the post
OUT_R = 5.5             # further out than any of the post
MIN_SCALE_MM = 2.0      # the post's radius (mm) below which it is left plain


def barb_radius(mm: float, gap_mm: float) -> float:
    """The barb's radius (LDU) for a bore with ``gap_mm`` of clearance, ``mm`` a LDU."""
    return float(min(POST_R + MOST_OVER, POST_R + (max(gap_mm, 0.0) + SNAP_MM) / mm))


def printable(mesh: trimesh.Trimesh, corner_mm: np.ndarray | list[float], mm: float, gap_mm: float
              ) -> trimesh.Trimesh | None:
    """The hand with its post made to click in; None when it has no such post (another kind of hand), is no solid, or
    is too small for the fingers to print.

    ``mesh`` is in LDraw's frame, moved so that its low corner, ``corner_mm``, is the origin."""
    if POST_R * mm < MIN_SCALE_MM or not is_solid(mesh):
        return None
    hand = manifold(mesh).translate(tuple(float(c) for c in corner_mm))
    core = _revolved([(0.0, 1.0), (POST_R - 0.3, 1.0), (POST_R - 0.3, POST_END - 1.0), (0.0, POST_END - 1.0)], mm)
    if (hand ^ core).volume() < 0.97 * core.volume():
        return None                                     # no post there
    beside = _revolved([(POST_R + 0.5, 1.0), (OUT_R, 1.0), (OUT_R, POST_END + 1.0), (POST_R + 0.5, POST_END + 1.0)], mm)
    if (hand ^ beside).volume() > 1e-3 * mm ** 3:
        return None                                     # not a post: there is more of the hand around it
    beyond = _revolved([(0.0, POST_END + 0.3), (OUT_R, POST_END + 0.3), (OUT_R, POST_END + 3), (0.0, POST_END + 3)], mm)
    if (hand ^ beyond).volume() > 1e-3 * mm ** 3:
        return None                                     # longer than LDraw's
    r = barb_radius(mm, gap_mm)
    old = _revolved([(0.0, BARB_AT), (OUT_R, BARB_AT), (OUT_R, POST_END + 1.0), (0.0, POST_END + 1.0)], mm)
    new = _revolved([(0.0, BARB_AT), (POST_R, BARB_AT), (r, BARB_AT + BARB_RISE),
                     (r, BARB_AT + BARB_RISE + BARB_FLAT), (TIP_R, POST_END), (0.0, POST_END)], mm)
    made = (hand - old) + new
    width = max(SLOT * mm, SLOT_LEAST_MM)
    length = (POST_END + 1.0 - SLOT_FROM) * mm
    slots = [manifold3d.Manifold.cube(size, True).translate((0.0, 0.0, SLOT_FROM * mm + length / 2))
             for size in ((width, 2 * OUT_R * mm, length), (2 * OUT_R * mm, width, length))]
    bore = manifold3d.Manifold.cylinder(length, BORE_R * mm, -1.0, 96).translate((0.0, 0.0, SLOT_FROM * mm))
    for tool in (bore, *slots):
        made = made - tool
    if made.status() != manifold3d.Error.NoError or made.volume() <= 0:
        return None
    whole = max(made.decompose(), key=lambda p: p.volume())          # (no crumbs of a thin edge)
    return mesh_of(whole.translate(tuple(-float(c) for c in corner_mm)))


def _revolved(points: list[tuple[float, float]], mm: float) -> manifold3d.Manifold:
    """(radius, height) points in LDU, turned around z (the post's axis)."""
    ring = nonzero_section([np.asarray(points, dtype=float) * mm])
    if ring.is_empty() or ring.area() <= 0:
        ring = nonzero_section([np.asarray(points[::-1], dtype=float) * mm])
    return ring.revolve(96)
