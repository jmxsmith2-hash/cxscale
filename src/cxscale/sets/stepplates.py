"""Plates by building step: the pieces of a model's first steps on the first plates, so you can start building
while the rest prints.

The steps are taken in order, a few at a time (a *batch*: about ``BATCH_PLATES`` plates of pieces). Each batch's
pieces go on plates of one colour each, as every build's plates are, so no plate changes filament. A batch has
many colours with only a few pieces each, though, and each of those would be a nearly empty plate. Those pieces
are put together on one plate printed *by object* (Bambu Studio's print sequence): each piece is printed whole
before the next, the pieces of one colour one after another, so the plate changes filament once per colour
rather than on every layer.

Printing by object has rules of its own (Bambu Studio checks them, ``by_object_rules``): the toolhead must not
hit a finished piece, so pieces stand the toolhead's clearance radius apart (about 72 mm on a P1 or X1), and
only the last piece printed may be taller than the gantry's rod clearance. A plate that can't keep those, or
would need more filaments than the AMS holds, stays one colour a plate.

``plan`` is pure: footprints in, plate groups out. ``run.build_set`` writes them.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

from cxscale.outputs import packing

BATCH_PLATES = 2.0      # a batch of steps holds about this many plates' worth of pieces
FILL = 0.6              # the share of a plate's area pieces cover on a well packed plate
LIGHT = 0.35            # a one-colour plate filled less than this is worth sharing by object


@dataclass(frozen=True)
class Rules:
    """What printing by object needs (Bambu Studio's ``extruder_clearance_*``): pieces this far apart, and none
    but the last printed taller than ``rod_mm``; none taller than ``lid_mm``."""
    radius_mm: float = 72.0
    rod_mm: float = 32.5
    lid_mm: float = 141.5


@dataclass
class Item:
    """Copies of one piece for one step: ``key`` is the caller's (part, piece), ``step`` is 0 for the first."""
    key: tuple[int, int]
    step: int
    slot: int                           # its filament slot, which is its colour
    size: tuple[float, float]           # width and depth on the plate, its brim's room included
    height: float
    copies: int
    outline: np.ndarray | None = None
    painted: bool = False               # it has a print: it changes filament itself, so it is never shared
    figure: bool = False                # a mini figure part: on plates with no other parts
    each: int = 0                       # a piece of a cut part: this many to a copy, kept together (0: it isn't one)


@dataclass
class Group:
    """Pieces that go on plates of their own, in this order: a ``by_object`` group is one plate."""
    items: list[tuple[int, int]] = field(default_factory=list)      # (item index, copies)
    by_object: bool = False
    steps: list[int] = field(default_factory=list)


def _plates(items: Sequence[Item], idx: Sequence[int], bed: tuple[float, float], gap: float,
            margin: float) -> tuple[int, list[float]]:
    """How many plates these items take packed ``gap`` apart, and how full each is (share of the bed's area)."""
    sizes, outlines, owner = [], [], []
    for i in idx:
        for _ in range(items[i].copies):
            sizes.append(items[i].size)
            outlines.append(items[i].outline)
            owner.append(i)
    spots = packing.pack(sizes, bed, gap, margin, None, outlines)
    used: dict[int, float] = {}
    extra = 0
    for size, spot in zip(sizes, spots, strict=True):
        if spot is None:
            extra += 1                  # (too big for a plate: one of its own)
            continue
        used[spot.plate] = used.get(spot.plate, 0.0) + size[0] * size[1]
    n = max(used, default=-1) + 1
    area = bed[0] * bed[1]
    return n + extra, [used.get(p, 0.0) / area for p in range(n)] + [1.0] * extra


def _batches(items: Sequence[Item], bed: tuple[float, float], gap: float, per_step: bool = False) -> list[list[int]]:
    """Item indices in batches of whole steps, in step order, each about ``BATCH_PLATES`` plates of pieces
    (``per_step``: a batch for each step)."""
    by_step: dict[int, list[int]] = {}
    for i, it in enumerate(items):
        by_step.setdefault(it.step, []).append(i)
    if per_step:
        return [by_step[st] for st in sorted(by_step)]
    budget = BATCH_PLATES * FILL * bed[0] * bed[1]
    out: list[list[int]] = []
    area = 0.0
    for step in sorted(by_step):
        mine = by_step[step]
        add = sum((items[i].size[0] + gap) * (items[i].size[1] + gap) * items[i].copies for i in mine)
        if out and area + add <= budget:
            out[-1].extend(mine)
            area += add
        else:
            out.append(list(mine))
            area = add
    return out


def _by_object_fits(items: Sequence[Item], idx: Sequence[int], bed: tuple[float, float], rules: Rules,
                    margin: float) -> bool:
    """Do these copies make one plate printed by object: room for the toolhead round each, one tall at most?"""
    tall = sum(items[i].copies for i in idx if items[i].height > rules.rod_mm)
    if tall > 1 or any(items[i].height > rules.lid_mm for i in idx):
        return False
    n, _ = _plates(items, idx, bed, rules.radius_mm, margin)
    return n == 1


def by_object_order(items: Sequence[Item], group: Group, rules: Rules) -> list[tuple[int, int]]:
    """The order a by-object plate prints in: colour by colour (one change each), a tall piece last of all."""
    return sorted(group.items, key=lambda e: (items[e[0]].height > rules.rod_mm, items[e[0]].slot, e[0]))


def plan(items: Sequence[Item], bed: tuple[float, float], gap: float, ams_slots: int, rules: Rules | None = None,
         margin: float = packing.MARGIN_MM, per_step: bool = False) -> list[Group]:
    """Groups of items, in printing order: plates of one colour each, batch by batch, with a batch's light plates
    shared on plates printed by object where the rules allow (``rules`` None: never by object). ``per_step`` makes
    each step a batch of its own, so no group holds two steps (each step has a file of its own)."""
    groups: list[Group] = []
    for batch in _batches(items, bed, gap, per_step):
        own: list[Group] = []
        shared: list[Group] = []
        for figure in (False, True):                 # mini figure parts share plates with nothing else
            mine = [i for i in batch if items[i].figure == figure]
            a, b = _share_light(items, mine, bed, gap, ams_slots, rules, margin)
            own += a
            shared += b
        for g in sorted([*own, *shared], key=lambda g: (min(items[i].step for i, _ in g.items), g.by_object)):
            g.steps = sorted({items[i].step for i, _ in g.items})
            groups.append(g)
    return groups


def _share_light(items: Sequence[Item], batch: Sequence[int], bed: tuple[float, float], gap: float, ams_slots: int,
                 rules: Rules | None, margin: float) -> tuple[list[Group], list[Group]]:
    """A batch's plates of one colour each, and the plates printed by object that its light colours share."""
    colours: dict[tuple[int, bool], list[int]] = {}       # a printed part's plates are apart, as always
    for i in batch:
        colours.setdefault((items[i].slot, items[i].painted), []).append(i)
    light: dict[int, list[int]] = {}             # slot -> items on a plate of its own that would be light
    own: list[Group] = []
    for slot, painted in sorted(colours):
        idx = colours[slot, painted]
        n, fill = _plates(items, idx, bed, gap, margin)
        if rules and not painted and n == 1 and fill[0] < LIGHT and not any(items[i].each for i in idx):
            light[slot] = idx
        else:
            own.append(Group(items=[(i, items[i].copies) for i in idx]))
    shared: list[Group] = []
    left = sorted(light, key=lambda s: sum(items[i].size[0] * items[i].size[1] * items[i].copies
                                           for i in light[s]))
    while rules and len(left) > 1:          # smallest colours first: as many as fit on one plate
        chosen: list[int] = []
        for slot in list(left):
            if len(chosen) >= ams_slots:
                break
            trial = [i for s in [*chosen, slot] for i in light[s]]
            if _by_object_fits(items, trial, bed, rules, margin):
                chosen.append(slot)
        if len(chosen) < 2:                 # one colour alone is no better than its own plate
            break
        shared.append(Group(items=[(i, items[i].copies) for s in chosen for i in light[s]], by_object=True))
        left = [s for s in left if s not in chosen]
    for slot in left:
        own.append(Group(items=[(i, items[i].copies) for i in light[slot]]))
    return own, shared
