"""Faces drawn over each other in one plane, resolved so that a part LDraw closes can skip the voxel remesh.

A part's surface can have faces lying on top of each other: the same area drawn twice by two primitives, two
primitives that touch along a plane each with its own face there (an inside wall), a stud standing on a face that
runs on under it, or the slivers the rounding adds where a rounded edge meets a straight one (``rounding.seams``).
Their edges then have three or more faces, and ``solids.closed_solid`` turns the part down.

``resolve_overlaps`` cuts each such plane into cells along every edge drawn in it (the faces' own and the bottoms
of the walls standing on it), and keeps each cell once or not at all, so that every edge ends up between exactly
two faces (or none). LDraw's faces are not all wound alike here, so a face's direction can't tell an inside wall
from a face drawn twice; the count can: a face drawn twice has one wall at its rim, so it is kept once; an inside
wall has walls on both sides, so it goes; a face under a stud goes while the face around the stud stays, as the
part's outer edges need it. That is one equation per edge, mod 2, solved for all cells at once. When the
equations have no solution, or more than one, the mesh is left as it was (and goes to the remesh).
"""

from __future__ import annotations

import manifold3d
import numpy as np
import shapely
import trimesh
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

NORMAL_EPS = 1e-3    # faces whose normals differ by about this (and offsets by the reach) are tried as one plane ...
SPLIT_ROUNDS = 8     # each round splits one edge of each face
SPLIT_PIECE_MM = 0.5  # an edge is searched for corners on it this much at a time
# a part past these is left to the remesh: on the 400 parts surveyed, those the step closes have at most 240
# planes worked on, 1.8 times their faces once cut into cells and 1.06 times that once split; those past them
# took up to minutes and were not closed
MAX_PLANES = 1000
MAX_LINKED_CELLS = 20_000     # cells that hang together, solved at once (a step that grows with their square)
MAX_CELL_GROWTH = 2.5
MAX_SPLIT_GROWTH = 1.5


def resolve_overlaps(mesh: trimesh.Trimesh, reach: float) -> trimesh.Trimesh:
    """``mesh`` with the faces drawn over each other in one plane resolved (see the module), or ``mesh`` itself when
    no edge has more than two faces or the overlaps can't be told apart. Corners closer than ``reach`` on the planes
    worked on are taken as one."""
    verts = np.asarray(mesh.vertices, np.float64)
    faces = np.asarray(mesh.faces, np.int64)
    if not len(faces):
        return mesh
    _, edge_of, counts = _edges(faces)
    bad_face = (counts[edge_of] > 2).any(axis=1)
    if not bad_face.any():
        return mesh
    cross = np.cross(verts[faces[:, 1]] - verts[faces[:, 0]], verts[faces[:, 2]] - verts[faces[:, 0]])
    size = np.linalg.norm(cross, axis=1)
    real = size > reach * reach
    normals = np.zeros_like(cross)
    normals[real] = cross[real] / size[real, None]
    plane = _planes(verts, faces, normals, real, reach)
    seeds = np.unique(plane[bad_face & real])
    if not len(seeds) or len(seeds) > MAX_PLANES:
        return mesh
    order = np.argsort(plane, kind="stable")
    starts = np.searchsorted(plane[order], seeds)
    ends = np.searchsorted(plane[order], seeds, side="right")
    corner_faces = _faces_of_corners(faces, len(verts))
    tree = cKDTree(verts)
    on = np.zeros(len(verts), bool)
    planar = np.zeros(len(verts), bool)
    stays = np.ones(len(faces), bool)
    added: list[np.ndarray] = [verts]
    cell_faces: list[np.ndarray] = []
    cell_ids: list[np.ndarray] = []
    total = len(verts)
    made_faces = 0
    for s, e in zip(starts.tolist(), ends.tolist(), strict=True):
        q = order[s:e]
        made = _plane_cells(verts, faces, q, normals, size, bad_face, corner_faces, tree, on, reach, total, len(cell_ids))
        if made is None:
            return mesh
        if not made[1]:
            continue
        new_pts, tris, ids, gone, flat = made
        stays[gone] = False
        planar[flat] = True
        made_faces += sum(len(t) for t in tris)
        if int(stays.sum()) + made_faces > MAX_CELL_GROWTH * len(faces):
            return mesh
        added.append(new_pts)
        total += len(new_pts)
        cell_faces += tris
        cell_ids += ids
    if not cell_faces:
        return mesh
    all_verts = np.vstack(added)
    tags = np.concatenate([np.full(int(stays.sum()), -1), *cell_ids])
    out = np.vstack([faces[stays], *cell_faces])
    keep = np.zeros(len(all_verts), bool)
    keep[np.flatnonzero(planar)] = True
    keep[len(verts):] = True
    out = _merged(all_verts, out, np.flatnonzero(keep), reach)
    live = _real(out)
    out, tags = out[live], tags[live]
    split = _split(all_verts, out, tags, np.unique(out[tags >= 0]), reach)
    if split is None:
        return mesh
    out, tags = split
    chosen = _choose(out, tags, len(cell_ids))
    if chosen is None:
        return mesh
    kept = out[(tags < 0) | chosen[np.maximum(tags, 0)]]
    if (_edges(kept)[2] > 2).any():
        return mesh
    result = trimesh.Trimesh(all_verts, kept, process=False)
    result.remove_unreferenced_vertices()
    return result


def _edges(faces: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(each edge's two corners, sorted; each face's three edges; how many faces each edge has)."""
    sides = np.sort(np.stack([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]], axis=1).reshape(-1, 2), axis=1)
    key, inverse, counts = np.unique(sides, axis=0, return_inverse=True, return_counts=True)
    return key, inverse.reshape(-1, 3), counts


def _real(faces: np.ndarray) -> np.ndarray:
    return (faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])


def _planes(verts: np.ndarray, faces: np.ndarray, normals: np.ndarray, real: np.ndarray, reach: float) -> np.ndarray:
    """A plane id for each face (-1 for a face of no area): faces whose normals (either way around) and offsets
    agree to within about ``NORMAL_EPS`` and ``reach`` share one."""
    n = normals.copy()
    big = np.argmax(np.abs(n), axis=1)
    n[n[np.arange(len(n)), big] < 0] *= -1
    d = np.einsum("ij,ij->i", n, verts[faces[:, 0]])
    key = np.column_stack([n / NORMAL_EPS, d / reach])
    grid = np.floor(key[real]).astype(np.int64)
    cells, first, inverse = np.unique(grid, axis=0, return_index=True, return_inverse=True)
    # a plane can straddle two grid cells: join cells whose own first faces lie within one step of each other
    pairs = cKDTree(key[real][first]).query_pairs(2.0, output_type="ndarray")
    roots = _groups(len(cells), pairs[:, 0], pairs[:, 1])
    out = np.full(len(faces), -1, np.int64)
    out[real] = roots[inverse.ravel()]
    return out


def _groups(n: int, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """A group id for each of ``n`` items, items ``a[k]`` and ``b[k]`` being in one group."""
    graph = coo_matrix((np.ones(len(a), np.int8), (np.asarray(a, np.int64), np.asarray(b, np.int64))), shape=(n, n))
    return connected_components(graph, directed=False)[1]


def _faces_of_corners(faces: np.ndarray, n: int) -> tuple[np.ndarray, np.ndarray]:
    """For each corner, the faces it is on: (start of each corner's run, the faces in runs)."""
    flat = faces.ravel()
    order = np.argsort(flat, kind="stable")
    return np.searchsorted(flat[order], np.arange(n + 1)), order // 3


def _plane_cells(verts: np.ndarray, faces: np.ndarray, q: np.ndarray, normals: np.ndarray, size: np.ndarray,
                 bad_face: np.ndarray,
                 corner_faces: tuple[np.ndarray, np.ndarray], tree: cKDTree, on: np.ndarray, reach: float,
                 first_new: int, first_cell: int
                 ) -> tuple[np.ndarray, list[np.ndarray], list[np.ndarray], np.ndarray, np.ndarray] | None:
    """The cells of one plane (its faces ``q``) around its faces with too many neighbors: (new corners, each cell's
    triangles, each cell's id per triangle, the faces they replace, the corners on the plane). An empty tuple's
    first item when there is nothing to do; None when a cell can't be triangulated."""
    # ... the one of its largest face, which the others must lie in to within the reach
    big = q[np.argmax(size[q])]
    n = normals[big]
    d = float(verts[faces[big, 0]] @ n)
    q = q[(np.abs(verts[faces[q]] @ n - d) <= reach).all(axis=1)]
    pts = np.unique(faces[q])
    center = (verts[pts].min(axis=0) + verts[pts].max(axis=0)) / 2
    radius = float(np.linalg.norm(verts[pts] - center, axis=1).max()) + reach
    near = np.asarray(tree.query_ball_point(center, radius), np.int64)
    flat = near[np.abs(verts[near] @ n - d) <= reach]
    flat = np.union1d(flat, pts)
    e1 = np.cross(n, [1.0, 0.0, 0.0] if abs(n[0]) < 0.9 else [0.0, 1.0, 0.0])
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(n, e1)
    origin = n * d
    to2 = np.column_stack([e1, e2])

    def flat2(p: np.ndarray) -> np.ndarray:
        return (p - origin) @ to2

    polys = shapely.polygons(flat2(verts[faces[q]].reshape(-1, 3)).reshape(-1, 3, 2))
    # the faces that overlap or touch a face with too many neighbors, and those that touch them, and so on
    roots = _groups(len(q), *shapely.STRtree(polys).query(polys, predicate="intersects"))
    pick = np.isin(roots, roots[bad_face[q]])
    q, polys = q[pick], polys[pick]
    if not len(q):
        return np.zeros((0, 3)), [], [], q, flat
    # the bottoms of other faces standing on the plane cut it too
    on[flat] = True
    starts, runs = corner_faces
    touching = np.unique(np.concatenate([runs[starts[v]:starts[v + 1]] for v in flat.tolist()]))
    touching = np.setdiff1d(touching, q)
    segs = []
    for k in range(3):
        u, w = faces[touching, k], faces[touching, (k + 1) % 3]
        both = on[u] & on[w]
        segs.append(np.column_stack([u[both], w[both]]))
    on[flat] = False
    lines = [shapely.boundary(polys)]
    seg = np.unique(np.sort(np.vstack(segs), axis=1), axis=0)
    if len(seg):
        walls = shapely.linestrings(flat2(verts[seg].reshape(-1, 3)).reshape(-1, 2, 2))
        lo, hi = shapely.total_bounds(polys).reshape(2, 2)
        lines.append(walls[shapely.intersects(walls, shapely.box(*(lo - reach), *(hi + reach)))])
    noded = shapely.union_all(np.concatenate(lines), grid_size=reach)
    cells = shapely.get_parts(shapely.polygonize(shapely.get_parts(noded)))
    if not len(cells):
        return None
    covered = np.bincount(shapely.STRtree(polys).query(shapely.point_on_surface(cells), predicate="within")[0],
                          minlength=len(cells)) > 0
    known = cKDTree(flat2(verts[flat]))
    new_pts: list[np.ndarray] = []
    tris: list[np.ndarray] = []
    ids: list[np.ndarray] = []
    for cell in cells[covered]:
        cell = shapely.geometry.polygon.orient(cell, 1.0)
        rings = [np.asarray(cell.exterior.coords)[:-1]] + [np.asarray(r.coords)[:-1] for r in cell.interiors]
        ring_pts = np.vstack(rings)
        t = np.asarray(manifold3d.triangulate([np.ascontiguousarray(r) for r in rings]), np.int64).reshape(-1, 3)
        u, w = ring_pts[t[:, 1]] - ring_pts[t[:, 0]], ring_pts[t[:, 2]] - ring_pts[t[:, 0]]
        if not len(t) or abs(np.abs(u[:, 0] * w[:, 1] - u[:, 1] * w[:, 0]).sum() / 2 - cell.area) > 1e-6 * max(cell.area, 1.0):
            return None
        dist, at = known.query(ring_pts)
        index = np.empty(len(ring_pts), np.int64)
        old = dist <= reach
        index[old] = flat[at[old]]
        fresh = int((~old).sum())
        index[~old] = first_new + np.arange(fresh)
        first_new += fresh
        new_pts.append(origin + ring_pts[~old] @ to2.T)
        tris.append(index[t])
        ids.append(np.full(len(t), first_cell + len(ids)))
    return (np.vstack(new_pts) if new_pts else np.zeros((0, 3))), tris, ids, q, flat


def _merged(verts: np.ndarray, faces: np.ndarray, which: np.ndarray, reach: float) -> np.ndarray:
    """``faces`` with the corners of ``which`` closer than ``reach`` to each other taken as one."""
    pairs = cKDTree(verts[which]).query_pairs(reach, output_type="ndarray")
    if not len(pairs):
        return faces
    group = _groups(len(which), pairs[:, 0], pairs[:, 1])
    first = np.full(group.max() + 1, len(verts), np.int64)
    np.minimum.at(first, group, which)            # each group's lowest corner stands for it
    parent = np.arange(len(verts))
    parent[which] = first[group]
    return parent[faces]


def _split(verts: np.ndarray, faces: np.ndarray, tags: np.ndarray, corners: np.ndarray, reach: float
           ) -> tuple[np.ndarray, np.ndarray] | None:
    """Every edge between two of ``corners`` split at the ``corners`` lying on it (within ``reach``, and further
    than ``reach`` from its ends) where the faces on its other side meet (a T-junction: an edge runs from one of its
    ends to that corner), so that the cells and the faces around them share their corners. A face keeps its tag in
    its pieces. None when that grows the faces past ``MAX_SPLIT_GROWTH`` times."""
    if not len(corners):
        return faces, tags
    most = MAX_SPLIT_GROWTH * len(faces)
    mark = np.zeros(len(verts), bool)
    mark[corners] = True
    tree = cKDTree(verts[corners])
    big = np.int64(len(verts))
    fresh = np.ones(len(faces), bool)       # faces made last round (all at first): only they can have more to split
    for _ in range(SPLIT_ROUNDS):
        half = np.stack([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]], axis=1).reshape(-1, 2)
        third = faces[:, [2, 0, 1]].ravel()
        look = np.flatnonzero(mark[half[:, 0]] & mark[half[:, 1]] & np.repeat(fresh, 3))
        if not len(look):
            break
        a, b = verts[half[look, 0]], verts[half[look, 1]]
        # a long edge is looked along in pieces, so a ball around it doesn't take in a whole plane's corners
        span = np.linalg.norm(b - a, axis=1)
        # (any corner within half a piece of a piece's middle: the exact test is below)
        pieces = np.maximum(1, np.ceil(span / SPLIT_PIECE_MM)).astype(np.int64)
        owner = np.repeat(np.arange(len(look)), pieces)
        step = (np.arange(len(owner)) - np.repeat(np.cumsum(pieces) - pieces, pieces) + 0.5) / pieces[owner]
        centers = cKDTree(a[owner] + step[:, None] * (b - a)[owner])
        near = centers.sparse_distance_matrix(tree, SPLIT_PIECE_MM / 2 + reach, output_type="ndarray")
        if not len(near):
            break
        both = np.unique(owner[near["i"]] * big + corners[near["j"]])
        which, corner = both // big, both % big
        h = look[which]
        p, o = half[h, 0], half[h, 1]
        ok = (corner != p) & (corner != o) & (corner != third[h])
        h, p, o, corner, which = h[ok], p[ok], o[ok], corner[ok], which[ok]
        d = verts[o] - verts[p]
        t = np.einsum("ij,ij->i", verts[corner] - verts[p], d) / span[which] ** 2
        off = np.linalg.norm(verts[corner] - verts[p] - t[:, None] * d, axis=1)
        ok = (t * span[which] > reach) & ((1 - t) * span[which] > reach) & (off <= reach)
        drawn = np.unique(np.minimum(half[:, 0], half[:, 1]) * big + np.maximum(half[:, 0], half[:, 1]))
        ok &= (np.isin(np.minimum(p, corner) * big + np.maximum(p, corner), drawn)
               | np.isin(np.minimum(o, corner) * big + np.maximum(o, corner), drawn))
        h, corner, t = h[ok], corner[ok], t[ok]
        if not len(h):
            break
        # one edge of a face a round: its first with a corner on it
        first = np.full(len(faces), np.iinfo(np.int64).max)
        np.minimum.at(first, h // 3, h)
        keep_hit = first[h // 3] == h
        h, corner, t = h[keep_hit], corner[keep_hit], t[keep_hit]
        order = np.lexsort((t, h))
        h, corner = h[order], corner[order]
        cut = np.flatnonzero(np.diff(h)) + 1
        keep = np.ones(len(faces), bool)
        new, new_tags = [], []
        for hh, on_edge in zip(h[np.concatenate([[0], cut])].tolist(), np.split(corner, cut), strict=True):
            f, k = divmod(hh, 3)
            pa, ob, c = faces[f][k], faces[f][(k + 1) % 3], faces[f][(k + 2) % 3]
            chain = [pa, *on_edge.tolist(), ob]
            new += [[chain[i], chain[i + 1], c] for i in range(len(chain) - 1)]
            new_tags += [tags[f]] * (len(chain) - 1)
            keep[f] = False
        faces = np.vstack([faces[keep], np.asarray(new, np.int64)])
        tags = np.concatenate([tags[keep], np.asarray(new_tags, np.int64)])
        fresh = np.concatenate([np.zeros(int(keep.sum()), bool), np.ones(len(new), bool)])
        if len(faces) > most:
            return None
    live = _real(faces)
    return faces[live], tags[live]


def _choose(faces: np.ndarray, tags: np.ndarray, cells: int) -> np.ndarray | None:
    """Which cells to keep, so that every edge with a cell on it has an even count (0 or 2) of faces: one equation
    per edge, mod 2, over the cells. None when there is no solution or more than one, or when more than
    ``MAX_LINKED_CELLS`` hang together.

    Cells that share no edge, not even through others, are solved apart: a row is then a few bits long. With every
    cell of the part in one row a part of 670,000 faces (385ap01) took minutes and 4 GB."""
    key, edge_of, _ = _edges(faces)
    edge = edge_of.ravel()
    tag = np.repeat(tags, 3)
    fixed = np.bincount(edge[tag < 0], minlength=len(key)) & 1
    total = np.bincount(edge, minlength=len(key))
    on = (tag >= 0) & (total[edge] > 1)         # (an open rim is left to the caps)
    edge, tag = edge[on], tag[on]
    order = np.argsort(edge, kind="stable")
    edge, tag = edge[order], tag[order]
    same = np.flatnonzero(edge[1:] == edge[:-1])
    group = _groups(cells, tag[same], tag[same + 1])
    sizes = np.bincount(group, minlength=1)
    if sizes.max() > MAX_LINKED_CELLS:
        return None
    by_group = np.argsort(group, kind="stable")
    local = np.empty(cells, np.int64)           # each cell's bit in its own group
    local[by_group] = np.arange(cells) - np.repeat(np.cumsum(sizes) - sizes, sizes)
    equations: list[dict[int, int]] = [{} for _ in sizes]
    for e, g, bit in zip(edge.tolist(), group[tag].tolist(), local[tag].tolist(), strict=True):
        rows = equations[g]
        rows[e] = rows.get(e, 0) ^ (1 << bit)
    keep = np.zeros(cells, bool)
    start = 0
    for rows, size in zip(equations, sizes.tolist(), strict=True):
        picked = _solve(rows, fixed, size)
        if picked is None:
            return None
        keep[by_group[start:start + size][picked]] = True
        start += size
    return keep


def _solve(rows: dict[int, int], fixed: np.ndarray, cells: int) -> list[int] | None:
    """The cells (bits of the rows) that are 1 in the one solution of ``rows``; None when there isn't just one."""
    basis: dict[int, tuple[int, int]] = {}     # highest cell -> (row, its right-hand side)
    for e, row in rows.items():
        rhs = int(fixed[e])
        while row:
            top = row.bit_length() - 1
            if top not in basis:
                basis[top] = (row, rhs)
                break
            other, other_rhs = basis[top]
            row ^= other
            rhs ^= other_rhs
        else:
            if rhs:
                return None         # no solution
    if len(basis) < cells:
        return None                 # more than one
    picked = []
    chosen = 0
    for top in sorted(basis):
        row, rhs = basis[top]
        rest = row & ~(1 << top) & chosen
        if (rhs ^ (rest.bit_count() & 1)) & 1:
            picked.append(top)
            chosen |= 1 << top
    return picked
