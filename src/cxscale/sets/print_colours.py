"""Fitting a printed part's colours into the AMS.

A printed LDraw part is painted on the 3MF, each colour on its own filament, so the part needs its own colour
plus every print colour loaded at once. When that is more than the AMS holds, the least important print colours
are merged into the closest ones that are kept, so the part prints in one go.

Importance is how far a colour is from the one it would merge into (CIE Lab), times the square root of how much
surface it covers: a small detail of a very different colour (a red button on a grey chest) outweighs a bigger patch
of a shade next to another (metallic silver beside pearl grey). With the area itself, small details always went
first, however much they stood out.
The part's own colour is never lost. Everything here is plain numbers, with no mesh or file work.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

import numpy as np

from cxscale.library.paint import SPLIT, Paint, Tree
from cxscale.minifigure import photo

DUPLICATE_DE = 1.0          # colours this close look the same, so they are one filament whatever the limit
AREA_POWER = 0.5            # fit_print: a merge costs colour distance x area ** AREA_POWER (1 lost small details)


def _lab(hex_colour: str) -> np.ndarray:
    return photo.lab(np.array(photo.hex_rgb(hex_colour), dtype=np.float64))


def _setup(own_hex: str, prints: Sequence[tuple[str, float]]) -> tuple[dict[int, np.ndarray], dict[int, float]]:
    labs = {0: _lab(own_hex), **{i + 1: _lab(h) for i, (h, _) in enumerate(prints)}}
    area = {i + 1: float(a) for i, (_, a) in enumerate(prints)}
    area[0] = float("inf")          # the part's own colour is the surface itself: it takes in, and is never taken in
    return labs, area


def same_look(own_hex: str, hexes: Sequence[str]) -> dict[int, int]:
    """Print colours (numbered from 1) that look the same as the part's own colour or an earlier print colour
    (within ``DUPLICATE_DE``) map to it; the others map to themselves. They share a filament whatever the limit."""
    labs, _ = _setup(own_hex, [(h, 0.0) for h in hexes])
    to = {i: i for i in labs}
    for a in sorted(labs):
        near = [b for b in sorted(labs) if b < a and to[b] == b and float(np.linalg.norm(labs[a] - labs[b])) < DUPLICATE_DE]
        if near:
            to[a] = near[0]
    return to


def fit_print(own_hex: str, prints: Sequence[tuple[str, float]], limit: int) -> dict[int, int]:
    """Which colour each print colour keeps, so the part (its own colour and the prints) uses at most ``limit``.

    ``prints`` is the (hex, painted area) of each print colour; they are numbered from 1, and 0 is the part's own
    colour. The result maps every number to the one that stands in for it: itself, another print colour, or 0.
    Colours that look the same (``same_look``) are one. After that the pair that costs least is merged until
    ``limit`` fit: the cost is the colour distance times the square root (``AREA_POWER``) of the area of the
    smaller of the two, which goes into the larger (so a merged colour's area adds up). The part's own colour is never merged away. A part that already
    fits is unchanged, and the same input always gives the same answer.
    """
    limit = max(1, limit)
    labs, area = _setup(own_hex, prints)
    to = same_look(own_hex, [h for h, _ in prints])
    alive = sorted(set(to.values()))
    for k, v in to.items():
        if k != v:
            area[v] += area[k]

    def de(a: int, b: int) -> float:
        return float(np.linalg.norm(labs[a] - labs[b]))

    while len(alive) > limit:
        pairs = [(de(a, b) * area[a] ** AREA_POWER, a, b) for a in alive if a for b in alive
                 if b != a and (area[b], -b) > (area[a], -a)]      # a is the smaller; a tie goes to the earlier number
        _, small, big = min(pairs)
        for k, v in to.items():
            if v == small:
                to[k] = big
        area[big] += area[small]
        alive.remove(small)
    return to


def _leaves(tree: int | Sequence[int], area: float, out: dict[int, float]) -> None:
    """Add the area of each colour in a face's tree (``area`` is the whole face's)."""
    if isinstance(tree, int):
        out[tree] = out.get(tree, 0.0) + area
        return
    todo = [area]                   # the area of each piece still to read, next one last
    for t in tree:
        a = todo.pop()
        if t == SPLIT:              # a pre-order list: SPLIT, then its four pieces
            todo.extend([a / 4] * 4)
        else:
            out[t] = out.get(t, 0.0) + a


def painted_areas(painted: Paint, face_areas: Sequence[float] | np.ndarray) -> dict[int, float]:
    """The surface area, in the units of ``face_areas``, of each colour number (0 and all) a paint job covers.

    A whole face counts its full area; a subdivided face gives each of its pieces a quarter of the piece it came from.
    """
    out: dict[int, float] = {}
    for face, tree in painted.items():
        _leaves(tree, float(face_areas[face]), out)
    return out


def remap(painted: Paint, to: Mapping[int, int]) -> Paint:
    """The paint job with every colour number moved to ``to[number]`` (a number not in ``to`` stays as it is).

    Every face stays, split markers and all, so the faces and the cuts are as they were; a tree whose pieces all
    end up the same colour becomes that one colour.
    """
    out: Paint = {}
    for face, tree in painted.items():
        if isinstance(tree, int):
            out[face] = to.get(tree, tree)
            continue
        mapped: Tree = [t if t < 0 else to.get(t, t) for t in tree]
        flat = set(mapped) - {SPLIT}
        out[face] = flat.pop() if len(flat) == 1 else mapped
    return out


def compact(painted: Paint, kept: Sequence[int]) -> Paint:
    """The paint job with the colour numbers in ``kept`` (ascending, none 0) renumbered 1, 2, ... in that order."""
    return remap(painted, {k: i + 1 for i, k in enumerate(kept)})


def reduce_part(own_hex: str, codes: Sequence[int], hexes: Sequence[str], painted: Paint,
                face_areas: Sequence[float] | np.ndarray, limit: int,
                names: Sequence[str] | None = None) -> tuple[list[int], Paint, str | None]:
    """A printed part fitted to ``limit`` filaments: the codes it keeps, its paint job renumbered to them, and a note.

    ``codes`` are the print's colours (colour ``i + 1`` in ``painted`` is ``codes[i]``), ``hexes`` how each looks.
    Merged colours turn into the one that stands in for them, and a colour that merged into the part's own turns
    into 0. The note says what happened, or is None when nothing had to (a part that fits comes back as it was).
    """
    areas = painted_areas(painted, face_areas)
    twin = same_look(own_hex, hexes)
    to = fit_print(own_hex, [(h, areas.get(i + 1, 0.0)) for i, h in enumerate(hexes)], limit)
    if all(k == v for k, v in to.items()):
        return list(codes), painted, None
    kept = sorted({v for v in to.values() if v})
    number = {k: i + 1 for i, k in enumerate(kept)}
    final = {k: (0 if v == 0 else number[v]) for k, v in to.items()}
    label = names or [str(c) for c in codes]
    moves = [f"{label[k - 1]} merged into {'the part colour' if v == 0 else label[v - 1]}"
             for k, v in sorted(to.items()) if k and k != v and twin[k] == k]
    note = None
    if moves:
        note = f"print reduced from {len(set(twin.values()))} to {len(kept) + 1} colours ({', '.join(moves)})"
    return [codes[k - 1] for k in kept], remap(painted, final), note


def fit_slots(own: int, painted: Paint, face_areas: Sequence[float] | np.ndarray, hex_of: Callable[[int], str],
              name_of: Callable[[int], str], limit: int) -> tuple[Paint, str | None]:
    """The same for a paint job that already holds filament slots (the minifigure maker's): colours whose slot is
    merged into another turn into that slot, or into 0 when it is ``own``, the part's slot. Returns the paint job
    and a note (None when nothing had to merge)."""
    areas = painted_areas(painted, face_areas)
    used = sorted(s for s in areas if s > 0 and s != own)
    if not used:
        return painted, None
    to = fit_print(hex_of(own), [(hex_of(s), areas[s]) for s in used], limit)
    twin = same_look(hex_of(own), [hex_of(s) for s in used])
    moved = {s: (0 if to[i + 1] == 0 else used[to[i + 1] - 1]) for i, s in enumerate(used)}
    out = remap(painted, {**moved, own: 0})
    moves = [f"{name_of(s)} merged into {'the part colour' if v == 0 else name_of(v)}"
             for i, (s, v) in enumerate(moved.items()) if v != s and twin[i + 1] == i + 1]
    kept = len({v for v in moved.values() if v})
    note = f"print reduced from {len(set(twin.values()))} to {kept + 1} colours ({', '.join(moves)})" if moves else None
    return out, note
