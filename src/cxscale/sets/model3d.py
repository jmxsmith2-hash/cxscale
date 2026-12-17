"""The set as a 3D model, for the window's model view: every piece where the model file puts it, in the set's colours
as they are now (so a recolour shows), and whether it has come off the printer yet, from the printing tracker of the
build at that scale.

A parts list doesn't say where its pieces go. Put a model file with it (``store.place``: the set's own model, say
from the LDraw library's official models or BrickLink Studio) and they go where that puts them; else they are packed
together into one block about as big as the pieces take up (``packed``), or laid out in rows (``tray``).

Each part's shape is LDraw's own (curves as LDraw draws them), welded and kept in the cache as a small binary file
(``geometry``): four bytes ``CXG1``, the corner and triangle counts (two little-endian uint32), the corners
(float32 x, y, z in LDraw units) and the triangles (uint32 corner numbers). A printed part, or one with a model's
stickers on it, then has its print: ``PNT1``, the count of its triangles (uint32), their corners (float32, nine
each) and the colour of each (uint32 0xRRGGBB). The pieces are placed in LDraw units with
LDraw's axes (y down); the window turns them over and scales them to millimetres.
"""

from __future__ import annotations

import struct
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np
from pydantic import BaseModel

from cxscale.core import settings as settings_mod
from cxscale.core.paths import cache_dir
from cxscale.core.scale import label, mm_per_ldu
from cxscale.core.tolerance import Tolerance
from cxscale.sets import colors
from cxscale.sets.model import SetDef

MAGIC = b"CXG1"
PRINT = b"PNT1"
FORMAT = 2                  # bump when the cached shapes' contents change
TRAY_GAP_LDU = 10.0         # between parts on the tray
TRAY_MIN_LDU = 200.0        # a tray row is at least this wide (10 studs), else about as wide as the tray is deep
IDENTITY = [1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0]


class Piece(BaseModel):
    part: str
    color: str
    hex: str
    trans: bool = False
    matrix: list[float]         # 4x4, row by row, LDraw units
    step: int = 0               # its building step (0 the first); the tray's pieces come after the last
    printed: bool = False


class ModelScene(BaseModel):
    set_id: str
    name: str
    scale: float
    scale_label: str
    mm_per_ldu: float           # at this scale; LDraw units to millimetres
    layout: str                 # model (the set's own model file) | placed (a model file put with a parts list) |
    #                             packed (a parts list packed into a block) | tray (a parts list laid out in rows)
    steps: int                  # building steps (0 for a parts list with no model file)
    loose: int = 0              # pieces with no place in the model file, beside it
    pieces: list[Piece]
    parts: dict[str, list[list[float]]]     # part -> its box in LDraw units [low corner, high corner]
    names: dict[str, str] = {}              # part -> its name in LDraw
    missing: list[str]          # parts with no shape (not in LDraw): not drawn
    build: str = ""             # the build whose tracker says what is printed ("" when there is none at this scale)
    printed: int = 0
    tracked: bool = False       # the build has a tracker with anything ticked


def _library():
    from cxscale.library.ldraw import Library

    root = settings_mod.ldraw_dir(settings_mod.load())
    return Library(root, round_curves=False) if root else None


SHARED_S = 60.0     # a library kept for the shapes asked for together (a model's): dropped once unused this long

_shared_lock = threading.Lock()
_shared: list[Any] = [None, None, 0.0]      # LDraw folder, its library, when last used


def _shared_library():
    """One library for the shapes the window asks for together: a model page asks for each of its parts at once,
    and they share most of what they're made of (studs, edges, curves), read once instead of once a part. Dropped
    once a minute goes by unused, so a changed LDraw library is read afresh. Call it holding ``_shared_lock``."""
    root = settings_mod.ldraw_dir(settings_mod.load())
    if root is None:
        return None
    now = time.monotonic()
    if _shared[1] is None or _shared[0] != str(root) or now - _shared[2] > SHARED_S:
        _shared[:2] = [str(root), _library()]
    _shared[2] = now
    return _shared[1]


def geometry(pid: str, library=None) -> bytes | None:
    """A part's shape (see the module's notes), from the cache when its LDraw file hasn't changed; None when LDraw
    has no such part.

    With no ``library``, the window's shared one, one part at a time: Python runs one thread at a time, so six
    asked for at once, each reading LDraw on its own, took 3.4 times as long as one after another."""
    if library is None:
        with _shared_lock:
            library = _shared_library()
            return None if library is None else _geometry(pid, library)
    return _geometry(pid, library)


def _geometry(pid: str, library) -> bytes | None:
    from cxscale.library.geometry import weld

    real = library.resolve_part(pid)
    file = library.part_path(real) if real else None
    if file is None:
        return None
    stamp = Path(file).stat().st_mtime_ns
    folder = cache_dir() / "geometry"
    kept = folder / f"{real}.{stamp}.v{FORMAT}.bin"
    if kept.is_file():
        return kept.read_bytes()
    loaded = library.load_part(real)
    if loaded is None or not len(loaded[0]):
        return None
    v, f = weld(np.asarray(loaded[0], dtype=float))
    data = MAGIC + struct.pack("<II", len(v), len(f)) + v.astype("<f4").tobytes() + f.astype("<u4").tobytes()
    data += _print(library, real)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob(f"{real}.*.bin"):
            old.unlink(missing_ok=True)
        kept.write_bytes(data)
    except OSError:
        pass
    return data


def _print(library, real: str) -> bytes:
    """A part's print (see the module's notes), or nothing when it has none."""
    try:
        painted = library.load_painted(real)
    except Exception:  # noqa: BLE001 - a print that can't be read leaves the part plain
        painted = None
    if painted is None or not len(painted[0]):
        return b""
    tris, codes = painted
    hexes = {}
    for code in set(codes.tolist()):
        known = library.colour(int(code)) or colors.of_code(int(code))
        hexes[code] = int(known[1].lstrip("#"), 16) if known else 0x9BA19D
    rgb = np.array([hexes[c] for c in codes.tolist()], dtype="<u4")
    return PRINT + struct.pack("<I", len(tris)) + np.asarray(tris, dtype="<f4").tobytes() + rgb.tobytes()


def _printed(set_id: str, scale: float, tol: Tolerance) -> tuple[dict[tuple[str, str], int], str, bool]:
    """(part, colour) -> whole copies off the printer, from the build's tracker; and the build's folder ("" when
    there is no build), and whether anything is ticked."""
    from cxscale.sets import progress
    from cxscale.sets.buildinfo import out_folder

    try:
        copies, any_ticked = progress.printed_copies(set_id, scale, tol)
    except progress.NotBuilt:
        return {}, "", False
    return copies, out_folder(set_id, scale, tol).name, any_ticked


def _tray(rest: list[tuple[str, str]], boxes: dict[str, list[list[float]]], start_x: float) -> list[tuple[str, str, list[float]]]:
    """Pieces laid out in rows, biggest first, each standing on the floor (LDraw's y down: its box's bottom at 0).
    The rows are about as wide as the tray ends up deep."""
    order = sorted(rest, key=lambda pc: -float(np.prod(np.ptp(np.array(boxes[pc[0]]), axis=0))))
    area = sum((boxes[p][1][0] - boxes[p][0][0] + TRAY_GAP_LDU) * (boxes[p][1][2] - boxes[p][0][2] + TRAY_GAP_LDU)
               for p, _ in rest)
    widest = max((boxes[p][1][0] - boxes[p][0][0] for p, _ in rest), default=0.0)
    width = max(TRAY_MIN_LDU, widest, 1.15 * float(np.sqrt(area)))
    out = []
    x = z = 0.0
    row_depth = 0.0
    for pid, color in order:
        lo, hi = np.array(boxes[pid][0]), np.array(boxes[pid][1])
        w, d = hi[0] - lo[0], hi[2] - lo[2]
        if x > 0 and x + w > width:
            x, z, row_depth = 0.0, z + row_depth + TRAY_GAP_LDU, 0.0
        m = list(IDENTITY)
        m[3], m[7], m[11] = start_x + x - lo[0], -hi[1], z - lo[2]
        out.append((pid, color, m))
        x += w + TRAY_GAP_LDU
        row_depth = max(row_depth, d)
    return out


def _packed(rest: list[tuple[str, str]], boxes: dict[str, list[list[float]]], start_x: float) -> list[tuple[str, str, list[float]]]:
    """Pieces stacked together into one block: the biggest first, each set down where it sits lowest on what is
    there already (turned a quarter round when that sits lower), within a square about as wide as the block ends up
    tall and a half. It is as big as the pieces take up, not the model's shape."""
    from numpy.lib.stride_tricks import sliding_window_view

    if not rest:
        return []
    size = {pid: np.ptp(np.array(boxes[pid]), axis=0) for pid, _ in rest}
    volume = sum(float(np.prod(size[p])) for p, _ in rest)
    widest = max(max(size[p][0], size[p][2]) for p, _ in rest)
    side = max(widest, (volume / 0.7 / 0.7) ** (1 / 3))       # 0.7 as tall as wide; 0.7 of it filled
    cell = max(2.0, side / 48)                                  # the height map's squares, in LDU
    n = int(np.ceil(side / cell))
    top = np.zeros((n, n))                                      # how high the stack is over each square (x, z)
    order = sorted(rest, key=lambda pc: (-float(size[pc[0]][0] * size[pc[0]][2]), -float(size[pc[0]][1]), pc[1], pc[0]))
    tie = np.add.outer(np.arange(n), np.arange(n)) * 1e-6       # level with each other: nearest the corner
    out = []
    for pid, color in order:
        lo, hi = boxes[pid]
        w, h, d = (float(v) for v in size[pid])
        best: tuple[float, bool, int, int, int, int] | None = None
        for turned in (False, True):
            fw, fd = (d, w) if turned else (w, d)
            cw, cd = min(n, max(1, int(np.ceil(fw / cell - 1e-6)))), min(n, max(1, int(np.ceil(fd / cell - 1e-6))))
            # the highest point under the piece at each place: along x, then along z (the same, much quicker)
            under = sliding_window_view(sliding_window_view(top, cw, axis=0).max(axis=2), cd, axis=1).max(axis=2)
            score = under + tie[:under.shape[0], :under.shape[1]]
            at = np.unravel_index(int(np.argmin(score)), score.shape)
            if best is None or under[at] < best[0] - 1e-6:
                best = (float(under[at]), turned, int(at[0]), int(at[1]), cw, cd)
        assert best is not None
        base, turned, i, j, cw, cd = best
        top[i:i + cw, j:j + cd] = base + h
        x, z = i * cell, j * cell
        m = list(IDENTITY)
        if turned:      # a quarter turn about y: x' = z, z' = -x
            m[0], m[2], m[8], m[10] = 0.0, 1.0, -1.0, 0.0
            m[3], m[11] = start_x + x - lo[2], z + hi[0]
        else:
            m[3], m[11] = start_x + x - lo[0], z - lo[2]
        m[7] = -base - hi[1]
        out.append((pid, color, m))
    return out


ARRANGE = ("packed", "tray")


def scene(s: SetDef, scale: float, tol: Tolerance | None = None, arrange: str = "packed") -> ModelScene:
    """The set at ``scale`` as pieces to draw. ``tol``: the build whose tracker says what is printed (by default
    the clearance a build at that scale would use). ``arrange``: how pieces with no place go (``ARRANGE``)."""
    if arrange not in ARRANGE:
        raise ValueError(f"arrange is one of {', '.join(ARRANGE)}")
    from cxscale.sets import stickers
    from cxscale.sets.preview import _boxes

    st = settings_mod.load()
    tol = tol or s.tolerance_for(scale, st.clearance_by_scale)
    library = _library()
    s, _ = stickers.stick(s, library)       # as a build has them: each sticker on its piece, which is a part of its own
    places = s.steps or s.placed
    ids = list(dict.fromkeys([*s.part_ids(), *(pc.id for step in places for pc in step.pieces)]))
    raw = _boxes(library, ids) if library is not None else {}
    boxes = {pid: [list(lo), list(hi)] for pid, (lo, hi) in raw.items()}
    missing = sorted(p for p in ids if p not in boxes)

    placed: list[tuple[str, str, list[float], int]] = []
    left: dict[tuple[str, str], int] = {}
    for p in s.parts:
        left[(p.id, p.color)] = left.get((p.id, p.color), 0) + p.qty
    for n, step in enumerate(places):
        for pc in step.pieces:
            placed.append((pc.id, pc.color, list(pc.matrix), n))
            if left.get((pc.id, pc.color), 0) > 0:
                left[(pc.id, pc.color)] -= 1
    rest = [(pid, c) for (pid, c), n in left.items() if pid in boxes for _ in range(n)]
    start = 0.0
    if placed:
        xs = [m[3] + boxes[pid][1][0] for pid, _, m, _ in placed if pid in boxes]
        start = (max(xs) if xs else 0.0) + 4 * TRAY_GAP_LDU
    lay = _packed if arrange == "packed" else _tray
    placed += [(pid, c, m, len(places)) for pid, c, m in lay(rest, boxes, start)]

    copies, build, ticked = _printed(s.id, scale, tol)
    pieces = []
    for pid, color, m, n in placed:
        if pid not in boxes:
            continue
        done = copies.get((pid, color), 0) > 0          # the same part in the same colour, in building order
        if done:
            copies[(pid, color)] -= 1
        pieces.append(Piece(part=pid, color=color, hex=colors.hex_of(color), trans=color.startswith("trans-"),
                            matrix=m, step=n, printed=done))
    for piece in pieces:       # copies printed in a colour the set no longer has (recoloured since): by the part
        if piece.printed:
            continue
        other = next((k for k, k_n in copies.items() if k[0] == piece.part and k_n > 0), None)
        if other is not None:
            copies[other] -= 1
            piece.printed = True
    drawn = list(dict.fromkeys(pc.part for pc in pieces))
    names = {}
    for pid in drawn:
        real = library.resolve_part(pid) if library is not None else None
        names[pid] = library.name(real) if real else ""
    return ModelScene(set_id=s.id, name=s.name, scale=scale, scale_label=label(scale), mm_per_ldu=mm_per_ldu(scale),
                      layout="model" if s.steps or s.placed_own else "placed" if s.placed else arrange, steps=len(places),
                      loose=sum(pc.step == len(places) for pc in pieces) if places else 0, pieces=pieces,
                      parts={p: boxes[p] for p in drawn}, names=names, missing=missing,
                      build=build, printed=sum(pc.printed for pc in pieces), tracked=ticked)
