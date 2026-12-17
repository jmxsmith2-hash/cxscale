"""A printed part that has its plain part's shape: one solid serves both, and the print is painted on.

Of LDraw's 21,000 parts, over 8,000 are another part with a pattern (3001p01 is 3001), and remeshing the half of them
that LDraw leaves open makes the same solids again and again. Here LDraw's own surfaces are compared, and the plain
part's solid is taken only when they are the same all over: the same box, the same studs, tubes and holes, and points
all over either surface on the other. A part that differs at all (another mould, a sticker with a thickness of its own) is made from its own file.
"""

from __future__ import annotations

import re

import numpy as np
import trimesh

from cxscale.library.geometry import hole_axes

PRINTED = re.compile(r"^(.*\d[a-z]?)p[a-z0-9]{2,4}$")     # 3001p01, 3626cps2, 973psz: LDraw's numbers for a printed part
BOX_LDU = 0.02
SURFACE_LDU = 0.06       # the pattern on a curve is drawn in flats of its own: a fiftieth of a millimetre at 1x
AREA_SHARE = 0.01
POINTS = 1200            # on each surface


def plain_id(pid: str) -> str | None:
    """The part that ``pid`` is a printed version of, by its number."""
    m = PRINTED.match(pid.lower())
    return m.group(1) if m else None


Loaded = tuple[np.ndarray, list[tuple[str, np.ndarray]]]    # ``Library.load_part``: triangles, and the fits placed


def same_shape(a: Loaded, b: Loaded) -> bool:
    """Are these two parts' surfaces the same, whatever is drawn on them?"""
    ta, tb = a[0].reshape(-1, 3, 3), b[0].reshape(-1, 3, 3)
    if not len(ta) or not len(tb):
        return False
    for end in (np.min, np.max):
        if np.abs(end(ta, axis=(0, 1)) - end(tb, axis=(0, 1))).max() > BOX_LDU:
            return False
    if _fits(a[1]) != _fits(b[1]):
        return False
    ma, mb = (trimesh.Trimesh(t.reshape(-1, 3), np.arange(3 * len(t)).reshape(-1, 3), process=False) for t in (ta, tb))
    if abs(ma.area - mb.area) > AREA_SHARE * mb.area:
        return False
    return _on(ma, mb) and _on(mb, ma)


def _fits(placed: list[tuple[str, np.ndarray]]) -> list[tuple]:
    return sorted((str(h["kind"]), *np.round(np.asarray(h["c"], float), 1).tolist(),
                   *np.round(np.abs(np.asarray(h["a"], float)), 1).tolist()) for h in hole_axes(placed))


def _on(a: trimesh.Trimesh, b: trimesh.Trimesh) -> bool:
    """Is every point of a sample of ``a``'s surface on ``b``'s?"""
    points = np.asarray(trimesh.sample.sample_surface(a, POINTS, seed=0)[0])
    # (a face of no area has no nearest point)
    b = trimesh.Trimesh(b.vertices, b.faces[b.area_faces > 1e-9], process=False)
    return bool(trimesh.proximity.closest_point(b, points)[1].max() <= SURFACE_LDU)
