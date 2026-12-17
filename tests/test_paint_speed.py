"""Painting a pattern onto a mesh: big faces are fast, and the result is what the plain face-by-face search gives."""

import math
import time

import numpy as np
import trimesh

from cxscale.library import paint


def reference(vertices, faces, pattern, colours, tol) -> dict:
    """The slow way, as paint_faces first did it: every face tests all the pattern triangles near its whole box."""
    tris, cols = np.asarray(pattern, dtype=float), np.asarray(colours, dtype=int)
    e0, e1 = tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]
    n = np.cross(e0, e1)
    n /= np.linalg.norm(n, axis=1)[:, None]
    d00, d01, d11 = (e0 * e0).sum(1), (e0 * e1).sum(1), (e1 * e1).sum(1)
    den = d00 * d11 - d01 * d01
    lo_t, hi_t = tris.min(axis=1), tris.max(axis=1)

    def colours_at(points, which):
        out = np.zeros(len(points), dtype=int)
        for k, pt in enumerate(points):
            best, found = math.inf, 0
            for m in which:
                w = pt - tris[m, 0]
                dist = abs(float(w @ n[m]))
                d20, d21 = float(w @ e0[m]), float(w @ e1[m])
                v, u = (d11[m] * d20 - d01[m] * d21) / den[m], (d00[m] * d21 - d01[m] * d20) / den[m]
                if v >= -paint.INSIDE and u >= -paint.INSIDE and v + u <= 1 + paint.INSIDE and dist <= tol and dist < best:
                    best, found = dist, int(cols[m])
            out[k] = found
        return out

    def tree(tri, which):
        longest = float(max(np.linalg.norm(tri[i] - tri[i - 1]) for i in range(3)))
        forced = max(0, math.ceil(math.log2(longest / paint.COARSE_MM))) if longest > paint.COARSE_MM else 0
        deepest = min(paint.MAX_DEPTH, max(forced, math.ceil(math.log2(longest / paint.RESOLUTION_MM))
                                           if longest > paint.RESOLUTION_MM else 0))
        forced = min(forced, deepest)

        def piece(t, depth):
            mids = (t + np.roll(t, -1, axis=0)) / 2
            if depth < forced:
                whole, colour = False, 0
            else:
                centre = t.mean(axis=0)
                probes = np.concatenate([t, mids, centre[None]])
                probes += (centre - probes) * 0.02
                got = colours_at(probes, which)
                whole, colour = bool((got == got[0]).all()) or depth == deepest, int(got[6])
            if whole:
                return [colour]
            kids = [piece(k, depth + 1) for k in (np.array([t[0], mids[0], mids[2]]), np.array([mids[0], t[1], mids[1]]),
                                                  np.array([mids[1], t[2], mids[2]]), mids)]
            if all(len(k) == 1 for k in kids) and len({k[0] for k in kids}) == 1:
                return kids[0]
            return [paint.SPLIT, *kids[0], *kids[1], *kids[2], *kids[3]]
        return piece(tri, 0)

    out = {}
    for i, f in enumerate(np.asarray(faces)):
        c = np.asarray(vertices)[f]
        nn = np.cross(c[1] - c[0], c[2] - c[0])
        s = np.linalg.norm(nn)
        if s <= 1e-12:
            continue
        nn /= s
        which = np.flatnonzero((np.abs(n @ nn) >= paint.FACING) & (lo_t <= c.max(0) + tol).all(1)
                               & (hi_t >= c.min(0) - tol).all(1))
        if not len(which):
            continue
        t = tree(c, which)
        if t != [0]:
            out[i] = t[0] if len(t) == 1 else t
    return out


def test_a_big_face_with_a_fine_pattern_paints_in_seconds():
    """A sticker's front is two triangles 200 mm across: the paint must not look at the whole pattern for each piece."""
    plate = trimesh.Trimesh([[0, 0, 0], [200, 0, 0], [200, 200, 0], [0, 200, 0]], [[0, 1, 2], [0, 2, 3]])
    stripes = []
    for k in range(20):
        a, b = 10 * k, 10 * k + 5                                       # a 5 mm stripe every 10 mm
        stripes += [[[a, 0, 0], [b, 0, 0], [b, 200, 0]], [[a, 0, 0], [b, 200, 0], [a, 200, 0]]]
    dots = [[[x, y, 0], [x + 2, y, 0], [x, y + 2, 0]] for x in range(5, 195, 15) for y in range(5, 195, 15)]
    pattern = np.array(stripes + dots, dtype=float)
    colours = np.array([1] * len(stripes) + [2] * len(dots))
    start = time.perf_counter()
    result = paint.paint_faces(plate.vertices, plate.faces, pattern, colours, tol_mm=0.5)
    took = time.perf_counter() - start
    assert took < 10, took                                            # about a second; the pairwise search took 30
    assert set(result) == {0, 1} and paint.colours_used(result) == {1, 2}


def test_paint_is_the_same_as_the_face_by_face_search():
    """A tilted, curved and layered pattern on a small mesh: the same trees, face for face."""
    sphere = trimesh.creation.icosphere(subdivisions=1, radius=4.0)
    rng = np.random.default_rng(3)
    verts = sphere.vertices[sphere.faces]
    pattern, colours = [], []
    for k, t in enumerate(verts):
        if t.mean(axis=0)[0] > -1.0:                                    # most of the sphere, in three colours
            pattern.append(t * (1 + rng.normal(0, 0.003)))
            colours.append(1 + k % 3)
    cut = np.array([[[-3, -3, 4.2], [3, -3, 4.2], [0, 3, 4.2]]], dtype=float)         # a layer lying across them
    pattern = np.concatenate([np.array(pattern), cut])
    colours = np.array(colours + [4])
    got = paint.paint_faces(sphere.vertices, sphere.faces, pattern, colours, tol_mm=0.3)
    want = reference(sphere.vertices, sphere.faces, pattern, colours, 0.3)
    assert got and got == want


def test_paint_is_the_same_on_a_flat_face_cut_by_a_curve():
    box = trimesh.creation.box(extents=[10, 10, 10])
    c = np.array([0.0, 0.0, 5.0])
    ring = [c + [2.5 * np.cos(t), 2.5 * np.sin(t), 0] for t in np.linspace(0, 2 * np.pi, 31)]
    pattern = np.array([[c, ring[i], ring[i + 1]] for i in range(30)])
    colours = np.ones(30, dtype=int)
    assert paint.paint_faces(box.vertices, box.faces, pattern, colours, 0.3) == \
        reference(box.vertices, box.faces, pattern, colours, 0.3)


def test_the_faces_a_pattern_could_touch_are_those_every_pair_finds():
    rng = np.random.default_rng(7)
    corner = rng.uniform(0, 20, (300, 1, 3))
    tris = corner + rng.normal(0, 0.6, (300, 3, 3))
    tris[:20] = corner[:20] + rng.normal(0, 6, (20, 3, 3))          # a few long ones across many cells
    p = paint._Pattern(tris, np.ones(len(tris), dtype=int), 0.1)
    centre = rng.uniform(-5, 25, (2000, 3))
    lo, hi = centre - rng.uniform(0, 2, (2000, 3)), centre + rng.uniform(0, 2, (2000, 3))
    normals = rng.normal(size=(2000, 3))
    normals /= np.linalg.norm(normals, axis=1, keepdims=True)
    every = ((np.abs(normals @ p.n.T) >= paint.FACING) & (p.lo[None] <= hi[:, None] + p.tol).all(axis=2)
             & (p.hi[None] >= lo[:, None] - p.tol).all(axis=2)).any(axis=1)
    got = p.touching(lo, hi, normals)
    assert every.any() and not every.all()
    assert np.array_equal(got, every)
