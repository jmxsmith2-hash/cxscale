"""Which way up a part prints: the way that makes the best part of the finished model.

LDraw parts are drawn axis-aligned, with the part's up along -y (``LDRAW_UP``), so there are six ways to stand
one on the plate. What each would cost the model, worst first:

- fit (``FIT``): studs, tubes and holes print round and to size standing up, and oval lying down. A stud that looks
  down has all of the part's face over it on supports. The more of them a part has, the more it matters.
- strength (``STRENGTH``): a thin bar snaps between its layers, so it lies down (an antenna, a blade, a pin, an axle);
  the thinner it prints, the more that matters.
- looks (``LOOKS``): of what is seen on the model (an underside is not), what hangs over nothing or supports is
  rough, a gentle slope shows its layers as steps, and a flat face comes out smoothest against the plate. A printed
  pattern is crispest there too.
- a steady stand: not tall on a small foot.
- what needs support, only to settle what is left; and then the way LDraw draws it.

Each comes to about 0 (good) to 1. The first way in ``DOWN`` wins a tie, so the answer never changes between runs.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import manifold3d
import numpy as np
import trimesh

from cxscale.library.geometry import hole_axes, is_solid, manifold
from cxscale.library.overhang import Hanging

LDRAW_UP = (0.0, -1.0, 0.0)             # a part's up in LDraw's frame (a stud points this way)
OVERHANG = math.sin(math.radians(45.0)) + 1e-6   # n.down above this: more than 45 degrees below horizontal
FLAT = math.cos(math.radians(10.0))     # n.down above this: a face looking straight down (within 10 degrees)
FIT, STRENGTH, LOOKS, PATTERN, STEADY, SUPPORT, DRAWN = 1.0, 1.5, 0.6, 0.6, 0.4, 0.1, 0.01     # what each weighs
# what a fit counts for, of each kind; one lying down counts whole, and a stud looking down more than that
FIT_WEIGHT = {"stud": 1.0, "dstud": 2.0, "dstud11": 2.0, "tube": 0.5, "ftube": 0.5, "htube": 0.5, "stube": 0.3,
              "stube2": 0.3, "dtube": 1.0, "post": 0.4, "round": 0.8, "axle": 0.8, "clip": 0.5}
HOLLOW = 1.0                            # ... and for the hollow underneath, where the next part's studs go,
HOLLOW_TALL = 3.0                       # ... and is no taller than this many times its depth
HOLLOW_SHARE = 0.25                     # which a part has when this much of its footprint is ceiling
STUD_DOWN = 0.3                         # how much more a stud looking down counts than one lying
STEP = (math.cos(math.radians(60.0)), math.cos(math.radians(3.0)))      # a slope shows its layers between these
STEP_WEIGHT, TOP_WEIGHT = 0.3, 0.1      # ... by this much of what hangs; and a flat top by this much
FOOT = 0.1                              # a part resting on less than this of its footprint is not steady
BAR_LDU = 15.0                          # a bar: its section is no wider than this (a pin and an axle are 12) ...
BAR_LONG_LDU = 20.0                     # ... nor longer, so a wall is none
BAR_ASPECT = (2.0, 4.0)                 # it begins to be weak this many times longer than wide, and is at the second
BAR_SAFE_MM = 5.0                       # wider than this it is stronger than it needs to be, so it matters less
LAYERS = 48                             # how many sections a part is looked at in, for its bars
ON_PLATE_MM = 0.05                      # a face this close to the lowest point is on the plate
UP_COS = 0.9                            # a stud within about 25 degrees of up counts as pointing up
# What the slicer supports: a face less than 30 degrees from horizontal (the plate project's
# ``support_threshold_angle``) that is not on the plate. A flat ceiling (within ``FLAT``) is left out: it bridges,
# and the plate files tell the slicer not to support bridges either (``bridge_no_support``).
SLICER_SUPPORT = math.cos(math.radians(30.0))
SUPPORT_MM2 = 4.0                       # a part with less than this to support (mm squared at 1x) needs none ...
SUPPORT_SHARE = 0.08                    # ... nor one with less than this share of its footprint
BRIM_ASPECT = 3.0                       # a part this many times taller than its narrower side gets a brim
BRIM_BASE = 0.1                         # ... or one taller than wide resting on less than this x height squared
ROLLS = (2.0, 0.7, 0.2)                 # a bar lying down: this much longer than wide, this high for its width, resting on less

# the direction that ends up facing the plate, tried in this order: LDraw's own way up first
DOWN = (np.array([0.0, 1.0, 0.0]), np.array([0.0, -1.0, 0.0]), np.array([0.0, 0.0, 1.0]),
        np.array([0.0, 0.0, -1.0]), np.array([1.0, 0.0, 0.0]), np.array([-1.0, 0.0, 0.0]))
NAMES = ("upright", "upside down", "on its back", "on its front", "on its side", "on its side")


@dataclass(frozen=True)
class Stance:
    """What a part needs on the plate standing one way: the area the slicer would support (mm squared, see
    ``SLICER_SUPPORT``; a flat ceiling is left out, it bridges), the area resting on the plate, and its size there
    (x, y, height)."""
    support_mm2: float
    contact_mm2: float
    size: tuple[float, float, float]
    hangs: Hanging | None = None        # what of it prints in mid-air, when that was looked for (``overhang.hanging``)


@dataclass(frozen=True)
class Orientation:
    rotation: np.ndarray        # 3x3: a point of the part in LDraw's frame -> where it is on the plate (z up)
    label: str                  # "studs up", "on its back", "upside down", "on its side", "on its front", "upright"
    score: float
    stance: Stance = Stance(0.0, 0.0, (0.0, 0.0, 0.0))

    @property
    def support_mm2(self) -> float:
        return self.stance.support_mm2


def _rotation(down: np.ndarray) -> np.ndarray:
    """The proper rotation that turns ``down`` to -z, and the first axis not along it to +x."""
    up = -down
    x = np.array([0.0, 1.0, 0.0]) if abs(down[0]) > 0.5 else np.array([1.0, 0.0, 0.0])
    y = np.cross(up, x)
    return np.vstack([x, y, up])


def _areas(v: np.ndarray, f: np.ndarray, normals: np.ndarray, area: np.ndarray, down: np.ndarray
           ) -> tuple[float, float, float, np.ndarray]:
    """Standing with ``down`` to the plate: the area of steep overhangs, of flat ceilings, and on the plate, and
    each corner's height."""
    height = v @ -down
    low = float(height.min())
    corner = height[f]                                       # (faces, 3)
    on_plate = (corner.max(axis=1) - low) <= ON_PLATE_MM
    toward = normals @ down                                  # 1: looking straight down
    flat = toward >= FLAT
    overhang = (toward > OVERHANG) & ~flat & ~on_plate
    return (float(area[overhang].sum()), float(area[flat & ~on_plate].sum()), float(area[flat & on_plate].sum()),
            height)


def _fit_axes(fits: Sequence[dict]) -> list[tuple[str, np.ndarray, float]]:
    """(kind, the way it looks, weight) of each fit; a hole's two ends, or a stack of them in a line, are one."""
    out: list[tuple[str, np.ndarray, float]] = []
    seen: set[tuple] = set()
    for h in fits:
        weight = FIT_WEIGHT.get(h["kind"])
        if weight is None:
            continue
        a = np.asarray(h["a"], dtype=float)
        n = float(np.linalg.norm(a))
        if n < 1e-9:
            continue
        a = a / n
        if h["kind"] in ("round", "axle", "clip"):
            c = np.asarray(h["c"], dtype=float)
            key = (h["kind"], *np.round(np.abs(a), 2), *np.round(c - a * (c @ a), 0))
            if key in seen:
                continue
            seen.add(key)
        out.append((h["kind"], -a, weight))             # (LDraw's studs run along -a: a part's up is -y)
    return out


def _fit_cost(axes: list[tuple[str, np.ndarray, float]], hollow: bool, down: np.ndarray) -> float:
    lost = total = 0.0
    for kind, a, weight in axes:
        total += weight
        along = float(a @ -down)
        if abs(along) < UP_COS:
            lost += weight
        elif along < 0 and "stud" in kind:
            lost += weight * (1.0 + STUD_DOWN)
    if hollow:
        total += HOLLOW
        if abs(down[1]) < UP_COS:
            lost += HOLLOW
    return lost / (total + 1.0)                         # a part with one fit loses half as much as one with many


def _bar(solid: manifold3d.Manifold, rotation: np.ndarray, mm: float) -> float:
    """How weak the part would be standing this way: 0, to 1 for a long bar of ``BAR_SAFE_MM`` or thinner."""
    stood = solid.transform(np.hstack([rotation, np.zeros((3, 1))]))
    box = stood.bounding_box()
    low, high = box[2], box[5]
    if high - low < BAR_ASPECT[0] * 2 * mm:
        return 0.0
    step = (high - low) / LAYERS
    worst = 0.0
    run: list[float] = []
    for k in range(LAYERS + 1):
        wide = 0.0
        if k < LAYERS:
            section = stood.slice(low + (k + 0.5) * step)
            if not section.is_empty():
                b = section.bounds()
                if max(b[2] - b[0], b[3] - b[1]) <= BAR_LONG_LDU * mm:
                    wide = math.sqrt(max(section.hull().area(), 0.0))
        if 0.0 < wide <= BAR_LDU * mm:
            run.append(wide)
            continue
        if run:
            mean = sum(run) / len(run)
            long = len(run) * step / mean
            weak = min(max((long - BAR_ASPECT[0]) / (BAR_ASPECT[1] - BAR_ASPECT[0]), 0.0), 1.0)
            worst = max(worst, weak * min(1.0, BAR_SAFE_MM / mean))
            run = []
    return worst


def _costs(v: np.ndarray, f: np.ndarray, normals: np.ndarray, area: np.ndarray, down: np.ndarray,
           axes: list[tuple[str, np.ndarray, float]], hollow: bool, seen: np.ndarray, weak: float,
           pattern: np.ndarray | None) -> dict[str, float]:
    """What standing with ``down`` to the plate costs, each already weighed."""
    steep, ceiling, contact, height = _areas(v, f, normals, area, down)
    low, high = float(height.min()), float(height.max())
    on_plate = (height[f].max(axis=1) - low) <= ON_PLATE_MM
    toward = normals @ down
    total = max(float(area.sum()), 1e-9)
    hangs = (toward > OVERHANG) & ~on_plate
    steps = (np.abs(toward) > STEP[0]) & (np.abs(toward) < STEP[1]) & ~hangs & ~on_plate
    flat_top = -toward >= STEP[1]
    rough = hangs + STEP_WEIGHT * steps + TOP_WEIGHT * flat_top

    def share(of: np.ndarray) -> float:
        return float((rough * area)[of].sum() / max(float(area[of].sum()), 1e-9))

    extent = np.ptp(v @ _rotation(down).T, axis=0)
    tall = (high - low) / max(math.sqrt(float(extent[0] * extent[1])), 1e-9)
    foot = contact / max(FOOT * float(extent[0] * extent[1]), 1e-9)        # 0 resting on a line (a wheel on its tread)
    print_cost = 0.0
    if pattern is not None and pattern.any():
        across = np.abs(toward) < 0.5                   # every layer of a pattern standing up changes filament
        print_cost = share(pattern) + 0.15 * float(area[pattern & across].sum() / max(float(area[pattern].sum()), 1e-9))
    return {"fit": FIT * _fit_cost(axes, hollow, down), "strength": STRENGTH * weak,
            "looks": LOOKS * share(seen) if seen.any() else 0.0, "pattern": PATTERN * print_cost,
            "steady": STEADY * max(min(max((tall - 1.0) / 2.0, 0.0), 1.0), 1.0 - min(foot, 1.0)),
            "support": SUPPORT * (steep + 0.25 * ceiling) / total, "drawn": 0.0 if down[1] > 0.5 else DRAWN}


def choose(mesh: trimesh.Trimesh, stud_axes: Sequence[Sequence[float]] | np.ndarray | None = (LDRAW_UP,),
           fits: Sequence[dict] | None = None, mm: float | None = None, painted: Sequence[int] | None = None
           ) -> Orientation:
    """The best way to stand ``mesh`` (in LDraw's frame, up along -y) on the plate: see the module.

    ``fits`` has the part's studs, tubes and holes (``geometry.hole_axes``). Without, ``stud_axes`` has the direction
    every stud points, one row per stud (none for a part without studs). ``mm`` is how long a LDU prints (how thin a
    bar is; not looked at without), ``painted`` the numbers of the faces with a printed pattern.
    """
    studs = np.asarray(stud_axes if stud_axes is not None else [], dtype=float).reshape(-1, 3)
    if len(studs):
        studs = studs / np.maximum(np.linalg.norm(studs, axis=1), 1e-12)[:, None]
    v = np.asarray(mesh.vertices, dtype=float)
    f = np.asarray(mesh.faces)
    if not len(f):
        return Orientation(_rotation(DOWN[0]), NAMES[0], 0.0)
    axes = _fit_axes(fits if fits is not None else [{"kind": "stud", "a": -s} for s in studs])
    normals = np.asarray(mesh.face_normals, dtype=float)
    area = np.asarray(mesh.area_faces, dtype=float)
    size = np.ptp(v, axis=0)
    _, ceiling, _, _ = _areas(v, f, normals, area, DOWN[0])
    under = min(float(size[0]), float(size[2]))             # a door's ledges, or a wheel's groove, are no hollow underneath
    hollow = (ceiling > HOLLOW_SHARE * float(size[0] * size[2]) and float(size[1]) <= HOLLOW_TALL * under
              and (not axes or any(abs(a[1]) >= UP_COS for _, a, _ in axes)))
    seen = normals[:, 1] < math.cos(math.radians(60.0))            # all but what looks down on the model
    pattern = None
    if painted is not None and len(painted):
        pattern = np.zeros(len(f), dtype=bool)
        pattern[[i for i in painted if 0 <= i < len(f)]] = True
    weak = [0.0] * len(DOWN)
    if mm is not None and is_solid(mesh):
        solid = manifold(mesh)
        for i in range(0, len(DOWN), 2):                           # (the same both ways up)
            weak[i] = weak[i + 1] = _bar(solid, _rotation(DOWN[i]), mm)
    hollow = hollow and not any(weak)                              # (a bar's collar is no hollow underneath)
    scores = [round(sum(_costs(v, f, normals, area, d, axes, hollow, seen, w, pattern).values()), 4)
              for d, w in zip(DOWN, weak, strict=True)]
    best = min(range(len(DOWN)), key=lambda i: (scores[i], i))
    rot = _rotation(DOWN[best])
    up = [a for kind, a, _ in axes if "stud" in kind]
    if up and sum(float(a @ -DOWN[best]) >= UP_COS for a in up) >= 0.5 * len(up):
        label = "studs up"
    elif not up and max(weak) >= 0.25 and not weak[best]:
        label = "lying down"
    else:
        label = NAMES[best]
    return Orientation(rot, label, scores[best], stance(mesh, rot))


def stance(mesh: trimesh.Trimesh, rotation: np.ndarray) -> Stance:
    """What ``mesh`` (in LDraw's frame) needs on the plate when turned by the 3x3 ``rotation`` (z up)."""
    rot = np.asarray(rotation, dtype=float)[:3, :3]
    v = np.asarray(mesh.vertices, dtype=float) @ rot.T
    f = np.asarray(mesh.faces)
    if not len(f):
        return Stance(0.0, 0.0, (0.0, 0.0, 0.0))
    normals = np.asarray(mesh.face_normals, dtype=float) @ rot.T
    area = np.asarray(mesh.area_faces, dtype=float)
    down = np.array([0.0, 0.0, -1.0])
    _, _, contact, height = _areas(v, f, normals, area, down)
    toward = normals @ down
    on_plate = (height[f].max(axis=1) - float(height.min())) <= ON_PLATE_MM
    steep = float(area[(toward > SLICER_SUPPORT) & (toward < FLAT) & ~on_plate].sum())
    w, d, h = (float(x) for x in np.ptp(v, axis=0))
    return Stance(round(steep, 3), round(contact, 3), (round(w, 3), round(d, 3), round(h, 3)))


def needs_support(st: Stance, scale: float) -> bool:
    """Does a part standing this way need support? When some of it prints in mid-air, if that was looked for
    (``overhang``): a slope or a hole across prints without. Where it couldn't be (not a solid), when what the slicer
    would support adds up to more than ``SUPPORT_MM2`` at 1x (it grows with ``scale`` squared) and more than
    ``SUPPORT_SHARE`` of its footprint.

    Measured on two real sets at 3.24x, plain bricks, plates and tiles (their ceilings bridge) and slopes lying
    on their sides come to 4% of the footprint or less, from bevels and a few faces of the remesh; the parts with
    a real underside (inverted slopes, holes across, a bar or arm sticking out, minifigure limbs) to 9% and
    more. A few small clips and pins fall between and print without."""
    if st.hangs is not None:
        return st.hangs.needs_support
    footprint = st.size[0] * st.size[1]
    return st.support_mm2 > max(SUPPORT_MM2 * scale * scale, SUPPORT_SHARE * footprint)


def needs_brim(st: Stance) -> bool:
    """Does a part standing this way need a brim to stay put? When it is tall for its base: its height is
    ``BRIM_ASPECT`` times its narrower side or more, or what rests on the plate is less than ``BRIM_BASE`` of
    its height squared (a pin or an antenna standing up, a rod on a small foot). And a round bar lying down, which
    rests on little more than a line."""
    w, d, h = st.size
    if h <= 0 or min(w, d) <= 0:
        return False
    if max(w, d) >= ROLLS[0] * min(w, d) and h >= ROLLS[1] * min(w, d) and st.contact_mm2 < ROLLS[2] * w * d:
        return True
    return h >= BRIM_ASPECT * min(w, d) or (h > min(w, d) and st.contact_mm2 < BRIM_BASE * h * h)


def best_rotation(mesh: trimesh.Trimesh, stud_axes: Sequence[Sequence[float]] | np.ndarray | None = (LDRAW_UP,)
                  ) -> np.ndarray:
    """The 3x3 rotation that stands ``mesh`` the best way up (see ``choose``)."""
    return choose(mesh, stud_axes).rotation


def oriented(mesh: trimesh.Trimesh, rotation: np.ndarray) -> trimesh.Trimesh:
    """A copy of ``mesh`` turned by the 3x3 or 4x4 ``rotation`` and moved so its low corner is the origin. The
    faces keep their numbers, so anything saved by face number (a printed pattern) still fits."""
    m = np.eye(4)
    m[:3, :3] = np.asarray(rotation)[:3, :3]
    out = mesh.copy()
    out.apply_transform(m)
    out.apply_translation(-out.bounds[0])
    return out


def stud_axes_of(library, pid: str) -> np.ndarray:
    """The direction each stud of LDraw part ``pid`` points, in LDraw's frame (one row per stud).

    Read from where the part places its stud primitives (``Library.load_part``), so a part with studs on its
    side says so. Without a library or the part, one stud straight up is assumed; a part with no studs gives none.
    """
    default = np.array([LDRAW_UP])
    if library is None:
        return default
    real = library.resolve_part(pid) or pid
    try:
        loaded = library.load_part(real)
    except (OSError, ValueError):
        loaded = None
    if loaded is None:
        return default
    return stud_axes(loaded[1])


def fits_of(library, pid: str) -> list[dict] | None:
    """The studs, tubes and holes of LDraw part ``pid`` (``geometry.hole_axes``), or None without it."""
    if library is None:
        return None
    try:
        loaded = library.load_part(library.resolve_part(pid) or pid)
    except (OSError, ValueError):
        return None
    return None if loaded is None else hole_axes(loaded[1])


def stud_axes(placed: list) -> np.ndarray:
    """``stud_axes_of`` from the primitives a part places (``Library.load_part``'s second half)."""
    axes = [np.asarray(m, dtype=float)[:3, :3] @ np.array(LDRAW_UP) for kind, m in placed if kind == "stud"]
    if not axes:
        return np.zeros((0, 3))
    a = np.array(axes)
    return a / np.maximum(np.linalg.norm(a, axis=1), 1e-12)[:, None]
