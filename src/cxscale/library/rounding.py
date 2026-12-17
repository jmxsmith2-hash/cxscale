"""True round curves for LDraw's circle primitives.

LDraw draws a circle as 16 straight sides (48 in its ``p/48`` folder). At 1x nobody sees it; scaled up, a round
1 x 1 brick at 3x is a 16 sided prism with flats 3 mm wide, and every stud and tube shows them too.

Each circle primitive is a unit circle around the Y axis, drawn segment by segment: a cylinder is one quad per
segment between two angles, a disc a fan from the center, a ring or cone a quad between two radii. So the
segments can be split exactly: a point between two corners is placed by angle, radius and height (polar
interpolation), which puts it on the true cylinder, cone or ring, not on the flat between the corners. Neighbors
that share an edge split it the same way, so the surface stays joined.

Three kinds of primitive are understood:

``turned``  cylinders, cones, rings and discs (cyli, cyls, cylh, con#, ring#, rin#, disc): every point by polar
            interpolation around the Y axis
``torus``   tori (tNN[ioq]RRRR): 1/NN of the big circle, of radius 1 around the Y axis at y = 0, with a tube of
            radius RRRR/10000 around it; ``o`` is the tube's outer quarter (from its outer equator to +Y), ``i`` its
            inner quarter (from +Y to its inner equator), ``q`` the whole tube. Edges along the big circle are cut
            as a cylinder's are (where the torus meets cylinders and rings); edges around the tube are cut by angle
            around the tube's center at that point of the big circle, so the tube comes out round too
``flat``    flat pieces with a circle on one side (ndis, chrd, tang): only their arc edges are split, the rest
            is fanned from the corner
``sphere``  sphere pieces (sphe): split evenly and pushed out to the radius

Anything else is left as LDraw draws it.
"""

from __future__ import annotations

import math
import re
import threading
from collections.abc import Iterator
from contextlib import contextmanager

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

from cxscale.library.geometry import WELD_DECIMALS

TURNED = re.compile(r"\d+-\d+(cyli|cyls|cylh|disc|con\d+|ring\d+|rin\d+)\.dat")
TORUS = re.compile(r"t\d\d[ioq]\d{4}\.dat")
FLAT = re.compile(r"\d+-\d+(ndis|chrd|tang)\.dat")
SPHERE = re.compile(r"\d+-\d+sphe\.dat")

SAG_LDU = 0.002    # a split segment sits within this of the true circle (0.0016 mm at 2x: the solid is refined to 0.002 mm)
MAX_SPLIT = 64     # never more pieces than this per LDraw segment (64: a 16 sided circle is round to SAG_LDU up to a 425 LDU radius)
WRAP_SAG_LDU = (0.01, 0.02)   # a part whose prints won't lay on its surfaces at SAG_LDU is tried at these (see ``ldraw``)
EPS = 1e-4
JOIN_LDU = 0.03    # points cut on the same circle by two primitives closer than this are one point
ANGLE_EPS = 1e-3   # radians: two corners at the same angle


def kind(name: str) -> str | None:
    """``turned``, ``torus``, ``flat`` or ``sphere`` for a circle primitive's file name, else None."""
    base = name.replace("\\", "/").rsplit("/", 1)[-1].lower()
    if TURNED.fullmatch(base):
        return "turned"
    if TORUS.fullmatch(base):
        return "torus"
    if FLAT.fullmatch(base):
        return "flat"
    if SPHERE.fullmatch(base):
        return "sphere"
    return None


_local = threading.local()


def sag() -> float:
    """How close to round curves are cut now: ``SAG_LDU``, unless ``sag_of`` says otherwise in this thread."""
    return getattr(_local, "sag", SAG_LDU)


@contextmanager
def sag_of(ldu: float) -> Iterator[None]:
    """Cut curves to within ``ldu`` of round in this thread while the block runs."""
    was = getattr(_local, "sag", None)
    _local.sag = ldu
    try:
        yield
    finally:
        if was is None:
            del _local.sag
        else:
            _local.sag = was


def splits(radius_ldu: float, sides: int) -> int:
    """How many pieces each of a circle's ``sides`` segments is cut into, so the circle (``radius_ldu`` as placed
    in the part) sits within ``sag()`` of round."""
    s = sag()
    if radius_ldu <= s * 2 or sides <= 0:
        return 1
    need = math.pi / math.acos(1 - s / radius_ldu)
    return max(1, min(MAX_SPLIT, math.ceil(need / sides)))


def _polar(p: np.ndarray) -> tuple[float, float, float]:
    return math.hypot(p[0], p[2]), math.atan2(p[2], p[0]), float(p[1])


def _along(a: np.ndarray, b: np.ndarray, k: int) -> list[np.ndarray]:
    """``k + 1`` points from ``a`` to ``b`` by angle, radius and height. A center point (radius 0) takes the
    other end's angle, so a line from the center stays straight."""
    ra, ta, ya = _polar(a)
    rb, tb, yb = _polar(b)
    if ra < EPS:
        ta = tb
    if rb < EPS:
        tb = ta
    d = (tb - ta + math.pi) % (2 * math.pi) - math.pi
    out = []
    for i in range(k + 1):
        t = i / k
        r, th = ra + (rb - ra) * t, ta + d * t
        out.append(np.array([r * math.cos(th), ya + (yb - ya) * t, r * math.sin(th)]))
    out[0], out[-1] = a.copy(), b.copy()      # the corners stay exactly where LDraw put them
    return out


def _same_angle(a: np.ndarray, b: np.ndarray) -> bool:
    ra, ta, _ = _polar(a)
    rb, tb, _ = _polar(b)
    if ra < EPS or rb < EPS:
        return True
    return abs((tb - ta + math.pi) % (2 * math.pi) - math.pi) < ANGLE_EPS


class _Split:
    """How many pieces an edge is cut into: from the edge's own radius as the part places it, never from the
    primitive's, so two primitives that share a circle (a cylinder and the ring on top of it) cut it alike."""

    def __init__(self, scale: float, sides: int, arcs: list[np.ndarray] | None = None, tube: float | None = None):
        self.scale, self.sides, self.arcs = scale, sides, arcs
        self.tube = scale if tube is None else tube      # a torus: how much the part enlarges its tube

    def __call__(self, a: np.ndarray, b: np.ndarray) -> int:
        r = max(math.hypot(a[0], a[2]), math.hypot(b[0], b[2]))
        return splits(r * self.scale, self.sides)

    def keep(self, pts: list[np.ndarray]) -> list[np.ndarray]:
        """A cut edge is kept in ``arcs`` (see ``seams``)."""
        if self.arcs is not None and len(pts) > 2:
            self.arcs.append(np.array(pts))
        return pts

    def points(self, a: np.ndarray, b: np.ndarray) -> list[np.ndarray]:
        """The points an edge is cut at, ends included."""
        return self.keep(_along(a, b, self(a, b)))

    def round_tube(self, a: np.ndarray, b: np.ndarray) -> int:
        """How many pieces a torus edge around its tube is cut into, from the tube's radius at its ends."""
        return splits(max(_on_tube(a)[2], _on_tube(b)[2]) * self.tube, self.sides)

    def tube_points(self, a: np.ndarray, b: np.ndarray) -> list[np.ndarray]:
        """A torus edge around its tube, cut by angle around the tube's center."""
        return self.keep(_round_tube(a, b, self.round_tube(a, b)))


def _zip(top: list[np.ndarray], bot: list[np.ndarray]) -> list[np.ndarray]:
    """Triangles joining two rows of points that run the same way (``top`` first, as LDraw winds a quad
    top-left, top-right, bottom-right, bottom-left), whatever the number of points in each."""
    n, m = len(top) - 1, len(bot) - 1
    i = j = 0
    out = []
    while i < n or j < m:
        if i < n and (j == m or (i + 1) / n <= (j + 1) / m):
            out.append(np.array([top[i], top[i + 1], bot[j]]))
            i += 1
        else:
            out.append(np.array([top[i], bot[j + 1], bot[j]]))
            j += 1
    return out


def _turned(poly: np.ndarray, cut: _Split) -> list[np.ndarray]:
    n = len(poly)
    if n == 4:
        for i in (0, 1):
            a, b, c, d = (poly[(i + j) % 4] for j in range(4))
            if _same_angle(b, c) and _same_angle(d, a) and not _same_angle(a, b) and not _same_angle(c, d):
                return _zip(cut.points(a, b), cut.points(d, c))
        return [poly[[0, 1, 2]], poly[[0, 2, 3]]]
    # a triangle: a fan from the center, or a ladder from the corner that stands at an angle of its own
    radii = [math.hypot(p[0], p[2]) for p in poly]
    for i in range(3):
        a, b, c = poly[i], poly[(i + 1) % 3], poly[(i + 2) % 3]
        if radii[i] < EPS:
            pts = cut.points(b, c)
            return [np.array([a, pts[j], pts[j + 1]]) for j in range(len(pts) - 1)]
    for i in range(3):
        a, b, c = poly[i], poly[(i + 1) % 3], poly[(i + 2) % 3]
        if _same_angle(b, c) and not _same_angle(a, b):
            q, s = cut.points(a, b), cut.points(a, c)
            return [np.array([a, q[1], s[1]])] + _zip(q[1:], s[1:])
    return [poly]


def _on_tube(p: np.ndarray) -> tuple[float, float, float]:
    """A point of a torus as (angle around the Y axis, angle around the tube from its outer equator toward +Y,
    distance from the tube's center circle: radius 1 around the Y axis at y = 0)."""
    u = math.hypot(p[0], p[2]) - 1
    return math.atan2(p[2], p[0]), math.atan2(p[1], u), math.hypot(u, p[1])


def _from_tube(theta: float, phi: float, s: float) -> np.ndarray:
    rho = 1 + s * math.cos(phi)
    return np.array([rho * math.cos(theta), s * math.sin(phi), rho * math.sin(theta)])


def _turn(a: float, b: float) -> float:
    return (b - a + math.pi) % (2 * math.pi) - math.pi


def _round_tube(a: np.ndarray, b: np.ndarray, k: int) -> list[np.ndarray]:
    """``k + 1`` points from ``a`` to ``b`` by both angles of the torus and the distance from the tube's center:
    on the torus for an edge around the tube (or one across it), whichever primitive cuts it."""
    ta, pa, sa = _on_tube(a)
    tb, pb, sb = _on_tube(b)
    dt, dp = _turn(ta, tb), _turn(pa, pb)
    out = [_from_tube(ta + dt * i / k, pa + dp * i / k, sa + (sb - sa) * i / k) for i in range(k + 1)]
    out[0], out[-1] = a.copy(), b.copy()
    return out


def _same_ring(a: np.ndarray, b: np.ndarray) -> bool:
    """Two corners of a torus on one circle around the Y axis (the same height and distance from it)."""
    return abs(a[1] - b[1]) < 1e-3 and abs(math.hypot(a[0], a[2]) - math.hypot(b[0], b[2])) < 1e-3


def _torus_edge(a: np.ndarray, b: np.ndarray, cut: _Split) -> list[np.ndarray]:
    """A torus edge cut by what it is: around the tube, along the big circle, or (a file's odd triangle) across."""
    if _same_angle(a, b):
        return cut.tube_points(a, b)
    if _same_ring(a, b):
        return cut.points(a, b)
    return cut.keep(_round_tube(a, b, max(cut(a, b), cut.round_tube(a, b))))


def _torus(poly: np.ndarray, cut: _Split) -> list[np.ndarray]:
    """A torus segment as a grid: its two edges around the tube cut into the same number of rows, each row cut
    along the big circle as finely as its own radius needs (``_zip`` joins rows of different counts)."""
    if len(poly) == 4:
        for i in (0, 1):
            a, b, c, d = (poly[(i + j) % 4] for j in range(4))
            if _same_angle(b, c) and _same_angle(d, a) and not _same_angle(a, b) and not _same_angle(c, d):
                left, right = cut.tube_points(a, d), cut.tube_points(b, c)
                if len(left) != len(right):
                    break
                n = len(left) - 1
                rows = [cut.points(a, b)]
                rows += [_along(left[j], right[j], cut(left[j], right[j])) for j in range(1, n)]
                rows.append(cut.points(d, c))
                return [t for j in range(n) for t in _zip(rows[j], rows[j + 1])]
    # anything else (a triangle): each edge cut by what it is, and a fan from a middle point on the torus
    n = len(poly)
    ring: list[np.ndarray] = []
    for i in range(n):
        ring += _torus_edge(poly[i], poly[(i + 1) % n], cut)[:-1]
    if len(ring) == n:
        return [poly] if n == 3 else [poly[[0, 1, 2]], poly[[0, 2, 3]]]
    t0, p0, _ = _on_tube(poly[0])
    parts = [_on_tube(p) for p in poly]
    mid = _from_tube(t0 + sum(_turn(t0, t) for t, _, _ in parts) / n, p0 + sum(_turn(p0, p) for _, p, _ in parts) / n,
                     sum(s for _, _, s in parts) / n)
    return [np.array([mid, ring[j], ring[(j + 1) % len(ring)]]) for j in range(len(ring))]


def _is_arc(a: np.ndarray, b: np.ndarray, step: float) -> bool:
    ra, ta, ya = _polar(a)
    rb, tb, yb = _polar(b)
    if ra < EPS or abs(ra - rb) > 1e-3 * ra or abs(ya - yb) > EPS:
        return False
    d = abs((tb - ta + math.pi) % (2 * math.pi) - math.pi)
    return ANGLE_EPS < d <= step + ANGLE_EPS


def _flat(poly: np.ndarray, cut: _Split) -> list[np.ndarray]:
    n = len(poly)
    step = 2 * math.pi / cut.sides
    arcs = [_is_arc(poly[i], poly[(i + 1) % n], step) for i in range(n)]
    if not any(arcs):
        return [poly] if n == 3 else [poly[[0, 1, 2]], poly[[0, 2, 3]]]
    # the corner to fan from: one on no arc (the square corner of an ndis); else every corner is on the circle
    # and the outline is convex, so any will do
    free = [i for i in range(n) if not arcs[i] and not arcs[(i - 1) % n]]
    start = free[0] if free else 0
    ring: list[np.ndarray] = []
    for j in range(n):
        i = (start + j) % n
        b = poly[(i + 1) % n]
        ring += cut.points(poly[i], b)[:-1] if arcs[i] else [poly[i]]
    return [np.array([ring[0], ring[m], ring[m + 1]]) for m in range(1, len(ring) - 1)]


def _sphere(poly: np.ndarray, cut: _Split) -> list[np.ndarray]:
    if len(poly) == 4:
        return _sphere(poly[[0, 1, 2]], cut) + _sphere(poly[[0, 2, 3]], cut)
    a, b, c = poly
    radius = float(np.mean(np.linalg.norm(poly, axis=1)))
    k = splits(radius * cut.scale, cut.sides)
    if k <= 1:
        return [poly]

    def slerp(p: np.ndarray, q: np.ndarray, t: float) -> np.ndarray:
        """Evenly by angle along the great circle from ``p`` to ``q``, from the edge's two ends alone: the
        triangle on the other side of the edge, or a cylinder or ring meeting it on the equator, cuts it at the
        same points."""
        np_, nq = float(np.linalg.norm(p)), float(np.linalg.norm(q))
        u, w = p / np_, q / nq
        ang = math.acos(max(-1.0, min(1.0, float(u @ w))))
        if ang < 1e-9:
            return p.copy()
        return (math.sin((1 - t) * ang) * u + math.sin(t * ang) * w) / math.sin(ang) * (np_ + (nq - np_) * t)

    def pt(r: int, s: int) -> np.ndarray:
        if r == 0:
            return a.copy()
        if s == 0:
            return slerp(a, b, r / k)
        if s == r:
            return slerp(a, c, r / k)
        if r == k:
            return slerp(b, c, s / k)
        p = a * (1 - r / k) + b * ((r - s) / k) + c * (s / k)
        n = np.linalg.norm(p)
        return p * (radius / n) if n > EPS else p

    rows = [[pt(r, s) for s in range(r + 1)] for r in range(k + 1)]
    rows[0][0], rows[k][0], rows[k][k] = a.copy(), b.copy(), c.copy()
    if cut.arcs is not None:     # the three edges, for ``join`` and ``seams``
        cut.arcs += [np.array([rows[r][0] for r in range(k + 1)]), np.array([rows[r][r] for r in range(k + 1)]),
                     np.array(rows[k])]
    out = []
    for r in range(k):
        for s in range(r + 1):
            out.append(np.array([rows[r][s], rows[r + 1][s], rows[r + 1][s + 1]]))
            if s < r:
                out.append(np.array([rows[r][s], rows[r + 1][s + 1], rows[r][s + 1]]))
    return out


def refine(poly: np.ndarray, how: str, scale: float, sides: int = 16,
           arcs: list[np.ndarray] | None = None, tube: float | None = None) -> list[np.ndarray]:
    """A primitive's polygon (3 or 4 corners, in the primitive's own frame) as triangles that follow the true
    curve. ``scale`` is how much the part enlarges the primitive across its circle; ``sides`` is how many
    segments its full circle has (16, or 48 for ``p/48``); ``tube``, for a torus, how much it enlarges the tube
    (``scale`` if not given). Each edge that was cut is added to ``arcs`` as its points, ends included."""
    poly = np.asarray(poly, dtype=np.float64)
    cut = _Split(scale, sides, arcs, tube)
    if how == "turned":
        return _turned(poly, cut)
    if how == "torus":
        return _torus(poly, cut)
    if how == "flat":
        return _flat(poly, cut)
    if how == "sphere":
        return _sphere(poly, cut)
    return [poly] if len(poly) == 3 else [poly[[0, 1, 2]], poly[[0, 2, 3]]]


def _match(*arrays: np.ndarray) -> list[np.ndarray]:
    """Ids for the rows of each array (points, already rounded), one id per distinct row across them all."""
    ids = np.unique(np.concatenate(arrays), axis=0, return_inverse=True)[1].ravel()
    return np.split(ids, np.cumsum([len(x) for x in arrays])[:-1])


def _decimals(pts: np.ndarray) -> np.ndarray:
    """``pts`` rounded to ``WELD_DECIMALS`` as Python's own ``round`` does (to the nearest decimal, ties by the
    exact value), which a point on LDraw's thousandths that ends in 5 can tell from numpy's ``round``. The seams
    have always been found this way, and on real parts it closes more than numpy's rounding (sweep, 2026-11)."""
    out = np.round(pts, WELD_DECIMALS)
    scaled = pts * 10 ** WELD_DECIMALS
    tie = np.abs(np.abs(scaled - np.floor(scaled)) - 0.5) < 1e-6
    for i, j in zip(*np.nonzero(tie), strict=True):
        out[i, j] = round(float(pts[i, j]), WELD_DECIMALS)
    return out


def seams(tris: np.ndarray, arcs: list[np.ndarray]) -> np.ndarray:
    """Slivers that close the part where a rounded edge meets a face LDraw drew with straight sides.

    A face drawn in the part file itself (not from a primitive), or a primitive that is not rounded (the cross of
    an axle hole), still ends on LDraw's straight side between two corners, or on points along it, while the
    rounded primitive next to it now bends out to the true arc: between them is a thin gap, and a gap a voxel
    wide lets the remesh leak (the round 2 x 2 brick 3941 came out a tenth of its volume). So an arc gets a fan
    from one end, filling the sliver between its straight side and the arc, when that straight side is an edge
    of another triangle (``tris``, as the part places them) or when nothing else meets the arc's own pieces.
    Arcs shared by two rounded primitives meet exactly and get nothing.
    """
    if not arcs or len(tris) == 0:
        return np.zeros((0, 3, 3))
    lens = np.array([len(a) for a in arcs])
    flat = np.concatenate(arcs)
    # every point to ``WELD_DECIMALS`` (where ``geometry.weld`` merges), as an id
    tri_ids, arc_ids = _match(_decimals(tris.reshape(-1, 3)), _decimals(flat))
    big = int(max(tri_ids.max(), arc_ids.max())) + 1
    f = tri_ids.reshape(-1, 3)

    def code(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        return np.minimum(x, y).astype(np.int64) * big + np.maximum(x, y)

    known, counts = np.unique(np.concatenate([code(f[:, i], f[:, (i + 1) % 3]) for i in range(3)]),
                              return_counts=True)

    def count(c: np.ndarray) -> np.ndarray:
        at = np.clip(np.searchsorted(known, c), 0, len(known) - 1)
        return np.where(known[at] == c, counts[at], 0)

    start = np.concatenate([[0], np.cumsum(lens)[:-1]])
    chord = code(arc_ids[start], arc_ids[start + lens - 1])
    # each arc's pieces: point i to i + 1 within the arc (the last point of an arc starts no piece)
    last = np.zeros(len(flat), dtype=bool)
    last[start + lens - 1] = True
    piece = np.where(last[:-1], 2, count(code(arc_ids[:-1], arc_ids[1:])))
    shared = np.minimum.reduceat(np.append(piece, 2), start) >= 2
    want = ~((count(chord) == 0) & shared)
    pick = np.nonzero(want)[0]
    pick = pick[np.sort(np.unique(chord[pick], return_index=True)[1])]   # one fan per chord: the first arc
    out = [np.array([pts[0], pts[j], pts[j + 1]]) for pts in (arcs[i] for i in pick) for j in range(1, len(pts) - 1)]
    return np.array(out).reshape(-1, 3, 3)


def join(tris: np.ndarray, arcs: list[np.ndarray]) -> tuple[np.ndarray, list[np.ndarray]]:
    """Make points cut on the same circle by two primitives one point.

    LDraw stores corners to four decimals, and some primitives (tori above all) are a little off the circle, so
    a cylinder and the torus on top of it cut their shared arc at points a hundredth of an LDU apart: too far
    for the weld, and the part would have a crack there. The points that were made by cutting (never LDraw's
    own corners) that are within ``JOIN_LDU`` of each other are moved onto one of them."""
    inner = [a[1:-1] for a in arcs if len(a) > 2]
    if not inner:
        return tris, arcs
    pts = np.concatenate(inner)
    keys = np.round(pts, 6)
    pts, first = np.unique(keys, axis=0, return_index=True)
    pts = np.concatenate(inner)[first]
    parent = np.arange(len(pts))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = int(parent[i])
        return i

    for i, j in cKDTree(pts).query_pairs(JOIN_LDU):
        ri, rj = root(i), root(j)
        if ri != rj:
            parent[max(ri, rj)] = min(ri, rj)
    roots = np.array([root(i) for i in range(len(pts))])
    moving = np.nonzero(roots != np.arange(len(pts)))[0]
    if not len(moving):
        return tris, arcs
    keys, target = np.round(pts[moving], 6), pts[roots[moving]]

    def fix(arr: np.ndarray) -> np.ndarray:
        flat = arr.reshape(-1, 3).copy()
        k_ids, f_ids = _match(keys, np.round(flat, 6))
        which = np.full(int(max(k_ids.max(), f_ids.max())) + 1, -1)
        which[k_ids] = np.arange(len(keys))
        hit = which[f_ids]
        flat[hit >= 0] = target[hit[hit >= 0]]
        return flat.reshape(arr.shape)

    lens = np.cumsum([len(a) for a in arcs])[:-1]
    return fix(tris), [a.reshape(-1, 3) for a in np.split(fix(np.concatenate(arcs)), lens)]


# Curves drawn by hand ---------------------------------------------------------------------------------------------
#
# Free-form parts (wings, arches, round-cornered bricks, dishes) draw their curves as straight polygons in the part
# file itself, not from a circle primitive. Where a run of those polygons' edges steps around a circle (every step
# turning by the same angle, all in one plane, every point on one circle) the run is cut onto that circle the way a
# primitive's arc is: the same number of pieces for the same radius and step, by angle around the circle's center.

RUN_TURN_EPS = math.radians(0.5)    # the steps of a run turn alike to within this
RUN_MIN_TURN = math.radians(1.0)    # a turn smaller than this is a straight line, not a curve
RUN_MAX_TURN = math.radians(22.5) + RUN_TURN_EPS   # LDraw's coarsest circle: 16 sides
RUN_FIT_LDU = 0.01                  # every point of a run lies within this of its circle (and of its plane)
SAME_LDU = 0.005                    # two hand-drawn corners this close are one corner
RUN_MIN_POINTS = 4                  # at least three edges (two turns that agree): three points always fit a circle


class _Circle:
    """A circle found in a part's hand-drawn edges, as the part places it: its center, its own frame (rows: X, Y
    (the axis) and Z), radius and how many sides its full circle would have at the run's step."""

    def __init__(self, center: np.ndarray, axis: np.ndarray, radius: float, step: float):
        self.center, self.radius = center, radius
        self.sides = max(3, round(2 * math.pi / step))
        u = np.cross(axis, [1.0, 0, 0] if abs(axis[0]) < 0.9 else [0, 0, 1.0])
        u /= np.linalg.norm(u)
        self.frame = np.array([u, axis, np.cross(u, axis)])

    def points(self, a: np.ndarray, b: np.ndarray) -> list[np.ndarray]:
        """The points an arc edge is cut at, ends included: ``_along`` in the circle's own frame."""
        k = splits(self.radius, self.sides)
        if k <= 1:
            return [a, b]
        pts = _along((a - self.center) @ self.frame.T, (b - self.center) @ self.frame.T, k)
        out = [p @ self.frame + self.center for p in pts]
        out[0], out[-1] = a.copy(), b.copy()
        return out


def _fit_circle(pts: np.ndarray) -> tuple[np.ndarray, np.ndarray, float] | None:
    """(center, axis, radius) of the circle through ``pts`` when they all lie within ``RUN_FIT_LDU`` of it."""
    mid = pts.mean(axis=0)
    _, _, vt = np.linalg.svd(pts - mid)
    axis = vt[2]
    if np.abs((pts - mid) @ axis).max() > RUN_FIT_LDU:
        return None
    x, y = (pts - mid) @ vt[0], (pts - mid) @ vt[1]
    m = np.column_stack([x, y, np.ones_like(x)])
    sol, *_ = np.linalg.lstsq(m, -(x * x + y * y), rcond=None)
    cx, cy = -sol[0] / 2, -sol[1] / 2
    r2 = cx * cx + cy * cy - sol[2]
    if r2 <= 0:
        return None
    r = math.sqrt(r2)
    if np.abs(np.hypot(x - cx, y - cy) - r).max() > RUN_FIT_LDU:
        return None
    return mid + cx * vt[0] + cy * vt[1], axis, r


def _ids(polys: list[np.ndarray]) -> tuple[list[list[int]], np.ndarray]:
    """Each polygon's corners as ids of distinct points, and those points. Corners within ``SAME_LDU`` of each
    other are one point: LDraw writes a corner two polygons share a little differently in each now and then, and
    an arc edge one of them cuts and the other leaves straight would overlap the cut one (41659)."""
    flat = np.concatenate(polys).reshape(-1, 3)
    _, first, inv = np.unique(np.round(flat, 4), axis=0, return_index=True, return_inverse=True)
    inv = inv.ravel()
    uniq = flat[first]
    pairs = cKDTree(uniq).query_pairs(SAME_LDU, output_type="ndarray")
    if len(pairs):
        graph = coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(len(uniq), len(uniq)))
        label = connected_components(graph, directed=False)[1]
        _, rep = np.unique(label, return_index=True)       # each group's point: its first
        inv, uniq = label[inv], uniq[rep]
    ids: list[int] = inv.tolist()
    out: list[list[int]] = []
    at = 0
    for poly in polys:
        out.append(ids[at:at + len(poly)])
        at += len(poly)
    return out, uniq


def _edge(a: int, b: int) -> tuple[int, int]:
    return (a, b) if a < b else (b, a)


def circle_runs(polys: list[np.ndarray]) -> dict[tuple[int, int], _Circle]:
    """The edges of ``polys`` (hand-drawn polygons, as placed) that lie on a circle run, keyed by their two
    corners' ids (``_ids``), smaller first."""
    return _runs(*_ids(polys))


def _runs(ids: list[list[int]], pts: np.ndarray) -> dict[tuple[int, int], _Circle]:
    nbrs: dict[int, set[int]] = {}
    for poly in ids:
        for i in range(len(poly)):
            a, b = poly[i], poly[(i + 1) % len(poly)]
            if a != b:
                nbrs.setdefault(a, set()).add(b)
                nbrs.setdefault(b, set()).add(a)
    trip = [(a, b, c) for b, ns in nbrs.items() for a in ns for c in ns if a != c]
    if not trip:
        return {}
    t = np.array(trip)
    d1, d2 = pts[t[:, 1]] - pts[t[:, 0]], pts[t[:, 2]] - pts[t[:, 1]]
    l1, l2 = np.linalg.norm(d1, axis=1), np.linalg.norm(d2, axis=1)
    turn = np.arccos(np.clip(np.einsum("ij,ij->i", d1, d2) / np.maximum(l1 * l2, 1e-12), -1, 1))
    ok = ((l1 > 10 * EPS) & (np.abs(l1 - l2) <= 2 * RUN_FIT_LDU + 0.01 * l1)
          & (turn >= RUN_MIN_TURN) & (turn <= RUN_MAX_TURN))
    if not ok.any():
        return {}
    ax = np.cross(d1, d2)
    ax /= np.maximum(np.linalg.norm(ax, axis=1), 1e-12)[:, None]
    succ: dict[tuple[int, int], list[tuple[int, float, np.ndarray]]] = {}
    for n in np.nonzero(ok)[0]:
        a, b, c = trip[n]
        succ.setdefault((a, b), []).append((c, float(turn[n]), ax[n]))
    used: set[tuple[int, int]] = set()

    def step(x: int, y: int, want: float, axis: np.ndarray, chain: list[int]) -> int | None:
        """The next corner after ``x``, ``y`` that turns as the run does, if any (the best match)."""
        best: tuple[int, float] | None = None
        for c, tn, a2 in succ.get((x, y), []):
            if (abs(tn - want) <= RUN_TURN_EPS and float(a2 @ axis) > 0.998 and _edge(y, c) not in used
                    and (c not in chain or c == chain[0]) and (best is None or abs(tn - want) < best[1])):
                best = (c, abs(tn - want))
        return best[0] if best else None

    out: dict[tuple[int, int], _Circle] = {}
    for (a, b), cands in succ.items():
        for c, tn, axis in cands:
            if _edge(a, b) in used or _edge(b, c) in used:
                continue
            chain = [a, b, c]
            closed = False
            while (nxt := step(chain[-2], chain[-1], tn, axis, chain)) is not None:
                if nxt == chain[0]:
                    closed = True
                    break
                chain.append(nxt)
            while not closed and (prv := step(chain[1], chain[0], tn, -axis, chain[::-1])) is not None:
                if prv == chain[-1]:
                    break
                chain.insert(0, prv)
            if len(chain) < RUN_MIN_POINTS:
                continue
            fit = _fit_circle(pts[chain])
            if fit is None:
                continue
            circ = _Circle(fit[0], fit[1], fit[2], tn)
            loop = chain + [chain[0]] if closed else chain
            for x, y in zip(loop, loop[1:], strict=False):
                used.add(_edge(x, y))
                out[_edge(x, y)] = circ
    return out


def as_triangles(poly: np.ndarray) -> list[np.ndarray]:
    return [poly] if len(poly) == 3 else [poly[[0, 1, 2]], poly[[0, 2, 3]]]


def hand_curves(polys: list[np.ndarray], straight: np.ndarray | None = None
                ) -> tuple[list[np.ndarray], list[np.ndarray]] | None:
    """Hand-drawn polygons (3 or 4 corners, as the part places them) as triangles with every circle run cut onto
    its circle, and the cut edges (for ``join`` and ``seams``); None when they have no circle run.

    A quad between two arcs (a wall, or a strip across a round face) is zipped from one arc to the other as a
    cylinder's segment is; any other polygon is fanned from a corner on no arc (the center of a fan, the far side
    of a face), or from its middle when every corner is on an arc.

    An arc edge that is also an edge of one of ``straight`` (the part's other triangles: a primitive's straight
    side, a box or a rectangle) stays straight: that side cannot follow it, and the sliver ``seams`` would put
    between them lies on the rounded face itself, a flap the remesh cannot close (41659)."""
    ids, pts = _ids(polys)
    runs = _runs(ids, pts)
    if runs and straight is not None and len(straight):
        keys = list(runs)
        ends = np.array(keys).reshape(-1)
        tri_ids, end_ids = _match(_decimals(straight.reshape(-1, 3)), _decimals(pts[ends]))
        big = int(max(tri_ids.max(), end_ids.max())) + 1
        f = tri_ids.reshape(-1, 3).astype(np.int64)
        known = np.unique(np.concatenate([np.minimum(f[:, i], f[:, (i + 1) % 3]) * big
                                          + np.maximum(f[:, i], f[:, (i + 1) % 3]) for i in range(3)]))
        e = end_ids.reshape(-1, 2).astype(np.int64)
        shared = np.isin(np.minimum(e[:, 0], e[:, 1]) * big + np.maximum(e[:, 0], e[:, 1]), known)
        for k, s in zip(keys, shared, strict=True):
            if s:
                del runs[k]
    if not runs:
        return None
    cuts: dict[tuple[int, int], list[np.ndarray]] = {}
    arcs: list[np.ndarray] = []

    def cut(i: list[int], poly: np.ndarray, j: int) -> list[np.ndarray] | None:
        """Edge ``j`` of a polygon cut onto its circle (from its own first corner), or None when it is on none.
        Both polygons on an edge take the same points: they are made once, from the edge's lower id."""
        a, b = i[j], i[(j + 1) % len(i)]
        e = _edge(a, b)
        circ = runs.get(e)
        if circ is None:
            return None
        if e not in cuts:
            pts = circ.points(poly[j], poly[(j + 1) % len(poly)])
            cuts[e] = pts if a < b else pts[::-1]
            if len(pts) > 2:
                arcs.append(np.array(pts))
        pts = list(cuts[e]) if a < b else list(cuts[e][::-1])
        return [poly[j], *pts[1:-1], poly[(j + 1) % len(poly)]]     # its own corners at the ends

    out: list[np.ndarray] = []
    for i, poly in zip(ids, polys, strict=True):
        n = len(poly)
        edges = [cut(i, poly, j) for j in range(n)]
        if all(e is None or len(e) <= 2 for e in edges):
            out += as_triangles(poly)
            continue
        if n == 4:
            for j in (0, 1):
                top, bot = edges[j], edges[j + 2]
                if top is not None and bot is not None and edges[j + 1] is None and edges[(j + 3) % 4] is None:
                    out += _zip(top, bot[::-1])
                    break
            else:
                out += _fan(poly, edges)
            continue
        out += _fan(poly, edges)
    return out, arcs


def _fan(poly: np.ndarray, edges: list[list[np.ndarray] | None]) -> list[np.ndarray]:
    n = len(poly)
    free = [j for j in range(n) if edges[j] is None and edges[(j - 1) % n] is None]
    start = free[0] if free else 0
    ring: list[np.ndarray] = []
    for m in range(n):
        j = (start + m) % n
        e = edges[j]
        ring += e[:-1] if e is not None else [poly[j]]
    if free:
        return [np.array([ring[0], ring[m], ring[m + 1]]) for m in range(1, len(ring) - 1)]
    mid = np.mean(ring, axis=0)
    return [np.array([mid, ring[m], ring[(m + 1) % len(ring)]]) for m in range(len(ring))]


def open_length(tris: np.ndarray) -> float:
    """The length of the edges only one triangle has, once welded (as ``geometry.weld`` does): where the surface
    is open."""
    if len(tris) == 0:
        return 0.0
    uniq, inv = np.unique(np.round(tris.reshape(-1, 3), WELD_DECIMALS), axis=0, return_inverse=True)
    f = inv.reshape(-1, 3)
    f = f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])]
    e = np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), axis=1)
    u, c = np.unique(e, axis=0, return_counts=True)
    o = u[c == 1]
    return float(np.linalg.norm(uniq[o[:, 0]] - uniq[o[:, 1]], axis=1).sum())


def signed_volume(tris: np.ndarray) -> float:
    """The volume a triangle soup encloses, counted by its winding."""
    if len(tris) == 0:
        return 0.0
    return float(np.einsum("ij,ij->i", tris[:, 0], np.cross(tris[:, 1], tris[:, 2])).sum() / 6)


# Prints wrapped onto their surface --------------------------------------------------------------------------------
#
# A printed part draws its print as polygons of its own, lying on the facets of LDraw's 16 sided circle where the
# plain part has a circle primitive: a printed minifigure head keeps the 2-4cyli for its back and draws the front, face
# and all, as hundreds of small polygons at odd points on the 16-gon's flats. Rounding the primitive leaves that
# front a 16 sided prism. So the part's cylinders and tori are taken as whole surfaces (all the way around), and a
# hand-drawn polygon that lies on one of their facets is moved onto the true surface: each corner by where it sits
# on its facet (between the facet's corner angles), and the polygon cut where it crosses the lines the primitive's
# own rounding cuts at, so it follows the curve as closely as the primitive does and meets it point for point.

WRAP_LDU = 0.01              # a hand-drawn corner this close to a facet of LDraw's circle lies on it
WRAP_LAYOUTS = (16, 48)      # the facets a print may sit on: LDraw's 16-gon (prints are drawn on it even in the
#                              48 sided library), or the 48-gon
CYLINDER = re.compile(r"\d+-\d+cyli\.dat")


class Surface:
    """A cylinder (``cyli``) or torus primitive as the part places it, extended all the way around. A point on it
    is given by two numbers: (angle around the axis, height in the primitive's frame) on a cylinder, (angle around the
    axis, angle around the tube) on a torus."""

    def __init__(self, xf: np.ndarray, sides: int, tube: float = 0.0):
        self.lin, self.off = xf[:3, :3].copy(), xf[:3, 3].copy()
        self.inv = np.linalg.inv(self.lin)
        self.tube = tube
        cols = np.linalg.norm(self.lin, axis=0)
        self.scale = round(float(max(cols[0], cols[2])), 4)
        self.sides = sides
        # where the primitive's own rounding cuts (``_Split``, ``_torus``): its segments around the axis, each cut
        # into as many pieces as the radius of the ring it is on needs, and (a torus) around the tube
        self.seg = 2 * math.pi / sides
        self.rows = (self.seg / splits(tube * round(float(max(cols[0], cols[1], cols[2])), 4), sides) if tube
                     else 0.0)
        # a ball around it, to find the points that may be on it
        far = 1 + tube
        box = np.array([[x, y, z] for x in (-far, far) for y in ((-tube, tube) if tube else (0, 1)) for z in (-far, far)])
        world = box @ self.lin.T + self.off
        self.center = world.mean(axis=0)
        self.reach = float(np.linalg.norm(world - self.center, axis=1).max()) + 2 * WRAP_LDU
        self.least = max(float(cols.min()), EPS)        # LDU to the primitive's unit, at the least
        # the same surface placed twice (two quarter tori of one ring, a cylinder in halves): one key
        axis = self.lin[:, 1] / max(float(cols[1]), EPS)
        turn = round(math.atan2(self.lin[2, 0], self.lin[0, 0]) % (2 * math.pi / 16), 4)   # facets line up
        self.key = (round(tube, 4), *np.round(self.off, 3), *np.round(cols, 3), *np.round(axis, 3), turn)

    @staticmethod
    def of(name: str, xf: np.ndarray, sides: int) -> Surface | None:
        base = name.replace("\\", "/").rsplit("/", 1)[-1].lower()
        if CYLINDER.fullmatch(base):
            return Surface(xf, sides)
        if TORUS.fullmatch(base):
            return Surface(xf, sides, int(base[4:8]) / 1e4)
        return None

    def point(self, prm: np.ndarray) -> np.ndarray:
        """The surface's points (as placed) at parameters ``prm`` (N, 2)."""
        th, b = prm[:, 0], prm[:, 1]
        if self.tube:
            rho = 1 + self.tube * np.cos(b)
            loc = np.column_stack([rho * np.cos(th), self.tube * np.sin(b), rho * np.sin(th)])
        else:
            loc = np.column_stack([np.cos(th), b, np.sin(th)])
        return loc @ self.lin.T + self.off

    def locate(self, pts: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """For points (N, 3) as placed: which lie on a facet of LDraw's circle on this surface (within
        ``WRAP_LDU``), the parameters of where each maps to on the true surface, and which sit on a facet's corner
        (they stay where they are)."""
        loc = (pts - self.off) @ self.inv.T
        n = len(pts)
        hit, prm, corner = np.zeros(n, bool), np.zeros((n, 2)), np.zeros(n, bool)
        # only a point between the coarsest facets' middles and the true surface can be on a facet
        slack, flat = 2 * WRAP_LDU / self.least, math.cos(math.pi / min(WRAP_LAYOUTS))
        if self.tube:       # a facet is short of the tube by its own sag around the tube and around the axis
            dist = np.hypot(np.hypot(loc[:, 0], loc[:, 2]) - 1, loc[:, 1])
            least = self.tube * flat - (1 + self.tube) * (1 - flat)
            near_any = (dist >= least - slack) & (dist <= self.tube + slack)
        else:
            dist = np.hypot(loc[:, 0], loc[:, 2])
            near_any = ((dist >= flat - slack) & (dist <= 1 + slack)
                        & (loc[:, 1] >= -slack) & (loc[:, 1] <= 1 + slack))
        if not near_any.any():
            return hit, prm, corner
        if not near_any.all():
            sub = self._locate_near(loc[near_any])
            idx = np.nonzero(near_any)[0]
            hit[idx], prm[idx], corner[idx] = sub
            return hit, prm, corner
        return self._locate_near(loc)

    def _locate_near(self, loc: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """``locate`` for points in the primitive's own frame."""
        n = len(loc)
        hit, prm, corner = np.zeros(n, bool), np.zeros((n, 2)), np.zeros(n, bool)
        best = np.full(n, np.inf)
        # the facet each point's angles point at, or (a point inside the tube near a facet's edge, where the
        # angles of a point on a chord fall on the far side) the one next to it
        near = ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1)) if self.tube else ((0, 0), (-1, 0), (1, 0))
        on = self._on_torus if self.tube else self._on_cylinder
        for sides in WRAP_LAYOUTS:
            for shift in near:
                rest = np.arange(n) if shift == (0, 0) else np.nonzero(~hit)[0]
                if not len(rest):
                    break
                ok, p, c, d = on(loc[rest], 2 * math.pi / sides, shift)
                take = ok & (d < best[rest])
                at = rest[take]
                hit[at] = True
                prm[at], corner[at], best[at] = p[take], c[take], d[take]
        return hit, prm, corner

    def pieces(self, phi: float) -> int:
        """Into how many pieces the primitive cuts a segment of the ring at angle ``phi`` around the tube."""
        return splits((1 + self.tube * math.cos(phi)) * self.scale if self.tube else self.scale, self.sides)

    def cells(self, lo: np.ndarray, hi: np.ndarray) -> list[list[tuple]]:
        """The pieces (convex, counter-clockwise, in parameters) the primitive's rounding makes, of every segment
        that meets the box from ``lo`` to ``hi``: a cylinder's strips; a torus's grid, where a row whose two rings
        are cut into different numbers of pieces is zipped into triangles as ``_torus`` zips it."""
        out: list[list[tuple]] = []
        if not self.tube:
            step = self.seg / self.pieces(0.0)
            for i in range(math.floor(lo[0] / step), math.floor(hi[0] / step) + 1):
                a, b = i * step, (i + 1) * step
                out.append([(a, lo[1] - 1), (b, lo[1] - 1), (b, hi[1] + 1), (a, hi[1] + 1)])
            return out
        for j in range(math.floor(lo[1] / self.rows), math.floor(hi[1] / self.rows) + 1):
            p0, p1 = j * self.rows, (j + 1) * self.rows
            k0, k1 = self.pieces(p0), self.pieces(p1)
            for i in range(math.floor(lo[0] / self.seg), math.floor(hi[0] / self.seg) + 1):
                a = i * self.seg
                if k0 == k1:
                    w = self.seg / k0
                    out += [[(a + m * w, p0), (a + (m + 1) * w, p0), (a + (m + 1) * w, p1), (a + m * w, p1)]
                            for m in range(k0)]
                    continue
                low = [np.array([a + self.seg * m / k0, p0]) for m in range(k0 + 1)]
                high = [np.array([a + self.seg * m / k1, p1]) for m in range(k1 + 1)]
                for t in _zip(high, low):
                    tri = [(float(q[0]), float(q[1])) for q in t]
                    out.append(tri if _cross2(*tri) > 0 else tri[::-1])
        return out

    def edge_points(self, a: np.ndarray, b: np.ndarray) -> list[np.ndarray]:
        """The parameters where the segment from ``a`` to ``b`` crosses the edges of ``cells``, in order from ``a``."""
        d = b - a
        ts: list[float] = []
        for cell in self.cells(np.minimum(a, b), np.maximum(a, b)):
            t0, t1 = 0.0, 1.0
            for m in range(len(cell)):
                p, q = cell[m], cell[(m + 1) % len(cell)]
                num = _cross2(p, q, (a[0], a[1]))      # > 0: inside
                den = (q[0] - p[0]) * d[1] - (q[1] - p[1]) * d[0]
                if abs(den) < 1e-15:
                    if num < -1e-12:
                        t0, t1 = 1.0, 0.0
                    continue
                t = -num / den
                if den > 0:
                    t0 = max(t0, t)
                else:
                    t1 = min(t1, t)
            if t1 - t0 > 1e-9:
                ts += [t0, t1]
        inner = sorted(t for t in ts if 1e-9 < t < 1 - 1e-9)
        keep = [t for i, t in enumerate(inner) if i == 0 or t - inner[i - 1] > 1e-9]
        return [a + t * d for t in keep]

    def _world(self, v: np.ndarray) -> np.ndarray:
        return np.linalg.norm(v @ self.lin.T, axis=1)

    def _on_cylinder(self, loc: np.ndarray, step: float, shift: tuple[int, int]) -> tuple[np.ndarray, ...]:
        x, y, z = loc[:, 0], loc[:, 1], loc[:, 2]
        a0 = (np.floor(np.arctan2(z, x) / step) + shift[0]) * step
        c0 = np.column_stack([np.cos(a0), np.sin(a0)])
        d = np.column_stack([np.cos(a0 + step), np.sin(a0 + step)]) - c0
        t = ((x - c0[:, 0]) * d[:, 0] + (z - c0[:, 1]) * d[:, 1]) / np.einsum("ij,ij->i", d, d)
        q = c0 + t[:, None] * d
        dist = self._world(np.column_stack([q[:, 0] - x, np.zeros_like(y), q[:, 1] - z]))
        edge = self._world(np.column_stack([d[:, 0], np.zeros_like(y), d[:, 1]]))
        ytol = WRAP_LDU / max(float(np.linalg.norm(self.lin[:, 1])), EPS)
        slack = WRAP_LDU / edge
        ok = (dist <= WRAP_LDU) & (t >= -slack) & (t <= 1 + slack) & (y >= -ytol) & (y <= 1 + ytol)
        tc = _snap(t, slack)
        corner = (tc == 0) | (tc == 1)
        return ok, np.column_stack([a0 + tc * step, _snap(y, np.full(len(y), ytol))]), corner, dist

    def _on_torus(self, loc: np.ndarray, step: float, shift: tuple[int, int]) -> tuple[np.ndarray, ...]:
        x, y, z = loc[:, 0], loc[:, 1], loc[:, 2]
        th, ph = np.arctan2(z, x), np.arctan2(y, np.hypot(x, z) - 1)
        ta, pa = (np.floor(th / step) + shift[0]) * step, (np.floor(ph / step) + shift[1]) * step
        r = self.tube

        def at(t: np.ndarray, p: np.ndarray) -> np.ndarray:
            rho = 1 + r * np.cos(p)
            return np.column_stack([rho * np.cos(t), r * np.sin(p), rho * np.sin(t)])

        c00, c10, c01, c11 = at(ta, pa), at(ta + step, pa), at(ta, pa + step), at(ta + step, pa + step)
        u, v = (th - ta) / step, (ph - pa) / step
        for _ in range(4):      # the facet is flat: a few Gauss-Newton steps find where on it the point is
            uu, vv = u[:, None], v[:, None]
            p = (1 - uu) * (1 - vv) * c00 + uu * (1 - vv) * c10 + (1 - uu) * vv * c01 + uu * vv * c11
            du = (1 - vv) * (c10 - c00) + vv * (c11 - c01)
            dv = (1 - uu) * (c01 - c00) + uu * (c11 - c10)
            res = loc - p
            a, b, c = np.einsum("ij,ij->i", du, du), np.einsum("ij,ij->i", du, dv), np.einsum("ij,ij->i", dv, dv)
            ru, rv = np.einsum("ij,ij->i", du, res), np.einsum("ij,ij->i", dv, res)
            det = np.where(np.abs(a * c - b * b) > 1e-18, a * c - b * b, 1e-18)
            u, v = u + (c * ru - b * rv) / det, v + (a * rv - b * ru) / det
        uu, vv = u[:, None], v[:, None]
        p = (1 - uu) * (1 - vv) * c00 + uu * (1 - vv) * c10 + (1 - uu) * vv * c01 + uu * vv * c11
        dist = self._world(p - loc)
        su = WRAP_LDU / np.maximum(self._world(c10 - c00), EPS)
        sv = WRAP_LDU / np.maximum(self._world(c01 - c00), EPS)
        ok = (dist <= WRAP_LDU) & (u >= -su) & (u <= 1 + su) & (v >= -sv) & (v <= 1 + sv)
        uc, vc = _snap(u, su), _snap(v, sv)
        corner = ((uc == 0) | (uc == 1)) & ((vc == 0) | (vc == 1))
        return ok, np.column_stack([ta + uc * step, pa + vc * step]), corner, dist


def _snap(t: np.ndarray, slack: np.ndarray) -> np.ndarray:
    """Where on a facet's side a point is (0 to 1), a point within ``slack`` of a corner put on it: LDraw keeps
    four decimals, and a print's corner on the facet's edge is on the line the rounding cuts along."""
    return np.where(t <= slack, 0.0, np.where(t >= 1 - slack, 1.0, t))


def _unwrap(prm: np.ndarray, tube: bool) -> np.ndarray:
    """Parameters with their angles taken the short way from the first point's."""
    out = prm.copy()
    for d in ((0, 1) if tube else (0,)):
        out[:, d] = prm[0, d] + (prm[:, d] - prm[0, d] + math.pi) % (2 * math.pi) - math.pi
    return out


def _cross2(p: tuple, q: tuple, a: tuple) -> float:
    """Which side of the line from ``p`` to ``q`` the point ``a`` is (> 0: left), in parameters."""
    return (q[0] - p[0]) * (a[1] - p[1]) - (q[1] - p[1]) * (a[0] - p[0])


def _meet(a: tuple, b: tuple, p: tuple, q: tuple) -> tuple:
    """Where the segment from ``a`` to ``b`` crosses the line through ``p`` and ``q`` (label -1: a new point),
    worked out from each one's lower end, so two polygons on the segment get the same point."""
    a, b = (a, b) if a[:2] <= b[:2] else (b, a)
    p, q = (p, q) if p[:2] <= q[:2] else (q, p)
    da, db = _cross2(p, q, a), _cross2(p, q, b)
    t = da / (da - db)
    return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]), -1)


def _side(label: int, n: int) -> set[int]:
    """The sides of an ``n`` cornered polygon a point is on: a corner (label >= 0) is on two, a point cut on a
    side (label -2 - side) on that one, any other point (-1) on none."""
    return {label, (label - 1) % n} if label >= 0 else ({-2 - label} if label <= -2 else set())


def _clip(poly: list[tuple], cell: list[tuple], n: int) -> list[tuple]:
    """The part of an ``n`` cornered polygon (parameters, label last: see ``_side``) inside a convex
    counter-clockwise ``cell``."""
    out = poly
    for m in range(len(cell)):
        p, q = cell[m], cell[(m + 1) % len(cell)]
        src, out = out, []
        for i in range(len(src)):
            a, b = src[i], src[(i + 1) % len(src)]
            sa, sb = _cross2(p, q, a), _cross2(p, q, b)
            if sa >= -1e-12:
                out.append(a)
            if (sa > 1e-12 and sb < -1e-12) or (sa < -1e-12 and sb > 1e-12):
                x, y, _ = _meet(a, b, p, q)
                both = _side(a[2], n) & _side(b[2], n)
                out.append((x, y, -2 - min(both) if both else -1))
        if len(out) < 3:
            return []
    return out


def _area(pts: list[tuple]) -> float:
    return sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
               for i in range(len(pts))) / 2


def _straight_edges(corners: np.ndarray, sizes: list[int], straight: np.ndarray | None) -> np.ndarray:
    """For each hand-drawn polygon's edge (corner i to the next): is it also an edge of a triangle in
    ``straight``? Such an edge stays straight, as in ``hand_curves``."""
    if straight is None or len(straight) == 0:
        return np.zeros(len(corners), dtype=bool)
    s_ids, c_ids = _match(np.round(straight.reshape(-1, 3), 4), np.round(corners, 4))
    big = int(max(s_ids.max(), c_ids.max())) + 1
    f = s_ids.reshape(-1, 3).astype(np.int64)
    known = np.unique(np.concatenate([np.minimum(f[:, i], f[:, (i + 1) % 3]) * big + np.maximum(f[:, i], f[:, (i + 1) % 3])
                                      for i in range(3)]))
    nxt = np.concatenate([np.roll(np.arange(n), -1) + at for n, at in zip(sizes, np.cumsum([0, *sizes[:-1]]), strict=True)])
    a, b = c_ids.astype(np.int64), c_ids[nxt].astype(np.int64)
    return np.isin(np.minimum(a, b) * big + np.maximum(a, b), known)


def _fan_from(ring: list[np.ndarray], start: int) -> list[np.ndarray]:
    ring = ring[start:] + ring[:start]
    return [np.array([ring[0], ring[m], ring[m + 1]]) for m in range(1, len(ring) - 1)]


def _wrap_whole(poly: np.ndarray, s: Surface, prm: np.ndarray, corner: list[bool], arcs: list[np.ndarray]
                ) -> list[np.ndarray]:
    """A polygon lying on one of ``s``'s facets, cut where the surface's primitive is cut and laid on it."""
    n = len(poly)
    uv = _unwrap(prm, bool(s.tube))
    ring = [(float(uv[i, 0]), float(uv[i, 1]), i) for i in range(n)]
    pieces: list[tuple[list[tuple], list[tuple[int, int, int]]]] = []
    cells = s.cells(uv.min(axis=0), uv.max(axis=0))
    for cell in cells:
        piece = _clip(ring, cell, n) if len(cells) > 1 else ring      # one cell holds the whole polygon
        piece = [q for m, q in enumerate(piece) if abs(q[0] - piece[m - 1][0]) + abs(q[1] - piece[m - 1][1]) > 1e-12]
        if len(piece) < 3 or abs(_area(piece)) < 1e-14:
            continue
        # a fan from the first corner, or from the middle when a point sits on a side through that corner
        fan = [(0, m, m + 1) for m in range(1, len(piece) - 1)]
        if any(abs(_area([piece[a], piece[b], piece[c]])) < 1e-14 for a, b, c in fan):
            piece = [*piece, (sum(q[0] for q in piece) / len(piece), sum(q[1] for q in piece) / len(piece), -1)]
            last = len(piece) - 1
            fan = [(last, m, (m + 1) % last) for m in range(last)]
        pieces.append((piece, fan))
    # every point laid on the surface at once; a facet's own corner stays where it is
    flat = [q for piece, _ in pieces for q in piece]
    world = s.point(np.array([q[:2] for q in flat]).reshape(-1, 2)) if flat else np.zeros((0, 3))
    own = s.point(uv)
    for i in range(n):
        if corner[i]:
            own[i] = poly[i]
    tris: list[np.ndarray] = []
    at = 0
    for piece, fan in pieces:
        pts = [own[q[2]] if q[2] >= 0 else world[at + m] for m, q in enumerate(piece)]
        at += len(piece)
        tris += [np.array([pts[a], pts[b], pts[c]]) for a, b, c in fan]
    # the sides that were cut, for ``join`` and ``seams``
    cuts: dict[int, dict[float, np.ndarray]] = {}
    for m, q in enumerate(flat):
        if q[2] <= -2:
            e = -2 - q[2]
            d = uv[(e + 1) % n] - uv[e]
            t = ((q[0] - uv[e, 0]) * d[0] + (q[1] - uv[e, 1]) * d[1]) / max(float(d @ d), 1e-300)
            cuts.setdefault(e, {}).setdefault(round(t, 9), world[m])
    for e, found in cuts.items():
        arcs.append(np.array([own[e], *(found[t] for t in sorted(found)), own[(e + 1) % n]]))
    return tris


Found = tuple[dict[int, list[int]], dict[tuple[int, int], np.ndarray], set[tuple[int, int]]]


def _found(surfaces: list[Surface], pts: np.ndarray) -> Found:
    """Which points lie on a facet of which surfaces: for each such point its surfaces (in the order given), the
    parameters of where it maps to on each, and the (point, surface) pairs where it is a facet's corner."""
    on: dict[int, list[int]] = {}
    prm: dict[tuple[int, int], np.ndarray] = {}
    corner: set[tuple[int, int]] = set()
    if not len(pts) or not surfaces:
        return on, prm, corner
    # each point once (polygons share their corners and sides)
    uniq, first, back = np.unique(pts, axis=0, return_index=True, return_inverse=True)
    back = back.ravel()
    same: dict[int, list[int]] = {}
    for g, u in enumerate(back.tolist()):
        if first[u] != g:
            same.setdefault(u, []).append(g)
    tree = cKDTree(uniq)
    for k, s in enumerate(surfaces):
        idx = np.array(tree.query_ball_point(s.center, s.reach), dtype=np.int64)
        if not len(idx):
            continue
        hit, p, c = s.locate(uniq[idx])
        for j in np.nonzero(hit)[0]:
            v = int(idx[j])
            for g in (int(first[v]), *same.get(v, [])):
                on.setdefault(g, []).append(k)
                prm[g, k] = p[j]
                if c[j]:
                    corner.add((g, k))
    return on, prm, corner


def _outline(polys: list[np.ndarray]) -> tuple[list[int], np.ndarray, np.ndarray]:
    """Each polygon's first corner's index, then every corner, every side's middle, every polygon's middle."""
    sizes = [len(p) for p in polys]
    corners = np.concatenate(polys).reshape(-1, 3)
    halves = np.concatenate([(p + np.roll(p, -1, axis=0)) / 2 for p in polys]).reshape(-1, 3)
    mids = np.array([p.mean(axis=0) for p in polys]).reshape(-1, 3)
    return [int(x) for x in np.cumsum([0, *sizes[:-1]])], corners, np.concatenate([corners, halves, mids])


def touches(polys: list[np.ndarray], surfaces: list[Surface]) -> bool:
    """Is any polygon wholly on a facet of one of ``surfaces`` (a print)? A quick look before ``wrap``: a part with
    none is left to ``seams`` where its faces meet the rounded primitives, as before."""
    if not polys or not surfaces:
        return False
    on, _, _ = _found(surfaces, np.array([p.mean(axis=0) for p in polys]))       # the middles first: few are
    return any(on_surfaces([polys[g] for g in on], surfaces))


def on_surfaces(polys: list[np.ndarray], surfaces: list[Surface]) -> list[bool]:
    """Which polygons lie wholly on a facet of one of ``surfaces`` (every corner and the middle)."""
    if not polys or not surfaces:
        return [False] * len(polys)
    first, corners, pts = _outline(polys)
    on, _, _ = _found(surfaces, pts)
    mid0 = 2 * len(corners)
    out = []
    for n_poly, poly in enumerate(polys):
        g = first[n_poly]
        common = set(on.get(mid0 + n_poly, []))
        for i in range(len(poly)):
            common &= set(on.get(g + i, []))
        out.append(bool(common))
    return out


def wrap(polys: list[np.ndarray], surfaces: list[Surface], straight: np.ndarray | None = None
         ) -> tuple[list[list[np.ndarray] | None], list[np.ndarray]]:
    """Hand-drawn polygons (as placed) that lie on a facet of LDraw's circle on one of ``surfaces``, moved onto
    the true surface: for each polygon its triangles, or None when it has no corner on any surface (it stays as
    drawn), and the edges that were cut (for ``join`` and ``seams``).

    A polygon wholly on one surface (every corner and its middle) is cut where the surface's own primitive is cut
    (``Surface.cells``) and each piece laid on the surface. One that only touches a surface (a flat face whose rim
    is on a cylinder) has its corners on a surface moved onto it and its sides that run along a surface cut alike,
    and is fanned from a corner off the surface. A side that is also an edge of a triangle in ``straight`` (a
    primitive drawn with straight sides) is never cut."""
    out: list[list[np.ndarray] | None] = [None] * len(polys)
    arcs: list[np.ndarray] = []
    if not polys or not surfaces:
        return out, arcs
    first, corners, pts = _outline(polys)
    on, prm, corner = _found(surfaces, pts)
    if not any(g < len(corners) for g in on):
        return out, arcs
    half0, mid0 = len(corners), 2 * len(corners)
    shared = _straight_edges(corners, [len(p) for p in polys], straight)
    for n_poly, poly in enumerate(polys):
        n, g = len(poly), first[n_poly]
        ons = [on.get(g + i, []) for i in range(n)]
        if not any(ons):
            continue
        whole = next((k for k in ons[0] if all(k in o for o in ons) and k in on.get(mid0 + n_poly, [])), None)
        if whole is not None:
            s = surfaces[whole]
            uv = np.array([prm[g + i, whole] for i in range(n)])
            if shared[g:g + n].any():           # fine while the shared sides need no cut
                ring_uv = _unwrap(uv, bool(s.tube))
                if any(shared[g + i] and s.edge_points(ring_uv[i], ring_uv[(i + 1) % n]) for i in range(n)):
                    whole = None
            if whole is not None:
                out[n_poly] = _wrap_whole(poly, s, uv, [(g + i, whole) in corner for i in range(n)], arcs)
                continue
        # touching a surface: its corners there moved onto it, its sides along it cut, the rest as drawn
        stay = [not ons[i] or (g + i, ons[i][0]) in corner for i in range(n)]
        pos = [poly[i].copy() if stay[i] else surfaces[ons[i][0]].point(prm[g + i, ons[i][0]][None])[0]
               for i in range(n)]
        ring: list[np.ndarray] = []
        place: list[int] = []
        for i in range(n):
            j = (i + 1) % n
            place.append(len(ring))
            ring.append(pos[i])
            if shared[g + i]:
                continue
            k = next((k for k in ons[i] if k in ons[j] and k in on.get(half0 + g + i, [])), None)
            if k is None:
                continue
            s = surfaces[k]
            ends = _unwrap(np.array([prm[g + i, k], prm[g + j, k]]), bool(s.tube))
            cut = s.edge_points(ends[0], ends[1])
            if cut:
                mid = list(s.point(np.array(cut)))
                ring += mid
                arcs.append(np.array([pos[i], *mid, pos[j]]))
        if len(ring) > n:
            free = [i for i in range(n) if not ons[i]]
            out[n_poly] = _fan_from(ring, place[free[0]] if free else 0)
        elif not all(stay):
            out[n_poly] = as_triangles(np.array(pos))
    return out, arcs
