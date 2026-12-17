"""Closing LDraw's surface into a solid without Blender, and mending the solid Blender makes.

LDraw draws a part as faces that touch, overlap and leave gaps where one primitive meets another. These steps
turn that into one closed solid where they can (``exact_solid``: cracks stitched, flat, bent and folded holes
capped, the tubes under bricks and slopes closed with rings and strips), mend what Blender's remesh leaves open
(``mend_solid``), and split a closed solid's long edges so a printed pattern can be painted on it
(``for_paint``). ``build`` runs them; each returns the mesh unchanged, or None, when it can't do its job.
"""

from __future__ import annotations

import math
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import manifold3d
import numpy as np
import shapely
import trimesh
from scipy.spatial import cKDTree

from cxscale.library.geometry import fix_winding, solid_of
from cxscale.library.overlaps import resolve_overlaps

MEND_RINGS = 8         # ``mend_solid``: most rings of faces taken out around a crack in Blender's output ...
MEND_REACH = 12        # ... and the widest hole (in voxels) that is then patched
PAINT_SPLIT_MM = 16.0  # a closed solid with a printed pattern and longer edges than this ...
PAINT_EDGE_MM = 6.0    # ... has them split to about this (``for_paint``)
STITCH_LDU = 0.0025    # an open corner this close to an open edge is on it (``stitch_cracks``): just over the rounding's
                       # sag (rounding.SAG_LDU), how far a curve's corner can sit off another drawing of the same curve
FOLD_POINTS = 4000      # ``_folded``: points tried in the solid's box ...
FOLD_SLACK = 0.02       # ... and the share of its volume they may miss it by, beyond their spread
TINY_MM = 0.002        # a face thinner than this, or an edge shorter, is the sliver Blender's tidy dissolves (bl_remesh.py)
BENT_CORNERS = 60      # ``cap_bent_holes``: a hole with more corners than this is left (all it fixed have at most 38) ...
BENT_ANGLE = 0.0141    # ... and faces of its fill closer than this (radians, 0.8 degrees) are one flat piece
RING_FLAT = 0.005      # ``cap_folded_rings``: a rim's corners this share of its size from a plane are on it (the
#                        rounding moves a tube's corners up to 0.45% of its size off the slant it ends against)


def _slivers(mesh: trimesh.Trimesh) -> int:
    """Faces with an edge shorter than ``TINY_MM`` or thinner than that across: the cleanup after Blender drops them."""
    if not len(mesh.faces):
        return 0
    tri = np.asarray(mesh.triangles)
    edges = np.linalg.norm(tri - np.roll(tri, 1, axis=1), axis=2)
    longest = edges.max(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        across = np.where(longest > 0, 2 * np.asarray(mesh.area_faces) / longest, 0.0)
    return int(((edges.min(axis=1) < TINY_MM) | (across < TINY_MM)).sum())


def _flipped(mesh: trimesh.Trimesh, rounds: int = 20) -> trimesh.Trimesh:
    """``mesh`` with its slivers that have no short edge (a corner almost on the far side) flipped away: the long
    side is flipped with the face beyond it whenever that makes the thinner of the two faces less thin, a few rounds
    over, so a fan of long faces works itself out. The join of a part's shells leaves such slivers where a round stud
    meets the brick under it (3067a, 2465 with curves rounded to 0.002 LDU), and LDraw's own surface has faces with
    three corners in a line where a rounded arc meets a straight side (18605); one is enough to refuse the part.
    The shape is the same; a flip that would fold a face over is not made. A flat patch whose sliver no flip takes
    away is triangulated afresh (``_refilled``)."""
    faces = np.asarray(mesh.faces).copy()
    verts = np.asarray(mesh.vertices)

    def across(tri: np.ndarray) -> float:
        p = verts[tri]
        longest = float(np.linalg.norm(p - np.roll(p, 1, axis=0), axis=1).max())
        return float(np.linalg.norm(np.cross(p[1] - p[0], p[2] - p[0]))) / longest if longest > 0 else 0.0

    def normal(tri: np.ndarray) -> np.ndarray:
        p = verts[tri]
        return np.cross(p[1] - p[0], p[2] - p[0])

    for _ in range(rounds):
        tri = verts[faces]
        edges = np.linalg.norm(tri - np.roll(tri, 1, axis=1), axis=2)
        area2 = np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
        caps = np.nonzero((edges.min(axis=1) >= TINY_MM) & (area2 / edges.max(axis=1) < TINY_MM))[0]
        if not len(caps):
            break
        owner: dict[tuple[int, int], int] = {}
        for i, (a, b, c) in enumerate(faces):
            owner[(a, b)], owner[(b, c)], owner[(c, a)] = i, i, i
        done: set[int] = set()
        flips = 0
        for i in caps.tolist():
            if i in done:
                continue
            for k in np.argsort(-edges[i])[:2]:    # the long side, or the other long side of a needle
                k = int(k)                          # (side k joins corner k-1 to corner k)
                a, b, c = int(faces[i][k - 1]), int(faces[i][k]), int(faces[i][(k + 1) % 3])
                j = owner.get((b, a))
                if j is None or j in done:
                    continue
                d = next(int(x) for x in faces[j] if x != a and x != b)
                if d == c or (c, d) in owner or (d, c) in owner:    # (the new side is one some face has already)
                    continue
                new = (np.array([c, a, d]), np.array([c, d, b]))
                if min(across(t) for t in new) <= min(across(faces[i]), across(faces[j])):
                    continue
                up = normal(faces[i]) + normal(faces[j])
                if any(normal(t) @ up <= 0 for t in new):
                    continue
                faces[i], faces[j] = new
                done.update((i, j))
                flips += 1
                break
        if not flips:
            break
    return _refilled(trimesh.Trimesh(verts, faces, process=False))


def _thin(verts: np.ndarray, faces: np.ndarray) -> np.ndarray:
    """Which of ``faces`` are slivers (``_slivers``)."""
    tri = verts[faces]
    edges = np.linalg.norm(tri - np.roll(tri, 1, axis=1), axis=2)
    area2 = np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        return (edges.min(axis=1) < TINY_MM) | ~(area2 / edges.max(axis=1) >= TINY_MM)


def _refilled(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """``mesh`` with each flat patch that holds a sliver no flip took away triangulated afresh, over the patch's own
    corners (constrained Delaunay, which keeps its triangles as fat as the outline allows). The join leaves such
    slivers on a flat face where its outline has corners almost in a line (the bottom of 22888, 30182), and flipping
    one only makes another. The patch is the faces around the sliver within ``TINY_MM / 2`` of the plane of the face
    beside it; it is left as it was if its outline isn't one flat polygon (with holes) of the same area, or its new
    triangles still have a sliver."""
    verts = np.asarray(mesh.vertices)
    faces = np.asarray(mesh.faces)
    bad = _thin(verts, faces)
    if not bad.any():
        return mesh
    tri = verts[faces]
    normals = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])        # twice the area, facing out
    beside: dict[int, list[int]] = {}
    for a, b in mesh.face_adjacency.tolist():
        beside.setdefault(a, []).append(b)
        beside.setdefault(b, []).append(a)
    done = np.zeros(len(faces), bool)
    drop, add = [], []
    for sliver in np.flatnonzero(bad):
        near = [k for k in beside.get(int(sliver), []) if not bad[k]]
        if done[sliver] or not near:
            continue
        ref = min(near, key=lambda k: float(np.abs((verts[faces[sliver]] - verts[faces[k][0]]) @ normals[k]).max()
                                             / np.linalg.norm(normals[k])))
        normal = normals[ref] / np.linalg.norm(normals[ref])
        on = (np.abs(tri @ normal - normal @ verts[faces[ref][0]]).max(axis=1) <= TINY_MM / 2) & (bad | (normals @ normal > 0))
        if not on[sliver]:
            continue
        patch, todo = [int(sliver)], [int(sliver)]
        seen = {int(sliver)}
        while todo:
            for k in beside.get(todo.pop(), []):
                if k not in seen and on[k]:
                    seen.add(k)
                    patch.append(k)
                    todo.append(k)
        done[patch] = True
        new = _patch_faces(verts, faces[patch], normal)
        if new is not None:
            drop.append(patch)
            add.append(new)
    if not add:
        return mesh
    keep = np.ones(len(faces), bool)
    keep[np.concatenate(drop)] = False
    return trimesh.Trimesh(verts, np.vstack([faces[keep], *add]), process=False)


def _patch_faces(verts: np.ndarray, patch: np.ndarray, normal: np.ndarray) -> np.ndarray | None:
    """New faces over the flat patch of faces ``patch`` (facing ``normal``), from its own outline's corners: a
    constrained Delaunay triangulation, or None when its outline isn't one polygon of the patch's area or the new
    faces still have a sliver."""
    sides = np.sort(np.vstack([patch[:, [0, 1]], patch[:, [1, 2]], patch[:, [2, 0]]]), axis=1)
    sides, counts = np.unique(sides, axis=0, return_counts=True)
    nxt: dict[int, list[int]] = {}
    for a, b in sides[counts == 1].tolist():
        nxt.setdefault(a, []).append(b)
        nxt.setdefault(b, []).append(a)
    if not nxt or any(len(v) != 2 for v in nxt.values()):
        return None
    loops, seen = [], set()
    for start in nxt:
        if start in seen:
            continue
        loop, prev, at = [start], -1, start
        while True:
            seen.add(at)
            step = nxt[at][0] if nxt[at][0] != prev else nxt[at][1]
            if step == start:
                break
            loop.append(step)
            prev, at = at, step
        loops.append(loop)
    across = np.cross(normal, np.eye(3)[int(np.argmin(np.abs(normal)))])
    across /= np.linalg.norm(across)
    frame = np.stack([across, np.cross(normal, across)])
    flat = {v: tuple(verts[v] @ frame.T) for loop in loops for v in loop}
    rings = [shapely.LinearRing([flat[v] for v in loop]) for loop in loops]
    edge = int(np.argmax([shapely.Polygon(r).area for r in rings]))
    outline = shapely.Polygon(rings[edge], [r for k, r in enumerate(rings) if k != edge])
    tri = verts[patch]
    area = float(np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1).sum() / 2)
    if not outline.is_valid or abs(outline.area - area) > 1e-5 * max(area, 1.0):
        return None
    corner = {xy: v for v, xy in flat.items()}
    new = []
    for t in shapely.constrained_delaunay_triangles(outline).geoms:
        ids = [corner.get(xy) for xy in list(t.exterior.coords)[:3]]
        if None in ids:
            return None
        if np.cross(verts[ids[1]] - verts[ids[0]], verts[ids[2]] - verts[ids[0]]) @ normal < 0:
            ids.reverse()
        new.append(ids)
    faces = np.asarray(new, np.int64).reshape(-1, 3)
    if not len(faces) or _thin(verts, faces).any():
        return None
    return faces


def stitch_cracks(mesh: trimesh.Trimesh, reach: float, rounds: int = 8) -> trimesh.Trimesh:
    """``mesh`` with its cracks stitched: each open edge is split at the open corners lying on it (within
    ``reach``), so the faces on both sides of a crack share their corners and meet. No corner moves.

    LDraw draws a part from primitives that meet along a line but are not always cut into the same corners there:
    one long edge against several short ones, or a stud's circle against the circle of the hole in the face under
    it, each with its own corners. Those are cracks, not holes: they have no area, and a cap can't close them."""
    verts = np.asarray(mesh.vertices, float)
    faces = np.asarray(mesh.faces, np.int64)
    for _ in range(rounds):
        half = np.stack([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]], axis=1).reshape(-1, 2)
        _, inverse, counts = np.unique(np.sort(half, axis=1), axis=0, return_inverse=True, return_counts=True)
        loose = np.flatnonzero(counts[inverse.reshape(-1)] == 1)
        if not len(loose):
            break
        corners = np.unique(half[loose])
        tree = cKDTree(verts[corners])
        split: dict[int, tuple[int, list[int]]] = {}       # face -> (its edge, the corners on it in order)
        for h in loose.tolist():
            if h // 3 in split:
                continue                        # one edge of a face a round
            a, b = half[h]
            pa, d = verts[a], verts[b] - verts[a]
            length = float(np.linalg.norm(d))
            if length <= reach:
                continue
            near = corners[tree.query_ball_point(pa + d / 2, length / 2 + reach)]
            near = near[(near != a) & (near != b)]
            if not len(near):
                continue
            t = (verts[near] - pa) @ d / length ** 2
            off = np.linalg.norm(verts[near] - pa - np.outer(t, d), axis=1)
            on = (t > 1e-9) & (t < 1 - 1e-9) & (off <= reach)
            if on.any():
                split[h // 3] = (h % 3, near[on][np.argsort(t[on])].tolist())
        if not split:
            break
        keep = np.ones(len(faces), bool)
        added = []
        for f, (k, on) in split.items():
            a, b, c = faces[f][k], faces[f][(k + 1) % 3], faces[f][(k + 2) % 3]
            chain = [a, *on, b]
            added += [[chain[i], chain[i + 1], c] for i in range(len(chain) - 1)]
            keep[f] = False
        faces = np.vstack([faces[keep], np.asarray(added, np.int64)])
    return trimesh.Trimesh(verts, faces, process=False)


def cap_flat_holes(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """``mesh`` with every hole whose rim is a flat, simple loop filled with a flat cap (the rim's own corners,
    no new ones). LDraw leaves some ends open on purpose: a hose segment's end (759) is a bare circle, to be
    joined to the next segment; a tube under a brick (``stud4``) ends open against the ceiling, its outer and inner
    circle one inside the other, and gets a ring; one rim with several of its piece inside it gets a face with those
    holes. A rim that is not flat (a crack between primitives) is left open."""
    loops = _rims(mesh)
    if not loops:
        return mesh
    verts = np.asarray(mesh.vertices)
    found: list[tuple[list[int], np.ndarray, np.ndarray, shapely.Polygon]] = []   # (loop, center, frame, outline)
    for loop in loops:
        pts = verts[loop]
        center = pts.mean(axis=0)
        frame = np.linalg.svd(pts - center)[2]
        if len(loop) < 3 or np.abs((pts - center) @ frame[2]).max() > TINY_MM / 2:
            continue
        outline = shapely.Polygon((pts - center) @ frame[:2].T)
        if outline.is_valid and outline.area >= TINY_MM:
            found.append((loop, center, frame, outline))
    # rims in one plane that overlap: two of one piece, one inside the other with a gap, are a tube's open end and
    # get a ring; any other overlap is the two ends of a crack (a hole's wall that misses the face around it), and
    # capping both would fill the hole, so none is
    overlaps: dict[int, list[int]] = {}
    for i, (_, ci, fi, oi) in enumerate(found):
        for j in range(i + 1, len(found)):
            _, cj, fj, oj = found[j]
            if abs(abs(fi[2] @ fj[2]) - 1) > 1e-6 or abs((cj - ci) @ fi[2]) > TINY_MM:
                continue
            other = _in_frame(oj, cj, fj, ci, fi)
            if other.is_valid and oi.intersection(other).area > TINY_MM:
                overlaps.setdefault(i, []).append(j)
                overlaps.setdefault(j, []).append(i)
    piece = _pieces(mesh) if overlaps else None
    caps = []
    for i, (loop, center, frame, outline) in enumerate(found):
        near = overlaps.get(i, [])
        if not near:
            flat2, ids = np.asarray(outline.exterior.coords)[:-1], np.asarray(loop, np.int64)
            if not outline.exterior.is_ccw:     # manifold3d takes the outline counter-clockwise
                flat2, ids = flat2[::-1], ids[::-1]
            tri = np.asarray(manifold3d.triangulate([np.ascontiguousarray(flat2)]), np.int64)
            if len(tri) and abs(_area2(flat2, tri) - outline.area) <= 1e-6 * max(outline.area, 1.0):
                caps.append(ids[tri])
        elif len(near) == 1 and len(overlaps[near[0]]) == 1 and near[0] > i:
            ring = _ring(loop, outline, found[near[0]], center, frame, piece)
            if ring is not None:
                caps.append(ring)
        elif len(near) > 1 and all(overlaps[j] == [i] for j in near) and piece is not None and all(
                piece[found[j][0][0]] == piece[loop[0]] for j in near):
            # one rim round several of its piece's, each overlapping only it: a flat face with holes in it (the
            # underside of 4202 around its tubes, all ending against one ceiling); ``_flat_faces`` checks the
            # holes are inside it and apart
            face = _flat_faces(verts, [np.asarray(loop, np.int64), *(np.asarray(found[j][0], np.int64) for j in near)],
                               frame[2])
            if face is not None:
                caps.append(face)
    if not caps:
        return mesh
    return trimesh.Trimesh(verts, np.vstack([np.asarray(mesh.faces), *caps]), process=False)


def _in_frame(outline: shapely.Polygon, center: np.ndarray, frame: np.ndarray, to_center: np.ndarray,
              to_frame: np.ndarray) -> shapely.Polygon:
    """A flat rim's ``outline`` (in its own ``frame`` about ``center``) in another rim's frame, corner for corner.

    Only the corners are mapped, not the ring's closing copy of the first: a matrix library may round that copy
    differently from the first corner (macOS's Accelerate did, by 2e-17), and the ring then closes on a hair-thin
    spike that makes the outline invalid, so two overlapping rims looked apart and both were capped."""
    corners = np.asarray(outline.exterior.coords)[:-1]
    return shapely.Polygon((corners @ frame[:2] + center - to_center) @ to_frame[:2].T)


def _pieces(mesh: trimesh.Trimesh) -> np.ndarray:
    """Which connected piece each corner of ``mesh`` is in."""
    return trimesh.graph.connected_component_labels(mesh.edges_unique, node_count=len(mesh.vertices))


def _ring(loop: list[int], outline: shapely.Polygon, other: tuple[list[int], np.ndarray, np.ndarray, shapely.Polygon],
          center: np.ndarray, frame: np.ndarray, piece: np.ndarray | None) -> np.ndarray | None:
    """The faces of a flat ring between two rims of one piece, one inside the other with a gap between them (both
    rims' own corners, no new ones), or None when they are not that."""
    loop2, c2, f2, o2 = other
    if piece is None or piece[loop[0]] != piece[loop2[0]]:
        return None
    rims = [(np.asarray(loop, np.int64), outline), (np.asarray(loop2, np.int64), _in_frame(o2, c2, f2, center, frame))]
    if not rims[1][1].is_valid:
        return None
    if rims[0][1].area < rims[1][1].area:
        rims.reverse()
    (outer, po), (inner, pi) = rims
    if not po.contains(pi) or po.exterior.distance(pi.exterior) <= TINY_MM:
        return None
    flat_o, flat_i = np.asarray(po.exterior.coords)[:-1], np.asarray(pi.exterior.coords)[:-1]
    if not po.exterior.is_ccw:                  # manifold3d: the outer loop counter-clockwise, a hole's clockwise
        outer, flat_o = outer[::-1], flat_o[::-1]
    if pi.exterior.is_ccw:
        inner, flat_i = inner[::-1], flat_i[::-1]
    flat2 = np.vstack([flat_o, flat_i])
    tri = np.asarray(manifold3d.triangulate([np.ascontiguousarray(flat_o), np.ascontiguousarray(flat_i)]), np.int64)
    area = po.area - pi.area
    if not len(tri) or abs(_area2(flat2, tri) - area) > 1e-6 * max(area, 1.0):
        return None
    return np.concatenate([outer, inner])[tri]


def _rims(mesh: trimesh.Trimesh) -> list[list[int]] | None:
    """The holes of ``mesh``, each as its loop of corners. None when an edge has more than two faces or a rim is not
    one simple loop; [] when it has no hole. Holes that touch at a corner are told apart there (``_touching_rims``)."""
    edges, counts = np.unique(mesh.edges_sorted, axis=0, return_counts=True)
    if (counts > 2).any():
        return None
    open_edges = edges[counts == 1]
    if (np.bincount(open_edges.ravel(), minlength=len(mesh.vertices)) > 2).any():
        return _touching_rims(mesh)
    nxt: dict[int, list[int]] = {}
    for a, b in open_edges.tolist():
        nxt.setdefault(a, []).append(b)
        nxt.setdefault(b, []).append(a)
    loops = []
    seen: set[int] = set()
    for start in nxt:
        if start in seen:
            continue
        loop, prev, at = [start], -1, start
        while True:
            seen.add(at)
            step = nxt[at][0] if nxt[at][0] != prev else nxt[at][1]
            if step == start:
                break
            loop.append(step)
            prev, at = at, step
        loops.append(loop)
    return loops


def _touching_rims(mesh: trimesh.Trimesh) -> list[list[int]] | None:
    """The holes of ``mesh`` where some touch at a corner, each as its loop of corners, or None when they can't be
    told apart. With the faces wound alike, each hole runs against its faces' winding; at a corner two holes touch,
    the faces around it are two fans, and a hole that comes in along one fan's edge goes on along the other's."""
    wound = trimesh.Trimesh(mesh.vertices, mesh.faces, process=False)
    fix_winding(wound)
    if not wound.is_winding_consistent:
        return None
    faces = np.asarray(wound.faces)
    half = np.stack([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]], axis=1).reshape(-1, 2)
    _, inverse, counts = np.unique(np.sort(half, axis=1), axis=0, return_inverse=True, return_counts=True)
    loose = np.flatnonzero(counts[inverse.reshape(-1)] == 1)
    ways: dict[int, list[tuple[int, int]]] = {}         # corner -> (next corner, face) along the holes
    for h in loose.tolist():
        a, b = half[h]
        ways.setdefault(int(b), []).append((int(a), h // 3))
    fan: dict[tuple[int, int], int] = {}                # (corner, face) -> its fan, where holes touch
    for v, out in ways.items():
        if len(out) == 2:
            fans = _fans(faces, v)
            if len(set(fans.values())) != 2:
                return None
            fan.update({(v, f): k for f, k in fans.items()})
        elif len(out) != 1:
            return None
    used: set[tuple[int, int]] = set()
    loops = []
    for v0, out0 in ways.items():
        for w0, f0 in out0:
            if (v0, w0) in used:
                continue
            loop, at = [v0], v0
            step = (w0, f0)
            while True:
                used.add((at, step[0]))
                at, face = step
                options = [o for o in ways[at] if (at, o[0]) not in used or (at, o[0]) == (v0, w0)]
                if len(ways[at]) == 2:
                    options = [o for o in ways[at] if fan[(at, o[1])] != fan[(at, face)]]
                if len(options) != 1:
                    return None
                step = options[0]
                if (at, step[0]) == (v0, w0):
                    break
                if (at, step[0]) in used:
                    return None
                loop.append(at)
            loops.append(loop)
    return loops


def _fans(faces: np.ndarray, v: int) -> dict[int, int]:
    """The faces round corner ``v``, each with its fan: faces joined through an edge at ``v`` are one fan."""
    around = np.flatnonzero((faces == v).any(axis=1)).tolist()
    fan = {f: f for f in around}

    def root(f: int) -> int:
        while fan[f] != f:
            fan[f] = fan[fan[f]]
            f = fan[f]
        return f
    first: dict[int, int] = {}
    for f in around:
        for w in faces[f].tolist():
            if w != v:
                if w in first:
                    fan[root(f)] = root(first[w])
                else:
                    first[w] = f
    return {f: root(f) for f in around}


def _cleaned(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """As the clearance step first cleans a solid it loads: corners merged at 1e-3 mm, faces of no area dropped."""
    m = mesh.copy()
    m.merge_vertices(digits_vertex=3)
    m.update_faces(m.nondegenerate_faces())
    m.remove_unreferenced_vertices()
    return m


def _patched(mesh: trimesh.Trimesh, voxel: float) -> trimesh.Trimesh | None:
    """``mesh`` (one shell) with its cracks closed: the faces around each bad edge are taken out, a ring more at a
    time (up to ``MEND_RINGS``), until what is left has only simple holes, each no wider than ``MEND_REACH`` voxels;
    each is filled with a fan from its middle, which must lie within a voxel of the surface that was there."""
    faces = np.asarray(mesh.faces)
    edges, counts = np.unique(mesh.edges_sorted, axis=0, return_counts=True)
    drop = np.isin(faces, np.unique(edges[counts != 2])).any(axis=1)
    for _ in range(MEND_RINGS):
        kept = trimesh.Trimesh(mesh.vertices, faces[~drop], process=False)
        loops = _rims(kept)
        verts = np.asarray(kept.vertices)
        if loops and all(np.ptp(verts[lp], axis=0).max() <= MEND_REACH * voxel for lp in loops):
            middles = np.array([verts[lp].mean(axis=0) for lp in loops])
            if trimesh.proximity.closest_point(mesh, middles)[1].max() > voxel:
                return None
            fans = [np.column_stack([lp, np.roll(lp, -1), np.full(len(lp), len(verts) + i)])
                    for i, lp in enumerate(np.asarray(lp, np.int64) for lp in loops)]
            out = trimesh.Trimesh(np.vstack([verts, middles]), np.vstack([kept.faces, *fans]), process=False)
            out.remove_unreferenced_vertices()
            fix_winding(out)
            if out.is_watertight and out.is_winding_consistent and _cleaned(out).is_watertight:
                if out.volume < 0:
                    out.invert()
                return out
        drop |= np.isin(faces, np.unique(faces[drop])).any(axis=1)
    return None


def _debris(shell: trimesh.Trimesh, voxel: float) -> bool:
    """Is this shell of Blender's output debris? Less than 16 square voxels of surface, a closed one of less than 8
    cubic voxels, or one thinner than half a voxel, however many faces it has: a voxel remesh makes nothing that
    thin itself (47325 at 2x came out with an open flat sheet of 217 faces lying on its side face)."""
    return _tiny(shell, voxel) or _thickness(shell) < voxel / 2


def _tiny(shell: trimesh.Trimesh, voxel: float) -> bool:
    return bool(shell.area < 16 * voxel ** 2 or (shell.is_watertight and abs(shell.volume) < 8 * voxel ** 3))


def _thickness(shell: trimesh.Trimesh) -> float:
    """How thick a shell is across its flattest direction (its corners' least principal axis). Trimesh's oriented
    box fails on a shell that is perfectly flat, which is just the shell this is asked about most."""
    v = np.asarray(shell.vertices, float)
    v = v - v.mean(axis=0)
    flattest = np.linalg.svd(v, full_matrices=False)[2][-1]
    return float(np.ptp(v @ flattest))


def is_closed_solid(mesh: trimesh.Trimesh) -> bool:
    """Is ``mesh`` closed once cleaned as the clearance step cleans it (``_cleaned``)? Then ``mend_solid`` leaves it."""
    m = _cleaned(mesh)
    return bool(m.is_watertight or not len(m.faces))


def mend_solid(mesh: trimesh.Trimesh, voxel: float) -> trimesh.Trimesh | None:
    """A closed solid from Blender's output for a part it could not close, or None.

    What is left open is mostly debris: loose flaps of one to three faces, and pairs of faces back to back
    (closed, but of no volume), which the decimate and tidy leave touching the solid, so its edges there have four
    faces (18895p02, 459b at 4x); and now and then a slit a few voxels long (47224c01-f1, 58846 at 4x). The debris
    is dropped (``_debris``), each slit is patched (``_patched``), and the shells are joined (``closed_solid``). The surface moves by less than a voxel.
    A big thin sheet that reaches more than ``MEND_REACH`` voxels past the rest is not debris but part of the part
    that came out paper thin: the part is then left open, so it is reported, rather than closed short."""
    m = _cleaned(mesh)
    if m.is_watertight or not len(m.faces):
        return None
    shells, sheets = [], []
    for body in m.split(only_watertight=False, repair=False):
        if _debris(body, voxel):
            if not _tiny(body, voxel) and len(body.faces) > 64:
                sheets.append(body)     # a big thin sheet: dropped only if it lies on the rest (below)
            continue
        patched = body if body.is_watertight else _patched(body, voxel)
        if patched is None:
            return None
        shells.append(patched)
    if not shells:
        return None
    whole = trimesh.Trimesh(*_stacked(shells), process=False)
    reach = MEND_REACH * voxel
    if any((sheet.bounds[0] < whole.bounds[0] - reach).any() or (sheet.bounds[1] > whole.bounds[1] + reach).any()
           for sheet in sheets):
        return None     # a big thin sheet reaching past the rest: part of the part, drawn paper thin (47325 at 2x)
    joined = closed_solid(whole)
    if joined is not None:
        return joined
    return whole if _cleaned(whole).is_watertight and whole.volume > 0 else None


def _stacked(meshes: list[trimesh.Trimesh]) -> tuple[np.ndarray, np.ndarray]:
    """The corners and faces of several meshes as one."""
    starts = np.cumsum([0] + [len(m.vertices) for m in meshes[:-1]])
    return (np.vstack([m.vertices for m in meshes]),
            np.vstack([np.asarray(m.faces) + s for m, s in zip(meshes, starts, strict=True)]))


def _manifold(mesh: trimesh.Trimesh) -> manifold3d.Manifold:
    # copies: manifold3d takes only writable, C-ordered arrays, and trimesh's cached ones are read-only
    return solid_of(manifold3d.Mesh64(vert_properties=np.array(mesh.vertices, np.float64, order="C"),
                                      tri_verts=np.array(mesh.faces, np.uint64, order="C")))


def _trimesh(solid: manifold3d.Manifold) -> trimesh.Trimesh:
    out = solid.to_mesh64()
    return trimesh.Trimesh(np.asarray(out.vert_properties)[:, :3], np.asarray(out.tri_verts, np.int64), process=False)


def cap_bent_holes(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """``mesh`` with each hole whose rim is not flat filled with the least surface that spans it, when that is one or
    two flat pieces (a fold between them); else ``mesh`` itself. For holes ``cap_flat_holes`` leaves: LDraw leaves
    a patch out here and there, mostly where two walls stop short of the corner they should meet in (the inside
    corner of 2357), or where a floor and a wall each stop short of their fold (1748). The least surface over such a
    rim is that patch. A hole that would need more pieces than two (a curved patch, or one the least surface gets
    wrong) is left, and the part goes to the remesh: on the 78 parts left open by bent holes, fills of up to two
    pieces came out within 0.03% of the remesh's volume, and every fill more than 1% off it had more pieces."""
    loops = _rims(mesh)
    if not loops:
        return mesh
    verts = np.asarray(mesh.vertices)
    caps = []
    for loop in loops:
        pts = verts[loop]
        center = pts.mean(axis=0)
        normal = np.linalg.svd(pts - center)[2][2]
        if len(loop) > BENT_CORNERS or np.abs((pts - center) @ normal).max() <= TINY_MM / 2:
            return mesh                 # too many corners, or flat: a hole ``cap_flat_holes`` chose not to cap
        tri = _least_surface(pts)
        if _flat_pieces(pts, tri) > 2:
            return mesh
        caps.append(np.asarray(loop, np.int64)[tri])
    return trimesh.Trimesh(verts, np.vstack([np.asarray(mesh.faces), *caps]), process=False)


def cap_folded_rings(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """``mesh`` with its holes closed in pairs: two rims of one piece, one inside the other, on one plane or on two
    that meet in a fold, joined by a ring that is flat on each plane (the rims' own corners, no new ones); else
    ``mesh`` itself, when any hole is not one of such a pair. A tube under a slope (3039, 3297) ends open against a
    folded ceiling: its rim runs over the flat part under the top and up the slant. The rounding also moves the
    corners of a round rim off a slant by a little more than ``cap_flat_holes`` allows, so a rim is on a plane
    within ``RING_FLAT`` of its size."""
    return _cap_pairs(mesh, _folded_ring)


def cap_curved_rings(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """``mesh`` with its holes closed in pairs like ``cap_folded_rings``, but each pair joined by a strip of
    triangles from rim to rim (``_strip``), for a tube that ends against a curved ceiling (the curved slopes 13548,
    3045): no plane holds its rims, and the strip stands in for the ceiling between them."""
    return _cap_pairs(mesh, _strip)


def _cap_pairs(mesh: trimesh.Trimesh,
               join: Callable[[np.ndarray, np.ndarray, np.ndarray], np.ndarray | None]) -> trimesh.Trimesh:
    """``mesh`` with every hole closed by ``join`` (corners, outer rim, inner rim -> faces, or None) with the rim
    inside it or around it, of the same piece; else ``mesh`` itself."""
    loops = _rims(mesh)
    if not loops:
        return mesh
    verts = np.asarray(mesh.vertices)
    piece = _pieces(mesh)
    lo = [verts[loop].min(axis=0) for loop in loops]
    hi = [verts[loop].max(axis=0) for loop in loops]
    caps, used = [], set()
    for i, outer in enumerate(loops):
        for j, inner in enumerate(loops):
            if i in used or j in used or i == j or piece[outer[0]] != piece[inner[0]]:
                continue
            if (lo[i] <= lo[j]).all() and (hi[j] <= hi[i]).all() and np.ptp(verts[outer], axis=0).max() > np.ptp(
                    verts[inner], axis=0).max():
                faces = join(verts, np.asarray(outer, np.int64), np.asarray(inner, np.int64))
                if faces is not None:
                    caps.append(faces)
                    used |= {i, j}
    if len(used) < len(loops):
        return mesh
    return trimesh.Trimesh(verts, np.vstack([np.asarray(mesh.faces), *caps]), process=False)


def _strip(verts: np.ndarray, outer: np.ndarray, inner: np.ndarray) -> np.ndarray:
    """The faces of a strip between rims ``outer`` and ``inner`` (one inside the other): both turned the same way
    around their mean plane, the inner one starting at the corner nearest the outer one's first, then a triangle at a
    time onto whichever rim's next corner gives the shorter new side."""
    normal = np.linalg.svd(verts[outer] - verts[outer].mean(axis=0))[2][2]
    center = verts[inner].mean(axis=0)

    def turned(loop: np.ndarray) -> np.ndarray:
        rel = verts[loop] - center
        return loop if float((np.cross(rel, np.roll(rel, -1, axis=0)) @ normal).sum()) > 0 else loop[::-1]

    o, i = turned(outer), turned(inner)
    i = np.roll(i, -int(np.argmin(np.linalg.norm(verts[i] - verts[o[0]], axis=1))))
    a = b = 0
    faces = []
    while a < len(o) or b < len(i):
        here_o, next_o = o[a % len(o)], o[(a + 1) % len(o)]
        here_i, next_i = i[b % len(i)], i[(b + 1) % len(i)]
        if b >= len(i) or (a < len(o) and np.linalg.norm(verts[next_o] - verts[here_i])
                            <= np.linalg.norm(verts[here_o] - verts[next_i])):
            faces.append((here_o, next_o, here_i))
            a += 1
        else:
            faces.append((here_o, next_i, here_i))
            b += 1
    return np.asarray(faces, np.int64)


def _folded_ring(verts: np.ndarray, outer: np.ndarray, inner: np.ndarray) -> np.ndarray | None:
    """The faces of a ring between rims ``outer`` and ``inner`` (one inside the other) lying on one plane or two,
    flat on each, or None when they don't lie so. On two planes each plane's run of the outer rim and of the inner
    one make one outline, closed across the fold by the corners where each rim crosses it."""
    both = verts[np.concatenate([outer, inner])]
    tol = max(TINY_MM / 2, RING_FLAT * float(np.ptp(verts[outer], axis=0).max()))
    planes = _planes(verts[outer], tol)
    if planes is None or not np.any([np.abs(both @ n - d) <= tol for n, d in planes], axis=0).all():
        return None
    if len(planes) == 1:
        return _flat_faces(verts, [outer, inner], planes[0][0])
    faces = []
    for normal, offset in planes:
        run_o = _run(outer, np.abs(verts[outer] @ normal - offset) <= tol)
        run_i = _run(inner, np.abs(verts[inner] @ normal - offset) <= tol)
        if run_o is None or run_i is None or len(run_o) < 2 or len(run_i) < 2:
            return None
        if np.linalg.norm(verts[run_o[-1]] - verts[run_i[-1]]) < np.linalg.norm(verts[run_o[-1]] - verts[run_i[0]]):
            run_i = run_i[::-1]         # the outer run's last corner goes on to the inner run's end nearest it
        part = _flat_faces(verts, [np.concatenate([run_o, run_i])], normal)
        if part is None:
            return None
        faces.append(part)
    return np.vstack(faces)


def _planes(pts: np.ndarray, tol: float) -> list[tuple[np.ndarray, float]] | None:
    """One or two planes (normal, offset) that every corner of the loop ``pts`` is within ``tol`` of, or None. The
    planes are fitted to short runs of the loop, refitted to all the corners on them, and the fewest are kept that
    cover every corner, those with the most corners first."""
    n = len(pts)
    width = max(4, n // 8)
    found = []
    for start in range(0, n, max(1, width // 2)):
        normal, offset = _fit(pts[np.arange(start, start + width) % n])
        if np.abs(pts @ normal - offset)[np.arange(start, start + width) % n].max() > tol:
            continue
        on = np.abs(pts @ normal - offset) <= tol
        if on.sum() >= 3:
            normal, offset = _fit(pts[on])
            on = np.abs(pts @ normal - offset) <= tol
            found.append((normal, offset, on))
    kept: list[tuple[np.ndarray, float]] = []
    covered = np.zeros(n, bool)
    while found and not covered.all() and len(kept) < 2:
        normal, offset, on = max(found, key=lambda f: int((f[2] & ~covered).sum()))
        if not (on & ~covered).any():
            break
        kept.append((normal, offset))
        covered |= on
    return kept if kept and covered.all() else None


def _fit(pts: np.ndarray) -> tuple[np.ndarray, float]:
    """The plane (normal, offset) nearest the points ``pts``."""
    center = pts.mean(axis=0)
    normal = np.linalg.svd(pts - center)[2][2]
    return normal, float(normal @ center)


def _run(loop: np.ndarray, on: np.ndarray) -> np.ndarray | None:
    """The corners of ``loop`` flagged ``on`` as one run along it (going around its end), or None when they are all
    of it or more than one run."""
    if on.all() or not on.any():
        return None
    off = np.flatnonzero(~on)
    rolled = np.roll(np.arange(len(loop)), -int(off[0]))       # starts at a corner off the plane
    flags = on[rolled]
    starts = np.flatnonzero(flags[1:] & ~flags[:-1]) + 1
    if len(starts) != 1:
        return None
    stop = starts[0] + int(np.argmin(flags[starts[0]:])) if not flags[starts[0]:].all() else len(flags)
    return np.asarray(loop)[rolled[starts[0]:stop]]


def _flat_faces(verts: np.ndarray, loops: list[np.ndarray], normal: np.ndarray) -> np.ndarray | None:
    """The faces over the flat outline whose edge is the first of ``loops`` and whose holes are the rest, seen
    across ``normal``, from their own corners; None when they don't make one."""
    axis = np.eye(3)[int(np.argmin(np.abs(normal)))]
    across = np.cross(normal, axis)
    across /= np.linalg.norm(across)
    frame = np.stack([across, np.cross(normal, across)])
    flat = [verts[loop] @ frame.T for loop in loops]
    outline = shapely.Polygon(flat[0], flat[1:])
    if not outline.is_valid or outline.area < TINY_MM:
        return None
    for k, (loop, pts) in enumerate(zip(loops, flat, strict=True)):
        if shapely.LinearRing(pts).is_ccw != (k == 0):     # manifold3d: the edge counter-clockwise, holes clockwise
            loops[k], flat[k] = loop[::-1], pts[::-1]
    tri = np.asarray(manifold3d.triangulate([np.ascontiguousarray(p) for p in flat]), np.int64).reshape(-1, 3)
    if not len(tri) or abs(_area2(np.vstack(flat), tri) - outline.area) > 1e-6 * max(outline.area, 1.0):
        return None
    return np.concatenate(loops)[tri]


def _least_surface(pts: np.ndarray) -> np.ndarray:
    """The triangles (corners of the closed loop ``pts``) of least total area that span the loop: for each run of
    corners i..j, the best corner k to make triangle (i, k, j) with, built up from the shortest runs."""
    n = len(pts)
    best = np.zeros((n, n))
    pick = np.zeros((n, n), np.int64)
    for gap in range(2, n):
        for i in range(n - gap):
            j = i + gap
            k = np.arange(i + 1, j)
            area = np.linalg.norm(np.cross(pts[k] - pts[i], pts[j] - pts[i]), axis=1) / 2
            total = best[i, k] + best[k, j] + area
            b = int(np.argmin(total))
            best[i, j], pick[i, j] = total[b], k[b]
    tri: list[tuple[int, int, int]] = []
    todo = [(0, n - 1)]
    while todo:
        i, j = todo.pop()
        if j - i >= 2:
            m = int(pick[i, j])
            tri.append((i, m, j))
            todo += [(i, m), (m, j)]
    return np.asarray(tri, np.int64)


def _flat_pieces(pts: np.ndarray, tri: np.ndarray) -> int:
    """How many flat pieces the triangles make: their directions, either way around, told apart past ``BENT_ANGLE``."""
    cross = np.cross(pts[tri[:, 1]] - pts[tri[:, 0]], pts[tri[:, 2]] - pts[tri[:, 0]])
    size = np.linalg.norm(cross, axis=1)
    normals = cross[size > TINY_MM * TINY_MM] / size[size > TINY_MM * TINY_MM, None]
    seen: list[np.ndarray] = []
    for n in normals:
        if not any(abs(float(n @ s)) >= math.cos(BENT_ANGLE) for s in seen):
            seen.append(n)
    return len(seen)


def _area2(pts: np.ndarray, tri: np.ndarray) -> float:
    a, b, c = pts[tri[:, 0]], pts[tri[:, 1]], pts[tri[:, 2]]
    u, w = b - a, c - a
    return float(np.abs(u[:, 0] * w[:, 1] - u[:, 1] * w[:, 0]).sum() / 2)


def closed_solid(mesh: trimesh.Trimesh) -> trimesh.Trimesh | None:
    """The solid of a part whose LDraw surface is already closed, or None when it isn't (then it is voxel-remeshed).

    The voxel remesh is right to about half a voxel, so sharp rims come out a little ragged; a part whose shells
    are each closed needs none of it. Every shell (connected piece) must be closed, orientable and free of slivers;
    each is turned to face out, and they are joined with manifold3d, which settles where they overlap (a stud sunk
    into a brick, one primitive inside another). The join must come out a valid closed solid that keeps no sliver
    once its corners are merged the way the clearance step merges them (``PartBuilder._cut``).
    """
    if not len(mesh.faces) or not mesh.is_watertight:      # every edge between exactly two faces
        return None
    shells = []
    for body in mesh.split(only_watertight=False, repair=False):   # (repair would close a shell missing a face)
        if not body.is_watertight:
            return None
        fix_winding(body)        # LDraw's faces are not all wound alike
        if _slivers(body):
            body = _flipped(body)               # (three corners in a line where a rounded arc meets a straight side)
        if not body.is_winding_consistent or _slivers(body):
            return None
        if body.volume < 0:
            body.invert()
        if body.volume <= 0:
            return None
        shells.append(_manifold(body))
    if not shells or any(s.status() != manifold3d.Error.NoError for s in shells):
        return None
    joined = manifold3d.Manifold.batch_boolean(shells, manifold3d.OpType.Add)
    if joined.status() != manifold3d.Error.NoError or joined.is_empty():
        return None
    out = _trimesh(joined)
    if _slivers(out):
        out = _flipped(out)
    tidy = out.copy()
    tidy.merge_vertices(digits_vertex=3)
    if not (out.is_watertight and tidy.is_watertight) or tidy.volume <= 0 or _slivers(tidy):
        return None
    return out


def exact_solid(mesh: trimesh.Trimesh, mm: float, check: bool = False) -> trimesh.Trimesh | None:
    """The closed solid of a part's surface (``mesh``, in mm, at ``mm`` per LDU) without the voxel remesh, or None:
    its cracks stitched, the faces drawn over each other resolved (``overlaps.resolve_overlaps``), its flat holes
    capped (and, failing that, the holes that are not flat filled: ``cap_bent_holes``, or the tubes open against a
    fold or a curve ringed: ``cap_folded_rings``, ``cap_curved_rings``) and its shells joined (``closed_solid``). A
    solid the overlaps step changed or a hole was filled in, or any with ``check``, must also not be folded through
    itself (``_folded``)."""
    reach = STITCH_LDU * mm
    stitched = stitch_cracks(mesh, reach)
    resolved = resolve_overlaps(stitched, reach)
    capped = cap_flat_holes(resolved)
    solid = closed_solid(capped)
    filled = False
    if solid is None:
        bent = cap_bent_holes(capped)
        filled = bent is not capped
        solid = closed_solid(bent) if filled else None
    for close in (cap_folded_rings, cap_curved_rings):
        if solid is None:
            rings = close(capped)
            filled = rings is not capped
            solid = closed_solid(rings) if filled else None
    if solid is not None and (check or filled or resolved is not stitched) and _folded(solid):
        return None
    return solid


def _folded(solid: trimesh.Trimesh) -> bool:
    """Does the solid's surface pass through itself? Then its volume (from the faces' winding) and the share of
    points in its box that it holds (by counting crossings) disagree: ``FOLD_POINTS`` points, allowing five times
    their spread and ``FOLD_SLACK`` of the volume. A plate 33291 loaded without the seams closed this way, with a
    quarter of its volume."""
    lo, hi = solid.bounds
    box = float(np.prod(hi - lo))
    if box <= 0:
        return True
    pts = lo + np.random.default_rng(0).random((FOLD_POINTS, 3)) * (hi - lo)
    with _steady_rays():
        share = float(solid.contains(pts).mean())
    spread = box * math.sqrt(max(share * (1 - share), 1 / FOLD_POINTS) / FOLD_POINTS)
    return abs(share * box - float(solid.volume)) > 5 * spread + FOLD_SLACK * abs(float(solid.volume))


@contextmanager
def _steady_rays() -> Iterator[None]:
    """trimesh's ``contains`` tries a point again along a random direction when its two rays disagree, drawn from
    one generator for the whole process, seeded afresh each run: a solid on the edge of ``_folded`` (4032 without
    its seams) was then kept one build and sent to Blender the next. Here the draws come from a generator of their
    own, seeded the same each time."""
    if not hasattr(trimesh.util, "_RANDOM_DEFAULT"):     # (another trimesh: its own way)
        yield
        return
    with _rays_lock:
        was = trimesh.util._RANDOM_DEFAULT
        trimesh.util._RANDOM_DEFAULT = np.random.default_rng(0)
        try:
            yield
        finally:
            trimesh.util._RANDOM_DEFAULT = was


_rays_lock = threading.Lock()


def for_paint(solid: trimesh.Trimesh, max_tris: int) -> trimesh.Trimesh:
    """A closed solid with a printed pattern, its long faces split (it stays the same shape).

    LDraw's own surface has faces right across a part (a sticker's front is two triangles). The paint is fast on
    them now, but a tree cut from a face that size follows the pattern badly: 004490g at 4x paints in 11 s with
    3790 faces and a 2.4 MB paint file, against 5 s with 7606 faces and 0.84 MB when split to edges of
    ``PAINT_EDGE_MM`` (or longer so as to stay near ``max_tris``).
    A solid with no edge over ``PAINT_SPLIT_MM`` is left as it is."""
    if float(solid.edges_unique_length.max()) <= PAINT_SPLIT_MM:
        return solid
    edge = max(PAINT_EDGE_MM, math.sqrt(float(solid.area) / (0.43 * max_tris)))
    fine = _trimesh(_manifold(solid).refine_to_length(edge))
    return fine if fine.is_watertight and not _slivers(fine) else solid
