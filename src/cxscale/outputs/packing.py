"""Putting footprints on plates: MaxRects bin packing, best short side fit.

One footprint (width, depth) per copy goes in; for each, the plate it lands on, its low corner there, and
whether it was turned a quarter turn (then width and depth swap). Biggest footprints are placed first and a
new plate is opened when nothing fits any open one. The gap holds between every two footprints and from every
footprint to the margin along the plate's edge. Nothing here is random: the same input gives the same plates.

The gap is done by growing each footprint by the gap on its far sides and the usable area by one gap too,
so two grown footprints that do not overlap are a gap apart and one against the edge keeps the margin.

A footprint too long for the plate straight (or turned a quarter) may still fit across it at an angle, like a
long plate on the diagonal. Given its outline (the convex hull of the part seen from above, ``outline``), it is
turned to the angle that leaves the most room (``angle_to_fit``) and goes on plates of its own after the others
(``_Sheet``): as many such copies to a plate as fit, then the corners they leave filled with the straight
footprints, biggest first. Every check there is exact on the convex outlines: a copy keeps the gap from every
other and the margin from the edge, measured between the shapes themselves, not their boxes.

Footprints of one *cluster* (the pieces a part too big for the bed was cut in, and their pins) are kept together:
each cluster goes on one plate when it fits one, else on as few as can be, one after the other, its footprints side
by side (``_clustered``). Those plates are then filled with the other footprints, as the ones above are.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Hashable, Sequence
from dataclasses import dataclass

import numpy as np
from scipy.spatial import ConvexHull, QhullError

EPS = 1e-9
MARGIN_MM = 6.0            # kept clear along the edge of a plate
GAP_MM = 6.0               # between two parts on a plate
ANGLE_STEP = 0.5           # degrees between the angles tried for a footprint that only fits across the plate
STEP_MM = 2.0              # how finely spots are tried on a plate with a part across it
GAP_TOLERANCE = 1e-7       # the gap on a plate with a part across it holds to this (mm)
SIDE_SLACK = 1e-6          # a corner this little beyond the gap from a side's line is measured all the same

Rect = tuple[float, float, float, float]       # x, y, width, depth


@dataclass(frozen=True)
class Spot:
    """Where one copy goes: the plate (0 is the first), its low corner on the plate, and whether it is turned.

    A copy across the plate has its ``angle`` instead (degrees about z, counterclockwise), and the low corner is
    that of its turned outline's box."""
    plate: int
    x: float
    y: float
    turned: bool = False
    angle: float = 0.0


def fits(size: tuple[float, float], bed: tuple[float, float], margin: float = MARGIN_MM) -> bool:
    """Does a footprint fit an empty plate inside its margins, turned if need be?"""
    room = (bed[0] - 2 * margin + EPS, bed[1] - 2 * margin + EPS)
    w, d = size
    return (w <= room[0] and d <= room[1]) or (d <= room[0] and w <= room[1])


def _start(bed: tuple[float, float], margin: float, gap: float,
           keepout: tuple[float, float] | None) -> list[Rect]:
    """The free space of an empty plate: the bed inside its margins (one gap bigger, see the module's note),
    less the back right corner from ``keepout`` (its low corner on the plate) outward."""
    x0, y0 = margin, margin
    wide, deep = bed[0] - 2 * margin + gap, bed[1] - 2 * margin + gap
    if keepout is None:
        return [(x0, y0, wide, deep)]
    kx = min(max(keepout[0], x0), x0 + wide)
    ky = min(max(keepout[1], y0), y0 + deep)
    free = []
    if kx - x0 > EPS:
        free.append((x0, y0, kx - x0, deep))
    if ky - y0 > EPS:
        free.append((x0, y0, wide, ky - y0))
    return free


def _inside(a: Rect, b: Rect) -> bool:
    return (a[0] >= b[0] - EPS and a[1] >= b[1] - EPS
            and a[0] + a[2] <= b[0] + b[2] + EPS and a[1] + a[3] <= b[1] + b[3] + EPS)


class _Plate:
    def __init__(self, free: list[Rect]) -> None:
        self.free = list(free)

    def best(self, w: float, d: float) -> tuple[float, float, Rect, bool] | None:
        """The free rectangle that takes (w, d) with the smallest short side left over, then the smallest long
        side; either way up. The score, the footprint's low corner, and whether it is turned."""
        found: tuple[float, float, float, float, bool] | None = None
        for fx, fy, fw, fd in self.free:
            for tw, td, turned in ((w, d, False), (d, w, True)):
                if tw <= fw + EPS and td <= fd + EPS:
                    left_w, left_d = fw - tw, fd - td
                    key = (min(left_w, left_d), max(left_w, left_d), fy, fx, turned)
                    if found is None or key < found:
                        found = key
                        where = (fx, fy, tw, td)
        if found is None:
            return None
        return found[0], found[1], where, found[4]

    def place(self, r: Rect) -> None:
        """Take ``r`` out of the free space: every free rectangle it touches is cut into what is left around it."""
        rx, ry, rw, rd = r
        kept: list[Rect] = []
        added: list[Rect] = []
        for f in self.free:
            fx, fy, fw, fd = f
            if rx >= fx + fw - EPS or rx + rw <= fx + EPS or ry >= fy + fd - EPS or ry + rd <= fy + EPS:
                kept.append(f)
                continue
            if rx > fx + EPS:
                added.append((fx, fy, rx - fx, fd))
            if rx + rw < fx + fw - EPS:
                added.append((rx + rw, fy, fx + fw - rx - rw, fd))
            if ry > fy + EPS:
                added.append((fx, fy, fw, ry - fy))
            if ry + rd < fy + fd - EPS:
                added.append((fx, ry + rd, fw, fy + fd - ry - rd))
        added = [a for i, a in enumerate(added) if not any(_inside(a, b) and (a != b or j < i)
                                                           for j, b in enumerate(added) if j != i)]
        kept = [k for k in kept if not any(_inside(k, a) for a in added)]
        self.free = kept + [a for a in added if not any(_inside(a, k) for k in kept)]


_packed: dict[bytes, list[Spot | None]] = {}      # pack's answers by what they were for (``pack_key``)
PACKED_KEPT = 256


def pack_key(sizes: Sequence[tuple[float, float]], bed: tuple[float, float], gap: float = GAP_MM,
             margin: float = MARGIN_MM, keepout: tuple[float, float] | None = None,
             outlines: Sequence[np.ndarray | None] | None = None,
             clusters: Sequence[Hashable | None] | None = None) -> bytes:
    """Everything ``pack`` works from, as one key: the same key, the same spots."""
    h = hashlib.sha256(repr(([tuple(float(v) for v in s) for s in sizes], tuple(float(v) for v in bed),
                             float(gap), float(margin), None if keepout is None else tuple(float(v) for v in keepout),
                             outlines is None, None if clusters is None else list(clusters))).encode())
    for o in outlines or ():
        h.update(b"-" if o is None else repr(np.shape(o)).encode() + np.ascontiguousarray(o, dtype=float).tobytes())
    return h.digest()


def remember(key: bytes, spots: list[Spot | None]) -> None:
    """Keep ``pack``'s answer for ``key`` (worked out elsewhere: in a worker process, side by side)."""
    if len(_packed) >= PACKED_KEPT:
        _packed.clear()
    _packed[key] = list(spots)


def pack(sizes: Sequence[tuple[float, float]], bed: tuple[float, float], gap: float = GAP_MM,
         margin: float = MARGIN_MM, keepout: tuple[float, float] | None = None,
         outlines: Sequence[np.ndarray | None] | None = None,
         clusters: Sequence[Hashable | None] | None = None) -> list[Spot | None]:
    """A spot for each footprint in ``sizes`` (width, depth), in the order given; None for one that does not
    fit an empty plate (the caller says it is too big for the bed).

    The answer is kept (``remember``), so the same footprints are packed once: a set's plates of one color, and
    the same color again on the plates of every color.

    ``keepout`` is the low corner of a square at the back right of every plate that is left empty (the prime
    tower), kept ``gap`` from the parts like everything else. ``outlines`` gives each footprint's outline (see
    ``outline``; copies of one part may share one): a footprint too big straight that fits at an angle goes
    across a plate of its own (see the module's note). Without it, a footprint fits straight or not at all.
    ``clusters`` names the cluster of each footprint kept together with others (None: none).
    """
    key = pack_key(sizes, bed, gap, margin, keepout, outlines, clusters)
    if key in _packed:
        return list(_packed[key])
    out = _pack(sizes, bed, gap, margin, keepout, outlines, clusters)
    remember(key, out)
    return out


def _pack(sizes: Sequence[tuple[float, float]], bed: tuple[float, float], gap: float, margin: float,
          keepout: tuple[float, float] | None, outlines: Sequence[np.ndarray | None] | None,
          clusters: Sequence[Hashable | None] | None = None) -> list[Spot | None]:
    out: list[Spot | None] = [None] * len(sizes)
    start = _start(bed, margin, gap, keepout)
    if not start:
        return out
    order = sorted(range(len(sizes)), key=lambda i: (-sizes[i][0] * sizes[i][1], -max(sizes[i]), i))
    sheets: list[_Sheet] = []
    if clusters is not None:
        _clustered(clusters, order, sizes, outlines, bed, gap, margin, keepout, sheets, out)
    across: dict[int, tuple[np.ndarray, float]] = {}       # copy -> its outline, and the angle it fits at
    if outlines is not None:
        angles: dict[int, float | None] = {}
        for i in order:
            o = outlines[i]
            if o is None or out[i] is not None or fits(sizes[i], bed, margin):
                continue
            if id(o) not in angles:
                angles[id(o)] = angle_to_fit(o, bed, margin)
            if (a := angles[id(o)]) is not None:
                across[i] = (o, a)
    _across(across, order, sizes, bed, gap, margin, keepout, sheets, out)
    plates: list[_Plate] = []
    for i in order:
        if i in across or out[i] is not None:
            continue
        w, d = sizes[i]
        gw, gd = w + gap, d + gap
        if not fits((w, d), bed, margin) or not _fits_start(gw, gd, start):
            continue
        index, hit = next(((n, h) for n, plate in enumerate(plates) if (h := plate.best(gw, gd)) is not None),
                          (len(plates), None))
        if hit is None:                                 # nothing open takes it: a new plate
            plates.append(_Plate(start))
            hit = plates[index].best(gw, gd)
            if hit is None:
                continue
        _, _, where, turned = hit
        plates[index].place(where)
        out[i] = Spot(index, where[0], where[1], turned)
    for i, spot in enumerate(out):                      # the plates with a part across them come after the rest
        if spot is not None and spot.plate < 0:
            out[i] = Spot(len(plates) - 1 - spot.plate, spot.x, spot.y, spot.turned, spot.angle)
    return out


def _fits_start(gw: float, gd: float, start: list[Rect]) -> bool:
    return any((gw <= fw + EPS and gd <= fd + EPS) or (gd <= fw + EPS and gw <= fd + EPS) for _, _, fw, fd in start)


def center(spot: Spot, size: tuple[float, float], bed: tuple[float, float]) -> Spot:
    """``spot`` moved to the middle of the plate (for a plate with one footprint on it)."""
    w, d = (size[1], size[0]) if spot.turned else size
    return Spot(spot.plate, (bed[0] - w) / 2, (bed[1] - d) / 2, spot.turned)


# -- across the plate ---------------------------------------------------------------------------------------

def outline(points: np.ndarray | Sequence[Sequence[float]]) -> np.ndarray:
    """The convex hull of the points' x and y, counterclockwise (its box's corners if it has no area)."""
    xy = np.asarray(points, dtype=float)
    if not xy.size:
        return np.zeros((0, 2))
    xy = xy.reshape(len(xy), -1)[:, :2]
    try:
        return np.asarray(xy[ConvexHull(xy).vertices], dtype=float)       # qhull gives a 2D hull counterclockwise
    except (QhullError, ValueError):
        lo, hi = xy.min(axis=0), xy.max(axis=0)
        return np.array([[lo[0], lo[1]], [hi[0], lo[1]], [hi[0], hi[1]], [lo[0], hi[1]]])


def grown(points: np.ndarray, pad: float) -> np.ndarray:
    """A convex outline grown by ``pad`` all around: an octagon about each corner that holds the round growth,
    so what it keeps clear is never less than ``pad`` (a brim around the part)."""
    pts = np.asarray(points, dtype=float)
    if not pad or not len(pts):
        return pts
    k = np.radians(np.arange(0.0, 360.0, 45.0) + 22.5)
    ring = np.stack([np.cos(k), np.sin(k)], axis=1) * pad / math.cos(math.radians(22.5))
    return outline((pts[:, None, :] + ring[None]).reshape(-1, 2))


def turn(points: np.ndarray, angle: float) -> np.ndarray:
    """``points`` (x, y rows) turned ``angle`` degrees counterclockwise about the origin."""
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    return np.asarray(points, dtype=float) @ np.array([[c, s], [-s, c]])


def _extents(points: np.ndarray, angles: np.ndarray) -> np.ndarray:
    """The width and depth of the box round ``points`` turned by each of ``angles`` (degrees), a row each."""
    r = np.radians(angles)[:, None]
    x = np.cos(r) * points[None, :, 0] - np.sin(r) * points[None, :, 1]
    y = np.sin(r) * points[None, :, 0] + np.cos(r) * points[None, :, 1]
    return np.stack([np.ptp(x, axis=1), np.ptp(y, axis=1)], axis=1)


def angle_to_fit(points: np.ndarray, bed: tuple[float, float], margin: float = MARGIN_MM) -> float | None:
    """The angle (degrees, counterclockwise) at which an outline too big for a plate straight or turned a quarter
    fits inside its margins: of every ``ANGLE_STEP``, the one that leaves the most room on its tighter side, 45
    on a tie. None when it fits straight, or at no angle."""
    pts = np.asarray(points, dtype=float)
    if not len(pts):
        return None
    straight = np.ptp(pts, axis=0)
    if fits((float(straight[0]), float(straight[1])), bed, margin):
        return None
    room = np.array([bed[0] - 2 * margin, bed[1] - 2 * margin])
    angles = np.concatenate([[45.0], np.arange(0.0, 180.0, ANGLE_STEP)])
    slack = (room[None, :] - _extents(pts, angles)).min(axis=1)
    best = int(np.argmax(slack))                       # the first of the best: 45 when it is one of them
    return float(angles[best]) if slack[best] >= -EPS else None


def fits_somehow(points: np.ndarray, bed: tuple[float, float], margin: float = MARGIN_MM) -> bool:
    """Does an outline fit an empty plate inside its margins: straight, turned, or at an angle?"""
    pts = np.asarray(points, dtype=float)
    if not len(pts):
        return False
    w, d = (float(x) for x in np.ptp(pts, axis=0))
    return fits((w, d), bed, margin) or angle_to_fit(pts, bed, margin) is not None


def fits_inside(shape: np.ndarray, bed: tuple[float, float], margin: float = MARGIN_MM) -> bool:
    """Does ``shape``, turned as it is, fit inside a plate's margins?"""
    w, d = (float(v) for v in np.ptp(shape, axis=0))
    return w <= bed[0] - 2 * margin + EPS and d <= bed[1] - 2 * margin + EPS


def _box(x: float, y: float, w: float, d: float) -> np.ndarray:
    return np.array([[x, y], [x + w, y], [x + w, y + d], [x, y + d]])


def distance(points: np.ndarray, poly: np.ndarray) -> np.ndarray:
    """How far each point is from the convex polygon ``poly`` (counterclockwise): 0 inside it."""
    a = np.asarray(poly, dtype=float)
    points = np.asarray(points, dtype=float).reshape(-1, 2)
    ab = np.roll(a, -1, axis=0) - a                                      # (k, 2)
    ap = points[:, None, :] - a[None, :, :]                              # (n, k, 2)
    length = np.maximum((ab * ab).sum(axis=1), EPS)
    t = np.clip((ap * ab[None]).sum(axis=2) / length[None], 0.0, 1.0)
    near = ap - t[..., None] * ab[None]
    dist = np.sqrt((near * near).sum(axis=2)).min(axis=1)
    inside = ((ab[None, :, 0] * ap[..., 1] - ab[None, :, 1] * ap[..., 0]) >= -EPS).all(axis=1)
    dist[inside] = 0.0
    return dist


def beyond_sides(points: np.ndarray, poly: np.ndarray) -> np.ndarray:
    """How far each point is outside the furthest of the lines along the sides of the convex polygon ``poly``
    (counterclockwise): never more than its ``distance`` from the polygon, so a point this far from it at least is far
    enough, and only the others need measuring. One product of the points and the sides, where ``distance`` works
    out the nearest point of every side (on a plate with a big part across it, most of the time of packing it)."""
    a = np.asarray(poly, dtype=float)
    ab = np.roll(a, -1, axis=0) - a
    length = np.sqrt(np.maximum((ab * ab).sum(axis=1), EPS))
    out = np.stack([ab[:, 1], -ab[:, 0]]) / length                       # (2, k): each side's outward normal
    return (np.asarray(points, dtype=float) @ out - (a * out.T).sum(axis=1)).max(axis=1)


def apart(a: np.ndarray, b: np.ndarray) -> float:
    """The distance between two convex polygons (0 when they touch or overlap)."""
    return float(distance(np.zeros((1, 2)), outline((np.asarray(b)[:, None, :] - np.asarray(a)[None]).reshape(-1, 2)))[0])


class _Sheet:
    """A plate with a part across it: everything on it as convex outlines on the plate."""

    def __init__(self, bed: tuple[float, float], gap: float, margin: float,
                 keepout: tuple[float, float] | None) -> None:
        self.bed, self.gap, self.margin = bed, gap, margin
        self.shapes: list[np.ndarray] = []
        self.across: list[int] = []                     # the copies across it
        self.cluster = False                            # it has a cluster on it
        self.tried: list[tuple[float, float]] = []      # straight footprints that found no room (room only shrinks)
        self.tower: np.ndarray | None = None
        if keepout is not None:
            kx, ky = keepout
            self.tower = _box(kx, ky, bed[0] - margin - kx, bed[1] - margin - ky)
            self.shapes.append(self.tower)

    def spot(self, shape: np.ndarray, beside: Sequence[np.ndarray] = ()) -> tuple[float, float] | None:
        """The lowest, then leftmost, low corner (every ``STEP_MM``, and against the far margins) where
        ``shape`` (its box's low corner at the origin) is inside the margins and the gap from everything here. With
        ``beside``, the one whose shape is nearest to one of those (middle to middle)."""
        w, d = (float(v) for v in shape.max(axis=0))
        hi_x, hi_y = self.bed[0] - self.margin - w, self.bed[1] - self.margin - d
        if hi_x < self.margin - EPS or hi_y < self.margin - EPS:
            return None
        hi_x, hi_y = max(hi_x, self.margin), max(hi_y, self.margin)
        xs = np.unique(np.append(np.arange(self.margin, hi_x, STEP_MM), hi_x))
        ys = np.unique(np.append(np.arange(self.margin, hi_y, STEP_MM), hi_y))
        gx, gy = np.meshgrid(xs, ys)
        corners = np.stack([gx.ravel(), gy.ravel()], axis=1)        # by y, then x
        ok = np.ones(len(corners), dtype=bool)
        for other in self.shapes:
            left = np.flatnonzero(ok)
            if not len(left):
                return None
            # the corners where the shape would come too close: near the other less this one (exact when convex)
            no_fit = outline((other[:, None, :] - shape[None, :, :]).reshape(-1, 2))
            need = self.gap - GAP_TOLERANCE
            side = beyond_sides(corners[left], no_fit)
            if need > SIDE_SLACK:           # a corner inside every side's line is inside: too close, no need to measure
                ok[left[side < -SIDE_SLACK]] = False
                near = left[(side >= -SIDE_SLACK) & (side < need + SIDE_SLACK)]
            else:
                near = left[side < need + SIDE_SLACK]
            if len(near):
                ok[near] = distance(corners[near], no_fit) >= need
        hit = np.flatnonzero(ok)
        if not len(hit):
            return None
        best = int(hit[0])
        if len(beside):
            mids = np.array([(s.min(axis=0) + s.max(axis=0)) / 2 for s in beside])
            away = np.linalg.norm(corners[hit][:, None, :] + shape.max(axis=0) / 2 - mids[None], axis=2).min(axis=1)
            best = int(hit[np.argmin(np.round(away, 6))])
        return float(corners[best, 0]), float(corners[best, 1])

    def put(self, shape: np.ndarray, at: tuple[float, float]) -> np.ndarray:
        placed = shape + np.asarray(at)
        self.shapes.append(placed)
        return placed


def _across(across: dict[int, tuple[np.ndarray, float]], order: Sequence[int], sizes: Sequence[tuple[float, float]],
            bed: tuple[float, float], gap: float, margin: float, keepout: tuple[float, float] | None,
            sheets: list[_Sheet], out: list[Spot | None]) -> None:
    """Put the copies that only fit at an angle across plates of their own, then fill those plates' corners with
    the straight footprints that fit there, biggest first. Writes each one's spot into ``out``, the plate as
    ``-1 - n`` for the ``n``th of these plates (``pack`` numbers them after its own). ``sheets`` has the plates
    with clusters on them already, which are filled too."""
    if not across and not sheets:
        return
    for i in order:
        if i not in across:
            continue
        pts, angle = across[i]
        tries = []
        for a in dict.fromkeys((angle, -angle % 180.0)):        # and the other diagonal, around the prime tower
            rotated = turn(pts, a)
            shape = rotated - rotated.min(axis=0)
            if fits_inside(shape, bed, margin):
                tries.append((a, shape))
        for n in range(len(sheets) + 1):
            sheet = sheets[n] if n < len(sheets) else _Sheet(bed, gap, margin, keepout)
            found = next(((a, shape, at) for a, shape in tries if (at := sheet.spot(shape)) is not None), None)
            if found is None:
                continue
            a, shape, at = found
            if n == len(sheets):
                sheets.append(sheet)
            sheet.put(shape, at)
            sheet.across.append(i)
            out[i] = Spot(-1 - n, at[0], at[1], False, a)
            break
    for sheet in sheets:                          # one part alone across its plate: in the middle, if it can go there
        if len(sheet.across) != 1 or sheet.cluster:
            continue
        i = sheet.across[0]
        spot = out[i]
        assert spot is not None
        shape = sheet.shapes[-1] - np.array([spot.x, spot.y])
        w, d = (float(v) for v in shape.max(axis=0))
        mid = ((bed[0] - w) / 2, (bed[1] - d) / 2)
        if sheet.tower is None or apart(shape + np.asarray(mid), sheet.tower) >= gap - GAP_TOLERANCE:
            sheet.shapes[-1] = shape + np.asarray(mid)
            out[i] = Spot(spot.plate, mid[0], mid[1], False, spot.angle)
    for i in order:                                 # the corners: straight footprints, biggest first
        if i in across or out[i] is not None or not fits(sizes[i], bed, margin):
            continue
        w, d = sizes[i]
        for n, sheet in enumerate(sheets):
            if any((a <= w + EPS and b <= d + EPS) or (a <= d + EPS and b <= w + EPS) for a, b in sheet.tried):
                continue                            # one no bigger found no room here, so this will not either
            at = sheet.spot(_box(0, 0, w, d))
            turned = False
            if at is None and abs(w - d) > EPS:
                at = sheet.spot(_box(0, 0, d, w))
                turned = True
            if at is None:
                sheet.tried.append((w, d))
                continue
            sheet.put(_box(0, 0, d, w) if turned else _box(0, 0, w, d), at)
            out[i] = Spot(-1 - n, at[0], at[1], turned)
            break


# -- kept together -----------------------------------------------------------------------------------------

Way = tuple[bool, float, np.ndarray]        # turned a quarter, at an angle, and the shape that makes (low corner 0, 0)


def _ways(size: tuple[float, float], points: np.ndarray | None, bed: tuple[float, float], margin: float) -> list[Way]:
    """How a footprint of a cluster can lie: straight, turned a quarter, a half or three, or else at an angle."""
    pts = _box(0, 0, *size) if points is None else np.asarray(points, dtype=float)
    angles = [0.0, 90.0, 180.0, 270.0]
    if not fits(size, bed, margin) and (a := angle_to_fit(pts, bed, margin)) is not None:
        angles = [a, -a % 180.0, a + 180.0, -a % 180.0 + 180.0]
    ways: list[Way] = []
    for a in dict.fromkeys(angles):
        shape = turn(pts, a)
        shape = shape - shape.min(axis=0)
        if fits_inside(shape, bed, margin) and not any(
                len(shape) == len(s) and np.allclose(shape[np.lexsort(shape.round(6).T)], s[np.lexsort(s.round(6).T)],
                                                     atol=1e-6) for _, _, s in ways):
            ways.append((a == 90.0, 0.0 if a in (0.0, 90.0) else a, shape))
    return ways


def _clustered(clusters: Sequence[Hashable | None], order: Sequence[int], sizes: Sequence[tuple[float, float]],
               outlines: Sequence[np.ndarray | None] | None, bed: tuple[float, float], gap: float, margin: float,
               keepout: tuple[float, float] | None, sheets: list[_Sheet], out: list[Spot | None]) -> None:
    """Put each cluster's footprints on plates together: on a plate that is already there (added to ``sheets``) when
    all of it goes on one, else on plates of its own one after the other, as few as it fits on. Biggest first, each
    next to what is there of its cluster. Writes their spots into ``out`` as ``_across`` does."""
    members: dict[Hashable, list[int]] = {}
    for i in order:                                     # (biggest footprint first, so the biggest cluster too)
        if (c := clusters[i]) is not None:
            members.setdefault(c, []).append(i)
    known: dict[tuple, list[Way]] = {}

    def ways_of(i: int) -> list[Way]:
        o = outlines[i] if outlines is not None else None
        key = (sizes[i], id(o) if o is not None else None)
        if key not in known:
            known[key] = _ways(sizes[i], o, bed, margin)
        return known[key]

    def put(i: int, n: int, sheet: _Sheet, near: list[np.ndarray]) -> bool:
        for turned, angle, shape in ways_of(i):
            at = sheet.spot(shape, near)
            if at is not None:
                near.append(sheet.put(shape, at))
                out[i] = Spot(-1 - n, at[0], at[1], turned, angle)
                return True
        return False

    for mine in members.values():
        mine = [i for i in mine if ways_of(i)]
        if not mine:
            continue
        for n, sheet in enumerate(sheets):              # all of it beside another cluster
            had = len(sheet.shapes)
            placed: list[np.ndarray] = []
            if all(put(i, n, sheet, placed) for i in mine):
                break
            del sheet.shapes[had:]
        else:
            first = len(sheets)
            at_hand: list[list[np.ndarray]] = []        # the cluster's shapes on each of its plates
            for i in mine:
                if any(put(i, first + k, sheets[first + k], at_hand[k]) for k in range(len(at_hand))):
                    continue
                sheets.append(_Sheet(bed, gap, margin, keepout))
                sheets[-1].cluster = True
                at_hand.append([])
                if not put(i, len(sheets) - 1, sheets[-1], at_hand[-1]):      # (the prime tower is in its way)
                    sheets.pop()
                    at_hand.pop()
                    out[i] = None


def plates_together(shapes: Sequence[np.ndarray], bed: tuple[float, float], gap: float = GAP_MM,
                    margin: float = MARGIN_MM) -> int:
    """How many plates one cluster of outlines takes."""
    sizes = [(float(np.ptp(s[:, 0])), float(np.ptp(s[:, 1]))) for s in shapes]
    spots = pack(sizes, bed, gap, margin, None, shapes, [0] * len(shapes))
    return max((s.plate for s in spots if s is not None), default=-1) + 1 + sum(s is None for s in spots)
