"""3MF files: the mesh in millimetres, its colour, and what it is (name, count, scale, clearance).

A file holds one part, or several parts as separate objects laid out on plates (``Plate``). The colour is
written twice: as the core-spec material, which most slicers read, and as Bambu Studio's own project files
(see ``bambu``), so the file opens there with each object on the filament slot of its colour.
"""

from __future__ import annotations

import os
import zipfile
import zlib
from collections.abc import Callable, Hashable, Iterator, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import TracebackType
from typing import IO, Any
from xml.sax.saxutils import escape, quoteattr

import numpy as np
import trimesh
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

from cxscale.core import settings as printer_settings
from cxscale.outputs import bambu, packing
from cxscale.outputs.packing import GAP_MM, MARGIN_MM

MERGE_MM = 0.0005          # corners closer than half a micron are one corner
SPECK_TRIES = 5            # rounds of joining the ends of no-length edges, backing off at each pinch it makes
NUDGE_MM = 0.0001         # how far apart two corners on the same spot are moved, at most (a tenth of a micron)
DECIMALS = 6              # places a corner is written to (a corner that would clash with another gets all of them)
CHUNK = 1 << 20             # a mesh kept in a file is written into a 3MF this many bytes at a time
ZIP_LEVEL = 1              # deflate level of the 3MF zip: 1 is three times quicker than 6, for files about a quarter bigger
FIN_MM2 = 0.01             # a scrap of surface smaller than this, hanging on an overloaded edge, is a fin
INSTANCES = True           # a part with several copies is one object with an instance each; False: one object per copy.
                           # On a plate printed by object each copy is always an object of its own: Bambu Studio's
                           # window gives only an object's first instance a place in the order, and leaves the other
                           # copies unsliced (8017's step 12 at 3.24x: two 6141s, one sliced; its command line slices both)
TOWER_MM = 70.0            # the back right corner kept clear for the prime tower when a file changes filament
TOWER_INSET_MM = 55.0      # the tower's own corner, in from the plate's back right
MATERIALS_ID = 1           # the colours; objects are numbered from FIRST_OBJECT_ID
FIRST_OBJECT_ID = 2
# Bambu Studio (2.x) crashes opening a project of more plates than this: 36 open, 37 crash it (2026-11-29). A file
# with more plates is written as several, each of this many (``part_file``).
MAX_PLATES = 36
# every file says where the brick shapes come from: LDraw.org's library is CC BY 4.0, which asks for credit with
# anything made from it (the 3MF core spec's own metadata names)
CREDITS = {"Designer": "CXscale", "LicenseTerms": "Brick shapes from the LDraw.org Parts Library (https://www.ldraw.org), CC BY 4.0. Made with CXscale, AGPL-3.0."}
CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
MATERIAL = "http://schemas.microsoft.com/3dmanufacturing/material/2015/02"
CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
    "</Types>"
)
RELS = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Target="/3D/3dmodel.model" Id="rel0" '
    'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>'
)


@dataclass(frozen=True)
class Filament:
    """One filament slot of a file: a colour name, its ``#RRGGBB``, and its material ("PLA", or "TPU" for a cloth
    part: Bambu Studio gets the printer's Generic TPU for that slot)."""
    name: str
    hex: str
    material: str = "PLA"


@dataclass(frozen=True)
class MeshBlock:
    """A part's mesh as it goes into a file, made once and written to every file the part appears in.

    The ``<mesh>`` is ``xml``, or (for a big set, so thousands of them aren't held in memory) the file ``xml_path``,
    read a piece at a time as it is written (``saved``); a file whose name ends ``.z`` holds it compressed
    (``kept``: a part's mesh kept beside it in the cache)."""
    xml: str
    lo: tuple[float, float, float]
    hi: tuple[float, float, float]
    painted: frozenset[int]           # the filament slots its painted faces use
    outline: np.ndarray | None = field(default=None, compare=False)   # its convex hull seen from above (x, y)
    xml_path: str | None = None

    def saved(self, folder: Path, name: str) -> MeshBlock:
        """The same block with its ``<mesh>`` in ``folder/name.xml`` instead of in memory."""
        path = folder / f"{name}.xml"
        path.write_bytes(self.xml.encode())
        return replace(self, xml="", xml_path=str(path))

    def kept(self, path: Path) -> MeshBlock:
        """The same block with its ``<mesh>`` compressed into ``path`` (a name ending ``.z``) instead of in memory."""
        path.write_bytes(zlib.compress(self.xml.encode(), 1))
        return replace(self, xml="", xml_path=str(path))

    def chunks(self) -> Iterator[bytes]:
        """The ``<mesh>``, as bytes, a piece at a time."""
        if self.xml_path is None:
            yield self.xml.encode()
            return
        unzip = zlib.decompressobj() if self.xml_path.endswith(".z") else None
        with open(self.xml_path, "rb") as f:
            while chunk := f.read(CHUNK):
                yield unzip.decompress(chunk) if unzip else chunk
        if unzip:
            yield unzip.flush()


ROWS = 1 << 16             # rows of text made at a time (``_rows_text``)


def _sorted_rows(a: np.ndarray) -> np.ndarray:
    """Each row of a 2- or 3-column array of ints sorted, as ``np.sort(a, axis=1)`` (but without a sort per row)."""
    if a.shape[1] == 2:
        return np.column_stack([np.minimum(a[:, 0], a[:, 1]), np.maximum(a[:, 0], a[:, 1])])
    x, y, z = a[:, 0], a[:, 1], a[:, 2]
    lo, hi = np.minimum(np.minimum(x, y), z), np.maximum(np.maximum(x, y), z)
    return np.column_stack([lo, x + y + z - lo - hi, hi])


def _unique_rows(a: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``np.unique(a, axis=0, return_inverse=True, return_counts=True)``, the same answer, quicker.

    numpy sorts the rows as raw records, slowly; rows of small ints are packed into one int64 each, and rows of
    floats sorted a column at a time (``lexsort``), both in the same order as numpy's."""
    a = np.asarray(a)
    n, k = a.shape
    if not n:
        return a[:0], np.zeros(0, np.int64), np.zeros(0, np.int64)
    if a.dtype.kind in "iu" and int(a.min()) >= 0 and (int(a.max()) + 1) ** k < 2 ** 62:
        base = int(a.max()) + 1
        key = a[:, 0].astype(np.int64)
        for j in range(1, k):
            key = key * base + a[:, j]
        keys, first, inverse, counts = np.unique(key, return_index=True, return_inverse=True, return_counts=True)
        return a[first], inverse.reshape(-1), counts
    order = np.lexsort(a.T[::-1])
    run = a[order]
    new = np.ones(n, dtype=bool)
    new[1:] = (run[1:] != run[:-1]).any(axis=1)
    inverse = np.empty(n, np.int64)
    inverse[order] = np.cumsum(new) - 1
    starts = np.flatnonzero(new)
    return run[starts], inverse, np.diff(np.append(starts, n))


def _rows_text(template: str, rows: np.ndarray, special: np.ndarray, other: Callable[[int], str]) -> str:
    """``template % row`` for every row, joined, except the rows marked ``special``, which are ``other(i)``."""
    out: list[str] = []
    at = 0
    for i in [*np.flatnonzero(special).tolist(), len(rows)]:
        for s in range(at, i, ROWS):
            e = min(i, s + ROWS)
            out.append((template * (e - s)) % tuple(rows[s:e].ravel().tolist()))
        if i < len(rows):
            out.append(other(i))
        at = i + 1
    return "".join(out)


def _merge_close(uniq: np.ndarray, inverse: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Fuse corners closer than MERGE_MM (the tiny slivers a cut leaves), through the whole cluster at once."""
    pairs = cKDTree(uniq).query_pairs(MERGE_MM, output_type="ndarray")
    if not len(pairs):
        return uniq, inverse
    n = len(uniq)
    _, label = connected_components(coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(n, n)),
                                    directed=False)
    centres = np.zeros((label.max() + 1, 3))
    np.add.at(centres, label, uniq)
    centres /= np.bincount(label)[:, None]
    return centres, label[inverse.reshape(-1)]


def _closed(f: np.ndarray) -> bool:
    """Is every edge shared by exactly two faces, with no face collapsed?"""
    if not len(f) or ((f[:, 0] == f[:, 1]) | (f[:, 1] == f[:, 2]) | (f[:, 2] == f[:, 0])).any():
        return False
    edges = _sorted_rows(f[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2))
    return bool((_unique_rows(edges)[2] == 2).all())


def _without_fins(v: np.ndarray, f: np.ndarray) -> np.ndarray:
    """Which faces to keep so that no edge has more than two: all of them, less the fins.

    A sliver that the cut left can end up, once its corners are merged, as a few tiny triangles lying flat on
    the surface, back to back: a pocket with nothing in it, hanging on by edges that then carry four faces. Seen
    through its ordinary two-face edges alone such a pocket is cut off from the rest of the surface, so it is
    found as a scrap of next to no area that touches an overloaded edge, and dropped.
    """
    keep = np.ones(len(f), dtype=bool)
    edges = _sorted_rows(f[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2))
    _, which, count = _unique_rows(edges)
    if not (count > 2).any():
        return keep
    face = np.repeat(np.arange(len(f)), 3)
    plain = np.flatnonzero(count[which] == 2)                      # the edge slots whose edge has two faces
    order = plain[np.argsort(which[plain], kind="stable")]         # pair up the two faces of each
    a, b = face[order[0::2]], face[order[1::2]]
    _, piece = connected_components(coo_matrix((np.ones(len(a)), (a, b)), shape=(len(f), len(f))), directed=False)
    corners = v[f]
    area = np.linalg.norm(np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]), axis=1) / 2
    overloaded = np.zeros(piece.max() + 1, dtype=bool)
    overloaded[piece[face[count[which] > 2]]] = True
    scrap = overloaded & (np.bincount(piece, weights=area) < FIN_MM2)
    return ~scrap[piece]


def _collapse_specks(v: np.ndarray, f: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    """A closed surface without its edges shorter than MERGE_MM, and without the flat triangles they leave.

    A cut can leave edges of no length at all, with triangles of no area on them. The surface is closed through
    them, but a reader that joins equal corners turns them into folds. Each such edge's two ends become one
    corner and its triangles go. Returned only if the surface is still closed (the corners, faces, and which of
    the given faces each kept face is); None when there is nothing to collapse or collapsing would open it.
    """
    edges = _sorted_rows(f[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2))
    short = edges[np.linalg.norm(v[edges[:, 0]] - v[edges[:, 1]], axis=1) < MERGE_MM]
    n = len(v)
    may = np.ones(n, dtype=bool)               # corners still allowed to join; a few at a pinch are left as they are
    for _ in range(SPECK_TRIES):
        s = short[may[short[:, 0]] & may[short[:, 1]]]
        if not len(s):
            return None
        _, label = connected_components(coo_matrix((np.ones(len(s)), (s[:, 0], s[:, 1])), shape=(n, n)),
                                        directed=False)
        g = label[f]
        kept = np.flatnonzero((g[:, 0] != g[:, 1]) & (g[:, 1] != g[:, 2]) & (g[:, 2] != g[:, 0]))
        g = g[kept]
        _, twin, count = _unique_rows(_sorted_rows(g))
        alone = count[twin] == 1   # two triangles on the same three corners, back to back: both go
        kept, g = kept[alone], g[alone]
        e = _sorted_rows(g[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2))
        u, at, c = _unique_rows(e)
        bad = np.unique(u[c != 2])
        if not len(bad) and len(g):
            centres = np.zeros((label.max() + 1, 3))
            np.add.at(centres, label, v)
            centres /= np.bincount(label)[:, None]
            return centres, g, kept
        may[np.isin(label, bad)] = False       # joining these made a pinch: leave them be and try again
    return None


def _apart(v: np.ndarray, f: np.ndarray) -> np.ndarray:
    """Corners that are separate corners of the surface but at exactly the same point, moved a hair apart.

    A cut can leave two pieces of surface touching at a point or along an edge (a pinch). The surface is still
    closed, through two corners that sit on the same spot, but a reader that joins corners by position (many do)
    makes them one and finds four faces on an edge. Each of those corners but one moves, by a quarter of its
    shortest edge and never more than NUDGE_MM, toward the middle of its own corners' neighbours, so it stays on
    its own piece of surface.
    """
    _, at, count = _unique_rows(v)
    if not len(v) or np.max(count) < 2:
        return v
    shared = np.flatnonzero(count[at] > 1)
    first = np.zeros(len(v), dtype=bool)
    first[np.unique(at, return_index=True)[1]] = True
    move = shared[~first[shared]]
    if not len(move):
        return v
    edges = f[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)
    edges = np.vstack([edges, edges[:, ::-1]])
    edges = edges[np.argsort(edges[:, 0], kind="stable")]
    lo, hi = np.searchsorted(edges[:, 0], move), np.searchsorted(edges[:, 0], move, side="right")
    v = v.copy()
    for i, s, e in zip(move.tolist(), lo.tolist(), hi.tolist(), strict=True):
        nbrs = np.unique(edges[s:e, 1])
        if not len(nbrs):
            continue
        toward = v[nbrs].mean(axis=0) - v[i]
        size = float(np.linalg.norm(toward))
        lengths = np.linalg.norm(v[nbrs] - v[i], axis=1)
        shortest = float(lengths[lengths > 0].min()) if (lengths > 0).any() else 0.0
        if size > 0 and shortest > 0:
            v[i] = v[i] + toward / size * min(NUDGE_MM, shortest / 4)
    return v


def _clean(mesh: trimesh.Trimesh) -> tuple[np.ndarray, np.ndarray, np.ndarray, bool]:
    """Vertices and faces as a slicer wants them: shared corners, no collapsed triangles, facing outward.

    A mesh that is already closed keeps its corners, less its edges of no length (``_collapse_specks``). One read from an STL is a triangle soup (every triangle
    with its own three vertices). Slicers read that as every edge open and offer to repair it, so identical
    corners are merged. Only exactly equal corners are merged, so a closed mesh stays closed; rounding them first
    would pull neighbours together and open cracks.

    Also returned: which of the mesh's faces each written face is, so per-face data can follow, and whether
    the triangles were flipped.
    """
    v = np.asarray(mesh.vertices, float) + 0.0                      # + 0.0 turns -0.0 into 0.0
    f = np.asarray(mesh.faces)
    if _closed(f):                                                  # already closed: only its specks of edges go
        uniq, kept = v, np.arange(len(f))
        tidy = _collapse_specks(v, f)
        if tidy is not None:
            uniq, f, kept = tidy
    else:
        uniq, inverse, _ = _unique_rows(v)
        uniq, inverse = _merge_close(uniq, inverse)
        f = inverse.reshape(-1)[f]
        kept = np.flatnonzero((f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 2] != f[:, 0]))
        f = f[kept]
        # merging a sliver's corners can fold its two sides onto each other: two triangles on the same three
        # corners, back to back. They enclose nothing and give their edges four faces, so both go (one stays if
        # there are three).
        _, twin, count = _unique_rows(_sorted_rows(f))
        first = np.zeros(len(f), dtype=bool)
        first[np.unique(twin, return_index=True)[1]] = True
        alone = (count[twin] == 1) | ((count[twin] % 2 == 1) & first)
        kept, f = kept[alone], f[alone]
        solid = _without_fins(uniq, f)
        kept, f = kept[solid], f[solid]
    uniq = _apart(uniq, f)
    a, b, c = (uniq[f[:, i]] for i in range(3))
    flipped =float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum()) < 0
    if flipped:                                                           # inside out: flip every triangle
        f = f[:, ::-1]
    used, f = np.unique(f, return_inverse=True)
    return uniq[used], f.reshape(-1, 3), kept, flipped


def _vertices_xml(v: np.ndarray) -> str:
    """The ``<vertex>`` list, each corner to a micron's thousandth (6 places), but never two corners alike.

    A part can have two corners less than a micron apart (one float step of the STL it was cached as, at the
    end of a sliver). At 6 places they would be written as the same point, and a reader that joins equal points
    would find four faces on their edges; those few corners are written in full instead, so they stay apart.
    """
    _, at, count = _unique_rows(np.round(v, DECIMALS))
    clash = count[at] > 1

    def full(i: int) -> str:
        x, y, z = v[i].tolist()
        return f'<vertex x="{x!r}" y="{y!r}" z="{z!r}"/>'
    return _rows_text(f'<vertex x="%.{DECIMALS}f" y="%.{DECIMALS}f" z="%.{DECIMALS}f"/>', v, clash, full)


Painted = Sequence[int] | np.ndarray | Mapping[int, "int | Sequence[int]"]


def mesh_block(mesh: trimesh.Trimesh, paint: Painted | None = None) -> MeshBlock:
    """The ``<mesh>`` of a part.

    ``paint`` gives faces a filament slot other than the part's own: a slot for every face (0 for the part's
    own colour), or a mapping from a face's number to its slot or its tree (see ``bambu.paint_code``).
    """
    v, f, kept, flipped = _clean(mesh)
    codes: dict[int, str] = {}              # by written face
    painted: set[int] = set()
    if paint is not None:
        if isinstance(paint, Mapping):
            given = dict(paint)
        else:
            slots = np.asarray(paint, dtype=int)
            if len(slots) != len(mesh.faces):
                raise ValueError("paint needs one filament slot for each face")
            given = {int(i): int(slots[i]) for i in np.flatnonzero(slots)}
        for at, face in enumerate(kept.tolist()):
            what = given.get(face)
            if what is None or what == 0:
                continue
            if isinstance(what, int | np.integer):
                if what < 0:
                    raise ValueError("a filament slot cannot be negative")
                painted.add(int(what))
                # a face of one colour says so twice: the core-spec material, and Bambu Studio's paint code
                codes[at] = f' pid="{MATERIALS_ID}" p1="{int(what) - 1}" paint_color="{bambu.paint_code(int(what))}"'
            elif not flipped:               # a tree is laid out on the corners as they were, so not on a flipped face
                painted.update(t for t in what if t > 0)
                codes[at] = f' paint_color="{bambu.paint_code(what)}"'
    verts = _vertices_xml(v)
    coded = np.zeros(len(f), dtype=bool)
    coded[list(codes)] = True

    def with_code(i: int) -> str:
        a, b, c = f[i].tolist()
        return f'<triangle v1="{a}" v2="{b}" v3="{c}"{codes[i]}/>'
    tris = _rows_text('<triangle v1="%d" v2="%d" v3="%d"/>', f, coded, with_code)
    lo, hi = (v.min(axis=0), v.max(axis=0)) if len(v) else (np.zeros(3), np.zeros(3))
    return MeshBlock(xml=f"<mesh><vertices>{verts}</vertices><triangles>{tris}</triangles></mesh>",
                     lo=(float(lo[0]), float(lo[1]), float(lo[2])), hi=(float(hi[0]), float(hi[1]), float(hi[2])),
                     painted=frozenset(painted), outline=packing.outline(v) if len(v) else None)


def part_file(path: Path, k: int) -> Path:
    """The ``k``-th file (0 is the first) of a plate file too big for one: ``all_colours.3mf``,
    ``all_colours_2.3mf``, ``all_colours_3.3mf`` ..."""
    return path if k == 0 else path.with_name(f"{path.stem}_{k + 1}{path.suffix}")


def _objects(model: IO[bytes], size: int = CHUNK) -> Iterator[tuple[int, bytes]]:
    """Each ``<object>`` of a 3MF's model, read a piece at a time: (its id, its XML)."""
    start_tag, end_tag = b'<object id="', b"</object>"
    buf = bytearray()
    scan = 0                     # where the search for the end of the object being read goes on from
    while True:
        start = buf.find(start_tag)
        end = buf.find(end_tag, max(start, scan)) if start >= 0 else -1
        if end < 0:
            scan = max(0, len(buf) - len(end_tag))
            data = model.read(size)
            if not data:
                return
            buf += data
            continue
        end += len(end_tag)
        head = start + len(start_tag)
        yield int(buf[head:buf.index(b'"', head)]), bytes(buf[start:end])
        del buf[:end]
        scan = 0


def layout(sizes: Sequence[tuple[float, float]], bed: tuple[float, float],
           clear: tuple[float, float] | None = None, gap: float = GAP_MM) -> list[tuple[int, float, float]]:
    """Put footprints on plates in rows, in the order given: the plate and low corner of each.

    A footprint that is alone on its plate is centred. One too big for the plate gets a plate to itself.
    ``clear`` is the low corner of a square at the back right of every plate that is left empty.
    """
    wide, deep = bed[0] - 2 * MARGIN_MM, bed[1] - 2 * MARGIN_MM

    def blocked(x: float, y: float, w: float, d: float) -> bool:
        return clear is not None and x + w > clear[0] - gap and y + d > clear[1] - gap

    placed: list[tuple[int, float, float]] = []
    plate, x, y, row, count = 0, MARGIN_MM, MARGIN_MM, 0.0, 0      # count: footprints on the current plate
    for w, d in sizes:
        if w > wide or d > deep:
            if count:
                plate += 1
            placed.append((plate, MARGIN_MM, MARGIN_MM))
            plate, x, y, row, count = plate + 1, MARGIN_MM, MARGIN_MM, 0.0, 0
            continue
        if count and (x + w > bed[0] - MARGIN_MM or blocked(x, y, w, d)):          # the row is full
            x, y, row = MARGIN_MM, y + row + gap, 0.0
        if count and (y + d > bed[1] - MARGIN_MM or blocked(x, y, w, d)):          # the plate is full
            plate, x, y, row, count = plate + 1, MARGIN_MM, MARGIN_MM, 0.0, 0
        placed.append((plate, x, y))
        x, row, count = x + w + gap, max(row, d), count + 1
    per_plate = np.bincount([p for p, _, _ in placed]) if placed else np.zeros(0, dtype=int)
    return [(p, (bed[0] - w) / 2, (bed[1] - d) / 2) if per_plate[p] == 1 and not blocked(px, py, w, d)
            else (p, px, py) for (p, px, py), (w, d) in zip(placed, sizes, strict=True)]


def slot_of(filaments: Sequence[Filament], color_name: str, material: str = "PLA") -> int:
    """The filament slot (1 is the first) holding ``color_name`` in ``material``."""
    for i, fil in enumerate(filaments):
        if fil.name == color_name and fil.material == material:
            return i + 1
    raise ValueError(f"no filament slot holds {color_name!r}" + ("" if material == "PLA" else f" in {material}"))


@dataclass
class _Entry:
    title: str
    slot: int
    lo: tuple[float, float, float]
    hi: tuple[float, float, float]
    painted: frozenset[int]
    copies: int
    group: int
    oids: list[int]                     # the object each copy is: one id for all copies, or one per copy
    outline: np.ndarray | None = None   # seen from above, for one that only fits across a plate
    settings: dict[str, str] | None = None     # Bambu Studio settings of its own (supports, a brim)
    pad: float = 0.0                    # room kept round it on the plate beyond the gap (its brim)
    cluster: Hashable | None = None     # copies kept beside those of the other entries of this cluster ...
    each: int = 1                       # ... this many of them with each

    def oid(self, copy: int) -> int:
        """The object copy ``copy`` is: its own, or the one all the copies are instances of."""
        return self.oids[copy] if len(self.oids) > 1 else self.oids[0]


class Plate:
    """A 3MF with several parts in it, each its own object on its own filament slot.

    Parts are written as they are added, so a whole set never has to be in memory at once. A part with
    ``copies`` is written once and put on the plates that many times (an instance each, see ``INSTANCES``).
    Closing packs every copy on as many plates as it needs (``packing``). Use it as a context manager.
    """

    def __init__(self, path: Path, title: str, filaments: Sequence[Filament],
                 meta: dict[str, str] | None = None, print_settings: dict[str, Any] | None = None,
                 gap_mm: float = GAP_MM, bed_mm: tuple[float, float, float] | None = None,
                 background: bool = False) -> None:
        """``print_settings`` go over the saved project's (Bambu Studio's own keys, like ``layer_height``);
        ``gap_mm`` is kept between parts (wider for parts with supports and brims, which spread); ``bed_mm`` is the
        printer's width, depth and height, which plates are packed to (the printer in use, if left out). With
        ``background`` the parts are written into the file by a thread of its own (``close`` waits for it)."""
        if not filaments:
            raise ValueError("a file needs at least one filament")
        self.path = path
        self.filaments = list(filaments)
        self.print_settings = dict(print_settings or {})
        self.gap_mm = gap_mm
        self.bed_mm = bed_mm or printer_settings.load().bed_mm
        self._entries: list[_Entry] = []
        self._next_id = FIRST_OBJECT_ID
        self.plates: list[list[int]] = []            # after close: the part (as numbered by ``add``) of each copy, per plate
        self.spots: dict[tuple[int, int], packing.Spot] = {}     # after close: (part, copy) -> its spot on its plate
        self.group_gaps: dict[int, float] = {}       # a group packed with another gap than ``gap_mm``
        self.by_object: set[int] = set()             # groups printed one piece at a time (Bambu's "by object")
        self.plate_groups: list[int] = []            # after close: the group of each plate
        # ``background``: the parts' meshes are compressed into the file by a thread of its own, so a set's plate
        # files are written side by side (zlib lets go of the GIL)
        self._writer = ThreadPoolExecutor(1, thread_name_prefix="plate") if background else None
        self._writes: list[Future] = []
        self._zip = zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=ZIP_LEVEL)
        self._zip.writestr("[Content_Types].xml", CONTENT_TYPES)
        self._zip.writestr("_rels/.rels", RELS)
        self._model = self._zip.open("3D/3dmodel.model", "w", force_zip64=True)
        metas = "".join(f"<metadata name={quoteattr(k)}>{escape(str(val))}</metadata>" for k, val in {
            "Application": bambu.application(), "BambuStudio:3mfVersion": "1", "Title": title, **CREDITS,
            **(meta or {})}.items())
        bases = "".join(f'<m:base name={quoteattr(fil.name)} displaycolor="#{fil.hex.lstrip("#").upper()}FF"/>'
                        for fil in self.filaments)
        self._head = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            f'<model unit="millimeter" xml:lang="en-US" xmlns="{CORE}" xmlns:m="{MATERIAL}" '
            f'xmlns:BambuStudio="{bambu.NAMESPACE}">{metas}<resources>'
            f'<m:basematerials id="{MATERIALS_ID}">{bases}</m:basematerials>').encode()
        self._model.write(self._head)
        self.files: list[tuple[Path, int]] = []      # after close: the file each plate is in, and its number there
        self._open = True

    def add(self, block: MeshBlock, title: str, slot: int, group: int = 0, copies: int = 1,
            settings: Mapping[str, str] | None = None, cluster: Hashable | None = None, each: int = 1) -> int:
        """Add a part on filament ``slot`` (1 is the first), ``copies`` times; returns its number (0 for the
        first part added). Parts of another ``group`` go on plates of their own, so a file can keep parts that
        change filament apart from those that don't. ``settings`` are Bambu Studio settings for this part alone
        (see ``bambu.model_settings``); a brim among them gets its width of room kept round it on the plate.
        Parts of one ``cluster`` are kept together (``packing``): the first copy of each with the first of the
        others, and so on, ``each`` copies of this one at a time (a cut part's pieces, and its pins)."""
        for s in {slot, *block.painted}:
            if not 1 <= s <= len(self.filaments):
                raise ValueError(f"filament slot {s} is not one of the file's {len(self.filaments)}")
        if copies < 1:
            raise ValueError("a part needs at least one copy")
        oids = []
        for _ in range(1 if INSTANCES and group not in self.by_object else copies):
            oid = self._next_id
            self._next_id += 1
            head = (f'<object id="{oid}" type="model" pid="{MATERIALS_ID}" pindex="{slot - 1}" '
                    f'name={quoteattr(title)}>').encode()
            if self._writer is None:
                self._write_object(head, block)
            else:                # written by this file's own thread, while the next parts are added
                self._writes.append(self._writer.submit(self._write_object, head, block))
            oids.append(oid)
        own = {str(k): str(v) for k, v in settings.items()} if settings else None
        pad = float(own.get("brim_width", 0)) if own and own.get("brim_type", "no_brim") != "no_brim" else 0.0
        self._entries.append(_Entry(title, slot, block.lo, block.hi, block.painted, copies, group, oids,
                                    block.outline, own, pad, cluster, each))
        return len(self._entries) - 1

    def _write_object(self, head: bytes, block: MeshBlock) -> None:
        self._model.write(head)
        for chunk in block.chunks():
            self._model.write(chunk)
        self._model.write(b"</object>")

    def _drain(self) -> None:
        """Wait for the parts still being written by this file's thread (and raise what went wrong there)."""
        if self._writer is None:
            return
        try:
            for w in self._writes:
                w.result()
        finally:
            self._writer.shutdown(wait=True, cancel_futures=True)
            self._writer, self._writes = None, []

    @property
    def slots_used(self) -> set[int]:
        """The filament slots the parts added so far need."""
        return {s for e in self._entries for s in (e.slot, *e.painted)}

    def _arrange(self, bed: tuple[float, float]) -> tuple[list[tuple[int, int, int, packing.Spot]],
                                                          tuple[float, float] | None]:
        """Pack every copy: (part, copy, plate, spot) for each, and where the prime tower stands if any plate
        has one. A group's plates are its own, and only a group that changes filament keeps the tower's corner free."""
        placed: list[tuple[int, int, int, packing.Spot]] = []
        first = 0                                       # the first plate of the group being laid out
        tower: tuple[float, float] | None = None
        for g, mine, corner, gap, sizes, outlines, together in self._groups(bed):
            if corner:
                tower = (bed[0] - MARGIN_MM - TOWER_INSET_MM, bed[1] - MARGIN_MM - TOWER_INSET_MM)
            spots = packing.pack(sizes, bed, gap, MARGIN_MM, corner, outlines, together)
            count: dict[int, int] = {}
            for spot in spots:
                if spot is not None:
                    count[spot.plate] = count.get(spot.plate, 0) + 1
            top = max(count, default=-1)
            for (i, c), size, spot in zip(mine, sizes, spots, strict=True):
                pad = self._entries[i].pad
                if spot is None:                        # too big for a plate's margins: a plate of its own
                    top += 1
                    spot = packing.Spot(top, max(0.0, (bed[0] - size[0]) / 2 + pad),
                                        max(0.0, (bed[1] - size[1]) / 2 + pad))
                    pad = 0.0
                elif spot.angle:                        # across the plate: packing put it, in the middle if alone
                    pass
                elif count[spot.plate] == 1:            # alone on its plate: in the middle, unless the tower is there
                    mid = packing.centre(spot, size, bed)
                    w, d = (size[1], size[0]) if mid.turned else size
                    if corner is None or mid.x + w + gap <= corner[0] or mid.y + d + gap <= corner[1]:
                        spot = mid
                if pad and not spot.angle:              # the part sits inside the room kept for its brim
                    spot = packing.Spot(spot.plate, spot.x + pad, spot.y + pad, spot.turned)
                placed.append((i, c, first + spot.plate, spot))
            self.plate_groups += [g] * (top + 1)
            first += top + 1
        return placed, tower

    def _groups(self, bed: tuple[float, float]) -> Iterator[tuple[int, list[tuple[int, int]], tuple[float, float] | None,
                                                                   float, list[tuple[float, float]],
                                                                   list[np.ndarray | None], list[Hashable | None] | None]]:
        """Each group's copies, as ``packing.pack`` packs them: (group, its copies (part, copy), the prime tower's
        corner if it has one, the gap, each copy's footprint and outline, and the cluster each copy is kept with, or
        None when none is)."""
        for g in sorted({e.group for e in self._entries}):
            mine = [(i, c) for i, e in enumerate(self._entries) if e.group == g for c in range(e.copies)]
            used = {s for i, _ in mine for s in (self._entries[i].slot, *self._entries[i].painted)}
            # (a plate printed by object has no prime tower: Bambu Studio purges into the chute)
            corner = (bed[0] - MARGIN_MM - TOWER_MM, bed[1] - MARGIN_MM - TOWER_MM) \
                if len(used) > 1 and g not in self.by_object else None
            gap = self.group_gaps.get(g, self.gap_mm)
            sizes = [(self._entries[i].hi[0] - self._entries[i].lo[0] + 2 * self._entries[i].pad,
                      self._entries[i].hi[1] - self._entries[i].lo[1] + 2 * self._entries[i].pad) for i, _ in mine]
            padded: dict[int, np.ndarray | None] = {}       # one outline a part, shared by its copies
            for i, _ in mine:
                if i not in padded:
                    padded[i] = self._padded(i)
            outlines = [padded[i] for i, _ in mine]
            together: list[Hashable | None] = [
                None if (e := self._entries[i]).cluster is None else (e.cluster, c // e.each) for i, c in mine]
            yield g, mine, corner, gap, sizes, outlines, together if any(t is not None for t in together) else None

    def packing_asked(self) -> list[tuple]:
        """What ``close`` will ask ``packing.pack`` for: the arguments of each call, so they can be worked out
        ahead, side by side (``packing.remember``)."""
        bed = self.bed_mm[:2]
        return [(sizes, bed, gap, MARGIN_MM, corner, outlines, together)
                for _, _, corner, gap, sizes, outlines, together in self._groups(bed)]

    def _padded(self, i: int) -> np.ndarray | None:
        """Entry ``i``'s outline grown by its pad (``packing.grown``)."""
        e = self._entries[i]
        return None if e.outline is None else packing.grown(e.outline, e.pad)

    def _transform(self, i: int, spot: packing.Spot, ox: float, oy: float) -> str:
        """The build item's transform for a copy of entry ``i``: turned as ``spot`` says, its box on the spot."""
        e = self._entries[i]
        if spot.angle:            # turned by the angle about z: x' = c x - s y, y' = s x + c y
            c, s = float(np.cos(np.radians(spot.angle))), float(np.sin(np.radians(spot.angle)))
            ring = self._padded(i)
            if ring is None:
                ring = np.array([[e.lo[0], e.lo[1]], [e.hi[0], e.lo[1]], [e.hi[0], e.hi[1]], [e.lo[0], e.hi[1]]])
            low = packing.turn(ring, spot.angle).min(axis=0)          # the low corner packing placed
            return (f"{c:.9f} {s:.9f} 0 {-s:.9f} {c:.9f} 0 0 0 1 "
                    f"{ox + spot.x - low[0]:.6f} {oy + spot.y - low[1]:.6f} {-e.lo[2]:.6f}")
        if spot.turned:           # a quarter turn about z: x' = -y, y' = x, then the low corner on the spot
            return f"0 1 0 -1 0 0 0 0 1 {ox + spot.x + e.hi[1]:.6f} {oy + spot.y - e.lo[0]:.6f} {-e.lo[2]:.6f}"
        return f"1 0 0 0 1 0 0 0 1 {ox + spot.x - e.lo[0]:.6f} {oy + spot.y - e.lo[1]:.6f} {-e.lo[2]:.6f}"

    def close(self) -> list[list[int]]:
        """Pack the copies onto plates and write the rest of the file. Returns, for each plate, the number
        (see ``add``) of the part each copy on it is.

        More than ``MAX_PLATES`` plates go in several files (``part_file``), ``MAX_PLATES`` to a file, as Bambu
        Studio can't open more: ``files`` says which file each plate is in, and its number there."""
        if not self._open:
            return self.plates
        self._open = False
        self._drain()
        placed, tower = self._arrange(self.bed_mm[:2])
        n_plates = max((p for _, _, p, _ in placed), default=-1) + 1
        firsts = list(range(0, n_plates, MAX_PLATES)) or [0]
        if len(firsts) == 1:
            self._finish(self._zip, self._model, placed, range(n_plates), tower)
        else:                # the objects are in the file already: each part file copies those it needs
            self._model.write(b"</resources><build></build></model>")
            self._model.close()
            self._zip.close()
            whole = self.path.with_name(self.path.name + ".whole")
            os.replace(self.path, whole)
            try:
                for k, first in enumerate(firsts):
                    self._write_part(whole, part_file(self.path, k), placed,
                                     range(first, min(first + MAX_PLATES, n_plates)), tower)
            finally:
                whole.unlink(missing_ok=True)
        plates: list[list[int]] = [[] for _ in range(n_plates)]
        for i, _c, plate, _spot in sorted(placed, key=lambda p: (p[2], self._entries[p[0]].slot, p[0], p[1])):
            plates[plate].append(i)
        self.files = [(part_file(self.path, n // MAX_PLATES), n % MAX_PLATES + 1) for n in range(n_plates)]
        k = len(firsts)
        while part_file(self.path, k).is_file():     # parts left from an earlier, bigger file
            part_file(self.path, k).unlink()
            k += 1
        self.plates = plates
        self.spots = {(i, c): spot for i, c, _, spot in placed}
        return plates

    def _finish(self, zf: zipfile.ZipFile, model: IO[bytes], placed: list[tuple[int, int, int, packing.Spot]],
                plates: range, tower: tuple[float, float] | None) -> None:
        """Write the build of these plates (numbered from 1 in this file), close the model, add the project's
        settings and close ``zf``."""
        bed = self.bed_mm[:2]
        on_plate: list[list[tuple[int, int]]] = [[] for _ in plates]     # (object id, instance) in build order
        items, used = [], set()
        instances: dict[int, int] = {}            # an object's copies are its instances 0, 1, 2 ... in build order
        mine = [p for p in placed if p[2] in plates]
        # the build list: by plate, then colour, then the order added
        for i, c, plate, spot in sorted(mine, key=lambda p: (p[2], self._entries[p[0]].slot, p[0], p[1])):
            e = self._entries[i]
            local = plate - plates.start
            ox, oy = bambu.plate_origin(local, len(plates), bed)
            oid = e.oid(c)
            items.append(f'<item objectid="{oid}" transform="{self._transform(i, spot, ox, oy)}" printable="1"/>')
            instance = instances.get(oid, 0)
            instances[oid] = instance + 1
            on_plate[local].append((oid, instance))
            used.add(oid)
        model.write(f'</resources><build>{"".join(items)}</build></model>'.encode())
        model.close()
        whole = plates.start == 0 and plates.stop >= max((p for _, _, p, _ in placed), default=-1) + 1
        objects = [(oid, e.title, e.slot, e.settings) for e in self._entries for oid in e.oids
                   if whole or oid in used]
        groups = self.plate_groups[plates.start:plates.stop]
        sequence = [{"print_sequence": "by object"} if g in self.by_object else {} for g in groups]
        zf.writestr("Metadata/model_settings.config", bambu.model_settings(objects, on_plate, sequence))
        zf.writestr("Metadata/project_settings.config",
                    bambu.project_settings([fil.hex for fil in self.filaments], max(len(plates), 1), tower,
                                           self.print_settings, self.bed_mm,
                                           materials=[fil.material for fil in self.filaments]))
        zf.close()

    def _write_part(self, whole: Path, path: Path, placed: list[tuple[int, int, int, packing.Spot]],
                    plates: range, tower: tuple[float, float] | None) -> None:
        """One file of a plate file too big for one: these plates, and the objects on them copied from ``whole``."""
        oids = {self._entries[i].oid(c) for i, c, p, _ in placed if p in plates}
        zf = zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=ZIP_LEVEL)
        try:
            zf.writestr("[Content_Types].xml", CONTENT_TYPES)
            zf.writestr("_rels/.rels", RELS)
            model = zf.open("3D/3dmodel.model", "w", force_zip64=True)
            model.write(self._head)
            with zipfile.ZipFile(whole) as src, src.open("3D/3dmodel.model") as objects:
                for oid, xml in _objects(objects):
                    if oid in oids:
                        model.write(xml)
            self._finish(zf, model, placed, plates, tower)
        except BaseException:
            zf.close()
            path.unlink(missing_ok=True)
            raise

    def __enter__(self) -> Plate:
        return self

    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None,
                 tb: TracebackType | None) -> None:
        if exc_type is None:
            self.close()
        elif self._open:                   # half a file is worse than none
            self._open = False
            try:
                self._drain()
            except Exception:  # noqa: BLE001 - the error being raised already says what went wrong
                pass
            self._model.close()
            self._zip.close()
            self.path.unlink(missing_ok=True)


def write_3mf(path: Path, mesh: trimesh.Trimesh | MeshBlock, title: str, color_name: str, color_hex: str,
              meta: dict[str, str] | None = None, *, filaments: Sequence[Filament] | None = None,
              paint: Painted | None = None, settings: Mapping[str, str] | None = None,
              material: str = "PLA") -> None:
    """One part in a file, centred on the plate (across it, at an angle, when that is the only way it fits).

    ``filaments`` are the file's filament slots, and the part goes on the one named ``color_name`` (in
    ``material``: a cloth part's is TPU); left
    out, the part's own colour is the only slot. ``paint`` gives faces another slot (see ``mesh_block``).
    ``settings`` are Bambu Studio settings for the part alone (see ``Plate.add``).
    """
    slots = list(filaments) if filaments else [Filament(color_name, color_hex, material)]
    block = mesh if isinstance(mesh, MeshBlock) else mesh_block(mesh, paint)
    with Plate(path, title, slots, meta) as plate:
        plate.add(block, title, slot_of(slots, color_name, material), settings=settings)
