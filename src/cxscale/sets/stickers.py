"""A model's stickers, printed on the parts they're stuck to.

In a model file (.ldr, .mpd, .io) a sticker is a piece of its own: a paper-thin slab with a print, placed on the face
of another piece. On its own it can't be printed. So before a build, each sticker is found the piece it sits on, and
that piece becomes a part of its own: the part with the sticker on it, as LDraw draws its own stickered parts (the
part, then the sticker where it goes). Such a part is built as the plain part (a sticker adds no shape) with the
sticker's print painted on, each colour on its filament, as a printed part is.

The part is written to CXscale's cache (``ldraw.stuck_dir``) as ``<part>-st<8 hex>.dat``, the hex from the part, its
stickers and where they go, so the same stickers in the same places are the same part in every set and build.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

import numpy as np

from cxscale.library.ldraw import MAIN_COLOUR, Library, stuck_dir
from cxscale.sets import colors
from cxscale.sets.model import SetDef, SetPart, Step

ON_TOLERANCE_LDU = 2.0      # a sticker's middle is on a piece when within this of the piece's box (it lies on a face)
CODE_OF = {name: code for code, name in colors.BY_CODE.items()}


@dataclass
class Stuck:
    """What ``stick`` did."""
    parts: int = 0              # pieces that now carry stickers
    stickers: int = 0           # stickers put on them
    loose: list[str] = field(default_factory=list)     # stickers on nothing found: left out


def _box(library: Library, pid: str, cache: dict[str, tuple[np.ndarray, np.ndarray] | None]):
    if pid not in cache:
        from cxscale.sets.preview import _boxes

        got = _boxes(library, [pid]).get(pid)
        cache[pid] = (np.array(got[0], float), np.array(got[1], float)) if got else None
    return cache[pid]


def _line(code: int, m: np.ndarray, ref: str) -> str:
    """An LDraw type 1 line placing ``ref`` by ``m`` (4x4)."""
    nums = [m[0, 3], m[1, 3], m[2, 3], *m[0, :3], *m[1, :3], *m[2, :3]]
    return f"1 {code} " + " ".join(f"{round(float(v), 4):g}" for v in nums) + f" {ref}.dat"


def _write(library: Library, host: str, stickers: list[tuple[str, int, np.ndarray]]) -> str:
    """The part ``host`` with ``stickers`` (sticker part, colour code, placement on the part) on it, written to the
    cache when it isn't there yet; returns its id."""
    lines = [_line(code, rel, sid) for sid, code, rel in sorted(stickers, key=lambda x: (x[0], x[2].round(3).tobytes()))]
    real = library.resolve_part(host) or host
    digest = hashlib.sha1("\n".join([real, *lines]).encode()).hexdigest()[:8]
    pid = f"{host}-st{digest}"
    names = ", ".join(dict.fromkeys(library.name(s) for s, _, _ in stickers))
    text = "\n".join([f"0 {library.name(real)} with {names}", f"0 Name: {pid}.dat",
                      "0 Author: CXscale (a model's stickers on the part they're stuck to)",
                      _line(MAIN_COLOUR, np.eye(4), real), *lines]) + "\n"
    folder = stuck_dir()
    path = folder / f"{pid}.dat"
    try:
        if not path.is_file() or path.read_text(encoding="latin-1") != text:
            folder.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="latin-1")
    except OSError:
        return host                 # can't write it: the part stays plain
    library.forget(pid)
    return pid


def test(library: Library | None = None):
    """Whether a part is a sticker on its own, as ``library`` (by default the one in the settings) says; with no
    library, nothing is."""
    if library is None:
        from cxscale.sets.model3d import _library

        library = _library()
    seen: dict[str, bool] = {}

    def is_sticker(pid: str) -> bool:
        if library is None:
            return False
        if pid not in seen:
            real = library.resolve_part(pid)
            seen[pid] = real is not None and library.is_sticker(real)
        return seen[pid]
    return is_sticker


def stick(s: SetDef, library: Library | None) -> tuple[SetDef, Stuck]:
    """``s`` with each sticker of its model put on the piece it's stuck to (see the module's notes): by its
    building steps, or else its places (``placed``: a model with no STEP lines, or one put with a parts list). A set
    with no places or no stickers comes back as it is."""
    done = Stuck()
    key = "steps" if s.steps else "placed"
    places: list[Step] = getattr(s, key)
    if library is None or not places:
        return s, done
    sticker = test(library)
    where = [(n, i, pc) for n, st in enumerate(places) for i, pc in enumerate(st.pieces)]
    found = [(n, i, pc) for n, i, pc in where if sticker(pc.id)]
    if not found:
        return s, done
    boxes: dict[str, tuple[np.ndarray, np.ndarray] | None] = {}
    hosts, host_boxes = [], []
    for n, i, pc in where:
        hb = None if sticker(pc.id) else _box(library, pc.id, boxes)
        if hb is not None:
            hosts.append((n, i, pc))
            host_boxes.append(hb)
    if hosts:
        mats = np.array([np.asarray(pc.matrix, float).reshape(4, 4) for _, _, pc in hosts])
        inv = np.linalg.inv(mats)
        lo = np.array([b[0] for b in host_boxes]) - ON_TOLERANCE_LDU
        hi = np.array([b[1] for b in host_boxes]) + ON_TOLERANCE_LDU
    on: dict[int, list[tuple[str, int, np.ndarray]]] = {}       # host's place in ``hosts`` -> its stickers
    gone: set[tuple[int, int]] = set()
    for n, i, pc in found:
        m = np.asarray(pc.matrix, float).reshape(4, 4)
        box = _box(library, pc.id, boxes)
        middle = m @ np.append((box[0] + box[1]) / 2 if box else np.zeros(3), 1.0)
        best = None
        if hosts:
            local = np.einsum("hij,j->hi", inv, middle)[:, :3]          # the sticker's middle in each piece's frame
            inside = np.all((local >= lo) & (local <= hi), axis=1)
            if inside.any():
                # nearest a face of its box (a sticker lies on a face), then the piece from the nearest step
                face = np.minimum(local - lo, hi - local).min(axis=1) - ON_TOLERANCE_LDU
                apart = np.array([abs(h[0] - n) for h in hosts])
                order = np.lexsort((apart, np.round(np.abs(face), 2)))
                best = next((int(k) for k in order if inside[k]), None)
        gone.add((n, i))
        if best is None:
            done.loose.append(f"{pc.id} {library.name(library.resolve_part(pc.id) or pc.id)}".strip())
            continue
        code = CODE_OF.get(pc.color, MAIN_COLOUR)       # its own colour (its background), else the part's
        on.setdefault(best, []).append((library.resolve_part(pc.id) or pc.id, code, inv[best] @ m))
        done.stickers += 1

    renamed: dict[tuple[int, int], str] = {}
    for k, stickers in on.items():
        n, i, pc = hosts[k]
        renamed[(n, i)] = _write(library, pc.id, stickers)
    done.parts = sum(1 for (n, i), new in renamed.items() if new != places[n].pieces[i].id)

    # the steps: each sticker taken off, each piece it is on renamed; the parts list to match (a parts list with a
    # model put with it has the sticker sheet, not each sticker: only what it has is taken off it)
    steps = [Step(pieces=[pc.model_copy(update={"id": renamed.get((n, i), pc.id)}) for i, pc in enumerate(st.pieces)
                          if (n, i) not in gone]) for n, st in enumerate(places)]
    count: dict[tuple[str, str], int] = {}
    for p in s.parts:
        count[(p.id, p.color)] = count.get((p.id, p.color), 0) + p.qty

    def take(key: tuple[str, str]) -> bool:
        if count.get(key, 0) > 0:
            count[key] -= 1
            return True
        return False

    for _, _, pc in found:
        take((pc.id, pc.color))
    for (n, i), new in renamed.items():
        old = places[n].pieces[i]
        if new != old.id and take((old.id, old.color)):
            count[(new, old.color)] = count.get((new, old.color), 0) + 1
    parts = [SetPart(id=pid, color=c, qty=q) for (pid, c), q in count.items() if q > 0]
    out = s.model_validate(s.model_dump() | {"parts": [p.model_dump() for p in parts],
                                             key: [st.model_dump() for st in steps if st.pieces]})
    return out, done

