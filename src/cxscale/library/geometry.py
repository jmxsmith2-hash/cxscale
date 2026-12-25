"""Mesh helpers: welding triangle soup and collapsing hole primitives to distinct axes."""

from __future__ import annotations

import math
import os
import zipfile
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any, cast

import manifold3d
import numpy as np
import trimesh
from trimesh.iteration import reduce_cascade

WELD_DECIMALS = 2
EXACT = ".npz"            # beside a finished part's STL: the same mesh, exactly
SECTIONS = 48             # fewest sides on a cutter's circle
SAG_MM = 0.001            # most a cutter's polygon may fall inside its circle: a hundredth of a 0.1 mm clearance


def sections_for(radius: float) -> int:
    """Sides for a circle of this radius (mm): enough that the flats sit within ``SAG_MM`` of the true circle.

    A fixed 48 sides leaves 0.05 mm of sag at 10x (a 24 mm radius), half of the smallest clearance.
    """
    if radius <= SAG_MM:
        return SECTIONS
    return max(SECTIONS, math.ceil(math.pi / math.acos(1 - SAG_MM / radius)))


# manifold3d 4 renamed two things CXscale uses; these work with 3.2 to 4, the versions pyproject allows
def compose(parts: Sequence[manifold3d.Manifold]) -> manifold3d.Manifold:
    """Separate solids as one (``Manifold.compose`` before manifold3d 4; there, their union, which is the same for
    solids that don't touch, as ``decompose``'s pieces don't)."""
    if not parts:
        return manifold3d.Manifold()
    joined = getattr(manifold3d.Manifold, "compose", None)
    if joined is not None:
        return joined(list(parts))
    return manifold3d.Manifold.batch_boolean(list(parts), manifold3d.OpType.Add)


_MANIFOLD_ERROR: tuple[type[BaseException], ...] = tuple(
    e for e in [getattr(manifold3d, "ManifoldError", None)] if isinstance(e, type))


def solid_of(mesh: manifold3d.Mesh | manifold3d.Mesh64) -> manifold3d.Manifold:
    """``Manifold(mesh)``, welding corners that lie on one another when it isn't closed as given: manifold3d
    before 4 did that by itself; 4 raises (or, without the weld, leaves a solid with an error status)."""
    try:
        made = manifold3d.Manifold(mesh)
        if made.status() == manifold3d.Error.NoError:
            return made
    except _MANIFOLD_ERROR:
        made = None
    weld = getattr(mesh, "merge", None)
    if weld is None:
        if made is None:
            raise ValueError("not a closed solid")
        return made
    welded = weld()
    if isinstance(welded, bool):            # manifold3d 3 welds the mesh itself, and says whether it changed it
        welded = mesh
    return manifold3d.Manifold(welded)


def nonzero_section(contours: Sequence[np.ndarray]) -> manifold3d.CrossSection:
    """A 2D section of these contours by the non-zero winding rule (``CrossSection.non_zero`` from manifold3d 4,
    ``FillRule.NonZero`` before)."""
    made = getattr(manifold3d.CrossSection, "non_zero", None)
    if made is not None:
        return made([np.ascontiguousarray(c, dtype=float) for c in contours])
    m3d: Any = manifold3d                     # (typed loosely: FillRule and this signature exist before 4 only)
    return m3d.CrossSection([np.ascontiguousarray(c, dtype=float) for c in contours], m3d.FillRule.NonZero)


_SOLID = "_cxscale_solid"   # on a mesh ``boolean`` made: (its data's hash then, its volume, the manifold3d solid)


def _kept(mesh: trimesh.Trimesh) -> tuple[int, float, manifold3d.Manifold] | None:
    """What ``boolean`` kept about a mesh it made, if the mesh has not been changed since."""
    kept = getattr(mesh, _SOLID, None)
    return kept if kept is not None and kept[0] == hash(mesh) else None


def is_solid(mesh: trimesh.Trimesh) -> bool:
    """trimesh's ``is_volume`` (closed, wound alike, more than no volume), at no cost for a mesh ``boolean`` made."""
    return _kept(mesh) is not None or bool(mesh.is_volume)


def volume(mesh: trimesh.Trimesh) -> float:
    """The mesh's volume, at no cost for a mesh ``boolean`` made. 0 for an empty mesh (trimesh 5.2 says no)."""
    kept = _kept(mesh)
    if kept is not None:
        return kept[1]
    return float(mesh.volume) if len(mesh.faces) else 0.0


def manifold(mesh: trimesh.Trimesh) -> manifold3d.Manifold:
    """The mesh's manifold3d solid (for a mesh that ``is_solid``)."""
    kept = _kept(mesh)
    if kept is not None:
        return kept[2]
    return solid_of(manifold3d.Mesh(vert_properties=np.array(mesh.vertices, dtype=np.float32),
                                    tri_verts=np.array(mesh.faces, dtype=np.uint32)))


def boolean(kind: str, meshes: Sequence[trimesh.Trimesh]) -> trimesh.Trimesh:
    """``trimesh.boolean.<kind>(meshes, engine="manifold")`` ("difference", "union" or "intersection").

    trimesh turns each mesh into a manifold3d solid and back for every boolean, and checks each first with
    ``is_volume``; on a part of a hundred thousand faces that costs several times the boolean. The result here
    keeps its solid, so the next boolean on it starts from there, and the check is the solid's own. Raises as
    trimesh does when a mesh is not a closed solid."""
    if not all(is_solid(m) for m in meshes):
        raise ValueError("Not all meshes are volumes!")
    solids = [manifold(m) for m in meshes]
    if kind == "difference":
        if len(solids) < 2:
            raise ValueError("Difference only defined over two meshes.")
        out = solids[0] - (solids[1] if len(solids) == 2 else reduce_cascade(lambda a, b: a + b, solids[1:]))
    elif kind == "union":
        out = reduce_cascade(lambda a, b: a + b, solids)
    elif kind == "intersection":
        out = reduce_cascade(lambda a, b: a ^ b, solids)
    else:
        raise ValueError(f"Invalid boolean operation: {kind!r}")
    return mesh_of(out)


def mesh_of(solid: manifold3d.Manifold) -> trimesh.Trimesh:
    """The solid's mesh, which keeps the solid (``boolean``)."""
    got = solid.to_mesh()
    made = trimesh.Trimesh(vertices=got.vert_properties, faces=got.tri_verts, process=False)
    size = float(solid.volume())
    if solid.status() == manifold3d.Error.NoError and len(made.faces) and size > 0:
        setattr(made, _SOLID, (hash(made), size, solid))
    return made


@lru_cache(maxsize=256)
def _tube(outer_r: float, inner_r: float, height: float, inner_height: float) -> tuple[np.ndarray, np.ndarray]:
    ring = boolean("difference", [trimesh.creation.cylinder(radius=outer_r, height=height, sections=sections_for(outer_r)),
                                  trimesh.creation.cylinder(radius=inner_r, height=inner_height,
                                                            sections=sections_for(inner_r))])
    return np.array(ring.vertices), np.array(ring.faces)


def tube(outer_r: float, inner_r: float, height: float, inner_height: float) -> trimesh.Trimesh:
    """A cylinder ``height`` long less a coaxial one ``inner_height`` long, both centered on the origin along Z,
    each with ``sections_for`` its radius. Made once for each size: every stud of a part gets the same."""
    v, f = _tube(outer_r, inner_r, height, inner_height)
    return trimesh.Trimesh(v.copy(), f.copy(), process=False)


def subtract(mesh: trimesh.Trimesh, tools: list[trimesh.Trimesh]) -> tuple[trimesh.Trimesh, bool]:
    """``mesh`` minus the tools. Returns (result, True), or (mesh, False) when the boolean fails or breaks it."""
    try:
        cut = boolean("difference", [mesh, *tools])
    except Exception:  # noqa: BLE001 - the boolean engine raises plain exceptions; keep the uncut part
        return mesh, False
    if _kept(cut) is not None:
        return cut, True
    return mesh, False


def weld(tris: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Triangle soup (N,3,3) -> (vertices, faces) with coincident vertices merged and degenerate faces dropped."""
    flat = tris.reshape(-1, 3)
    uniq, inv = np.unique(np.round(flat, WELD_DECIMALS), axis=0, return_inverse=True)
    faces = inv.reshape(-1, 3)
    ok = (faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])
    return uniq, faces[ok]


# Studs and tubes are cylinders in the primitive: 4 LDU long along local -Y from the origin, and this
# radius. The placing transform scales them, so the real radius and length come from its columns.
SURFACE_RADIUS_LDU = {"stud": 6.0, "tube": 8.0, "post": 4.0, "ftube": 8.0, "stube": 8.0, "stube2": 8.0,
                      "dstud": 12.0, "dstud11": 12.0, "dtube": 16.0, "htube": 8.0, "antistud": 6.0}
# Large studs: a stud (stud7) is 12 in radius and a tube (stud8) 16, both 4 long like the standard ones; the closed large
# stud (stud20) is 11 long. A half tube (``htube``: 1-4stud4 ... 3-4stud4) is a stud4 of which only the arc from the
# primitive's +X toward its +Z is there: ``hole_axes`` gives it ``arc`` (those two directions and the sweep, radians).
SURFACE_BODY_LDU = {"dstud11": 11.0}
ARC_FRACTION = {"1-16stud4": 1 / 16, "1-8stud4": 1 / 8, "1-4stud4": 1 / 4, "3-16stud4": 3 / 16, "2-4stud4": 1 / 2,
                "2-4stud4a": 1 / 2, "3-4stud4": 3 / 4}
# The sloped tubes (stud4s, stud4s2) sit between a plain tube and the slanted underside of a slope. Their height is
# the placing transform's Y column ("len": the height at the axis) and falls away along the primitive's own +X:
# at x (as a share of the radius) a stud4s is len * (1 - x) tall, and a stud4s2 the same for x > 0 and len for x < 0.
SLOPED_TUBES = ("stube", "stube2")
# The tubes with fillets (stud4f*): a plain tube but for a web at each fillet, a flat rib from the tube out to the
# part's wall along the primitive's own +-X or +-Z. Read from the st4jfil* placements in each file: (x, z) per fillet.
FILLETED_TUBES = {
    "stud4f1n": ((1, 0),), "stud4f1s": ((1, 0),), "stud4f1w": ((1, 0),),
    "stud4f2n": ((1, 0), (-1, 0)), "stud4f2s": ((1, 0), (-1, 0)), "stud4f2w": ((1, 0), (-1, 0)),
    "stud4f3n": ((1, 0), (0, -1), (-1, 0)), "stud4f3s": ((1, 0), (0, -1), (-1, 0)),
    "stud4f4n": ((1, 0), (0, -1), (-1, 0), (0, 1)), "stud4f4s": ((1, 0), (0, -1), (-1, 0), (0, 1)),
    "stud4f5n": ((1, 0), (0, 1)),
}
SURFACE_LENGTH_LDU = 4.0
RACK_TOOTH_LDU = (5.0, 3.0, 1.0)      # a rack tooth primitive: height, half-width at the root, half-width at the tip


WHEEL_PIN_LDU = (4.0, 11.0)   # a wheel pin's shaft (wpin.dat): its radius, as wide as a small wheel's bore, and how
                              # far it runs from its base to the snap lip at its tip (1 LDU long, 4.33 round)
BORES = ("clip", "barhole", "bar")      # fits stored as a placed cylinder: a clip's bore, a hollow stud's, a thin bar


def hole_axes(holes: list[tuple[str, np.ndarray]]) -> list[dict]:
    """Collapse fit primitives to distinct (kind, center, axis, frame). LDraw holes run along local Y.

    For a stud or tube the body runs from the center along ``-a`` for ``len`` LDU, with outer radius ``r``.
    """
    out: list[dict] = []
    for kind, m in holes:
        kind, _, prim = kind.partition(":")      # a filleted tube is "ftube:<primitive>": which one says where its webs are
        c = m[:3, 3]
        a = m[:3, 1]
        n = np.linalg.norm(a)
        if n < 1e-9:
            continue
        a = a / n
        x = m[:3, 0]
        x = x / max(float(np.linalg.norm(x)), 1e-9)
        z = np.cross(a, x)
        if kind in BORES:      # the placed bore (or bar) cylinder runs from its origin along column 1: use its middle
            c = c + m[:3, 1] / 2
        arc = ([x, m[:3, 2] / max(float(np.linalg.norm(m[:3, 2])), 1e-9)] if kind == "htube" else [x, x])
        if kind == "pin":       # a pin end: which way it points matters (a loose pin has two ends at one place)
            if not any(o["kind"] == "pin" and o["prim"] == prim and np.allclose(o["c"], c, atol=0.5)
                       and float(o["a"] @ a) > 1 - 1e-3 for o in out):
                out.append({"kind": "pin", "prim": prim, "c": c, "a": a, "x": x, "z": z,
                            "rs": float(np.linalg.norm(m[:3, 0])), "n": float(n)})
            continue
        dup = any(o["kind"] == kind and np.allclose(o["c"], c, atol=0.5) and abs(abs(o["a"] @ a) - 1) < 1e-3
                  and (kind != "htube" or (np.allclose(o["arc"][0], arc[0], atol=1e-3)
                                           and np.allclose(o["arc"][1], arc[1], atol=1e-3)
                                           and abs(o["arc"][2] - 2 * np.pi * ARC_FRACTION[prim]) < 1e-6))
                  for o in out)
        if not dup:
            spec = {"kind": kind, "c": c, "a": a, "x": x, "z": z}
            if kind in BORES:
                spec["r"] = float(np.linalg.norm(m[:3, 0]))
                spec["len"] = float(n)
            if kind == "wheelpin":     # its shaft runs from the origin along -a, to its snap lip
                spec["r"] = WHEEL_PIN_LDU[0] * float(np.linalg.norm(m[:3, 0]))
                spec["len"] = WHEEL_PIN_LDU[1] * float(n)
            if kind == "rack":     # the tooth stands on its origin along +a: its height, and half its width at the root
                spec["len"] = RACK_TOOTH_LDU[0] * float(n)
                spec["r"] = RACK_TOOTH_LDU[1] * float(np.linalg.norm(m[:3, 0]))
            if kind in SURFACE_RADIUS_LDU:
                spec["r"] = SURFACE_RADIUS_LDU[kind] * float(np.linalg.norm(m[:3, 0]))
                spec["len"] = (1.0 if kind in SLOPED_TUBES else SURFACE_BODY_LDU.get(kind, SURFACE_LENGTH_LDU)) * float(n)
            if kind == "htube":     # where the arc starts (the primitive's +X), where it turns to (+Z), how far it goes
                spec["arc"] = [x.tolist(), arc[1].tolist(), 2 * np.pi * ARC_FRACTION[prim]]
            if kind == "ftube":     # unit vectors from the axis out to each web, in the part's frame
                webs = [m[:3, :3] @ np.array([fx, 0.0, fz]) for fx, fz in FILLETED_TUBES[prim]]
                spec["fillets"] = [(w / np.linalg.norm(w)).tolist() for w in webs]
            out.append(spec)
    return out


_STL_FACE = np.dtype([("normal", "<f4", 3), ("corners", "<f4", (3, 3)), ("attr", "<u2")])


def stl_longest(path: Path | str) -> float:
    """The longest side of an STL's box, in its units, read straight from the file (a binary STL, as CXscale
    writes them: much quicker than loading it); any other is loaded."""
    path = Path(path)
    with open(path, "rb") as f:
        head = f.read(84)
        count = int(np.frombuffer(head[80:84], "<u4")[0]) if len(head) == 84 else -1
        if count > 0 and path.stat().st_size == 84 + 50 * count:
            corners = np.fromfile(f, dtype=_STL_FACE, count=count)["corners"].reshape(-1, 3)
            return float((corners.max(0) - corners.min(0)).max())
    return float(load_mesh(path).extents.max())


def load_mesh(path: Path | str) -> trimesh.Trimesh:
    """A stored mesh, exactly as stored (no merging or fixing).

    An STL holds 32-bit numbers and no shared corners, which is enough to lose the hair-thin slivers a cut leaves
    and with them the closed surface. So a finished part is also kept exactly (``save_exact``), and that copy is
    the one loaded when it is there.

    Raises ``ValueError`` for a file with no triangles in it (trimesh reads an empty STL as an empty scene): a
    Blender run that failed can leave one.
    """
    exact = Path(path).with_suffix(EXACT)
    if exact.is_file():
        with np.load(exact) as stored:
            return trimesh.Trimesh(stored["v"], stored["f"], process=False)
    loaded = _read_stl(Path(path))
    if not isinstance(loaded, trimesh.Trimesh) or not len(loaded.faces):
        raise ValueError(f"{Path(path).name} holds no triangles (an empty or broken file)")
    return loaded


_STL_ROW = np.dtype([("normals", "<f4", (3,)), ("vertices", "<f4", (3, 3)), ("attributes", "<u2")])


def _read_stl(path: Path) -> trimesh.Trimesh:
    """A binary STL as ``trimesh.load(path, process=False)`` reads it, the same corners, faces and normals, about
    nine times quicker: trimesh copies the corners out of the file's rows, then again into 64-bit numbers, and a
    new clearance or scale reads every solid of the set. Any other file (an ASCII STL, a short one) goes to
    trimesh."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(84)
            n = int(np.frombuffer(head, "<u4", 1, 80)[0]) if len(head) == 84 else -1
            if n <= 0 or os.fstat(fh.fileno()).st_size != 84 + n * _STL_ROW.itemsize:
                raise ValueError("not a binary STL")
            rows = np.fromfile(fh, dtype=_STL_ROW, count=n)
    except ValueError:
        return cast(trimesh.Trimesh, trimesh.load(path, process=False))
    vertices = np.empty((n * 3, 3), dtype=np.float64)
    vertices[:] = rows["vertices"].reshape(-1, 3)
    return trimesh.Trimesh(vertices=vertices, faces=np.arange(n * 3, dtype=np.int64).reshape(-1, 3),
                           face_normals=rows["normals"], face_attributes={"stl": rows["attributes"]},
                           process=False)


def save_exact(mesh: trimesh.Trimesh, stl: Path) -> None:
    """Keep ``mesh`` beside its STL as it is in memory: every corner in full, and which faces share it.

    The same file as ``np.savez_compressed`` writes (``np.load`` reads it), compressed at zlib's level 1 rather than
    its 6: four times quicker, for files 2% bigger (on the medium test set's parts)."""
    with zipfile.ZipFile(stl.with_suffix(EXACT), "w", zipfile.ZIP_DEFLATED, allowZip64=True, compresslevel=1) as zf:
        for name, a in (("v", np.asarray(mesh.vertices, dtype=np.float64)), ("f", np.asarray(mesh.faces, dtype=np.int32))):
            with zf.open(f"{name}.npy", "w", force_zip64=True) as out:
                np.lib.format.write_array(out, np.ascontiguousarray(a), allow_pickle=False)


def fix_winding(mesh: trimesh.Trimesh) -> None:
    """``trimesh.repair.fix_winding``, the same faces flipped, many times quicker on a big part.

    trimesh walks the faces breadth first from the first face of each connected piece and flips each face it
    reaches to match the face it came from, working out for every pair the edge they share with a few small numpy
    calls: most of the time spent before Blender on a cold build. Here the walk is trimesh's own (networkx, the
    same order and the same first faces), and for a pair of plain triangles sharing one edge, whether the second is
    flipped is worked out for all pairs at once: it is when the shared edge runs the same way in both faces as they
    stand, that is, as first read with the first face's flips. Any other pair (a face with a repeated corner, two
    faces sharing more than one edge) is done by trimesh's own code, on the faces as they stand then."""
    if mesh.is_winding_consistent:
        return
    import networkx as nx
    from trimesh.geometry import faces_to_edges
    from trimesh.grouping import group_rows

    raw = mesh.faces.view(np.ndarray).copy()
    adjacency = np.asarray(mesh.face_adjacency)
    graph_all = nx.from_edgelist(adjacency)
    if len(adjacency):
        a, b = raw[adjacency[:, 0]], raw[adjacency[:, 1]]
        plain = ((a[:, 0] != a[:, 1]) & (a[:, 1] != a[:, 2]) & (a[:, 2] != a[:, 0])
                 & (b[:, 0] != b[:, 1]) & (b[:, 1] != b[:, 2]) & (b[:, 2] != b[:, 0])
                 & ((a[:, :, None] == b[:, None, :]).sum(axis=(1, 2)) == 2))
        # the shared edge's way around in each face: forward when its smaller corner comes first
        shared = np.asarray(mesh.face_adjacency_edges)
        lo, hi = shared.min(axis=1), shared.max(axis=1)

        def forward(f: np.ndarray) -> np.ndarray:
            nxt = np.roll(f, -1, axis=1)
            return ((f == lo[:, None]) & (nxt == hi[:, None])).any(axis=1)

        same = forward(a) == forward(b)
        pair_of = {(int(u), int(v)): i for i, (u, v) in enumerate(adjacency.tolist())}
    flips = np.zeros(len(raw), dtype=bool)
    faces = raw.copy()
    flipped = 0
    adj = graph_all.adj
    for components in nx.connected_components(graph_all):
        start = next(iter(graph_all.subgraph(components).nodes()))
        for parent, child in _bfs_edges(adj, start):
            i = pair_of.get((parent, child), pair_of.get((child, parent)))
            if i is not None and plain[i]:
                if flips[parent] != same[i]:        # (unflipped and the same way, or flipped and the other way)
                    flips[child] = True
                    flipped += 1
                continue
            # trimesh's own step, on the faces as they stand
            face_pair = np.array([parent, child])
            pair = np.array([raw[parent][::-1] if flips[parent] else raw[parent], raw[child]])
            edges = faces_to_edges(pair)
            overlap = group_rows(np.sort(edges, axis=1), require_count=2)
            if len(overlap) == 0:
                continue
            edge_pair = edges[overlap[0]]
            if edge_pair[0][0] == edge_pair[1][0]:
                flips[face_pair[1]] = True
                flipped += 1
    if flipped > 0:
        faces[flips] = raw[flips][:, ::-1]
        mesh.faces = faces


def _bfs_edges(adj, source):
    """``networkx.bfs_edges`` on the connected piece of ``source``, read straight from the whole graph's adjacency
    (``adj``): the same pairs in the same order (a subgraph view of a piece lists each node's neighbors in the
    whole graph's order, as all of them are in the piece), without the views' cost."""
    seen = {source}
    level = [source]
    while level:
        nxt = []
        for parent in level:
            for child in adj[parent]:
                if child not in seen:
                    seen.add(child)
                    nxt.append(child)
                    yield parent, child
        level = nxt
