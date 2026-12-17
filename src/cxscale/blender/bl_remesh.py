"""Blender headless: voxel-remesh every STL in a folder into a watertight solid.

Run: blender -b -P bl_remesh.py -- <in_dir> <out_dir> <voxel_mm> <max_tris>

Exact repair could not close these meshes - LDraw parts are surface data with genuine
tessellation T-junctions, and both a hand-rolled T-junction split and trimesh's fill_holes
left dozens of boundary loops (Euler -44 on a 5-hole beam). Voxel remeshing is what the sp3
project settled on for the same reason. At 2x scale the thinnest brick wall is ~0.8 mm, so a
0.12 mm voxel still puts ~7 samples across it.

A voxel surface is only right to about half a voxel: curves come out lumpy and sharp edges as a little
staircase. So once the part is remeshed (and decimated), every corner is moved onto the nearest point of LDraw's
own surface, when one is within ``SNAP`` voxels and faces the same way: curves land on the true curve, and
corners near an edge land on one face or the other, which squares the edge up.

That leaves the surface within about a fortieth of a millimeter at 2x, mostly where a decimated triangle cuts across a
curve or a sharp edge. With ``refine`` in remesh.json (mm) the solid is then refined to within that of LDraw's surface:
each edge that crosses a crease between two of LDraw's faces gets a corner on the crease (``crease``), and each edge
whose middle is still off gets one on the surface (``refine``), a few rounds; faces are added only where they are needed.

A part LDraw already closes is made without Blender (library/solids.py ``closed_solid``), unless it has more than
MAXTRI faces: then it is sent here as well, the closed solid in ``exact/<file>``, and listed under ``decimate`` in
remesh.json. It is decimated only (no weld or remesh), then snapped and refined onto the closed solid's own surface
like a remeshed part (a plain decimate left 33230 0.14 mm off at 2x, twice the remesh); if that leaves a crack it is
decimated without the refine, and if that does too the part is remeshed the usual way from ``<file>``. A part done
either of the first two ways gets an empty ``<name>.decimated`` beside its STL in the output.

A part listed under ``winding`` in remesh.json has a solid made by winding number in ``exact/<file>``
(library/winding.py): closed, but only as close to LDraw's surface as its lattice, with a million faces or more.
It is remeshed like any part, from that solid rather than from ``<file>``, and snapped and refined onto LDraw's
surface (``<file>``); then without the snap; then from ``<file>`` the usual way. (Decimating it alone, a million
faces to 20,000, left 47325 with 27 cracks.) A part made from it gets ``<name>.winding`` beside its STL.
"""
import bmesh
import bpy
import sys
import os
import glob
import json

from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

argv = sys.argv[sys.argv.index("--") + 1:]
IN, OUT, VOX, MAXTRI = argv[0], argv[1], float(argv[2]), int(argv[3])
os.makedirs(OUT, exist_ok=True)

# voxels.json (optional) gives a coarser voxel for big parts: {"<file>.stl": voxel_mm}
try:
    with open(os.path.join(IN, "voxels.json")) as f:
        VOXELS = json.load(f)
except (OSError, ValueError):
    VOXELS = {}

# coarse.json (optional): above 3x a part is remeshed finer than it used to be, and this is the voxel it used to get:
# {"<file>.stl": voxel_mm}. A finer voxel can see a gap that a coarser one bridged, between two of LDraw's surfaces
# (a cavity left inside 3894's end wall at 6x) or in the rounded curves (32054 at 6x came out with 52 cracks, and
# 0.4 mm off): so a part that comes out cracked, or with more than STRAY_SHARE of its surface over a voxel off
# LDraw's, is made again at this voxel, and the better of the two is kept (an empty <name>.coarse in the output
# says it was this one).
try:
    with open(os.path.join(IN, "coarse.json")) as f:
        COARSE = json.load(f)
except (OSError, ValueError):
    COARSE = {}
STRAY_SHARE = 0.0025

# finer.json (optional): a big part (coarser than the usual voxel) that comes out cracked, or kept only without the
# snap, is made again at this finer voxel, and the finer one is kept when it has fewer cracks, or as few and the snap:
# {"<file>.stl": voxel_mm}. Whether the snap holds on a big part's thin walls goes by the voxel: 208c01 lost it at
# 700 across and kept it at 1400 (0.22 mm off LDraw's surface -> 0.02), 47855 the other way around. An empty-but-for-
# the-voxel <name>.finer in the output says the finer one was kept (``remesh.retry_voxel``).
try:
    with open(os.path.join(IN, "finer.json")) as f:
        FINER = json.load(f)
except (OSError, ValueError):
    FINER = {}

# remesh.json (optional): {"adaptivity": 0.05, "exact": ["<file>.stl", ...], "snap": 1.5, "decimate": [...]}. Adaptivity lets the remesh leave big
# faces where the part is flat, so most parts come out under MAXTRI and skip the decimate, which took 95% of the
# time (2 s a part, against 0.1). The exact ones (gears) get none: it flattens their curved flanks.
try:
    with open(os.path.join(IN, "remesh.json")) as f:
        _opts = json.load(f)
    ADAPT = float(_opts.get("adaptivity", 0.0))
    EXACT = set(_opts.get("exact", []))
    SNAP = float(_opts.get("snap", 0.0))
    DECIMATE = set(_opts.get("decimate", []))
    REFINE = float(_opts.get("refine", 0.0))
    REFINE_ROUNDS = int(_opts.get("refine_rounds", 4))
    REFINE_FACES = int(_opts.get("refine_faces", 0))
    WINDING = set(_opts.get("winding", []))
except (OSError, ValueError, TypeError, AttributeError):
    ADAPT, EXACT, SNAP, DECIMATE, REFINE, REFINE_ROUNDS, REFINE_FACES = 0.0, set(), 0.0, set(), 0.0, 4, 0
    WINDING = set()
SNAP_FACING = 0.5      # a corner moves only onto a face within 60 degrees of its own direction (either way around:
                       # LDraw's faces are not all wound alike)


TINY_MM = 0.002


def clear():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()


def apply_modifier(ob, mod):
    """``bpy.ops.object.modifier_apply``: the same mesh, taken from the scene's own working-out of the modifier.
    The operator first updates the scene, which works the new modifier out, and then works it out again: on a big
    part, a remesh or a decimate done twice."""
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg), depsgraph=dg)
    old = ob.data
    ob.modifiers.remove(mod)
    ob.data = me
    bpy.data.meshes.remove(old)


def cracks(ob):
    """Edges with only one face, or more than two, once the solid is cleaned as the build cleans every solid it
    loads (library/solids.py ``_cleaned``): corners joined to 0.001 mm (as the STL stores them), faces of no area
    dropped. 0 when the solid has no crack. Counted on Blender's own mesh, a pair of faces back to back, or two
    corners a hair apart, was a crack that the cleanup closes: big parts were made again without the snap and the
    refine for it, and then from straight-sided curves (95658 at 6x: five such edges, 0.14 mm off, 0.035 now;
    30187c03 at 2x, 84637bp07)."""
    import numpy as np

    me = ob.data
    n = len(me.vertices)
    co = np.empty(3 * n)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3).astype(np.float32).astype(np.float64)
    _, first, same = np.unique(np.round(co, 3), axis=0, return_index=True, return_inverse=True)
    me.calc_loop_triangles()
    tri = np.empty(3 * len(me.loop_triangles), dtype=np.int64)
    me.loop_triangles.foreach_get("vertices", tri)
    tri = same.ravel()[tri.reshape(-1, 3)]
    at = co[first]
    a, b, c = at[tri[:, 0]], at[tri[:, 1]], at[tri[:, 2]]
    twice = np.linalg.norm(np.cross(b - a, c - a), axis=1)
    longest = np.max([np.linalg.norm(b - a, axis=1), np.linalg.norm(c - b, axis=1), np.linalg.norm(a - c, axis=1)],
                     axis=0)
    tri = tri[twice > 1e-8 * np.maximum(longest, 1e-12)]        # (trimesh's nondegenerate_faces, at tol.merge)
    edges = np.sort(np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]]), axis=1)
    _, count = np.unique(edges, axis=0, return_counts=True)
    return int((count != 2).sum())


def _triangulate(bm):
    """Split each face of more than three corners into triangles. Only those are handed to Blender: it leaves a
    triangle as it is, and passing it every face of a big part took longer than the split (a refine does this each
    round). The faces are passed in the mesh's order, so the result is the same."""
    faces = [f for f in bm.faces if len(f.verts) > 3]
    if faces:
        bmesh.ops.triangulate(bm, faces=faces)


def tidy(ob):
    """Adaptive meshing, and a decimate to more than about 20,000 faces, leave faces with three corners in a line.
    Split into triangles they give triangles of no area, which the cleanup after Blender drops, opening slits
    (93595 adaptive, the 8 tooth gear 3647 decimated to 60,000): they are dissolved here, where the solid stays closed."""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    _triangulate(bm)
    bmesh.ops.dissolve_degenerate(bm, dist=TINY_MM, edges=bm.edges[:])
    _triangulate(bm)
    bm.to_mesh(ob.data)
    bm.free()
    ob.data.update()


def surface(ob):
    """LDraw's own surface, to snap to."""
    me = ob.data
    return BVHTree.FromPolygons([v.co.copy() for v in me.vertices], [tuple(p.vertices) for p in me.polygons],
                                all_triangles=False, epsilon=0.0)


def ldraw_surface(path):
    """LDraw's surface from the staged ``<file>``, to snap a winding solid onto (and nothing left in the scene)."""
    clear()
    bpy.ops.wm.stl_import(filepath=path)
    tree = surface(bpy.context.selected_objects[0])
    clear()
    return tree


def snap(ob, tree, reach):
    """Move each corner onto the nearest point of ``tree`` within ``reach`` mm that faces its way. Returns how
    many moved. A corner bridging a hole LDraw left open is further than that from any face and stays.
    (Pulling corners near a sharp edge onto the edge line itself was tried: rims came out more ragged, and a
    pin, 6558, was left with cracks. ``crease`` adds new corners on the edge line instead, and moves none.)

    Where a wall is thinner than the reach, corners from both sides can land on one face of LDraw's, or next to
    each other: a face turns over or thins to nothing, two corners are joined, and the solid is pinched. A part
    with a crack was then made again without the snap, and without the refine, everywhere (u9145c01 at 6x: 0.02 mm
    off, 0.006 snapped). So such corners stay where the voxels put them, and the rest of the part is snapped: each
    round puts back the corners of a face the move turned over or thinned to a sliver (``_flipped``), and any corner
    moved next to another (``REFINE_NEAR``), until none is left."""
    import numpy as np

    me = ob.data
    n = len(me.vertices)
    was = np.empty(3 * n)
    nor = np.empty(3 * n)
    me.vertices.foreach_get("co", was)
    me.vertices.foreach_get("normal", nor)
    was, nor = was.reshape(-1, 3), nor.reshape(-1, 3)
    co = was.copy()
    moved = np.zeros(n, bool)
    for i in range(n):
        hit, hn, _, _ = tree.find_nearest(Vector(was[i]), reach)
        if hit is None or hn is None:
            continue
        if abs(hn.x * nor[i, 0] + hn.y * nor[i, 1] + hn.z * nor[i, 2]) < SNAP_FACING:
            continue
        co[i] = hit
        moved[i] = True
    me.calc_loop_triangles()
    tri = np.empty(3 * len(me.loop_triangles), dtype=np.int64)
    me.loop_triangles.foreach_get("vertices", tri)
    tri = tri.reshape(-1, 3)
    before = _shapes(was, tri)
    while moved.any():
        back = set(np.unique(tri[_flipped(before, _shapes(co, tri))]).tolist())
        kd = KDTree(n)
        for i in range(n):
            kd.insert(co[i], i)
        kd.balance()
        for i in np.flatnonzero(moved).tolist():
            for _, j, _ in kd.find_range(co[i], REFINE_NEAR):
                if j != i and np.linalg.norm(was[i] - was[j]) >= REFINE_NEAR:   # (not two the voxels put there)
                    back.update((i, j))
        back = [i for i in back if moved[i]]
        if not back:
            break
        co[back] = was[back]
        moved[back] = False
    me.vertices.foreach_set("co", co.ravel())
    me.update()
    # two corners can land on one point (a sharp corner of LDraw's): joined here as the cleanup after Blender
    # would join them, so a pinch it makes shows up in ``cracks`` and the part is done another way (32080 at 4x)
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=TINY_MM)
    bm.to_mesh(me)
    bm.free()
    me.update()
    return int(moved.sum())


def _shapes(co, tri):
    """Each triangle's normal (not of unit length), and whether it is a sliver (as ``_move`` judges one)."""
    import numpy as np

    a, b, c = co[tri[:, 0]], co[tri[:, 1]], co[tri[:, 2]]
    cr = np.cross(b - a, c - a)
    longest = np.max([np.linalg.norm(b - a, axis=1), np.linalg.norm(c - b, axis=1), np.linalg.norm(a - c, axis=1)],
                     axis=0)
    return cr, np.linalg.norm(cr, axis=1) < 2 * TINY_MM * longest


def _flipped(before, after):
    """The triangles a move turned over, or made a sliver that wasn't one."""
    (n0, thin0), (n1, thin1) = before, after
    return (thin1 & ~thin0) | ((n0 * n1).sum(1) < 0)


# Refining (``crease``, ``refine``): a corner is moved only where that keeps the solid closed and clean.
REFINE_TURN = 0.0         # it may turn a face by up to 90 degrees, not more; it may not make a face thinner than TINY_MM,
REFINE_GAP = 5 * TINY_MM  # ... nor come closer than this to a corner it shares an edge with (the tidy would join them),
REFINE_BUDGET = 8         # ... and stops at this many times the face cap: 33230 (a 16 x 16 quarter-circle brick) went
                          # to a million faces. At 8 (160,000 at the usual cap) 3941, 39789 and 18892 are as close as with
                          # no cap; 33230 is 0.07 mm off at p95 against 0.011, and 30621 0.006 against 0.0016.
REFINE_RETRIES = 6        # ... and for a big part a round that opened a crack is done again without the splits by it
REFINE_FAR = 10           # ... but then only edges this many tolerances off (0.02 mm at 2x)
REFINE_NEAR = 0.003       # ... nor within this of any other corner (the cleanup after Blender joins corners to 0.001 mm)


def _facing(hn, nor):
    return hn is not None and abs(hn.dot(nor)) >= SNAP_FACING


CREASE = 0.87          # two faces meet at a crease when their normals are more than 30 degrees apart


def _on_surface(tree, co, nor, reach):
    """The nearest point of LDraw's surface to ``co`` and its normal turned the way ``nor`` faces, or (None, None)."""
    hit, hn, _, _ = tree.find_nearest(co, reach)
    if hit is None or not _facing(hn, nor):
        return None, None
    return hit, (hn if hn.dot(nor) >= 0 else -hn)


def crease(ob, tree, tol, reach):
    """Square up the sharp edges the voxels leave beveled. An edge whose two corners lie on two of LDraw's faces
    that meet at an angle crosses the crease between them: it is split, and the new corner put on the crease, where
    the two faces' planes meet, nearest the edge's middle (and only if LDraw's surface is there). Both halves then
    lie on their own face. Returns the corners put on a crease."""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bm.normal_update()
    open_before = _open(bm)
    on = {v: _on_surface(tree, v.co, v.normal, reach) for v in bm.verts}
    target = {}
    for e in bm.edges:
        if len(e.link_faces) != 2:
            continue
        a, b = e.verts
        (ha, na), (hb, nb) = on[a], on[b]
        if ha is None or hb is None or abs(na.dot(nb)) > CREASE:
            continue
        m = (a.co + b.co) / 2
        # the point nearest m on both planes: m + s*na + t*nb, solved for the two plane equations
        g = na.dot(nb)
        ra, rb = na.dot(ha - m), nb.dot(hb - m)
        det = 1.0 - g * g
        s, t = (ra - g * rb) / det, (rb - g * ra) / det
        x = m + s * na + t * nb
        if (x - m).length > reach or (x - m).length <= tol:
            continue
        hit, _, _, d = tree.find_nearest(x, 2 * tol)
        if hit is None or not _split_ok(e, x):
            continue
        target[e] = x
    if not target:
        bm.free()
        return 0
    mids = {tuple(round(c, 6) for c in (e.verts[0].co + e.verts[1].co) / 2): x for e, x in target.items()}
    made = bmesh.ops.subdivide_edges(bm, edges=list(target), cuts=1, use_grid_fill=False)
    _triangulate(bm)
    bm.normal_update()
    moved, still = 0, []
    for v in made["geom_inner"]:
        if not isinstance(v, bmesh.types.BMVert):
            continue
        x = mids.get(tuple(round(c, 6) for c in v.co))
        if x is not None and _move(v, x):
            moved += 1
        else:
            still.append(v)
    still += _crowded(bm)
    _unsplit(bm, still)
    if _open(bm) > open_before:
        bm.free()
        return 0
    bm.to_mesh(ob.data)
    bm.free()
    ob.data.update()
    return moved


def _open(bm):
    """The edges with only one face, or more than two (``cracks``). A crack already there doesn't stop the refine
    (it stopped it outright, so one crack left the whole part unrefined): a round may only not add one."""
    return sum(1 for e in bm.edges if not e.is_manifold)


def _unsplit(bm, verts):
    """Take out the corners a split made that were not moved: each lies on the edge it split, and a face of it and
    that edge's two ends would have no area (the cleanup after Blender drops such faces, and opens the solid)."""
    if verts:
        bmesh.ops.dissolve_verts(bm, verts=verts, use_face_split=False, use_boundary_tear=False)
        _triangulate(bm)
        bm.normal_update()


def _move(v, x):
    """Move ``v`` to ``x`` unless that turns one of its faces over. Returns whether it moved."""
    if any((e.other_vert(v).co - x).length < REFINE_GAP for e in v.link_edges):
        return False                # (the tidy would join the two, and that can pinch the solid)
    was, faces = v.co.copy(), list(v.link_faces)
    normals = [f.normal.copy() for f in faces]
    _WAS[v] = was
    v.co = x
    for f, n in zip(faces, normals):
        f.normal_update()
        longest = max(e.calc_length() for e in f.edges)
        if 2 * f.calc_area() < 2 * TINY_MM * longest or f.normal.dot(n) < REFINE_TURN:
            v.co = was
            del _WAS[v]
            for g in faces:
                g.normal_update()
            return False
    return True


_WAS: dict = {}      # the corners moved since ``_crowded`` last looked, and where each was


def _crowded(bm):
    """Put back each corner just moved that came within ``REFINE_NEAR`` of another corner (not one beside it: those
    ``_move`` keeps apart): the cleanup after Blender would join the two, and that opens the solid. Returns them."""
    back = []
    if _WAS:
        bm.verts.index_update()
        kd = KDTree(len(bm.verts))
        for v in bm.verts:
            kd.insert(v.co, v.index)
        kd.balance()
        for v, was in _WAS.items():
            if v.is_valid and any(i != v.index for _, i, _ in kd.find_range(v.co, REFINE_NEAR)):
                v.co = was
                back.append(v)
        _WAS.clear()
        if back:            # (a corner that stays where it was moved to: _move has brought its faces' normals up to date)
            bm.normal_update()
    return back


def _split_ok(e, x):
    """Would splitting edge ``e`` with a corner at ``x`` keep each face beside it the right way around, clear of
    slivers, and ``x`` clear of the corners it joins? (Checked before the split, so few new corners stay unmoved.)"""
    for f in e.link_faces:
        if len(f.verts) != 3:
            return False
        lp = next(lp for lp in f.loops if lp.edge is e)
        a, b, c = lp.vert.co, lp.link_loop_next.vert.co, lp.link_loop_prev.vert.co
        for p, q, r in ((a, x, c), (x, b, c)):
            if min((p - x).length if p is not x else REFINE_GAP, (q - x).length if q is not x else REFINE_GAP,
                   (r - x).length if r is not x else REFINE_GAP) < REFINE_GAP:
                return False
            cr = (q - p).cross(r - p)
            longest = max((q - p).length, (r - q).length, (p - r).length)
            if cr.length < 2 * TINY_MM * longest or cr.normalized().dot(f.normal) < REFINE_TURN:
                return False
    return True


def refine(ob, tree, tol, reach, rounds, faces=0, retries=0):
    """Split every edge whose middle is more than ``tol`` mm off LDraw's surface (within ``reach``, facing its way),
    and snap the new corner onto it; ``rounds`` times, or until none is off. A curve's chords and the bevel the voxels
    leave on a sharp edge halve each round, and faces are added only where the surface is still off. An edge is split
    only where its new corner can go (``_split_ok``); a new corner that can't move after all is taken out again
    (``_unsplit``). A around that would open a crack is undone, and done again without the splits next to the crack
    (``retries`` times, then the refining stops there): one bad split anywhere stopped it for the whole part, and a
    big part, remeshed at a coarser voxel, was left most of a voxel off (30187c03 at 2x: 0.09 mm, 0.04 done again).
    After a crack only edges more than ``REFINE_FAR`` tolerances off are split. (Done for every part, it took small
    ones to the face cap, files a fifth bigger, for 0.003 mm no print shows: they are within that of LDraw's surface
    at the usual voxel.) With ``faces`` the part
    stops at that many faces, the edges furthest off split first (``REFINE_BUDGET``). Returns the edges split."""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    split = 0
    open_before = _open(bm)
    find = tree.find_nearest
    asked = {}          # an edge's middle -> what LDraw's surface said there (None: not off): the same each round
    short = 2 * tol
    skip = set()        # the middles of edges whose split opened a crack: not split again
    least = tol         # how far off an edge must be to be split: REFINE_FAR tolerances once a round has cracked
    done = 0
    while done < rounds:
        if faces and (faces - len(bm.faces)) // 2 <= 0:
            break                           # no face left to add: no edge would be split
        bm.normal_update()
        bad = []
        for e in bm.edges:
            a, b = e.verts
            ac, bc = a.co, b.co
            if (ac - bc).length < short:
                continue
            lf = e.link_faces
            if len(lf) != 2:
                continue
            mid = (ac + bc) / 2
            key = (mid.x, mid.y, mid.z)
            if key in skip:
                continue
            got = asked.get(key, asked)
            if got is asked:
                hit, hn, _, d = find(mid, reach)
                got = asked[key] = None if hit is None or d <= tol else (hit, hn, d)
            if got is None:
                continue
            hit, hn, d = got
            if d <= least:
                continue
            if not _facing(hn, (lf[0].normal + lf[1].normal).normalized()):
                continue
            if not _split_ok(e, hit):
                continue
            bad.append((d, e))
        if faces:                           # a split adds two faces: the edges furthest off go first
            bad = sorted(bad, key=lambda de: -de[0])[:max(0, (faces - len(bm.faces)) // 2)]
        bad = [e for _, e in bad]
        if not bad:
            break
        where = [((e.verts[0].co + e.verts[1].co) / 2, e.calc_length()) for e in bad]
        before = bm.copy()
        made = bmesh.ops.subdivide_edges(bm, edges=bad, cuts=1, use_grid_fill=False)
        _triangulate(bm)
        bm.normal_update()
        kept, still = 0, []
        for v in made["geom_inner"]:
            if not isinstance(v, bmesh.types.BMVert):
                continue
            hit, hn, _, _ = tree.find_nearest(v.co, reach)
            if hit is not None and _facing(hn, v.normal) and _move(v, hit):
                kept += 1
            else:
                still.append(v)
        still += _crowded(bm)
        _unsplit(bm, still)
        if _open(bm) > open_before:
            near = _near_cracks(bm, where) if retries > 0 else None
            bm.free()
            bm = before
            if not near:
                break
            retries -= 1
            skip.update(near)
            least = REFINE_FAR * tol
            continue
        before.free()
        done += 1
        split += len(bad)
        if not kept:
            break
    bm.to_mesh(ob.data)
    bm.free()
    ob.data.update()
    return split


def _near_cracks(bm, where):
    """The middles (as ``refine`` keys them) of the edges just split, of ``where`` (middle, length), whose new corner
    lies within two of the edge's lengths of an edge with no face on one side or more than two."""
    corners = {v for e in bm.edges if not e.is_manifold for v in e.verts}
    if not corners:
        return set()
    kd = KDTree(len(corners))
    for i, v in enumerate(corners):
        kd.insert(v.co, i)
    kd.balance()
    return {(m.x, m.y, m.z) for m, length in where if kd.find(m)[2] <= 2 * length}


def remesh(path, name, adapt, maxtri=MAXTRI, snapping=True, voxels=True, voxel=None):
    """Import, weld, voxel-remesh and decimate one part (to ``maxtri`` faces; 0: no decimate), and snap it onto
    LDraw's surface unless ``snapping`` is off. Without ``voxels`` the part is a closed solid already: it is only
    decimated, snapped back onto its own surface unless ``snapping`` is off, and tidied. Returns (the object, faces
    before the decimate)."""
    wound = name in WINDING and os.path.normcase(path) != os.path.normcase(os.path.join(IN, name))
    # a winding solid snaps onto LDraw's surface, read before the solid (the import selects what it brings in)
    ldraw = ldraw_surface(os.path.join(IN, name)) if wound and SNAP > 0 and snapping else None
    clear()
    bpy.ops.wm.stl_import(filepath=path)
    ob = bpy.context.selected_objects[0]
    bpy.context.view_layer.objects.active = ob
    if ob.data.users > 1:       # Blender 4.0's importer can share the mesh, and a shared mesh takes no modifier
        ob.data = ob.data.copy()
    if not voxels:
        # an STL keeps no shared corners: join them back, at the cleanup's own distance and no further
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=TINY_MM / 2)
        bm.to_mesh(ob.data)
        bm.free()
        ob.data.update()
        tree = surface(ob) if SNAP > 0 and snapping and not wound else ldraw   # the closed solid is LDraw's own
        n = len(ob.data.polygons)
        if maxtri and n > maxtri:
            d = ob.modifiers.new("dec", "DECIMATE")
            d.decimate_type = "COLLAPSE"
            d.ratio = maxtri / float(n)
            apply_modifier(ob, d)
        if tree is not None:
            onto(ob, tree, SNAP * (VOXELS.get(name, VOX) if wound else VOX), maxtri, wound and is_coarse(VOXELS.get(name, VOX)))
        tidy(ob)
        return ob, n

    # weld first so the remesher sees one shell, not a pile of loose primitives
    m = ob.modifiers.new("weld", "WELD")
    m.merge_threshold = 0.004
    apply_modifier(ob, m)
    voxel = voxel or VOXELS.get(name, VOX)
    tree = surface(ob) if SNAP > 0 and snapping and not wound else ldraw

    r = ob.modifiers.new("remesh", "REMESH")
    r.mode = "VOXEL"
    r.voxel_size = voxel
    r.use_smooth_shade = False
    r.adaptivity = adapt
    apply_modifier(ob, r)

    n = len(ob.data.polygons)
    if maxtri and n > maxtri:
        d = ob.modifiers.new("dec", "DECIMATE")
        d.decimate_type = "COLLAPSE"
        d.ratio = maxtri / float(n)
        apply_modifier(ob, d)
    if tree is not None:
        onto(ob, tree, SNAP * voxel, maxtri, is_coarse(voxel))
    tidy(ob)
    return ob, n


def is_coarse(voxel):
    """Is ``voxel`` coarser than the usual one, as a big part's is (``max_voxels_across``)? Its refine gets retries."""
    return voxel > 1.01 * VOX


def onto(ob, tree, reach, maxtri, big=False):
    """Snap the corners of ``ob`` onto LDraw's surface (``tree``) and, with ``refine``, refine it onto that (``big``:
    a part remeshed at a coarser voxel, whose refine goes on past a crack)."""
    snap(ob, tree, reach)
    if REFINE > 0:
        retries = REFINE_RETRIES if big else 0
        crease(ob, tree, REFINE, reach)
        budget = REFINE_FACES or REFINE_BUDGET * maxtri
        refine(ob, tree, REFINE, reach, REFINE_ROUNDS, budget, retries)
        crease(ob, tree, REFINE, reach)
        refine(ob, tree, REFINE, reach, 2, budget, retries)


def tries(path, name, adapt):
    """The ways to remesh a part, in order, until one comes out closed: (file, adaptivity, faces, snap, voxels, note).

    A closed part with too many faces (``decimate``) is first only decimated, from ``exact/<file>``, and refined onto
    its own surface; then decimated only.

    Adaptive meshing can leave a small crack where big and small faces meet, and the decimate can pinch two
    surfaces into an edge with four faces (the round 2x2 brick 3941 at 2x, 20,000 faces): a part like that is done
    again without adaptivity, then decimated a little less. Not decimating at all is no way out: the remesh itself
    can pinch a part with thin walls (58846 at 3.24x), and it then came out open with 3 million faces.

    The snap, and the rounded curves, can each pinch a big part with thin walls too (6059, 823, 32080 at 4x, about
    one part in fifty): such a part is done again without the snap, then from LDraw's straight-sided shape
    (``flat/<file>``, when the build left one), the way every part was made before curves were rounded."""
    exact = os.path.join(os.path.dirname(path), "exact", name)
    if name in WINDING and os.path.isfile(exact):
        yield exact, adapt, MAXTRI, True, True, "  (the winding solid)"
        if adapt > 0:
            yield exact, 0.0, MAXTRI, True, True, "  (the winding solid, without adaptivity: it left a crack)"
        yield exact, 0.0, int(MAXTRI * 1.25), True, True, "  (the winding solid, more faces: the decimate left a crack)"
        yield exact, 0.0, int(MAXTRI * 1.25), False, True, "  (the winding solid, without the snap: it left a crack)"
    elif name in DECIMATE and os.path.isfile(exact):
        yield exact, 0.0, MAXTRI, True, False, "  (decimated only: LDraw's surface is closed)"
        yield exact, 0.0, MAXTRI, False, False, "  (decimated only, not refined: the refine left a crack)"
    yield path, adapt, MAXTRI, True, True, ""
    if adapt > 0:
        yield path, 0.0, MAXTRI, True, True, "  (again without adaptivity: it left a crack)"
    yield path, 0.0, int(MAXTRI * 1.25), True, True, "  (again with more faces: the decimate left a crack)"
    yield path, 0.0, int(MAXTRI * 1.5), True, True, "  (again with more faces: the decimate left a crack)"
    if SNAP > 0:
        yield path, 0.0, int(MAXTRI * 1.25), False, True, "  (again without the snap: it left a crack)"
    flat = os.path.join(os.path.dirname(path), "flat", name)
    if os.path.isfile(flat):
        yield flat, adapt, MAXTRI, False, True, "  (again with straight-sided curves: rounding left a crack)"
        if adapt > 0:
            yield flat, 0.0, MAXTRI, False, True, "  (again with straight-sided curves: rounding left a crack)"
        yield flat, 0.0, int(MAXTRI * 1.25), False, True, "  (again with straight-sided curves: rounding left a crack)"


def reference(path):
    """LDraw's surface of a part, welded as the remesh welds it, to measure a result against (``stray``)."""
    clear()
    bpy.ops.wm.stl_import(filepath=path)
    ob = bpy.context.selected_objects[0]
    bpy.context.view_layer.objects.active = ob
    if ob.data.users > 1:
        ob.data = ob.data.copy()
    m = ob.modifiers.new("weld", "WELD")
    m.merge_threshold = 0.004
    apply_modifier(ob, m)
    return surface(ob)


def stray(ob, tree, far):
    """The share of the solid's surface (by area) more than ``far`` from LDraw's (``tree``)."""
    total = off = 0.0
    for p in ob.data.polygons:
        total += p.area
        hit = tree.find_nearest(p.center)
        if hit[0] is None or hit[3] > far:
            off += p.area
    return off / total if total else 1.0


def best(path, name, voxel=None, first=False):
    """The first way (``tries``) that comes out closed, else the one with the fewest cracks (with ``first``, the
    first way, cracked or not). Returns (the object, faces before the decimate, cracks, note, made from LDraw's
    voxels, the file it was made from, snapped)."""
    tried: list[tuple[int, int, str, float, int, bool, bool]] = []
    for src, adapt, cap, snapping, voxels, again in tries(path, name, 0.0 if name in EXACT else ADAPT):
        ob, n = remesh(src, name, adapt, cap, snapping, voxels, voxel)
        bad = cracks(ob)
        if not bad or (first and voxels):
            return ob, n, bad, again, voxels, src, snapping
        tried.append((bad, len(tried), src, adapt, cap, snapping, voxels))
    # none came out closed: the one with the fewest cracks is kept, and the cleanup after Blender may close it
    bad, _, src, adapt, cap, snapping, voxels = min(tried)
    ob, n = remesh(src, name, adapt, cap, snapping, voxels, voxel)
    return ob, n, bad, "  (%d cracks left whatever was tried)" % bad, voxels, src, snapping


def export(ob, name, file=None):
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    target = os.path.join(OUT, file or name)
    if "stl_export" in dir(bpy.ops.wm):      # (bpy.ops answers hasattr for any name)
        bpy.ops.wm.stl_export(filepath=target, export_selected_objects=True)
    else:                   # before Blender 4.2: the STL add-on's exporter
        bpy.ops.export_mesh.stl(filepath=target, use_selection=True)


def note(stem, src, voxels, snapping=True):
    """Blender's notes beside a part: ``.winding`` when it was made from its winding solid, ``.decimated`` when
    from LDraw's closed surface (decimated only), and ``.unsnapped`` when the way kept was one without the snap
    (the snap, or the refine after it, left it cracked): further from LDraw's surface than it might be."""
    if SNAP > 0 and not snapping:
        open(os.path.join(OUT, stem + ".unsnapped"), "w").close()
    if stem + ".stl" in WINDING and os.path.normcase(src) == os.path.normcase(os.path.join(IN, "exact", stem + ".stl")):
        open(os.path.join(OUT, stem + ".winding"), "w").close()
    elif not voxels:
        open(os.path.join(OUT, stem + ".decimated"), "w").close()


def finer_or_old(path, name, coarse):
    """A part above 3x: remeshed at the finer voxel, and if that comes out cracked or astray, at the old one
    (``coarse``) too, and if both crack, the other ways at the finer voxel as well; the best is kept (fewest cracks,
    then least astray). Returns (faces before the decimate, faces, note, made at the old voxel, made from voxels,
    the file it was made from, snapped)."""
    tree = reference(path)      # (a tree of its own: it outlives the scene, which each try clears)
    fine = VOXELS.get(name, VOX)
    made = []       # (score, try, file, faces before, faces, note, old voxel, voxels, made from, snapped)

    def keep(ob, n, bad, again, voxels, src, snapping, old):
        score = (bad, stray(ob, tree, fine))
        file = "_try%d_%s" % (len(made), name)
        export(ob, name, file)
        made.append((score, len(made), file, n, len(ob.data.polygons), again, old, voxels, src, snapping))
        return score

    # with an old voxel to fall back to, a finer remesh that cracks goes straight to it: the other ways at the finer
    # voxel took 32054 at 6x 110 s, and all left it cracked
    score = keep(*best(path, name, first=True), False)
    if score[0] or score[1] > STRAY_SHARE:
        old = keep(*best(path, name, coarse), True)
        if score[0] and old[0]:
            keep(*best(path, name), False)
    win = min(made)
    for m in made:
        if m is win:
            os.replace(os.path.join(OUT, m[2]), os.path.join(OUT, name))
        else:
            os.remove(os.path.join(OUT, m[2]))
    _, _, _, n, faces, again, old, voxels, src, snapping = win
    if old:
        first_bad, first_share = made[0][0]
        again += "  (at the old voxel, %g mm: at %g mm %d cracks, %.2f%% astray)" % (coarse, fine, first_bad,
                                                                                     100 * first_share)
    return n, faces, again, old, voxels, src, snapping


for path in sorted(glob.glob(os.path.join(IN, "*.stl"))):
    name = os.path.basename(path)
    stem = os.path.splitext(name)[0]
    coarse = COARSE.get(name)
    if coarse:
        n, faces, again, old, voxels, src, snapping = finer_or_old(path, name, coarse)
        if old:
            open(os.path.join(OUT, stem + ".coarse"), "w").close()
        note(stem, src, voxels, snapping)
        print("REMESHED %s  %d -> %d tris%s" % (name, n, faces, again), flush=True)
        continue
    ob, n, bad, again, voxels, src, snapping = best(path, name)
    finer = FINER.get(name)
    if finer and voxels and SNAP > 0 and (bad or not snapping):
        faces = len(ob.data.polygons)
        export(ob, name, "_first_" + name)
        ob, n2, bad2, again2, voxels2, src2, snapping2 = best(path, name, finer)
        why = "%d cracks" % bad if bad else "no snap"
        if (bad2, not snapping2) < (bad, not snapping):
            export(ob, name)
            os.remove(os.path.join(OUT, "_first_" + name))
            with open(os.path.join(OUT, stem + ".finer"), "w") as f:
                f.write(repr(finer))
            n, bad, voxels, src, snapping, faces = n2, bad2, voxels2, src2, snapping2, len(ob.data.polygons)
            again = again2 + "  (at a finer voxel, %g mm: at %g mm %s)" % (finer, VOXELS.get(name, VOX), why)
        else:
            os.replace(os.path.join(OUT, "_first_" + name), os.path.join(OUT, name))
            again += "  (no better at a finer voxel, %g mm)" % finer
        note(stem, src, voxels, snapping)
        print("REMESHED %s  %d -> %d tris%s" % (name, n, faces, again), flush=True)
        continue
    export(ob, name)
    note(stem, src, voxels, snapping)
    print("REMESHED %s  %d -> %d tris%s" % (name, n, len(ob.data.polygons), again), flush=True)

print("ALL DONE")
