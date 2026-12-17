"""Printed patterns: which colour each face of a finished part is.

LDraw draws a print as coloured triangles lying on the part's surface. The remesh rebuilds the surface and
loses them, so they are put back here: every point of the finished surface takes the colour of the pattern
triangle it lies on (within the remesh's error, and facing the same way).

A face that crosses the edge of a colour is not cut, which would change the mesh. It is described as a tree:
the face is split into four smaller triangles (a corner each, and the middle), and those again, until every
piece is one colour or is ``RESOLUTION_MM`` across. That is the form Bambu Studio keeps painted faces in, and
it makes the edge of a colour as fine as a nozzle can print it at any scale, however coarse the mesh.

A tree is a list of numbers read front to back: ``SPLIT`` is followed by its four pieces (the piece at
corner 0, at corner 1, at corner 2, then the middle one); any other number is a colour, 0 for the part's own.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

SPLIT = -1
RESOLUTION_MM = 0.2        # the smallest piece: finer than a 0.4 mm nozzle draws
COARSE_MM = 1.6            # pieces are made at least this small wherever a pattern is near, so no detail is stepped over
MAX_DEPTH = 10
FACING = 0.5               # a face takes a pattern triangle's colour only when they face within 60 degrees
INSIDE = 1e-6              # slack on a pattern triangle's edges, so the seam between two of them has no gap
BATCH = 4_000_000          # most point-triangle pairs tested at once
GRID_MAX_ENTRIES = 4_000_000   # most (cell, triangle) pairs in the grid over the pattern
CELL_SIZE = 0.25           # a cell is this much of a typical pattern triangle's box
GRID_MAX_SIDE = 4000       # most cells along one side of it

Tree = list[int]
Paint = dict[int, "int | Tree"]


def _box_cells(first: np.ndarray, last: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Every grid cell of each box (its first and last cell along each axis): (which box, the cell)."""
    counts = last - first + 1
    per = counts.prod(axis=1)
    box = np.repeat(np.arange(len(per)), per)
    local = np.arange(len(box)) - np.repeat(np.cumsum(per) - per, per)
    c = counts[box]
    ix, rest = local // (c[:, 1] * c[:, 2]), local % (c[:, 1] * c[:, 2])
    return box, first[box] + np.stack([ix, rest // c[:, 2], rest % c[:, 2]], axis=1)


class _Pattern:
    """The pattern triangles, ready for asking which one a point lies on.

    A point only needs the triangles whose box (grown by the tolerance along its normal) holds it, so they are put
    in a grid of cells: a cell lists the triangles whose grown box touches it, and a point looks in its own cell only. The
    cost of a point is then the same on a huge face as on a small one, and does not grow with the pattern.
    """

    def __init__(self, tris: np.ndarray, colours: np.ndarray, tol: float):
        e0, e1 = tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]
        n = np.cross(e0, e1)
        size = np.linalg.norm(n, axis=1)
        ok = size > 1e-12                              # a collapsed triangle covers nothing
        self.a, self.e0, self.e1 = tris[ok, 0], e0[ok], e1[ok]
        self.n = n[ok] / size[ok, None]
        self.d00 = np.einsum("ij,ij->i", self.e0, self.e0)
        self.d01 = np.einsum("ij,ij->i", self.e0, self.e1)
        self.d11 = np.einsum("ij,ij->i", self.e1, self.e1)
        self.den = self.d00 * self.d11 - self.d01 * self.d01
        self.colour = np.asarray(colours)[ok]
        self.lo, self.hi = tris[ok].min(axis=1), tris[ok].max(axis=1)
        self.tol = tol
        if len(self.a):
            self._grid()

    def _grid(self) -> None:
        slack = 1e-6 * (1 + float(np.abs(self.hi).max()))
        margin = self.tol * np.abs(self.n) + slack             # a point within tol of the plane is this far out of the box
        lo, hi = self.lo - margin, self.hi + margin
        self.origin = lo.min(axis=0)
        span = hi.max(axis=0) - self.origin
        cell = max(float(np.median((hi - lo).max(axis=1))) * CELL_SIZE, float(np.max(span)) / GRID_MAX_SIDE, 1e-9)
        while True:
            first = np.floor((lo - self.origin) / cell).astype(np.int64)
            last = np.floor((hi - self.origin) / cell).astype(np.int64)
            counts = last - first + 1
            if int(counts.prod(axis=1).sum()) <= GRID_MAX_ENTRIES:
                break
            cell *= 1.5                                # long triangles: bigger cells, so each is in fewer of them
        self.cell = cell
        self.dims = last.max(axis=0) + 1
        per = counts.prod(axis=1)
        tri = np.repeat(np.arange(len(per)), per)
        local = np.arange(len(tri)) - np.repeat(np.cumsum(per) - per, per)
        c = counts[tri]
        ix, rest = local // (c[:, 1] * c[:, 2]), local % (c[:, 1] * c[:, 2])
        cells = first[tri] + np.stack([ix, rest // c[:, 2], rest % c[:, 2]], axis=1)
        key = (cells[:, 0] * self.dims[1] + cells[:, 1]) * self.dims[2] + cells[:, 2]
        order = np.lexsort((tri, key))                 # by cell, and by triangle inside it
        key, self.entries = key[order], tri[order]
        self.keys, self.starts = np.unique(key, return_index=True)
        self.ends = np.append(self.starts[1:], len(key))
        # a point's barycentric coordinates are its offset from the corner dotted with a vector of each
        along = np.hstack([self.a, self.n, (self.d11[:, None] * self.e0 - self.d01[:, None] * self.e1) / self.den[:, None],
                           (self.d00[:, None] * self.e1 - self.d01[:, None] * self.e0) / self.den[:, None]])
        self.rows = along[self.entries]

    def touching(self, lo: np.ndarray, hi: np.ndarray, normals: np.ndarray) -> np.ndarray:
        """For each face (its box and unit normal), is there a triangle that it could lie on?

        Only the triangles in a grid cell the face's box touches are tried (the grid over their boxes grown by the
        tolerance), so a face costs the same however big the pattern is."""
        out = np.zeros(len(lo), dtype=bool)
        if not len(lo):
            return out
        grow = self.tol + 1e-9 * (1 + float(np.abs(self.hi).max()))   # a hair more, so rounding loses no pair
        tlo, thi = self.lo - grow, self.hi + grow
        origin = tlo.min(axis=0)
        cell = max(float(np.median((thi - tlo).max(axis=1))), float(np.max(thi.max(axis=0) - origin)) / GRID_MAX_SIDE,
                   1e-9)
        while True:
            first = np.floor((tlo - origin) / cell).astype(np.int64)
            last = np.floor((thi - origin) / cell).astype(np.int64)
            dims = last.max(axis=0) + 1
            f_first = np.clip(np.floor((lo - origin) / cell).astype(np.int64), 0, dims - 1)
            f_last = np.clip(np.floor((hi - origin) / cell).astype(np.int64), 0, dims - 1)
            if (int((last - first + 1).prod(axis=1).sum()) <= GRID_MAX_ENTRIES
                    and int((f_last - f_first + 1).prod(axis=1).sum()) <= 4 * GRID_MAX_ENTRIES):
                break
            cell *= 1.5
        tri, cells = _box_cells(first, last)
        key = (cells[:, 0] * dims[1] + cells[:, 1]) * dims[2] + cells[:, 2]
        order = np.argsort(key, kind="stable")
        key, entries = key[order], tri[order]
        keys, starts = np.unique(key, return_index=True)
        ends = np.append(starts[1:], len(key))
        # a face outside the grid on any side (its clipped range is then empty or wrong) can touch nothing
        near = ((lo <= thi.max(axis=0)) & (hi >= tlo.min(axis=0))).all(axis=1)
        face, fcells = _box_cells(f_first[near], f_last[near])
        face = np.flatnonzero(near)[face]
        fkey = (fcells[:, 0] * dims[1] + fcells[:, 1]) * dims[2] + fcells[:, 2]
        at = np.minimum(np.searchsorted(keys, fkey), len(keys) - 1)
        hit = keys[at] == fkey
        face, at = face[hit], at[hit]
        count = ends[at] - starts[at]
        done = 0
        while done < len(face):
            stop = int(np.searchsorted(np.cumsum(count[done:]), BATCH, side="right")) + done
            stop = min(len(face), max(stop, done + 1))
            c = count[done:stop]
            total = int(c.sum())
            f = np.repeat(face[done:stop], c)
            e = np.repeat(starts[at[done:stop]] - (np.cumsum(c) - c), c) + np.arange(total)
            t = entries[e]
            ok = np.abs(np.einsum("ij,ij->i", normals[f], self.n[t])) >= FACING
            ok &= (self.lo[t] <= hi[f] + self.tol).all(axis=1)
            ok &= (self.hi[t] >= lo[f] - self.tol).all(axis=1)
            out[f[ok]] = True
            done = stop
        return out

    def colours_at(self, points: np.ndarray, normals: np.ndarray) -> np.ndarray:
        """The colour at each point (and the unit normal of the face it is on): that of the nearest triangle it
        lies on within the tolerance and facing its face, else 0."""
        out = np.zeros(len(points), dtype=int)
        if not len(points):
            return out
        cells = np.floor((points - self.origin) / self.cell).astype(np.int64)
        inside = ((cells >= 0) & (cells < self.dims)).all(axis=1)
        key = (cells[:, 0] * self.dims[1] + cells[:, 1]) * self.dims[2] + cells[:, 2]
        at = np.minimum(np.searchsorted(self.keys, key), len(self.keys) - 1)
        found = inside & (self.keys[at] == key)
        count = np.where(found, self.ends[at] - self.starts[at], 0)
        ends = np.cumsum(count)
        i = 0
        while i < len(points):
            j = int(np.searchsorted(ends, (ends[i - 1] if i else 0) + BATCH, side="right"))
            j = min(len(points), max(j, i + 1))
            self._test(points[i:j], normals[i:j], count[i:j], self.starts[at[i:j]], out[i:j])
            i = j
        return out

    def _test(self, points: np.ndarray, normals: np.ndarray, count: np.ndarray, start: np.ndarray,
              out: np.ndarray) -> None:
        total = int(count.sum())
        if not total:
            return
        e = np.repeat(start - (np.cumsum(count) - count), count) + np.arange(total)    # the entries asked about
        p = np.repeat(np.arange(len(points)), count)
        row = self.rows[e]                                          # per entry, so a cell's triangles are together
        w = np.repeat(points, count, axis=0) - row[:, :3]
        dist = np.abs(np.einsum("ik,ik->i", w, row[:, 3:6]))
        v, u = np.einsum("ik,ik->i", w, row[:, 6:9]), np.einsum("ik,ik->i", w, row[:, 9:])
        on = ((v >= -INSIDE) & (u >= -INSIDE) & (v + u <= 1 + INSIDE) & (dist <= self.tol)
              & (np.abs(np.einsum("ik,ik->i", row[:, 3:6], np.repeat(normals, count, axis=0))) >= FACING))
        t = self.entries[e]
        p, t, dist = p[on], t[on], dist[on]
        order = np.lexsort((t, dist, p))               # nearest first, the lower triangle among equals
        p, t = p[order], t[order]
        first = np.ones(len(p), dtype=bool)
        first[1:] = p[1:] != p[:-1]
        out[p[first]] = self.colour[t[first]]


def _tree(tri: np.ndarray, colours_at: Callable[[np.ndarray], np.ndarray]) -> Tree:
    """The tree of one face (a 3x3 array of corners), given a function for the colour at each point."""
    return _trees(tri[None], lambda points, owner: colours_at(points))[0]


def _trees(corners: np.ndarray, colours_at: Callable[[np.ndarray, np.ndarray], np.ndarray]) -> list[Tree]:
    """The tree of each face (corners (F,3,3)), all at once: one depth at a time, with every piece of every face
    that is not yet one colour split in four. ``colours_at(points, face)`` is the colour at points, each on a face."""
    longest = np.linalg.norm(corners - np.roll(corners, 1, axis=1), axis=2).max(axis=1)
    with np.errstate(divide="ignore"):
        forced = np.where(longest > COARSE_MM, np.maximum(0, np.ceil(np.log2(longest / COARSE_MM))), 0).astype(int)
        fine = np.where(longest > RESOLUTION_MM, np.ceil(np.log2(longest / RESOLUTION_MM)), 0).astype(int)
    deepest = np.minimum(MAX_DEPTH, np.maximum(forced, fine))
    forced = np.minimum(forced, deepest)
    levels: list[tuple[np.ndarray, np.ndarray]] = []       # per depth: is each piece whole, and its colour
    tris, owner = corners, np.arange(len(corners))          # the pieces, face by face, in order
    for depth in range(MAX_DEPTH + 1):
        mids = (tris + np.roll(tris, -1, axis=1)) / 2       # the middles of sides 0-1, 1-2, 2-0
        whole, colour = np.zeros(len(tris), dtype=bool), np.zeros(len(tris), dtype=int)
        look = np.flatnonzero(depth >= forced[owner])
        if len(look):
            t = tris[look]
            centre = t.mean(axis=1)
            probes = np.concatenate([t, mids[look], centre[:, None]], axis=1)
            probes += (centre[:, None] - probes) * 0.02     # just inside, so a shared edge is not asked twice
            got = colours_at(probes.reshape(-1, 3), np.repeat(owner[look], 7)).reshape(-1, 7)
            whole[look] = (got == got[:, :1]).all(axis=1) | (depth >= deepest[owner[look]])
            colour[look] = got[:, 6]
        levels.append((whole, colour))
        if whole.all():
            break
        t, m, owner = tris[~whole], mids[~whole], np.repeat(owner[~whole], 4)
        tris = np.stack([np.stack([t[:, 0], m[:, 0], m[:, 2]], axis=1), np.stack([m[:, 0], t[:, 1], m[:, 1]], axis=1),
                         np.stack([m[:, 1], t[:, 2], m[:, 2]], axis=1), m], axis=1).reshape(-1, 3, 3)
    below: list[Tree] = []                                  # the trees of the next depth down, four per split piece
    for whole, colour in reversed(levels):
        here: list[Tree] = []
        k = 0
        for is_whole, c in zip(whole.tolist(), colour.tolist(), strict=True):
            if is_whole:
                here.append([c])
                continue
            kids = below[k:k + 4]
            k += 4
            if all(len(kid) == 1 for kid in kids) and len({kid[0] for kid in kids}) == 1:
                here.append(kids[0])                        # four pieces of one colour are one piece
            else:
                here.append([SPLIT, *kids[0], *kids[1], *kids[2], *kids[3]])
        below = here
    return below


def paint_faces(vertices: np.ndarray, faces: np.ndarray, pattern: np.ndarray, colours: np.ndarray,
                tol_mm: float) -> Paint:
    """The colour of every face of a mesh that a pattern touches.

    ``pattern`` is the pattern's triangles (K,3,3) in the mesh's own frame and ``colours`` a number from 1 up
    for each. A face that is one colour throughout maps to that number, any other to its tree; a face left in
    the part's own colour is not in the result.
    """
    out: Paint = {}
    if not len(pattern) or not len(faces):
        return out
    p = _Pattern(np.asarray(pattern, dtype=float), np.asarray(colours, dtype=int), tol_mm)
    if not len(p.a):
        return out
    corners = np.asarray(vertices, dtype=float)[np.asarray(faces)]
    lo, hi = corners.min(axis=1), corners.max(axis=1)
    normals = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    size = np.linalg.norm(normals, axis=1)
    maybe = np.flatnonzero((size > 1e-12) & (lo <= p.hi.max(axis=0) + tol_mm).all(axis=1)
                           & (hi >= p.lo.min(axis=0) - tol_mm).all(axis=1))
    if not len(maybe):
        return out
    unit = normals[maybe] / size[maybe, None]
    keep = p.touching(lo[maybe], hi[maybe], unit)           # a face no triangle could lie on is left alone
    maybe, unit = maybe[keep], unit[keep]
    if not len(maybe):
        return out
    for i, tree in zip(maybe.tolist(), _trees(corners[maybe], lambda points, face: p.colours_at(points, unit[face])), strict=True):
        if tree != [0]:
            out[i] = tree[0] if len(tree) == 1 else tree
    return out


def colours_used(paint: Paint) -> set[int]:
    """The colour numbers (not 0) that a paint job uses."""
    used: set[int] = set()
    for tree in paint.values():
        used.update([tree] if isinstance(tree, int) else tree)
    return used - {0, SPLIT}
