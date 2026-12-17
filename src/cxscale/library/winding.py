"""A solid made by winding number, for the few parts Blender's voxel remesh gets wrong.

Blender's remesh tells a part's inside from its outside by which way its faces point near each voxel. Where LDraw
leaves a surface open, or draws faces inside a hole, it can take the inside of a wall for outside: the Technic
connector 47325 came out at 1,850 mm³ at 2x (47326, the same part with its rubber insert, 7,600), its axle end as
sheets with no volume, and the Technic ball sockets 5 x 2 (47296, 61053, 61054) much the same.

Here the inside is counted instead. LDraw says which way each face points (BFC: a file's ``CERTIFY CCW`` or ``CW``,
``INVERTNEXT`` before a sub-file, a mirrored placement), which CXscale's loader doesn't follow (it doesn't need to:
the remesh and the exact solid don't care). ``oriented`` loads a part following it, every face's front out. The
loaded part (rounded, as Blender gets it) has each face turned to match the nearest of those, and a grid is filled
by counting, along rays in x, y and z, the faces crossed going in less those crossed going out: a point is inside
when that winding number is at least one along two of the three axes (one stray crossing then spoils one axis, not
the point). A face drawn inside a hole, front out of the material, counts as the hole's own wall.

The grid is the body-centered lattice manifold3d's level set samples (two cubic grids, one shifted half a step), so
the level set only looks values up; specks of inside and small voids are cleared first, as Blender's remesh would.
The result is closed and manifold, with about as many faces as a voxel remesh at the same step (a million or so);
the build hands it to Blender to remesh and snap onto LDraw's surface like any part (``bl_remesh.py``, ``winding``).
LDraw draws 47325 open where 47326's rubber insert covers it: it closes there, and with the insert matches 47326 to
1.5% of its volume.

Only parts listed under ``winding`` in fit_overrides.json are made this way.
"""

from __future__ import annotations

import logging
from pathlib import Path

import manifold3d
import numpy as np
import trimesh
from scipy import ndimage

from cxscale.library.ldraw import MAX_DEPTH, Library

log = logging.getLogger(__name__)

SPECK_SHARE = 0.01     # a piece of inside smaller than this share of the biggest (and than SPECK_POINTS) is dropped
SPECK_POINTS = 64
VOID_POINTS = 4096     # a closed void of fewer grid points than this is filled
SMOOTH = 0.7           # the inside is blurred this much (grid steps) before the level set, so the surface falls
                       # between grid points rather than half way, and one-point sheets go


class Unoriented(ValueError):
    """The part uses a file that doesn't say which way its faces point (no ``BFC CERTIFY``)."""


def oriented(lib: Library, pid: str) -> np.ndarray | None:
    """The part's triangles (N, 3, 3) in LDU, each wound counter-clockwise seen from the front as BFC says, the
    primitives straight-sided as LDraw draws them; None when the part isn't in the library. Raises
    ``Unoriented`` when some file it uses isn't BFC certified."""
    path = lib.part_path(pid)
    if path is None:
        return None
    out: list[np.ndarray] = []
    _walk(lib, path, np.eye(4), False, out, set(), 0)
    return np.array(out, dtype=np.float64).reshape(-1, 3, 3)


def _walk(lib: Library, path: Path, xf: np.ndarray, invert: bool, out: list[np.ndarray], seen: set, depth: int
          ) -> None:
    if depth > MAX_DEPTH:
        return
    try:
        lines = path.read_text(encoding="latin-1").splitlines()
    except OSError:
        return
    certified, ccw, invert_next = False, True, False
    for raw in lines:
        t = raw.split()
        if not t:
            continue
        if t[0] == "0":
            words = [w.upper() for w in t[1:]]
            if words[:1] == ["BFC"]:
                if "NOCERTIFY" in words:
                    certified = False
                elif "CERTIFY" in words:
                    certified = True
                if "CW" in words:
                    ccw = False
                elif "CCW" in words:
                    ccw = True
                if "INVERTNEXT" in words:
                    invert_next = True
            continue
        if t[0] == "1" and len(t) >= 15:
            v = [float(x) for x in t[2:14]]
            sub = np.array([[v[3], v[4], v[5], v[0]], [v[6], v[7], v[8], v[1]], [v[9], v[10], v[11], v[2]],
                            [0.0, 0.0, 0.0, 1.0]])
            flip = invert ^ invert_next ^ bool(np.linalg.det(sub[:3, :3]) < 0)
            invert_next = False
            p = lib.resolve_sub(" ".join(t[14:]))
            if p is None or lib._is_sticker(p):
                continue
            m = xf @ sub
            key = (p, tuple(np.round(m.ravel(), 4)))
            if key in seen:
                continue
            seen.add(key)
            _walk(lib, p, m, flip, out, seen, depth + 1)
            continue
        n = {"3": 3, "4": 4}.get(t[0])
        if n and len(t) >= 2 + 3 * n:
            if not certified:
                raise Unoriented(f"{path.name} doesn't say which way its faces point (no BFC CERTIFY)")
            poly = np.array([float(x) for x in t[2:2 + 3 * n]]).reshape(n, 3) @ xf[:3, :3].T + xf[:3, 3]
            if (not ccw) ^ invert:
                poly = poly[::-1]
            out.append(poly[[0, 1, 2]])
            if n == 4:
                out.append(poly[[0, 2, 3]])
            invert_next = False


def turned_like(mesh: trimesh.Trimesh, ref: np.ndarray) -> trimesh.Trimesh:
    """``mesh`` with each face turned to point the way the nearest face of ``ref`` (triangles, the same frame) does,
    and the whole turned out (positive volume)."""
    rm = trimesh.Trimesh(ref.reshape(-1, 3), np.arange(len(ref) * 3).reshape(-1, 3), process=False)
    keep = rm.area_faces > 0
    rm.update_faces(keep)
    _, _, near = trimesh.proximity.closest_point(rm, mesh.triangles_center)
    faces = mesh.faces.copy()
    flip = np.einsum("ij,ij->i", mesh.face_normals, rm.face_normals[near]) < 0
    faces[flip] = faces[flip][:, ::-1]
    out = trimesh.Trimesh(mesh.vertices, faces, process=False)
    if out.volume < 0:
        out.invert()
    return out


def lattice(lo: np.ndarray, hi: np.ndarray, edge: float) -> tuple[np.ndarray, np.ndarray]:
    """manifold3d's level set over ``lo``..``hi`` with ``edge``: (each axis's step, its points along each axis for
    the corner grid). The corners lie at ``lo + a * step`` and the centers half a step on; ``a`` runs from -1 to
    n + 1, one step past the box each way, which covers every point the level set asks for."""
    n = np.floor((hi - lo) / edge).astype(int)
    step = (hi - lo) / n
    return step, n + 3


def _winding(mesh: trimesh.Trimesh, axes: list[np.ndarray]) -> np.ndarray:
    """The winding number at each point of the grid ``axes`` (x, y, z), counted along each axis: (3, nx, ny, nz)."""
    shape = tuple(len(a) for a in axes)
    normals = mesh.face_normals
    out = np.zeros((3, *shape), dtype=np.int16)
    for ax in range(3):
        o1, o2 = [a for a in range(3) if a != ax]
        a1, a2 = np.meshgrid(axes[o1], axes[o2], indexing="ij")
        origins = np.zeros((a1.size, 3))
        origins[:, o1], origins[:, o2] = a1.ravel(), a2.ravel()
        start = axes[ax][0] - (axes[ax][1] - axes[ax][0])
        origins[:, ax] = start
        d = np.zeros(3)
        d[ax] = 1.0
        locs, ray, tri = mesh.ray.intersects_location(origins, np.tile(d, (len(origins), 1)), multiple_hits=True)
        # the first grid point past each crossing
        idx = np.searchsorted(axes[ax], locs[:, ax], side="right")
        keep = idx < shape[ax]
        w = np.zeros((a1.size, shape[ax]), dtype=np.int16)
        np.add.at(w, (ray[keep], idx[keep]), -np.sign(normals[tri[keep], ax]).astype(np.int16))
        w = np.cumsum(w, axis=1, dtype=np.int16).reshape(shape[o1], shape[o2], shape[ax])
        out[ax] = np.moveaxis(w, 2, ax)
    return out


def _inside(mesh: trimesh.Trimesh, axes: list[np.ndarray]) -> np.ndarray:
    """Which points of the grid ``axes`` are inside: winding number at least one along two of the three axes."""
    inside = (_winding(mesh, axes) >= 1).sum(axis=0) >= 2
    lab, k = ndimage.label(inside)
    if k:
        sizes = np.bincount(lab.ravel())[1:]
        keep = np.flatnonzero(sizes >= max(SPECK_POINTS, SPECK_SHARE * sizes.max())) + 1
        inside = np.isin(lab, keep)
    lab, k = ndimage.label(~inside)
    if k:
        sizes = np.bincount(lab.ravel())
        faces = [lab[0], lab[-1], lab[:, 0], lab[:, -1], lab[:, :, 0], lab[:, :, -1]]
        border = set(np.unique(np.concatenate([f.ravel() for f in faces])).tolist())
        voids = [i for i in range(1, k + 1) if i not in border and sizes[i] < VOID_POINTS]
        inside |= np.isin(lab, voids)
    return inside


def winding_solid(mesh: trimesh.Trimesh, step: float) -> trimesh.Trimesh | None:
    """The solid ``mesh`` (faces pointing out, as ``turned_like`` leaves them) bounds, by winding number, on a
    lattice of about ``step``: closed and manifold, or None when nothing is inside."""
    lo = mesh.bounds[0] - 2 * step
    hi = mesh.bounds[1] + 2 * step
    # off LDraw's round coordinates, so no grid line runs along a face or an edge
    lo = lo + np.array([0.1234, 0.2345, 0.3456]) * step
    steps, counts = lattice(lo, hi, step)
    corners = [lo[i] + steps[i] * (np.arange(counts[i]) - 1) for i in range(3)]
    centers = [c + steps[i] / 2 for i, c in enumerate(corners)]
    fields = []
    for axes in (corners, centers):
        inside = _inside(mesh, axes)
        fields.append(ndimage.gaussian_filter(inside.astype(np.float32), SMOOTH) - 0.5)
    if not any((f > 0).any() for f in fields):
        return None
    nx, ny, nz = (int(c) for c in counts)
    values = np.concatenate([f.ravel() for f in fields]).astype(float).tolist()
    half = nx * ny * nz
    x0, y0, z0 = (float(v) for v in lo)
    ix, iy, iz = (1.0 / float(s) for s in steps)

    def sdf(x: float, y: float, z: float) -> float:
        u, v, w = (x - x0) * ix + 1.0, (y - y0) * iy + 1.0, (z - z0) * iz + 1.0
        ru = round(u)
        if abs(u - ru) < 0.25:              # a corner
            a, b, c, base = ru, round(v), round(w), 0
        else:                               # a center
            a, b, c, base = int(u), int(v), int(w), half
        if not (0 <= a < nx and 0 <= b < ny and 0 <= c < nz):
            return -0.5
        return values[base + (a * ny + b) * nz + c]

    solid = manifold3d.Manifold.level_set(sdf, [*lo, *hi], step)
    if solid.is_empty():
        return None
    out = solid.to_mesh64()
    return trimesh.Trimesh(np.asarray(out.vert_properties)[:, :3], np.asarray(out.tri_verts, dtype=np.int64),
                           process=False)
