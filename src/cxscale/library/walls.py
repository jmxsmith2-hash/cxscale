"""The inside walls of a brick, where a stud of the brick below presses on them.

A stud that goes into a brick's underside is held by the brick's own walls (and ribs) as well as by its tubes or
post. The tubes have a clearance of their own (``tubes``); this gives the walls theirs (``walls``): at each place
under the part a stud goes, the walls round it are moved back by half the clearance (the stud takes the other half),
or, below zero, brought in by half of it, only where a wall stands. The tubes and posts are left out of it.

Where the studs go is found on the stud grid (20 LDU, half a pitch in from the part's edges where it is a whole number
of studs wide, else lined up with its studs, its tubes, or its edges),
on the part's underside (its lowest plane, and each tube's end), and kept where a stud fits there and touches a wall,
but not on an upright pin or axle hole, which keeps its own number.
"""

from __future__ import annotations

import numpy as np
import shapely
import trimesh
from shapely.geometry import Point, Polygon

from cxscale.library import interference
from cxscale.library.geometry import sections_for, subtract

PITCH_LDU = 20.0          # the stud grid
WHOLE_LDU = 0.75          # a part this near a whole number of studs wide is that many (the solid's edge wanders)
SHORT_LDU = 2.5           # ... and one with no studs or tubes up to this short of it too, from its middle (a beam: 2, by its bevels)
STUD_R_LDU = 6.0          # a stud's radius
SHARE = 0.5               # the clearance is split between the stud and the wall it meets
UP = np.array([0.0, -1.0, 0.0])    # LDraw's up: a part's studs point this way, its underside faces the other
STUD_IN_LDU = 4.5         # how far up a stud reaches into a part (4, and a little room above it)
STEP_LDU = 0.5            # the heights the room for a stud is looked at, from the underside up
LEAST_IN_LDU = 2.0        # a spot with less room for a stud than this is no place a stud goes
FITS_AT = 0.9             # where, as a share of a stud's radius, nothing may stand ...
TOUCH_AT = 6.6            # ... and where a wall must stand (LDU from the spot's middle), for a stud to be held there
INSIDE_LDU = 0.5          # how far into a wall a narrowing reaches (it is joined to the wall over this)
BELOW_LDU = 1.0           # how far below the underside the cutter starts (air only)
TUBE_ROOM_LDU = 0.5       # a sample this near a tube or post is the tube's, not a wall's
TUBE_KINDS = ("tube", "post", "ftube", "stube", "stube2", "dtube", "htube", "antistud")   # (an antistud: the tubes' number)
HOLE_KINDS = ("round", "axle")    # a pin or axle hole a stud could go into has its own number: no spot of the walls'
ON_AXIS_LDU = 5.0         # a spot this near an upright hole's axis is the hole's (a stud stands in it or not at all)
RING = 24                 # samples round a spot
WEDGE_STEP = 360 / 72     # degrees: the narrowing is made of wedges this wide where a wall stands


def _ring(n: int = RING) -> np.ndarray:
    ang = np.linspace(0, 2 * np.pi, n, endpoint=False)
    return np.stack([np.cos(ang), np.zeros(n), np.sin(ang)], axis=1)   # in LDraw's x-z plane


def _grid_offset(stored: list[dict], low: np.ndarray, high: np.ndarray) -> tuple[float, float]:
    """Where the stud grid starts in x and z. Across a part a whole number of studs wide, half a pitch in from its
    edge: the studs below a brick are always that far from its outside walls, even where its own studs are not (a
    jumper's one stud sits half a pitch off). Across a part with something sticking out, on its studs, its tubes (half
    a pitch off). With neither, across a part a little short of a whole number (a Technic beam, 18 x 58 with its
    beveled ends), from its middle; or else its edge."""
    found = None
    for kind, shift in (("stud", 0.0), ("tube", PITCH_LDU / 2), ("post", PITCH_LDU / 2)):
        for s in stored:
            if found is None and s["kind"] == kind and abs(float(np.asarray(s["a"], float) @ UP)) > 0.999:
                c = np.asarray(s["c"], float)
                found = (float(c[0] + shift), float(c[2] + shift))
    out = []
    for i, axis in ((0, 0), (2, 1)):
        width = float(high[i] - low[i])
        whole = round(width / PITCH_LDU)
        if whole >= 1 and abs(width - whole * PITCH_LDU) <= WHOLE_LDU:
            out.append(float(low[i] + PITCH_LDU / 2))
        elif found is not None:
            out.append(found[axis])
        elif whole >= 1 and 0 < whole * PITCH_LDU - width <= SHORT_LDU:
            out.append(float((low[i] + high[i]) / 2 - (whole - 1) * PITCH_LDU / 2))
        else:
            out.append(float(low[i] + PITCH_LDU / 2))
    return out[0], out[1]


def _tubes(stored: list[dict]) -> list[tuple[float, float, float]]:
    """Each upright tube and post: its middle in x, z and its radius (LDU)."""
    out = []
    for s in stored:
        if s["kind"] in TUBE_KINDS and abs(float(np.asarray(s["a"], float) @ UP)) > 0.999 and "r" in s:
            c = np.asarray(s["c"], float)
            out.append((float(c[0]), float(c[2]), float(s["r"])))
    return out


def _planes(stored: list[dict], high_y: float) -> list[float]:
    """The heights (LDraw y, LDU) of the underside: the part's lowest plane, and where each tube ends."""
    ys = [high_y]
    for s in stored:
        if s["kind"] in TUBE_KINDS and "len" in s and abs(float(np.asarray(s["a"], float) @ UP)) > 0.999:
            a = np.asarray(s["a"], float)
            ys.append(float((np.asarray(s["c"], float) - a * float(s["len"]))[1]))
    out: list[float] = []
    for y in sorted(ys, reverse=True):
        if all(abs(y - o) > 0.5 for o in out):
            out.append(y)
    return out


def stud_spots(mesh: trimesh.Trimesh, stored: list[dict], mm: float) -> list[dict]:
    """Where a stud of the brick below goes into this part and touches a wall: each spot's middle on the underside
    ``c`` (LDU), the room a stud has there ``top`` (LDU up), and the tubes and posts beside it ``tubes``."""
    low, high = mesh.bounds / mm
    ox, oz = _grid_offset(stored, low, high)
    xs = ox + PITCH_LDU * np.arange(np.ceil((low[0] - ox) / PITCH_LDU - 1e-6), np.floor((high[0] - ox) / PITCH_LDU + 1e-6) + 1)
    zs = oz + PITCH_LDU * np.arange(np.ceil((low[2] - oz) / PITCH_LDU - 1e-6), np.floor((high[2] - oz) / PITCH_LDU + 1e-6) + 1)
    tubes = _tubes(stored)
    holes = [(float(s["c"][0]), float(s["c"][2])) for s in stored
             if s["kind"] in HOLE_KINDS and abs(float(np.asarray(s["a"], float) @ UP)) > 0.999]
    ring = _ring()
    heights = np.arange(STEP_LDU, STUD_IN_LDU + 1e-6, STEP_LDU)
    spots: list[dict] = []
    for y in _planes(stored, float(high[1])):
        cands = [np.array([x, y, z]) for x in xs for z in zs
                 if low[0] + STUD_R_LDU - 1e-6 <= x <= high[0] - STUD_R_LDU + 1e-6
                 and low[2] + STUD_R_LDU - 1e-6 <= z <= high[2] - STUD_R_LDU + 1e-6]
        cands = [c for c in cands if not any(np.allclose(c, s["c"], atol=0.5) for s in spots)
                 and not any(np.hypot(c[0] - hx, c[2] - hz) < ON_AXIS_LDU for hx, hz in holes)]
        if not cands:
            continue
        # the room a stud has at each spot, from the underside up: nothing on its axis or within its radius
        pts = [c + UP * h + ring * r for c in cands for h in heights for r in (0.0, STUD_R_LDU * FITS_AT)]
        hit = np.asarray(mesh.contains(np.concatenate(pts) * mm)).reshape(len(cands), len(heights), 2 * RING)
        inside = np.asarray(hit.any(axis=2))
        for c, filled in zip(cands, inside, strict=True):
            free = int(np.argmax(filled)) if filled.any() else len(heights)
            top = float(heights[free - 1]) if free else 0.0
            if top < LEAST_IN_LDU:
                continue
            near = [(tx, tz, tr) for tx, tz, tr in tubes if np.hypot(tx - c[0], tz - c[2]) < STUD_R_LDU + tr + 2]
            touch = c + UP * min(LEAST_IN_LDU, top) + ring * TOUCH_AT
            walls = [p for p in touch if not _by_tube(p, near)]
            if walls and mesh.contains(np.asarray(walls) * mm).any():
                spots.append({"c": c, "top": top, "tubes": near})
    return spots


def _by_tube(p: np.ndarray, tubes: list[tuple[float, float, float]]) -> bool:
    return any(np.hypot(p[0] - tx, p[2] - tz) < tr + TUBE_ROOM_LDU for tx, tz, tr in tubes)


def _placed(shape: Polygon, spot: dict, mm: float, bottom: float, height: float) -> trimesh.Trimesh:
    """A flat shape (x, z in mm about the spot's middle) stood up from ``bottom`` mm under the underside, ``height`` tall."""
    solid = trimesh.creation.extrude_polygon(shape, height)
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2] = [1.0, 0, 0], [0, 0, 1.0], UP        # x, z across; local z up the part
    m[:3, 3] = np.asarray(spot["c"], float) * mm - UP * bottom
    solid.apply_transform(m)
    return solid


def _joined(solids: list[trimesh.Trimesh]) -> trimesh.Trimesh:
    joined = trimesh.util.concatenate(solids)
    assert isinstance(joined, trimesh.Trimesh)
    return joined


def _tube_discs(spot: dict, mm: float, room: float):
    c = np.asarray(spot["c"], float)
    discs = [Point((tx - c[0]) * mm, (tz - c[2]) * mm).buffer(tr * mm + room, quad_segs=max(8, sections_for(tr * mm) // 4))
             for tx, tz, tr in spot["tubes"]]
    return shapely.union_all(discs) if discs else None


def _cutter(spot: dict, mm: float, tol: float) -> trimesh.Trimesh | None:
    r = STUD_R_LDU * mm + tol * SHARE
    disc = Point(0, 0).buffer(r, quad_segs=max(8, sections_for(r) // 4))
    tubes = _tube_discs(spot, mm, 0.01)
    if tubes is not None:
        disc = disc.difference(tubes)
    if disc.is_empty:
        return None
    parts = list(disc.geoms) if hasattr(disc, "geoms") else [disc]
    solids = [_placed(p, spot, mm, BELOW_LDU * mm, (BELOW_LDU + spot["top"]) * mm) for p in parts if p.area > 1e-9]
    return _joined(solids) if solids else None


def _narrowing(mesh: trimesh.Trimesh, spot: dict, mm: float, tol: float) -> trimesh.Trimesh | None:
    """Below zero: a ring ``tol`` thick inside the stud's room, only where a wall stands beside it."""
    c = np.asarray(spot["c"], float)
    mid = c + UP * spot["top"] / 2
    angles = np.arange(0, 360, WEDGE_STEP)
    out = STUD_R_LDU + INSIDE_LDU
    probe = np.array([mid + out * np.array([np.cos(np.radians(t)), 0, np.sin(np.radians(t))]) for t in angles])
    walled = mesh.contains(probe * mm) & ~np.array([_by_tube(p, spot["tubes"]) for p in probe])
    if not walled.any():
        return None
    reach = out * mm * 1.5
    wedges = []
    for t, ok in zip(angles, walled, strict=True):
        if ok:
            a0, a1 = np.radians(t - WEDGE_STEP * 0.6), np.radians(t + WEDGE_STEP * 0.6)
            wedges.append(Polygon([(0, 0), (reach * np.cos(a0), reach * np.sin(a0)), (reach * np.cos(a1), reach * np.sin(a1))]))
    inner = STUD_R_LDU * mm - abs(tol) * SHARE
    ring = Point(0, 0).buffer(out * mm, quad_segs=32).difference(Point(0, 0).buffer(inner, quad_segs=32))
    shape = ring.intersection(shapely.union_all(wedges))
    tubes = _tube_discs(spot, mm, 0.0)
    if tubes is not None:
        shape = shape.difference(tubes)
    parts = [p for p in (shape.geoms if hasattr(shape, "geoms") else [shape]) if p.area > 1e-9]
    if not parts:
        return None
    return _joined([_placed(p, spot, mm, 0.0, spot["top"] * mm) for p in parts])


def ease_walls(mesh: trimesh.Trimesh, stored: list[dict], mm: float, tol: float) -> tuple[trimesh.Trimesh, int]:
    """Move a part's inside walls back by half ``tol`` mm where a stud of the brick below presses on them (in by half
    of it below zero). Returns (mesh, places)."""
    if tol == 0 or not mesh.is_watertight:
        return mesh, 0
    spots = stud_spots(mesh, stored, mm)
    if tol > 0:
        tools = [t for t in (_cutter(s, mm, tol) for s in spots) if t is not None]
        if not tools:
            return mesh, 0
        out, ok = subtract(mesh, tools)
    else:
        tools = [t for t in (_narrowing(mesh, s, mm, tol) for s in spots) if t is not None]
        if not tools:
            return mesh, 0
        out, ok = interference.union(mesh, tools)
    return (out, len(tools)) if ok and out.is_watertight else (mesh, 0)
