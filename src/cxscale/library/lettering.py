"""Engraved lettering: a scale such as ``3.24x`` cut into the side of a part.

The letters are strokes (lines on a grid 4 wide and 6 tall) thickened with round ends, so they print cleanly
at any size: there is no font file to find. Only what a scale needs is drawn: the digits, a dot and ``x``.

The text goes on the part's front face (the side facing -y), centered on the flat part of that face, and reads
the right way looking at it with z up. It is cut ``depth`` mm in, but never more than ``WALL_SHARE`` of the
wall there, so a thin wall (a hollow brick at 1x) is never cut through.
"""

from __future__ import annotations

import numpy as np
import shapely
import trimesh
from shapely import affinity
from shapely.geometry import LineString, MultiPolygon, Point, Polygon

from cxscale.library.geometry import subtract

STROKE = 1.0              # stroke width, in grid units (a glyph is 6 tall)
GAP = 1.5                 # between two glyphs, in grid units
HEIGHT_SHARE = 0.55       # the text is this share of the face's flat height
WIDTH_SHARE = 0.85        # and never wider than this share of its length
DEPTH_MM = 0.6
WALL_SHARE = 0.4          # never cut deeper than this share of the wall
FACE_MM = 0.05            # how close to the front a hit must be to count as the flat face

Strokes = list[list[tuple[float, float]]]
GLYPHS: dict[str, tuple[float, Strokes]] = {          # character -> (width, strokes)
    "0": (4, [[(0, 1), (0, 5), (1, 6), (3, 6), (4, 5), (4, 1), (3, 0), (1, 0), (0, 1)]]),
    "1": (4, [[(1, 5), (2, 6), (2, 0)], [(1, 0), (3, 0)]]),
    "2": (4, [[(0, 5), (1, 6), (3, 6), (4, 5), (4, 4), (0, 0), (4, 0)]]),
    "3": (4, [[(0, 5), (1, 6), (3, 6), (4, 5), (4, 4), (3, 3), (1.5, 3)],
              [(3, 3), (4, 2), (4, 1), (3, 0), (1, 0), (0, 1)]]),
    "4": (4, [[(3, 0), (3, 6), (0, 2), (4, 2)]]),
    "5": (4, [[(4, 6), (0, 6), (0, 3.5), (3, 3.5), (4, 2.5), (4, 1), (3, 0), (1, 0), (0, 1)]]),
    "6": (4, [[(4, 5), (3, 6), (1, 6), (0, 5), (0, 1), (1, 0), (3, 0), (4, 1), (4, 2.5), (3, 3.5), (1, 3.5),
               (0, 2.5)]]),
    "7": (4, [[(0, 6), (4, 6), (1.5, 0)]]),
    "8": (4, [[(1, 3.2), (0, 4.1), (0, 5.1), (1, 6), (3, 6), (4, 5.1), (4, 4.1), (3, 3.2), (1, 3.2)],
              [(1, 3.2), (0, 2.2), (0, 1), (1, 0), (3, 0), (4, 1), (4, 2.2), (3, 3.2)]]),
    "9": (4, [[(0, 1), (1, 0), (3, 0), (4, 1), (4, 5), (3, 6), (1, 6), (0, 5), (0, 3.5), (1, 2.5), (3, 2.5),
               (4, 3.5)]]),
    ".": (0, [[(0, 0)]]),
    "x": (3, [[(0, 0), (3, 4)], [(0, 4), (3, 0)]]),
}


def text_outline(text: str) -> list[Polygon]:
    """``text`` as filled shapes, in grid units: the baseline's left end at (0, 0), glyphs 6 tall (7 with the
    rounded stroke ends). A character with no glyph is a ValueError."""
    shapes = []
    x = 0.0
    for ch in text:
        if ch not in GLYPHS:
            raise ValueError(f"no letter for {ch!r}: only digits, '.' and 'x'")
        width, strokes = GLYPHS[ch]
        for s in strokes:
            line = Point(s[0]) if len(s) == 1 else LineString(s)
            shapes.append(affinity.translate(line.buffer(STROKE / 2, quad_segs=8), x, 0))
        x += width + GAP
    whole = shapely.union_all(shapes)
    return [g for g in (whole.geoms if isinstance(whole, MultiPolygon) else [whole]) if g.area > 0]


def _front_face(mesh: trimesh.Trimesh) -> tuple[float, float, float, float] | None:
    """(x0, x1, z0, z1) of the flat part of the face at the mesh's lowest y, found by casting rays at it."""
    lo, hi = mesh.bounds
    xs = np.linspace(lo[0], hi[0], 41)[1:-1]
    zs = np.linspace(lo[2], hi[2], 81)[1:-1]
    gx, gz = np.meshgrid(xs, zs)
    starts = np.column_stack([gx.ravel(), np.full(gx.size, lo[1] - 1.0), gz.ravel()])
    with np.errstate(divide="ignore", invalid="ignore"):     # sliver triangles from the remesh: harmless
        locs, rays, _ = mesh.ray.intersects_location(starts, np.tile([0, 1.0, 0], (len(starts), 1)),
                                                     multiple_hits=False)
    flat = np.zeros(len(starts), bool)
    flat[rays[locs[:, 1] <= lo[1] + FACE_MM]] = True
    flat = flat.reshape(gx.shape)
    rows = np.where(flat.mean(axis=1) > 0.9)[0]        # heights where the face is flat almost all the way along
    if len(rows) < 2:
        return None
    run = np.split(rows, np.where(np.diff(rows) > 1)[0] + 1)
    best = max(run, key=len)                             # the tallest unbroken band
    return float(lo[0]), float(hi[0]), float(zs[best[0]]), float(zs[best[-1]])


def _wall(mesh: trimesh.Trimesh, x: float, z: float) -> float:
    """How thick the solid is going in from the front face at (x, z), in mm."""
    y0 = mesh.bounds[0][1] - 1.0
    with np.errstate(divide="ignore", invalid="ignore"):
        locs, _, _ = mesh.ray.intersects_location([[x, y0, z]], [[0, 1.0, 0]], multiple_hits=True)
    ys = np.sort(locs[:, 1]) if len(locs) else np.array([])
    return float(ys[1] - ys[0]) if len(ys) >= 2 else 0.0


def engrave_front(mesh: trimesh.Trimesh, text: str, depth: float = DEPTH_MM) -> tuple[trimesh.Trimesh, bool]:
    """Cut ``text`` into the front (lowest y) face of ``mesh``. Returns (mesh, True), or the mesh unchanged and
    False when there is no flat face to put it on or the cut fails."""
    if not mesh.is_watertight:
        return mesh, False
    face = _front_face(mesh)
    if face is None:
        return mesh, False
    x0, x1, z0, z1 = face
    outline = text_outline(text)
    tx0, ty0, tx1, ty1 = shapely.union_all(outline).bounds
    unit = min(HEIGHT_SHARE * (z1 - z0) / (ty1 - ty0), WIDTH_SHARE * (x1 - x0) / (tx1 - tx0))
    cx, cz = (x0 + x1) / 2, (z0 + z1) / 2
    wall = _wall(mesh, cx, cz)
    cut = min(depth, WALL_SHARE * wall) if wall > 0 else depth
    if cut <= 0:
        return mesh, False
    # the text's (u, v) -> (x, z), and its extrusion -> +y, into the part. Looking at the face from -y with z
    # up, +x is to the right, so it reads the right way. (Swapping y and z mirrors the solid, not the reading;
    # trimesh turns its faces back outwards itself.)
    m = np.array([[1.0, 0, 0, 0], [0, 0, 1.0, 0], [0, 1.0, 0, 0], [0, 0, 0, 1.0]])
    m[:3, 3] = [cx - (tx0 + tx1) / 2 * unit, mesh.bounds[0][1] - 1.0, cz - (ty0 + ty1) / 2 * unit]
    tools = []
    for p in outline:
        solid = trimesh.creation.extrude_polygon(affinity.scale(p, unit, unit, origin=(0, 0)), 1.0 + cut)
        solid.apply_transform(m)
        tools.append(solid)
    return subtract(mesh, tools)
