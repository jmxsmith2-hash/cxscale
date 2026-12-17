"""A figure's arms and hands without flats.

LDraw's circle primitives are made truly round (``rounding``), but the minifigure arm (3818, 3819 and their prints) and
hand (3820) are drawn by hand: flat faces a millimeter to three wide at 3x, which show on the print. Moving the corners
of those faces onto curves can't make them clean (the solid's points sit unevenly on them, and leave lumps), so the
outside is made afresh, and what fits is cut back exactly:

* The arm from its true shape: the upper arm a rounded block over the shoulder, the forearm a cylinder 5 round down to
  the sleeve, blended at the elbow. Its distance field is blurred, so the two run into one surface with no crease, and
  the surface is taken where the field is nought. Then it is cut flat where it lies against the torso (x = 0) and
  where the sleeve ends, the hole for the hand (2.5 round, 15 deep) and the bore behind the pin are bored, and the pin
  is the part's own.
* The hand from its own solid: blurred (mirrored across the end of the cuff, so that stays flat), which takes away the
  cuff's eight flats and the grip's facets. Then the grip's bore (4 round) and the gap between the fingers (7 wide) are
  cut again exactly and the post (2.5 round) put back as LDraw draws it.

A part only gets this when its solid is that shape (all 49 standard arms are one shape); any other arm or hand is left
as LDraw draws it. All in LDU, with LDraw's axes.
"""

from __future__ import annotations

import math
import re
from functools import lru_cache

import manifold3d
import numpy as np
import trimesh
from PIL import Image, ImageDraw
from scipy.ndimage import distance_transform_edt, gaussian_filter
from scipy.spatial import ConvexHull

from cxscale.library.geometry import is_solid, manifold, mesh_of

SMOOTHED = re.compile(r"minifig(?:ure)?,? (?:arm|hand)\b(?! truck)")
VERSION = 3                 # bump it when the curved solids come out differently (they are kept beside the solids)
SIGMA = 0.8                 # how far the blur reaches: an edge becomes about twice this round ...
HAND_SIGMA = 0.45           # ... the hand's (its fingers are thin, and its cuff is made round to begin with)
GRID = 0.2                  # the field's spacing ...
HAND_GRID = 0.15            # ... the hand's
EDGE = 0.35                 # how long the curved surface's edges are
KEEP = 0.002                # the finished surface is thinned to this
BOX = 0.6                   # a solid is the arm (or the hand) when its box is within this of the arm's ...
APART = 0.06                # ... and what is made of it differs from it by at most this share of it
SEGMENTS = 96               # a bored hole's sides
PAD = 8                     # cells the field is padded with

# the right arm (3818): the pin on x > 0, the rest on x < 0 behind the plane it lies against the torso on
ARM_BOX = ((-10.07, -6.5, -13.44), (7.0, 22.44, 6.5))
DOWN = np.array([0.0, 1.0, -1.0]) / math.sqrt(2)        # down the forearm
ACROSS = np.array([0.0, 1.0, 1.0]) / math.sqrt(2)       # across it
FOREARM = np.array([-5.0, 9.0, 0.0])                    # a point on its axis ...
FOREARM_R = 5.0                                         # ... its radius
SLEEVE = np.array([-5.0, 18.9, -9.9])                   # the middle of the sleeve's end
MITER = ((8.42, -6.54), (10.65, 5.42))                  # (y, z) of the two ends of the line where forearm meets upper arm
HOLE_R, HOLE_DEEP = 2.5, 15.0                           # the hole for the hand's post
BORE_R, BORE_FROM = 2.0, -3.0                           # the bore behind the pin
PIN_NECK = (5.3, 1.5)                                   # the pin is no wider than this up to this far from the face ...
PIN_R = 6.5                                             # ... nor this further on

# the hand (3820): the post along z from the end of the cuff (z = 0), the grip a half tube beyond
HAND_BOX = ((-6.0, -7.64, -15.53), (6.0, 4.61, 13.0))
GRIP = np.array([0.0, 4.502, -8.518])                   # the grip's axis starts here ...
GRIP_ALONG = np.array([0.0, -10.64966, -2.75422])       # ... and runs this far
GRIP_OPEN = -np.array([0.0, -1.5023, 5.8089]) / 6.0     # the way it opens (away from the wrist)
GRIP_R, GAP = 4.0, 3.5                                  # the bore, and half the gap between the fingers
CUFF_R, CUFF_LONG = 3.0, 5.0                            # the cuff, which LDraw draws with eight flats ...
CUFF_FLAT = ((0.0, -2.5, 0.0), (0.0, -3.87, -1.0086))   # ... and one flat under it (a point on it, and outwards)
POST_R, POST_LONG = 2.5, 13.0


def wanted(name: str) -> bool:
    """Is a part by this name a minifigure arm or hand (which LDraw draws by hand)?"""
    return bool(SMOOTHED.search(name.lower()))


def smoothed(mesh: trimesh.Trimesh, mm: float) -> trimesh.Trimesh | None:
    """``mesh`` (mm, where LDraw draws it) made without flats; None when it isn't the standard arm or hand, or it
    doesn't come out a good solid."""
    if not is_solid(mesh):
        return None
    was = manifold(mesh).scale((1 / mm,) * 3)
    if was.status() != manifold3d.Error.NoError or was.is_empty():
        return None
    lo, hi = (np.array(c, dtype=float) for c in (was.bounding_box()[:3], was.bounding_box()[3:]))
    sleeve = (DOWN, float(SLEEVE @ DOWN))
    if _near(lo, hi, ARM_BOX):
        made, flats = _arm(was), [(np.array([1.0, 0.0, 0.0]), 0.0), sleeve]
    elif _near(np.r_[-hi[0], lo[1:]], np.r_[-lo[0], hi[1:]], ARM_BOX):     # the left arm (3819): the right mirrored
        made = _arm(was.mirror((1.0, 0.0, 0.0))).mirror((1.0, 0.0, 0.0))
        flats = [(np.array([1.0, 0.0, 0.0]), 0.0), (DOWN * [-1.0, 1.0, 1.0], sleeve[1])]
    elif _near(lo, hi, HAND_BOX):
        made, flats = _hand(was), [(np.array([0.0, 0.0, 1.0]), 0.0)]
    else:
        return None
    made = _onto(made.simplify(KEEP), flats)
    if made.status() != manifold3d.Error.NoError or made.is_empty() or len(made.decompose()) != len(was.decompose()):
        return None
    if made.genus() != was.genus() or ((made - was).volume() + (was - made).volume()) > APART * was.volume():
        return None
    out = mesh_of(made.scale((mm,) * 3))
    return out if is_solid(out) else None


def _onto(solid: manifold3d.Manifold, flats: list[tuple[np.ndarray, float]]) -> manifold3d.Manifold:
    """``solid`` with every corner within ``KEEP`` of one of the ``flats`` (a unit normal and its offset) put back
    on it. manifold3d 4's ``simplify`` lets corners drift up to about a third of its tolerance off a flat face, so the
    side that lies against the torso, the sleeve's end and the hand's cuff would no longer be flat; before 4 it kept
    them, and this moves nothing."""
    def put(v: np.ndarray) -> np.ndarray:
        v = np.array(v, dtype=float)
        for n, d in flats:
            off = v @ n - d
            near = np.abs(off) < KEEP
            v[near] -= np.outer(off[near], n)
        return v

    if not hasattr(solid, "warp_batch"):
        return solid
    moved = solid.warp_batch(put)
    return moved if moved.status() == manifold3d.Error.NoError and not moved.is_empty() else solid


def _near(lo: np.ndarray, hi: np.ndarray, box: tuple[tuple[float, ...], tuple[float, ...]]) -> bool:
    return bool(np.abs(lo - box[0]).max() < BOX and np.abs(hi - box[1]).max() < BOX)


def _cylinder(r: float, start: np.ndarray, end: np.ndarray) -> manifold3d.Manifold:
    """A cylinder from ``start`` to ``end``."""
    axis = np.asarray(end, dtype=float) - start
    length = float(np.linalg.norm(axis))
    a = axis / length
    u = np.cross(a, [1.0, 0.0, 0.0] if abs(a[0]) < 0.9 else [0.0, 1.0, 0.0])
    u /= np.linalg.norm(u)
    return manifold3d.Manifold.cylinder(length, r, r, SEGMENTS).transform(np.column_stack([u, np.cross(a, u), a, start]))


def _surface(field: np.ndarray, lo: np.ndarray, grid: float, bounds: list[float]) -> manifold3d.Manifold:
    """The surface where ``field`` (on a grid from ``lo``, positive inside) is nought, within ``bounds``."""
    field = np.pad(field, PAD, mode="edge")                 # (the level set looks a little past its bounds)
    lo = np.asarray(lo) - PAD * grid
    _, ny, nz = field.shape
    at = field.ravel().tolist()
    sj, si = nz, ny * nz
    x0, y0, z0 = (float(c) for c in lo)

    def f(x: float, y: float, z: float) -> float:            # (trilinear: called once a point, so plain Python)
        fx, fy, fz = (x - x0) / grid, (y - y0) / grid, (z - z0) / grid
        i, j, k = int(fx), int(fy), int(fz)
        u, v, w = fx - i, fy - j, fz - k
        n = i * si + j * sj + k
        a = at[n] + (at[n + 1] - at[n]) * w
        b = at[n + sj] + (at[n + sj + 1] - at[n + sj]) * w
        c = at[n + si] + (at[n + si + 1] - at[n + si]) * w
        d = at[n + si + sj] + (at[n + si + sj + 1] - at[n + si + sj]) * w
        return (a + (b - a) * v) * (1 - u) + (c + (d - c) * v) * u

    return manifold3d.Manifold.level_set(f, bounds, EDGE, 0.0, 0.002)


def _upper_arm() -> np.ndarray:
    """Points whose hull is the upper arm, from over the shoulder to the elbow; and the line it meets the forearm on."""
    t = np.linspace(0, math.pi, 32)
    s, c = np.sin(t), np.cos(t)                 # from z = 6.5 over the top (or the outside) to z = -6.5
    out = [np.column_stack([0 * s, -6.5 * s, 6.5 * c]),
           np.column_stack([-2.5 * s, -5.75 * s, 6.5 * c]),
           np.column_stack([-1.666 - 3.334 * s, -4 * s, 6.5 * c]),
           np.array([[0.0, 2.45, 6.5]])]
    t = np.linspace(0, 2 * math.pi, 64)
    out.append(np.column_stack([-5 + 5.03 * np.cos(t), 8.05 + 0 * t, 6.5 * np.sin(t)]))      # around the elbow
    on, normal = _miter()
    ring = FOREARM + FOREARM_R * (np.cos(t)[:, None] * [1.0, 0.0, 0.0] + np.sin(t)[:, None] * ACROSS)
    out.append(ring + DOWN * (((on - ring) @ normal) / (DOWN @ normal))[:, None])               # and the miter
    points = np.vstack(out)
    return np.vstack([points, points * [-1.0, 1.0, 1.0]])         # mirrored, so the blur leaves its side at x = 0 square


def _miter() -> tuple[np.ndarray, np.ndarray]:
    """A point on the plane where forearm and upper arm meet, and its normal (toward the hand)."""
    (y0, z0), (y1, z1) = MITER
    normal = np.array([0.0, z1 - z0, -(y1 - y0)])
    return np.array([0.0, y0, z0]), normal / np.linalg.norm(normal)


@lru_cache(maxsize=1)
def _arm_outside() -> manifold3d.Manifold:
    """The right arm without its pin: curved, cut flat against the torso and at the sleeve, its holes bored."""
    lo, hi = np.array([-12.5, -9.0, -20.0]), np.array([2.5, 28.0, 9.0])
    grid = np.stack(np.meshgrid(*(np.arange(a, b, GRID) for a, b in zip(lo, hi, strict=True)), indexing="ij"), -1)
    shape, p = grid.shape[:3], grid.reshape(-1, 3).astype(np.float32)
    planes = np.unique(ConvexHull(_upper_arm()).equations.round(7), axis=0).astype(np.float32)
    upper = np.empty(len(p), dtype=np.float32)
    for k in range(0, len(p), 50000):           # how far outside the upper arm's hull (or inside: a little less)
        upper[k:k + 50000] = (p[k:k + 50000] @ planes[:, :3].T + planes[:, 3]).max(axis=1)
    on, normal = _miter()
    distance: np.ndarray = upper
    for side in (1.0, -1.0):                    # (the forearm mirrored too, or its side at x = 0 has a notch)
        r = p * [side, 1.0, 1.0] - FOREARM
        fore = np.maximum(np.linalg.norm(r - np.outer(r @ DOWN, DOWN), axis=1) - FOREARM_R, -((p - on) @ normal) - 0.6)
        distance = np.minimum(distance, fore)
    distance = distance.reshape(shape).astype(float)
    # blurred, a cylinder's side comes in by about sigma^2 / 2r: given back for the forearm's
    field = SIGMA ** 2 / 2 / (FOREARM_R + 0.5) - gaussian_filter(distance, SIGMA / GRID, mode="nearest")
    body = _surface(field, lo, GRID, [-12.2, -8.5, -18.5, 2.2, 27.0, 8.5])
    body = body.trim_by_plane((-1.0, 0.0, 0.0), 0.0).trim_by_plane(tuple(-DOWN), float(-(SLEEVE @ DOWN)))
    body -= _cylinder(HOLE_R, SLEEVE - DOWN * HOLE_DEEP, SLEEVE + DOWN)
    return body - _cylinder(BORE_R, np.array([BORE_FROM, 0.0, 0.0]), np.array([1.0, 0.0, 0.0]))


def _arm(solid: manifold3d.Manifold) -> manifold3d.Manifold:
    """The right arm ``solid`` made curved, with its own pin."""
    neck, past = PIN_NECK
    pin = solid ^ (_cylinder(neck, np.array([-0.5, 0.0, 0.0]), np.array([past + 0.01, 0.0, 0.0]))
                   + _cylinder(PIN_R, np.array([past, 0.0, 0.0]), np.array([20.0, 0.0, 0.0])))
    return _arm_outside() + pin


def _hand(solid: manifold3d.Manifold) -> manifold3d.Manifold:
    """The hand ``solid`` made curved, its grip's bore, the gap and its post exact."""
    on, out = (np.array(c) for c in CUFF_FLAT)
    out /= np.linalg.norm(out)
    solid += _cylinder(CUFF_R, np.array([0.0, 0.0, -CUFF_LONG]), np.zeros(3)).trim_by_plane(tuple(-out), float(-(on @ out)))
    box = np.array(solid.bounding_box())
    lo = np.floor(box[:3] / HAND_GRID) * HAND_GRID - 4 * HAND_SIGMA
    lo[2] = -math.ceil((-box[2] + 4 * HAND_SIGMA) / HAND_GRID) * HAND_GRID     # whole cells from the end of the cuff
    hi = box[3:] + 4 * HAND_SIGMA
    xs, ys = np.arange(lo[0], hi[0], HAND_GRID) + HAND_GRID / 2, np.arange(lo[1], hi[1], HAND_GRID) + HAND_GRID / 2
    zs = np.arange(lo[2], 0.0 - 1e-9, HAND_GRID) + HAND_GRID / 2
    inside = np.stack([_slice(solid, float(z), xs, ys) for z in zs], axis=-1)
    inside = np.concatenate([inside, inside[:, :, ::-1]], axis=-1)     # mirrored across the end of the cuff
    field = -gaussian_filter(_distance(inside) * HAND_GRID, HAND_SIGMA / HAND_GRID, mode="nearest")
    start = np.array([xs[0], ys[0], zs[0]])
    body = _surface(field, start, HAND_GRID, [lo[0], lo[1], lo[2], hi[0], hi[1], 1.0])
    body = body.trim_by_plane((0.0, 0.0, -1.0), 0.0)
    a = GRIP_ALONG / np.linalg.norm(GRIP_ALONG)
    body -= _cylinder(GRIP_R, GRIP - 2 * a, GRIP + GRIP_ALONG + 2 * a)
    side = np.cross(a, GRIP_OPEN)
    gap = manifold3d.Manifold.cube((2 * GAP, 20.0, 15.0)).translate((-GAP, -4.0, 0.0))
    body -= gap.transform(np.column_stack([side * np.sign(side[0]), a, GRIP_OPEN, GRIP]))
    return body + _cylinder(POST_R, np.array([0.0, 0.0, -0.5]), np.array([0.0, 0.0, POST_LONG]))


def _distance(inside: np.ndarray) -> np.ndarray:
    """How far (in cells) each cell is outside the solid that fills ``inside`` of it (less than nought: inside). A blurred
    distance keeps thin fingers; a blurred filling would wear them away."""
    full = inside >= 0.5
    out, into = distance_transform_edt(~full), distance_transform_edt(full)
    edge = (out <= 1.0) & (into <= 1.0)                     # (never both: a cell is one or the other)
    near = np.clip(0.5 - inside, -0.5, 0.5)                 # by how much a cell at the surface is filled
    return np.where(full, -(into - 0.5), out - 0.5) * ~edge + near * edge


def _slice(solid: manifold3d.Manifold, z: float, xs: np.ndarray, ys: np.ndarray, fine: int = 4) -> np.ndarray:
    """How much of each cell (centered on ``xs`` x ``ys``) at height ``z`` is in ``solid``, from 0 to 1."""
    step = float(xs[1] - xs[0])
    w, h = len(xs) * fine, len(ys) * fine
    x0, y0 = xs[0] - step / 2, ys[0] - step / 2
    img = np.zeros((h, w), dtype=bool)
    for poly in solid.slice(z).to_polygons():
        q = (np.asarray(poly) - [x0, y0]) / step * fine
        if len(q) >= 3:
            one = Image.new("1", (w, h), 0)
            ImageDraw.Draw(one).polygon([tuple(c) for c in q.tolist()], fill=1)
            img ^= np.asarray(one, dtype=bool)                          # (holes are inside outlines: odd-even)
    return img.reshape(h // fine, fine, w // fine, fine).mean(axis=(1, 3)).T
