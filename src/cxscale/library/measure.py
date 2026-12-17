"""Measuring a mesh: the size of a bore, a stud, a ball cavity and a gear tooth, as rays and slices find them.

The fit code uses these to size a part from LDraw's own geometry instead of from the remeshed solid, and the
tests use them to check that a finished part has the clearance it was asked for. Everything works on a
triangle soup as well as on a closed mesh, so LDraw's raw triangles can be measured too.
"""

from __future__ import annotations

import numpy as np
import trimesh

RAYS = 64                 # directions around an axis
SPHERE_RAYS = 240         # directions around a point
NUDGE_MM = 1e-3           # how far to one side a ray is cast again (``_first_hits``; Embree works in float32)


def frame(axis: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Two unit vectors square to ``axis`` and to each other."""
    t = np.array([1.0, 0, 0]) if abs(axis[0]) < 0.9 else np.array([0, 1.0, 0])
    x = np.cross(axis, t)
    x /= np.linalg.norm(x)
    return x, np.cross(axis, x)


def _ring(axis: np.ndarray, n: int) -> np.ndarray:
    u, v = frame(axis)
    ang = np.linspace(0, 2 * np.pi, n, endpoint=False)
    return np.cos(ang)[:, None] * u + np.sin(ang)[:, None] * v


def sphere_directions(n: int = SPHERE_RAYS) -> np.ndarray:
    """``n`` directions spread evenly over a sphere (a Fibonacci spiral)."""
    i = np.arange(n) + 0.5
    phi = np.arccos(1 - 2 * i / n)
    theta = np.pi * (1 + 5**0.5) * i
    return np.column_stack([np.cos(theta) * np.sin(phi), np.sin(theta) * np.sin(phi), np.cos(phi)])


def _first_hits(mesh: trimesh.Trimesh, origins: np.ndarray, directions: np.ndarray) -> np.ndarray:
    """How far each ray goes before it meets the mesh (inf when it never does).

    A ray that meets the mesh exactly on an edge between two faces can slip through it to the far side (a stud of
    3003 at 10x read -23.9 mm instead of 23.9, with the refined solid's many small faces), so each is cast twice, the
    second a hair to one side, and the nearer hit kept."""
    out = np.full(len(origins), np.inf)
    side = np.cross(directions, np.where(np.abs(directions[:, :1]) < 0.9, [[1.0, 0, 0]], [[0, 1.0, 0]]))
    side /= np.linalg.norm(side, axis=1, keepdims=True)
    for o in (origins, origins + side * NUDGE_MM):
        hits, ray, _ = mesh.ray.intersects_location(o, directions, multiple_hits=False)
        if len(hits):
            np.minimum.at(out, ray, np.linalg.norm(hits - o[ray], axis=1))
    return out


def bore_radii(mesh: trimesh.Trimesh, point: np.ndarray, axis: np.ndarray, n: int = RAYS) -> np.ndarray:
    """The distance from ``point`` on a bore's axis to its wall, in ``n`` directions square to the axis."""
    ring = _ring(np.asarray(axis, float), n)
    return _first_hits(mesh, np.tile(np.asarray(point, float), (n, 1)), ring)


def post_radii(mesh: trimesh.Trimesh, point: np.ndarray, axis: np.ndarray, reach: float, n: int = RAYS
               ) -> np.ndarray:
    """The radius of a stud or tube at ``point`` on its axis, in ``n`` directions: rays come in from ``reach`` out."""
    ring = _ring(np.asarray(axis, float), n)
    return reach - _first_hits(mesh, np.asarray(point, float) + ring * reach, -ring)


def post_radii_along(mesh: trimesh.Trimesh, point: np.ndarray, directions: np.ndarray, reach: float) -> np.ndarray:
    """Like ``post_radii`` but in the given unit ``directions`` (square to the axis) only, e.g. away from a web."""
    d = np.asarray(directions, float)
    return reach - _first_hits(mesh, np.asarray(point, float) + d * reach, -d)


def cavity_radii(mesh: trimesh.Trimesh, center: np.ndarray, n: int = SPHERE_RAYS) -> np.ndarray:
    """The distance from ``center`` to the first wall in ``n`` directions all around."""
    return _first_hits(mesh, np.tile(np.asarray(center, float), (n, 1)), sphere_directions(n))


def tooth_half_widths(mesh: trimesh.Trimesh, center: np.ndarray, axle: np.ndarray, u: np.ndarray, v: np.ndarray,
                      teeth: int, radii: np.ndarray, heights: np.ndarray) -> np.ndarray:
    """Half the width of a gear tooth, as an arc length, at each radius and each height along the axle.

    The mesh is sliced square to the axle at each height. Where the outline crosses the circle of a radius, the
    crossing furthest from the middle of its tooth is the flank; every tooth is folded onto one, so the answer
    is the widest of them. 0 where the outline never crosses (above the tip, below the root, or off the gear).
    """
    pitch = 2 * np.pi / teeth
    half = np.zeros((len(radii), len(heights)))
    for j, t in enumerate(heights):
        segs = trimesh.intersections.mesh_plane(mesh, axle, center + t * axle)
        if len(segs) == 0:
            continue
        a, b = segs[:, 0] - center, segs[:, 1] - center
        ax, ay, bx, by = a @ u, a @ v, b @ u, b @ v
        dx, dy = bx - ax, by - ay
        qa = dx * dx + dy * dy
        qb = 2 * (ax * dx + ay * dy)
        for i, r in enumerate(radii):
            qc = ax * ax + ay * ay - r * r
            disc = qb * qb - 4 * qa * qc
            ok = (disc >= 0) & (qa > 1e-18)
            if not ok.any():
                continue
            root = np.sqrt(disc[ok])
            best = 0.0
            for s in ((-qb[ok] - root) / (2 * qa[ok]), (-qb[ok] + root) / (2 * qa[ok])):
                on = (s >= 0) & (s <= 1)
                if on.any():
                    x, y = ax[ok][on] + s[on] * dx[ok][on], ay[ok][on] + s[on] * dy[ok][on]
                    delta = ((np.arctan2(y, x) + pitch / 2) % pitch) - pitch / 2
                    best = max(best, float(np.abs(r * delta).max()))
            half[i, j] = best
    return half


def _crossings(a: np.ndarray, b: np.ndarray, level: float) -> np.ndarray:
    """Where the segments ``a``-``b`` (rows of (height, position)) cross ``height == level``: the positions there."""
    lo, hi = a[:, 0] - level, b[:, 0] - level
    cross = (lo * hi <= 0) & (np.abs(hi - lo) > 1e-12)
    t = lo[cross] / (lo[cross] - hi[cross])
    return a[cross, 1] + t * (b[cross, 1] - a[cross, 1])


def fold(x: np.ndarray, pitch: float) -> np.ndarray:
    """``x`` measured from the nearest multiple of ``pitch``: between minus and plus half a pitch."""
    return (x + pitch / 2) % pitch - pitch / 2


def rack_half_widths(mesh: trimesh.Trimesh, origin: np.ndarray, up: np.ndarray, along: np.ndarray, pitch: float,
                     heights: np.ndarray, stations: np.ndarray, span: tuple[float, float]) -> np.ndarray:
    """Half the width of a rack's teeth at each height above their root, at each station across the rack.

    ``origin`` is the middle of one tooth's root, ``up`` the way the teeth point and ``along`` the way they
    repeat, every ``pitch``. Only the stretch ``span`` (from, to, measured along from the origin) is looked at.
    """
    wide = np.cross(up, along)
    half = np.zeros((len(heights), len(stations)))
    for j, w in enumerate(stations):
        segs = trimesh.intersections.mesh_plane(mesh, wide, origin + w * wide)
        if len(segs) == 0:
            continue
        a, b = segs[:, 0] - origin, segs[:, 1] - origin
        pa, pb = np.column_stack([a @ up, a @ along]), np.column_stack([b @ up, b @ along])
        for i, y in enumerate(heights):
            x = _crossings(pa, pb, y)
            x = x[(x >= span[0]) & (x <= span[1])]
            if len(x):
                half[i, j] = float(np.abs(fold(x, pitch)).max())
    return half


def worm_crossings(mesh: trimesh.Trimesh, center: np.ndarray, axle: np.ndarray, u: np.ndarray, v: np.ndarray,
                   lead: float, radius: float, angles: np.ndarray, span: tuple[float, float]) -> list[np.ndarray]:
    """For each angle around a worm: where its thread's outline crosses ``radius``, as a distance along the axle
    from where a thread starting at angle 0 would be (so every crossing of one flank gives the same number,
    whatever the angle, when ``lead`` is right; a left-hand thread has a negative lead)."""
    out = []
    for theta in angles:
        radial = np.cos(theta) * u + np.sin(theta) * v
        segs = trimesh.intersections.mesh_plane(mesh, np.cross(axle, radial), center)
        if len(segs) == 0:
            out.append(np.zeros(0))
            continue
        a, b = segs[:, 0] - center, segs[:, 1] - center
        z = _crossings(np.column_stack([a @ radial, a @ axle]), np.column_stack([b @ radial, b @ axle]), radius)
        z = z[(z >= span[0]) & (z <= span[1])]
        out.append(z - lead * theta / (2 * np.pi))
    return out


def worm_phase(crossings: list[np.ndarray], lead: float) -> tuple[float, float]:
    """(where the middle of the thread is, how well the angles agree: 1 is perfectly) from ``worm_crossings``
    taken near the tip, where the two flanks are close together."""
    z = np.concatenate(crossings) if crossings else np.zeros(0)
    if not len(z):
        return 0.0, 0.0
    turn = np.exp(2j * np.pi * z / abs(lead))
    mean = turn.mean()
    return float(np.angle(mean) / (2 * np.pi) * abs(lead)), float(abs(mean))
