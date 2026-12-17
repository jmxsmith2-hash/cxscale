"""What a printed pattern costs, worked out before slicing: the filament changes, the filament purged, and the time.

A part with a print changes filament wherever its layers hold more than one colour: Bambu Studio prints a layer
one filament after another, starting with the one the layer before ended on, so a layer with *k* colours costs
*k* - 1 changes (or *k* when it holds none of the last one's). Each change purges filament into the prime tower
(``bambu.flush_mm3``, the table the project carries) and takes time. Copies of a part on one plate print in the
same layers, so they share the changes: the cost is the plate's, not each copy's.

The own colour (slot 0 here) is in every layer: the walls inside and the infill are printed in it. A painted face
is counted in every layer it spans, so a print on a side runs its whole height (the canopy 30366ps1 of 8017: an
octagon frame from bottom to top, 1,289 changes).

Set against Bambu Studio's slices of 8017 at 3.24x on a P2S (changes, grams purged with the prime tower, and the
hours of both): the canopy 30366ps1 1,289 / 424 g / 33.5 h (estimated 1,316 / 474 g / 35 h), Vader's torso 973psz
32 / 21 g / 1.2 h (43 / 17 g / 1.2 h), his head 3626cps2 195 / 81 g / 5.5 h (285 / 105 g / 7.7 h: thin lines of
its print that the slicer drops are counted). Rough, then, but it tells a part that costs hours from one that
costs minutes. The time is ``SECONDS_PER_CHANGE`` a change and ``SECONDS_PER_GRAM`` a gram purged (fitted to them).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence

import numpy as np
import trimesh

SECONDS_PER_CHANGE = 61.0       # the toolhead's trip, cutting and loading
SECONDS_PER_GRAM = 99.0         # purging, at the flush's slow flow, and the prime tower
PLA_G_PER_MM3 = 1.24e-3
TOP_LAYERS, TOP_MM, BOTTOM_LAYERS = 5, 1.0, 3     # the project's top and bottom shells (Bambu Studio's presets)
FLAT = 0.5                      # a face whose normal points this far up (or down) is a top (or a bottom)


def _pieces(tree: Sequence[int], z: tuple[float, float, float]) -> list[tuple[int, float, float]]:
    """A paint tree's leaves on a triangle whose corners are at heights ``z``: (slot, lowest, highest) each. A split
    (-1) is followed by its four pieces: at the first corner, the second, the third, then the middle one."""
    out: list[tuple[int, float, float]] = []

    def walk(i: int, a: float, b: float, c: float) -> int:
        t = tree[i]
        if t >= 0:
            out.append((int(t), min(a, b, c), max(a, b, c)))
            return i + 1
        ab, bc, ca = (a + b) / 2, (b + c) / 2, (c + a) / 2
        i += 1
        for tri in ((a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca)):
            i = walk(i, *tri)
        return i

    try:
        walk(0, *z)
    except IndexError:          # a tree cut short: what was read of it
        pass
    return out


def layer_colours(mesh: trimesh.Trimesh, paint: Mapping[int, int | Sequence[int]], layer_mm: float) -> list[frozenset]:
    """The slots each layer of ``mesh`` (standing as printed, its bottom at its lowest point) holds, bottom first;
    0 is the part's own colour, in every layer. A face painted in pieces (a tree) counts each piece where it is."""
    z = mesh.vertices[:, 2][mesh.faces]
    up = mesh.face_normals[:, 2]
    bottom = float(mesh.bounds[0][2])
    n = max(1, int(np.ceil((float(mesh.bounds[1][2]) - bottom) / layer_mm - 1e-9)))
    top_mm, floor_mm = max(TOP_LAYERS * layer_mm, TOP_MM), BOTTOM_LAYERS * layer_mm
    spans: dict[int, tuple[list[float], list[float]]] = {}
    for face, what in paint.items():
        if not 0 <= face < len(z):
            continue
        if isinstance(what, int | np.integer):
            pieces = [(int(what), float(z[face].min()), float(z[face].max()))]
        else:
            za, zb, zc = (float(v) for v in z[face])
            pieces = _pieces(what, (za, zb, zc))
        # a print on a face looking up colours the top shell under it, one looking down the bottom shell over it
        down = top_mm if up[face] > FLAT else 0.0
        rise = floor_mm if up[face] < -FLAT else 0.0
        for slot, lo, hi in pieces:
            if slot > 0:
                got = spans.setdefault(slot, ([], []))
                got[0].append(lo - down)
                got[1].append(hi + rise)
    covered: dict[int, np.ndarray] = {}
    for slot, (los, his) in spans.items():
        lo = np.clip(((np.asarray(los) - bottom) / layer_mm).astype(int), 0, n - 1)
        hi = np.clip(((np.asarray(his) - bottom) / layer_mm).astype(int), 0, n - 1)
        marks = np.zeros(n + 1, dtype=int)
        np.add.at(marks, lo, 1)
        np.add.at(marks, hi + 1, -1)
        covered[slot] = np.cumsum(marks[:-1]) > 0
    return [frozenset({0, *(s for s, c in covered.items() if c[i])}) for i in range(n)]


def changes(layers: Sequence[frozenset]) -> Counter:
    """The filament changes printing ``layers`` takes, as (from, to) slot pairs and how many of each. Each layer
    starts with the filament the last one ended on, if it has it, and ends on one the next layer has."""
    out: Counter = Counter()
    cur: int | None = None
    for i, here in enumerate(layers):
        order = sorted(here)
        if cur in here:
            order.remove(cur)
            order.insert(0, cur)
        nxt = layers[i + 1] if i + 1 < len(layers) else frozenset()
        keep = [s for s in order[1:] if s in nxt]       # end on one the next layer has (not the first: it's done)
        if keep and len(order) > 1:
            order.remove(keep[0])
            order.append(keep[0])
        for a in order:
            if cur is not None and a != cur:
                out[cur, a] += 1
            cur = a
    return out


def cost(pairs: Counter | Sequence[Sequence[int]], colour_of: Mapping[int, str], extra_mm3: float = 110.0) -> dict:
    """What ``pairs`` of changes cost, with each slot's colour (hex): {"changes", "purge_g", "hours"}."""
    from cxscale.outputs.bambu import flush_mm3

    items = pairs.items() if isinstance(pairs, Counter) else [((int(a), int(b)), int(n)) for a, b, n in pairs]
    n, grams = 0, 0.0
    for (a, b), k in items:
        n += k
        grams += k * flush_mm3(colour_of.get(a, "#808080"), colour_of.get(b, "#808080"), extra_mm3) * PLA_G_PER_MM3
    return {"changes": n, "purge_g": round(grams, 1),
            "hours": round((n * SECONDS_PER_CHANGE + grams * SECONDS_PER_GRAM) / 3600, 2)}


def as_list(pairs: Counter) -> list[list[int]]:
    """``pairs`` as plain lists (from, to, count), to keep in JSON or send between processes."""
    return [[int(a), int(b), int(k)] for (a, b), k in sorted(pairs.items())]
