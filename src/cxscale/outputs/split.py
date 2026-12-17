"""A part too big for the bed, cut into as few pieces as fit, with pins to line them up when they are glued.

Every cut is flat. A part too tall is cut across its height first; what is too big seen from above is then cut
straight down (``_Search``), and each way of doing it is judged in this order:

1. the fewest pieces. A cut goes right through the piece it is made in, not through the whole part, so a square
   a little too big is three pieces and not a two by two grid; a cut can be at an angle, where that saves one;
2. no piece a sliver (``THIN_MM``);
3. all of it on as few plates as can be, so what is cut off prints beside what it was cut from;
4. the most cuts with room for a pin, cuts square to the part before ones at an angle, then the most even pieces.

Where a cut goes through solid enough material, a round hole is made on both sides of it, and a loose pin (printed
standing up, in the part's color) goes in both holes: the pieces line up as they were, and glue holds them. A cut
face too thin for a hole is only glued.

The holes are cut before the part is cut in pieces, as one round hole through the cut plane: the two halves of
one hole are then exactly in line. A hole stays ``WALL_MM`` (or more for a big pin) inside the part, away from
the other cuts, and short of the part's far side; one that can't is left out. The holes are the pin's size plus
the clearance per wall the part was built with, so a pin goes in the way a pin goes in its hole.

Every piece is moved back down onto the bed (a piece cut off the top stands on its cut face). The caller says
what fits a plate (``fits``, of an outline seen from above) and how many plates outlines take (``plates``).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field

import numpy as np
import shapely
import trimesh
from shapely.geometry.base import BaseGeometry

from cxscale.outputs import packing

MOST_PIECES = 64          # a part that needs more is left whole (its own file), not cut into dust
PIN_MIN_R = 1.5           # mm: a pin thinner than 3 mm breaks off; a face that can't take one is only glued
PIN_MAX_R = 5.0           # mm: a pin wider than 10 mm holds no better, and takes a deep hole
PIN_SHARE = 0.3           # a pin is this share of the widest circle the cut faces hold
PIN_DEPTH = 2.5           # each hole is this many pin radii deep, at most (a pin is twice that, less the gaps)
WALL_MM = 1.2             # least material kept around a hole and past its bottom (three walls of a 0.4 mm nozzle)
SLIVER_MM3 = 1.0          # a piece smaller than this is a crumb the cut made, not a piece
SPECK_MM2 = 1.0           # a smaller bit of a part seen from above, or of a hole in it, is left out
STEPS = 8                 # tries at a finer grid before giving up
THIN_MM = 12.0            # a piece narrower than this holds no pin and breaks off: cut so only if nothing else is fewer
SEARCH_PIECES = 8         # a part that a plain grid cuts in more pieces than this is cut so: no search for fewer
OFFSETS = 48              # places tried along the part for a cut
PEELS = 6                 # how many ways of cutting the first piece off are followed on from
LOOK_AT = 5               # of the best ways found, how many are tried out on the part itself (where the pins go)
SQUARE = (0.0, 90.0)
TILTED = tuple(float(a) for a in range(15, 180, 15) if a != 90)     # degrees, of a cut's normal

Plane = tuple[tuple[float, float, float], float]       # a cut: its normal, and how far along it
Fits = Callable[[np.ndarray, float], bool]             # an outline seen from above and a height: does it go on a plate?
Plates = Callable[[Sequence[np.ndarray]], int]         # how many plates these outlines take


@dataclass
class Cut:
    """A part in pieces: the pieces (each standing on the bed, in the part's frame turned as it was), the pin
    (standing up) and how many of it, and how many cut faces had no room for a pin and are only glued."""

    pieces: list[trimesh.Trimesh]
    pin: trimesh.Trimesh | None = None
    pins: int = 0
    glued: int = 0
    planes: list[Plane] = field(default_factory=list)       # each cut, in the part's frame

    @property
    def pin_mm(self) -> tuple[float, float]:
        """The pin's width and length (mm)."""
        if self.pin is None:
            return (0.0, 0.0)
        size = self.pin.extents
        return (round(float(size[0]), 2), round(float(size[2]), 2))


def _manifold(mesh: trimesh.Trimesh):
    import manifold3d

    from cxscale.library.geometry import solid_of

    return solid_of(manifold3d.Mesh(vert_properties=np.asarray(mesh.vertices, dtype=np.float32),
                                    tri_verts=np.asarray(mesh.faces, dtype=np.uint32)))


def _trimesh(man) -> trimesh.Trimesh:
    out = man.to_mesh()
    return trimesh.Trimesh(np.asarray(out.vert_properties)[:, :3], np.asarray(out.tri_verts), process=False)


@dataclass(frozen=True)
class _Node:
    """What is done with one piece: nothing (``plane`` None), or cut, and then what is done with each side."""

    plane: Plane | None = None
    above: _Node | None = None
    below: _Node | None = None

    def planes(self) -> Iterator[Plane]:
        if self.plane is not None and self.above and self.below:
            yield self.plane
            yield from self.above.planes()
            yield from self.below.planes()


_LEAF = _Node()


# -- seen from above ----------------------------------------------------------------------------------------

def _silhouette(man) -> BaseGeometry:
    """A solid seen from above. Cut straight down, a piece's outline is this one cut along the same line."""
    solid: list[BaseGeometry] = []
    holes: list[BaseGeometry] = []
    for ring in man.project().to_polygons():       # (a big mesh's has thousands of specks, which nothing here needs)
        poly = shapely.Polygon(ring) if len(ring) >= 3 else shapely.Polygon()
        if poly.area > SPECK_MM2:
            (solid if poly.exterior.is_ccw else holes).append(shapely.make_valid(poly))
    return shapely.union_all(solid).difference(shapely.union_all(holes)).simplify(0.02)


def _bodies(region: BaseGeometry) -> list[BaseGeometry]:
    """The separate pieces of a region (crumbs left out)."""
    return [g for g in getattr(region, "geoms", [region]) if g.geom_type == "Polygon" and g.area > 1.0]


def _hull(body: BaseGeometry) -> np.ndarray:
    return packing.outline(np.asarray(body.convex_hull.exterior.coords[:-1]))


def _normal(angle: float) -> np.ndarray:
    return np.array([round(math.cos(math.radians(angle)), 12), round(math.sin(math.radians(angle)), 12)])


def _side(region: BaseGeometry, n: np.ndarray, at: float) -> BaseGeometry:
    """The part of a region past ``at`` along ``n``."""
    far = 1e4
    along = np.array([-n[1], n[0]])
    edge = n * at
    return region.intersection(shapely.Polygon([edge - along * far, edge - along * far + n * far,
                                                edge + along * far + n * far, edge + along * far]))


def _halves(region: BaseGeometry, n: np.ndarray, at: float) -> tuple[BaseGeometry, BaseGeometry]:
    return _side(region, n, at), _side(region, -n, -at)


def _span(region: BaseGeometry, n: np.ndarray) -> tuple[float, float]:
    d = shapely.get_coordinates(region) @ n
    return float(d.min()), float(d.max())


def _plane(n: np.ndarray, at: float) -> Plane:
    return (float(n[0]), float(n[1]), 0.0), at


def _narrow(hull: np.ndarray) -> float:
    """The narrowest an outline is, across any of its sides."""
    d = np.roll(hull, -1, axis=0) - hull
    size = np.linalg.norm(d, axis=1)
    d = d[size > 1e-6] / size[size > 1e-6, None]
    return min((float(np.ptp(hull @ v)) for v in np.stack([-d[:, 1], d[:, 0]], axis=1)), default=0.0)


class _Search:
    """Ways of cutting one outline straight down into pieces that each fit."""

    def __init__(self, fits: Callable[[np.ndarray], bool], plates: Plates) -> None:
        self._fits, self._plates = fits, plates

    def ok(self, region: BaseGeometry) -> bool:
        """Does every piece of a region fit?"""
        return all(self._fits(_hull(b)) for b in _bodies(region))

    def solve(self, region: BaseGeometry, limit: tuple[float, float]) -> list[_Node]:
        """The best ways found, the best first; none when even a grid of ``MOST_PIECES`` is not enough."""
        if self.ok(region):
            return [_LEAF]
        grid = self._grid(region, limit)
        if grid is None:
            return []
        found, most = [grid], self._count(region, grid)
        if most <= SEARCH_PIECES:
            found += self._peel(region, most)
            found += self._slabs(region, most)
        fewest = min(self._count(region, f) for f in found)
        best = [f for f in found if self._count(region, f) == fewest]
        return sorted(best, key=lambda f: self.score(region, f))[:LOOK_AT]

    def leaves(self, region: BaseGeometry, node: _Node) -> list[BaseGeometry]:
        if node.plane is None or node.above is None or node.below is None:
            return _bodies(region)
        above, below = _halves(region, np.array(node.plane[0][:2]), node.plane[1])
        return self.leaves(above, node.above) + self.leaves(below, node.below)

    def _count(self, region: BaseGeometry, node: _Node) -> int:
        return len(self.leaves(region, node))

    def score(self, region: BaseGeometry, node: _Node) -> tuple:
        pieces = self.leaves(region, node)
        hulls = [_hull(p) for p in pieces]
        area = [p.area for p in pieces]
        tilted = sum(1 for n, _ in node.planes() if min(abs(n[0]), abs(n[1])) > 1e-9)
        return (len(pieces), sum(_narrow(h) < THIN_MM for h in hulls), self._plates(hulls), tilted,
                round((max(area) - min(area)) / sum(area), 6), list(node.planes()))

    def _grid(self, region: BaseGeometry, limit: tuple[float, float]) -> _Node | None:
        """Cut evenly along x and y, in as few as make each piece fit."""
        x0, y0, x1, y1 = region.bounds
        counts = [max(1, math.ceil(s / m - 1e-9)) for s, m in zip((x1 - x0, y1 - y0), limit, strict=True)]
        for _ in range(STEPS):
            if math.prod(counts) > MOST_PIECES:
                return None
            planes = [_plane(_normal(a), lo + (hi - lo) * k / c)
                      for a, lo, hi, c in ((0.0, x0, x1, counts[0]), (90.0, y0, y1, counts[1])) for k in range(1, c)]
            node = self._by_planes(region, planes)
            misfits = [b for b in self.leaves(region, node) if not self.ok(b)]
            if not misfits:
                return node
            over = [max((b.bounds[2 + a] - b.bounds[a]) / limit[a] for b in misfits) for a in (0, 1)]
            counts[int(np.argmax(over))] += 1
        return None

    def _by_planes(self, region: BaseGeometry, planes: list[Plane]) -> _Node:
        """Every plane through the whole of a region (one that misses a piece of it doesn't cut that piece)."""
        if not planes:
            return _LEAF
        above, below = _halves(region, np.array(planes[0][0][:2]), planes[0][1])
        if not _bodies(above) or not _bodies(below):
            return self._by_planes(region, planes[1:])
        return _Node(planes[0], self._by_planes(above, planes[1:]), self._by_planes(below, planes[1:]))

    def _twos(self, region: BaseGeometry) -> list[_Node]:
        """One cut that leaves only pieces that fit, the best ones (``score``). The cuts at an angle are only looked
        at when no square one will do, or none keeps it all on one plate."""
        out: list[_Node] = []
        for angles in (SQUARE, TILTED):
            ways = []
            for angle in angles:
                n = _normal(angle)
                lo, hi = _span(region, n)
                for k in range(1, OFFSETS):
                    at = lo + (hi - lo) * k / OFFSETS
                    above, below = _halves(region, n, at)
                    if _bodies(above) and _bodies(below) and self.ok(above) and self.ok(below):
                        ways.append(_Node(_plane(n, at), _LEAF, _LEAF))
            ranked = sorted(((self.score(region, w), w) for w in ways), key=lambda s: s[0])
            out += [w for _, w in ranked[:LOOK_AT]]
            if ranked and ranked[0][0][:3] == (2, 0, 1):
                break
        return out

    def _most(self, region: BaseGeometry, n: np.ndarray) -> float | None:
        """Where to cut so the side past it is as big as still fits (None: not even a little of it fits)."""
        lo, hi = _span(region, n)
        good, bad = hi - THIN_MM, lo
        if good <= lo or not self.ok(_side(region, n, good)):
            return None
        while good - bad > 0.1:
            mid = (good + bad) / 2
            if self.ok(_side(region, n, mid)):
                good = mid
            else:
                bad = mid
        return good

    def _peel(self, region: BaseGeometry, most: int) -> list[_Node]:
        """Cut the biggest piece that fits off one side, again and again, until one cut is left to make: the ways
        with the fewest pieces (no more than ``most``)."""
        # each way: the cuts made so far (the side past each is done), and what is left
        ways: list[tuple[list[Plane], BaseGeometry]] = [([], region)]
        for done in range(most - 1):
            found = []
            for cuts, left in ways:
                for node in self._twos(left):
                    for cut in reversed(cuts):
                        node = _Node(cut, _LEAF, node)
                    found.append(node)
            if found or done + 3 > most:
                return found
            nexts = []
            for cuts, left in ways:
                for angle in (*SQUARE, *TILTED):
                    for n in (_normal(angle), -_normal(angle)):
                        at = self._most(left, n)
                        if at is None:
                            continue
                        rest = _side(left, -n, -at)
                        if _bodies(rest):
                            nexts.append(([*cuts, _plane(n, at)], rest))
            nexts.sort(key=lambda w: (round(w[1].convex_hull.area, 3), w[0]))
            ways = nexts[:PEELS]
        return []

    def _slabs(self, region: BaseGeometry, most: int) -> list[_Node]:
        """Cut evenly one way, each slab then cut as few times as it needs."""
        out = []
        for angle in SQUARE:
            n = _normal(angle)
            lo, hi = _span(region, n)
            for count in range(2, most // 2 + 1):
                planes = [_plane(n, lo + (hi - lo) * k / count) for k in range(1, count)]
                rest = region
                slabs = []                      # the slab below each plane, from the low side up
                for _, at in planes:
                    slabs.append(self._slab(_side(rest, -n, -at), most))
                    rest = _side(rest, n, at)
                node = self._slab(rest, most)
                for plane, slab in zip(reversed(planes), reversed(slabs), strict=True):
                    node = _Node(plane, node, slab) if node and slab else None
                if node and self._count(region, node) <= most:
                    out.append(node)
        return out

    def _slab(self, slab: BaseGeometry, most: int) -> _Node | None:
        if self.ok(slab):
            return _LEAF
        ways = self._peel(slab, most - 1)
        return min(ways, key=lambda w: self.score(slab, w)) if ways else None


# -- the part itself ----------------------------------------------------------------------------------------

def _carve(man, node: _Node, met: list | None = None) -> list:
    """The solid cut as ``node`` says: each piece. ``met`` is given each (piece cut, plane) on the way."""
    if node.plane is None or node.above is None or node.below is None:
        return [man]
    above, below = man.split_by_plane(list(node.plane[0]), node.plane[1])
    if above.is_empty():
        return _carve(below, node.below, met)
    if below.is_empty():
        return _carve(above, node.above, met)
    if met is not None:
        met.append((man, node.plane))
    return _carve(above, node.above, met) + _carve(below, node.below, met)


def _sections(mesh: trimesh.Trimesh, plane: Plane) -> tuple[list, np.ndarray] | None:
    """The cut face: its outlines (shapely, flat) and the matrix back to the part's frame."""
    normal = np.asarray(plane[0])
    path = mesh.section(plane_normal=normal, plane_origin=normal * plane[1])
    if path is None:
        return None
    flat, to_3d = path.to_2D()
    polys = [p for p in flat.polygons_full if p.area > 0]
    return (polys, to_3d) if polys else None


def _widest(poly) -> tuple[np.ndarray, float]:
    """The middle of the widest circle inside an outline, and its radius."""
    line = shapely.maximum_inscribed_circle(poly, tolerance=max(0.05, math.sqrt(poly.area) / 200))
    c = np.asarray(line.coords[0])
    return c, float(line.length)


def _candidates(poly, r: float, wall: float, most: int = 400) -> list[np.ndarray]:
    """Where a pin of radius ``r`` could go in one outline: its widest point, and points spread evenly over the
    rest of where a hole would leave ``wall`` around it (at most ``most``)."""
    inner = poly.buffer(-(r + wall))
    if inner.is_empty:
        return []
    center, _ = _widest(poly)
    out = [center] if inner.contains(shapely.Point(*center)) else []
    x0, y0, x1, y1 = inner.bounds
    step = max(r, math.sqrt((x1 - x0) * (y1 - y0) / most))
    xs, ys = np.meshgrid(np.arange(x0, x1 + step / 2, step), np.arange(y0, y1 + step / 2, step))
    grid = np.column_stack([xs.ravel(), ys.ravel()])
    inside = shapely.contains_xy(inner, grid[:, 0], grid[:, 1])
    out += list(grid[inside])
    for part in getattr(inner, "geoms", [inner]):
        out.append(np.asarray(part.representative_point().coords[0]))
        out += [np.asarray(c) for c in part.exterior.coords[:-1]]     # its corners: as far apart as pins go
    return out[: 2 * most]


def _room(mesh: trimesh.Trimesh, origins: np.ndarray, normal: np.ndarray, r: float) -> np.ndarray:
    """How deep a hole of radius ``r`` can go from each origin along ``normal`` before it meets the part's other
    side (or a hollow in it): the nearest wall seen from the hole's middle and four points around its edge."""
    side = np.cross(normal, [0.0, 0.0, 1.0] if abs(normal[2]) < 0.9 else [1.0, 0.0, 0.0])
    side /= np.linalg.norm(side)
    other = np.cross(normal, side)
    offsets = np.array([np.zeros(3), r * side, -r * side, r * other, -r * other])
    starts = (origins[:, None, :] + offsets[None, :, :]).reshape(-1, 3)
    hits, rays, _ = mesh.ray.intersects_location(starts + normal * 1e-3, np.tile(normal, (len(starts), 1)))
    near = np.zeros(len(starts))          # a ray that meets nothing started outside the part: no room
    if len(hits):
        dist = np.einsum("ij,j->i", hits - starts[rays], normal)
        best = np.full(len(starts), np.inf)
        np.minimum.at(best, rays, dist)
        near = np.where(np.isfinite(best), best, 0.0)
    return near.reshape(len(origins), len(offsets)).min(axis=1)


def _pin_radius(widest: list[float]) -> float:
    """One pin size for the whole part, from the widest circle of each cut face."""
    if not widest:
        return 0.0
    return min(PIN_MAX_R, max(PIN_MIN_R, PIN_SHARE * float(np.median(widest))))


def _reach(pts: np.ndarray, normal: np.ndarray, plane: Plane, r: float, wall: float) -> np.ndarray:
    """How deep a hole of radius ``r`` can go from each point, both ways along ``normal``, and keep ``wall`` from
    another cut."""
    other = np.asarray(plane[0])
    cos = abs(float(normal @ other))
    room = np.abs(pts @ other - plane[1]) - wall - r * math.sqrt(max(0.0, 1.0 - cos * cos))
    if cos < 1e-6:
        return np.where(room >= 0, np.inf, 0.0)
    return np.maximum(room, 0.0) / cos


def _pin_spots(cuts: list[tuple[trimesh.Trimesh, Plane]], r: float, wall: float
               ) -> tuple[list[tuple[np.ndarray, np.ndarray]], float, int]:
    """Where the pins go (a point on a cut, and the cut's normal), how deep their holes can be, and how many cuts
    had room for none (glued only). ``cuts`` are each piece that is cut, and the plane it is cut on. Each part of
    each cut face gets one pin where the part is deepest both sides, and a second as far from it as can be (so the
    pieces can't turn about one)."""
    spots: list[tuple[np.ndarray, np.ndarray]] = []
    depth = r * PIN_DEPTH
    glued = 0
    for mesh, plane in cuts:
        found = _sections(mesh, plane)
        normal = np.asarray(plane[0])
        had = len(spots)
        for poly in found[0] if found else []:
            flat = _candidates(poly, r, wall)
            if not flat:
                continue
            to_3d = found[1]  # type: ignore[index]
            pts = np.array([(to_3d @ [x, y, 0.0, 1.0])[:3] for x, y in flat])
            pts += (plane[1] - pts @ normal)[:, None] * normal
            room = np.minimum(_room(mesh, pts, normal, r), _room(mesh, pts, -normal, r)) - wall
            room = np.minimum(room, depth)
            for _, other in cuts:
                if other != plane:                  # the hole would come out in the other cut
                    room = np.minimum(room, _reach(pts, normal, other, r, wall))
            ok = np.flatnonzero(room >= r)
            if not len(ok):
                continue
            first = ok[np.argmax(room[ok])]
            mine = [first]
            far = ok[np.linalg.norm(pts[ok] - pts[first], axis=1) >= 4 * r]
            if len(far):            # the second as far from the first as can be, then the first as far from it
                second = far[np.argmax(np.linalg.norm(pts[far] - pts[first], axis=1))]
                first = ok[np.argmax(np.linalg.norm(pts[ok] - pts[second], axis=1))]
                mine = [first, second]
            for k in mine:
                depth = min(depth, float(room[k]))
                spots.append((pts[k], normal))
        if len(spots) == had:
            glued += 1
    return spots, depth, glued


def _hole(point: np.ndarray, normal: np.ndarray, radius: float, depth: float) -> trimesh.Trimesh:
    """A round hole ``depth`` deep each side of a cut, as a solid to take away."""
    cyl = trimesh.creation.cylinder(radius=radius, height=2 * depth, sections=48)
    cyl.apply_transform(trimesh.geometry.align_vectors([0.0, 0.0, 1.0], normal))
    cyl.apply_translation(point)
    return cyl


def make_pin(radius: float, length: float) -> trimesh.Trimesh:
    """A pin standing on the bed, its ends beveled so it finds its hole."""
    bevel = min(0.4, radius / 4, length / 6)
    profile = np.array([[0, 0], [radius - bevel, 0], [radius, bevel], [radius, length - bevel],
                        [radius - bevel, length], [0, length]], dtype=float)
    return trimesh.creation.revolve(profile, sections=48)


def split(mesh: trimesh.Trimesh, limit: tuple[float, float, float], fits: Fits, clearance_mm: float,
          plates: Plates | None = None) -> Cut | None:
    """``mesh`` (standing as it prints, its low corner at the origin) in as few pieces as each ``fits``, and the pins
    joining them; ``None`` if it can't be done in ``MOST_PIECES`` or the cut fails.

    ``limit`` is the most a piece may measure along x, y and z lying square on the plate. ``fits`` is asked of each
    piece's outline seen from above and its height; ``plates`` says how many plates a list of outlines takes (left
    out: a plate each), and the ways that take fewest are kept to.
    """
    count: Plates = plates or len
    lo, hi = mesh.bounds
    layers = max(1, math.ceil((hi[2] - lo[2]) / limit[2] - 1e-9))
    if layers > MOST_PIECES:
        return None
    try:
        whole = _manifold(mesh)
    except Exception:            # noqa: BLE001 — manifold3d raises its own kinds for a mesh it won't take
        return None
    if whole.is_empty():
        return None
    high = [float(lo[2] + (hi[2] - lo[2]) * k / layers) for k in range(1, layers)]
    height = float(hi[2] - lo[2]) / layers
    search = _Search(lambda hull: fits(hull, height), count)
    solved: list[list[_Node]] = []           # for each layer from the bed up, the best ways of cutting it
    rest = whole
    for z in [*high, None]:
        layer = rest
        if z is not None:
            rest, layer = rest.split_by_plane([0.0, 0.0, 1.0], z)
        ways = search.solve(_silhouette(layer), limit[:2])
        if not ways:
            return None
        solved.append(ways)
    best: tuple[tuple, Cut] | None = None
    for k in range(max(len(w) for w in solved)):
        tree = solved[-1][min(k, len(solved[-1]) - 1)]
        for i in reversed(range(len(high))):
            tree = _Node(((0.0, 0.0, 1.0), high[i]), tree, solved[i][min(k, len(solved[i]) - 1)])
        cut = _attempt(mesh, whole, tree, clearance_mm)
        if cut is None or len(cut.pieces) > MOST_PIECES:
            continue
        outlines = [packing.outline(p.vertices) for p in cut.pieces]
        if not all(fits(o, float(p.extents[2])) for o, p in zip(outlines, cut.pieces, strict=True)):
            continue
        if cut.pin is not None:
            outlines += [packing.outline(cut.pin.vertices)] * cut.pins
        rank = (len(cut.pieces), count(outlines), cut.glued, k)
        if best is None or rank < best[0]:
            best = (rank, cut)
        if rank[1:3] == (1, 0):             # all on one plate with a pin in every cut: the next ones are no better
            break
    return best[1] if best else None


def _attempt(mesh: trimesh.Trimesh, whole, tree: _Node, clearance_mm: float) -> Cut | None:
    if tree.plane is None:
        return Cut(pieces=[mesh])
    met: list = []
    _carve(whole, tree, met)
    cuts = [(_trimesh(man), plane) for man, plane in met]
    widest = []
    for piece, plane in cuts:
        found = _sections(piece, plane)
        if found:
            widest.append(max(_widest(p)[1] for p in found[0]))
    r = _pin_radius(widest)
    wall = max(WALL_MM, 0.4 * r)
    spots, depth, glued = _pin_spots(cuts, r, wall) if r else ([], 0.0, len(cuts))
    holed = whole
    if spots:
        tools = [_hole(p, n, r + clearance_mm, depth) for p, n in spots]
        try:
            for tool in tools:
                holed = holed - _manifold(tool)
        except Exception:        # noqa: BLE001
            spots, holed, glued = [], whole, len(cuts)
    one = len(whole.decompose()) == 1
    pieces = []
    for man in _carve(holed, tree):
        for body in man.decompose() if one else [man]:    # a cut that leaves two loose bits made two pieces
            piece = _trimesh(body)
            if len(piece.faces) == 0 or abs(piece.volume) < SLIVER_MM3:
                continue
            piece.apply_translation([0.0, 0.0, -piece.bounds[0][2]])       # back down on the bed
            pieces.append(piece)
    if len(pieces) < 2:
        return None
    pieces.sort(key=lambda p: -abs(p.volume))               # piece 1 is the biggest
    pin = make_pin(r, 2 * (depth - clearance_mm)) if spots else None
    return Cut(pieces=pieces, pin=pin, pins=len(spots), glued=glued, planes=[plane for _, plane in cuts])
