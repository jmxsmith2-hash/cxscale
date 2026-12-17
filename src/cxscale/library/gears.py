"""Gear teeth: thin each tooth's flanks so two meshing gears have backlash.

LDraw builds a gear from one tooth primitive per tooth (``tooth8.dat``, ``toothb20.dat`` ...), each placed
at the root of its tooth with local +Y pointing out from the axle. Those placements give the gear's axle,
center, root radius and tooth count. The tooth profile itself comes from the repaired mesh: slicing it at a few heights, the
outline of a tooth at each radius gives its half-width.

The flanks are then moved in by warping the mesh sideways, toward the middle of each tooth. Everything
around a flank (from half way out from the tooth's center line to half way across the gap) moves by the
whole amount, so the flank moves by exactly that even where its measured width is a little off; the middle
of the tooth and the middle of the gap stay put and the stretch between takes up the slack, so the mesh
never tears or folds and stays watertight. The gap floor (the root circle) and the hub don't move.

Bevel gears work the same way: the tooth width is measured per radius *and* height, so the slope of the
tooth is followed.

A rack and a worm are the same move in other directions. A rack's teeth repeat along a line, so its flanks
move along that line (``ease_rack``); a round rack (the steering rack) has rings for teeth, measured outwards from
its axis. A worm's thread is one tooth wound around the axle, so at any angle its
flanks are a fixed distance apart along the axle, and they move along the axle (``ease_worm``).
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
import trimesh
from scipy.interpolate import RegularGridInterpolator

from cxscale.library import measure

MIN_TEETH = 6
RADII = 12               # radii the tooth width is measured at
HEIGHTS = 8              # and heights along the axle
MAX_EDGE = 1 / 8         # edges that climb the tooth are split down to this share of its height
MAX_SPLITS = 5
MAX_GROWTH = 12          # stop splitting when the mesh has this many times the faces it came with
RIGID = 0.5              # a flank's surroundings move whole from this share of the half-width to this share of the gap
RACK_TIP_SHARE = 1 / 3   # a rack tooth is a third as wide at its tip as at its root
WORM_ANGLES = 24         # angles around a worm that its thread is looked at
WORM_AGREE = 0.5         # how well the thread's place must agree from angle to angle (1: perfectly), and twice
                         # as well as for a thread wound the other way
WORM_NEAR_TIP = 0.92     # where up the thread its place is read: near the tip, where the two flanks are close together
ZONE = 0.25              # the teeth are whatever stands further out than this share of the tooth height above the root
FADE = 0.25              # share of the tooth height over which the thinning fades in from the root
MAX_THIN = 0.4           # never take more than this share of a tooth's half-width off one flank
MAX_FATTEN = 0.4         # and never grow a flank into more than this share of the gap beside it
OCCUPANCY = (0.08, 0.85)  # a gear has teeth: at mid-tooth the half-width is this share of the half-pitch


def _smooth(x: np.ndarray) -> np.ndarray:
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3 - 2 * x)


def gear_frame(tooth_origins: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray] | None:
    """(center, axle, u, v) of the gear whose tooth primitives sit at ``tooth_origins``; None when they are not on a circle."""
    return _frame(np.asarray(tooth_origins, float))


def _frame(centers: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray] | None:
    """(center, axle, u, v) from the tooth origins, or None when they don't lie on a circle."""
    center = centers.mean(axis=0)
    rel = centers - center
    _, s, vt = np.linalg.svd(rel)
    if s[0] < 1e-9 or s[2] > 0.05 * s[0]:
        return None
    axle = vt[2]
    u = rel[0] - axle * (rel[0] @ axle)
    if np.linalg.norm(u) < 1e-9:
        return None
    u /= np.linalg.norm(u)
    return center, axle, u, np.cross(axle, u)


def ease_teeth(mesh: trimesh.Trimesh, tooth_origins: list[list[float]], flank_mm: float
               ) -> tuple[trimesh.Trimesh, int]:
    """Move every tooth flank in by ``flank_mm`` (out, when it is negative). Returns (mesh, teeth eased); the input when it isn't a gear."""
    if len(tooth_origins) < MIN_TEETH or flank_mm == 0 or not mesh.is_watertight:
        return mesh, 0
    centers = np.asarray(tooth_origins, float)
    frame = _frame(centers)
    if frame is None:
        return mesh, 0
    center, axle, u, v = frame
    n = len(centers)
    pitch = 2 * np.pi / n

    rel = centers - center
    root = float(np.linalg.norm(rel - np.outer(rel @ axle, axle), axis=1).mean())
    theta0 = np.arctan2(rel @ v, rel @ u)
    if np.max(np.abs(((theta0 + pitch / 2) % pitch) - pitch / 2)) > 0.1 * pitch:
        return mesh, 0                       # not evenly spaced: not a gear we understand

    verts = np.asarray(mesh.vertices)
    vrel = verts - center
    t = vrel @ axle
    px, py = vrel @ u, vrel @ v
    r = np.hypot(px, py)
    tip = float(r.max())
    height = tip - root
    if height <= 0:
        return mesh, 0
    zone = r > root + ZONE * height
    if not zone.any():
        return mesh, 0
    t0, t1 = float(t[zone].min()), float(t[zone].max())
    if t1 - t0 < 1e-6:
        return mesh, 0

    theta_v = np.arctan2(py, px)
    delta_v = ((theta_v + pitch / 2) % pitch) - pitch / 2

    # how wide is a tooth at each radius and height? Slice the mesh at each height and read the half-width
    # off the outline (decimated meshes have long flat flanks with no vertices in the middle of them)
    radii = np.linspace(root + 0.2 * height, tip - 0.05 * height, RADII)
    heights = np.linspace(t0 + 0.06 * (t1 - t0), t1 - 0.06 * (t1 - t0), HEIGHTS)
    half = measure.tooth_half_widths(mesh, center, axle, u, v, n, radii, heights)
    mid_r = radii[RADII // 2]
    share = half[RADII // 2, HEIGHTS // 2] / (np.pi * mid_r / n)
    if not OCCUPANCY[0] <= share <= OCCUPANCY[1]:
        return mesh, 0                       # no teeth here, or a solid disc
    interp = RegularGridInterpolator((radii, heights), half, bounds_error=False, fill_value=None)

    # the flanks of a decimated mesh are a few long triangles; the thinning varies along them (it fades
    # in from the root), so split the faces in the teeth until each is short against the tooth height
    verts, faces = _split_teeth(np.asarray(mesh.vertices), np.asarray(mesh.faces), center, axle, u, v, root,
                                height * MAX_EDGE)
    vrel = verts - center
    t = vrel @ axle
    px, py = vrel @ u, vrel @ v
    r = np.hypot(px, py)
    theta_v = np.arctan2(py, px)
    delta_v = ((theta_v + pitch / 2) % pitch) - pitch / 2

    sel = (r > root) & (t >= t0 - 0.02 * (t1 - t0)) & (t <= t1 + 0.02 * (t1 - t0))
    rs, ts = r[sel], t[sel]
    h = interp(np.column_stack([np.clip(rs, radii[0], radii[-1]), np.clip(ts, heights[0], heights[-1])]))
    p = np.pi * rs / n                      # half the pitch arc: the middle of the gap
    fade = flank_mm * _smooth((rs - root) / (FADE * height))
    d = np.minimum(fade, MAX_THIN * h) if flank_mm > 0 else np.maximum(fade, -MAX_FATTEN * (p - h))
    theta, delta = theta_v[sel], delta_v[sel]
    s = rs * delta
    a = np.abs(s)
    room = (p - h) > 1e-9
    use = room & (h > 1e-9) & (np.abs(d) > 1e-9)
    # how much of the move each vertex takes: all of it around the flank, none at the middle of the tooth or
    # of the gap. The caps on d keep both ramps from folding (their slope stays above 0.2).
    inner, outer = RIGID * h, h + RIGID * (p - h)
    with np.errstate(divide="ignore", invalid="ignore"):
        share = np.where(a < inner, a / inner, np.where(a <= outer, 1.0, (p - a) / (p - outer)))
    s_new = s - np.sign(s) * d * np.clip(np.nan_to_num(share), 0.0, 1.0)
    theta_new = np.where(use, theta - delta + s_new / rs, theta)

    moved = verts.copy()
    idx = np.where(sel)[0]
    moved[idx] = (center + np.outer(ts, axle)
                  + np.outer(rs * np.cos(theta_new), u) + np.outer(rs * np.sin(theta_new), v))
    out = trimesh.Trimesh(moved, faces, process=False)
    wrong_way = out.volume < mesh.volume if flank_mm < 0 else out.volume > mesh.volume
    if not out.is_watertight or out.volume <= 0 or wrong_way:
        return mesh, 0
    return out, n


def _moved(s: np.ndarray, h: np.ndarray, p: np.ndarray, d: np.ndarray) -> np.ndarray:
    """Where a point ``s`` from the middle of its tooth goes when the flank (at ``h``, with the middle of the gap
    at ``p``) moves in by ``d``: everything around the flank moves whole, the two middles stay."""
    a = np.abs(s)
    inner, outer = RIGID * h, h + RIGID * (p - h)
    with np.errstate(divide="ignore", invalid="ignore"):
        share = np.where(a < inner, a / inner, np.where(a <= outer, 1.0, (p - a) / (p - outer)))
    return s - np.sign(s) * d * np.clip(np.nan_to_num(share), 0.0, 1.0)


def _capped(flank_mm: float, rise: np.ndarray, h: np.ndarray, p: np.ndarray) -> np.ndarray:
    """How far a flank moves at each point: it fades in over the first ``FADE`` of the tooth (``rise`` runs from
    0 at the root to 1 at the tip) and never takes too much of the tooth, or of the gap."""
    fade = flank_mm * _smooth(rise / FADE)
    return np.minimum(fade, MAX_THIN * h) if flank_mm > 0 else np.maximum(fade, -MAX_FATTEN * (p - h))


def _accept(mesh: trimesh.Trimesh, out: trimesh.Trimesh, flank_mm: float) -> bool:
    wrong_way = out.volume < mesh.volume if flank_mm < 0 else out.volume > mesh.volume
    return bool(out.is_watertight and out.volume > 0 and not wrong_way)


def ease_rack(mesh: trimesh.Trimesh, teeth: list[dict], flank_mm: float) -> tuple[trimesh.Trimesh, int]:
    """Move the flanks of a rack's teeth in by ``flank_mm`` (out, when negative). Returns (mesh, teeth eased).

    ``teeth`` are the tooth primitives, in millimeters: ``c`` the middle of the root, ``a`` the way the tooth
    points, ``x`` the way the teeth repeat, ``len`` the tooth's height and ``r`` half its width at the root.
    The tooth is LDraw's own trapezoid, so its width at each height is known and is not measured.

    A round rack's teeth (rings) also have ``root``, the radius they stand on, and ``c`` is on the axis: their height
    is then measured outwards from the axis, and what lies beyond the end teeth (the end of the rack) is left alone.

    Teeth that stand in one line facing one way are a row, and each row is eased by itself: a rack with teeth
    on two sides has two, and a tooth on its own (around the end of a rack) has no neighbors to space it by and
    is left as it is.
    """
    if flank_mm == 0 or not mesh.is_watertight:
        return mesh, 0
    rows: dict[tuple, list[dict]] = {}
    for tooth in teeth:
        up, along = np.asarray(tooth["a"], float), np.asarray(tooth["x"], float)
        if along[np.argmax(np.abs(along))] < 0:               # the same line, whichever way it was drawn
            along = -along
        c = np.asarray(tooth["c"], float)
        if "root" in tooth:                                   # rings: the axis line and the radius say which row
            key = (*np.round(along, 2), *np.round(c - along * (c @ along), 1), round(float(tooth["root"]), 1))
        else:
            key = (*np.round(up, 2), *np.round(along, 2), round(float(c @ up), 1),
                   round(float(c @ np.cross(up, along)), 1))
        rows.setdefault(key, []).append(tooth)
    eased = 0
    for row in rows.values():
        mesh, done = _ease_row(mesh, row, flank_mm)
        eased += done
    return mesh, eased


def _ease_row(mesh: trimesh.Trimesh, teeth: list[dict], flank_mm: float) -> tuple[trimesh.Trimesh, int]:
    """One row of a rack's teeth (see ``ease_rack``)."""
    if len(teeth) < 2:
        return mesh, 0
    first = teeth[0]
    origin, up, along = np.asarray(first["c"], float), np.asarray(first["a"], float), np.asarray(first["x"], float)
    height, root_half = float(first["len"]), float(first["r"])
    ring = float(first["root"]) if "root" in first else None
    tip_half = root_half * RACK_TIP_SHARE
    where = np.sort([(np.asarray(t["c"], float) - origin) @ along for t in teeth])
    pitch = float(np.median(np.diff(where)))
    if pitch <= 2 * root_half or np.abs(fold_to(where, pitch)).max() > 0.05 * pitch:
        return mesh, 0                       # the teeth touch, or are not evenly spaced: not a rack we understand
    lo, hi = float(where[0]) - pitch / 2, float(where[-1]) + pitch / 2

    def place(verts: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        rel = verts - origin
        if ring is None:
            return rel @ up, rel @ along
        return np.linalg.norm(rel - np.outer(rel @ along, along), axis=1) - ring, rel @ along

    verts, faces = _split(np.asarray(mesh.vertices), np.asarray(mesh.faces), lambda v: place(v)[0], 0.0,
                          height * MAX_EDGE)
    y, x = place(verts)
    sel = (y > 0) & (y <= height * 1.05) & (x > lo) & (x < hi)
    ys, s = y[sel], fold_to(x[sel], pitch)
    h = root_half - (root_half - tip_half) * np.clip(ys / height, 0.0, 1.0)
    p = np.full_like(h, pitch / 2)
    d = _capped(flank_mm, ys / height, h, p)
    moved = verts.copy()
    shift = _moved(s, h, p, d) - s
    if ring is not None:                     # the end of the rack is no flank: keep what is beyond the end teeth still
        shift[(x[sel] < where[0]) | (x[sel] > where[-1])] = 0.0
    moved[sel] += np.outer(shift, along)
    out = trimesh.Trimesh(moved, faces, process=False)
    return (out, len(teeth)) if _accept(mesh, out, flank_mm) else (mesh, 0)


def fold_to(x: np.ndarray, pitch: float) -> np.ndarray:
    """``x`` measured from the nearest multiple of ``pitch``."""
    return (np.asarray(x) + pitch / 2) % pitch - pitch / 2


def ease_worm(mesh: trimesh.Trimesh, center: np.ndarray, axle: np.ndarray, lead: float, root: float,
              flank_mm: float) -> tuple[trimesh.Trimesh, int]:
    """Move the flanks of a worm's thread in by ``flank_mm`` (out, when negative). Returns (mesh, turns eased).

    ``center`` is a point on the axle, ``lead`` how far the thread climbs in one turn and ``root`` the radius
    it stands on (all in millimeters). Which way the thread winds, and where it is, are read from the mesh.
    """
    if flank_mm == 0 or not mesh.is_watertight or lead <= 0:
        return mesh, 0
    center, axle = np.asarray(center, float), np.asarray(axle, float) / np.linalg.norm(axle)
    u, v = measure.frame(axle)
    rel = np.asarray(mesh.vertices) - center
    r = np.hypot(rel @ u, rel @ v)
    thread = r > root + 0.5 * (float(r.max()) - root)
    if not thread.any():
        return mesh, 0
    tip = float(r.max())
    height = tip - root
    z0, z1 = float((rel @ axle)[thread].min()), float((rel @ axle)[thread].max())
    angles = np.linspace(0, 2 * np.pi, WORM_ANGLES, endpoint=False)
    hands = []
    for hand in (lead, -lead):               # right hand, left hand: the one whose flanks line up from angle to angle
        near_tip = measure.worm_crossings(mesh, center, axle, u, v, hand, root + WORM_NEAR_TIP * height, angles, (z0, z1))
        hands.append((*measure.worm_phase(near_tip, hand), hand))
    (phase, agree, hand), (_, other, _) = sorted(hands, key=lambda found: -found[1])
    if agree < WORM_AGREE or agree < 2 * other:
        return mesh, 0                       # no thread of this lead here
    radii = np.linspace(root + 0.2 * height, tip - 0.05 * height, RADII)
    half = np.zeros(RADII)
    for i, rr in enumerate(radii):
        found = np.concatenate(measure.worm_crossings(mesh, center, axle, u, v, hand, rr, angles, (z0, z1)))
        if len(found):
            half[i] = float(np.percentile(np.abs(fold_to(found - phase, lead)), 90))   # the ends of the thread taper off
    if not OCCUPANCY[0] <= half[RADII // 2] / (lead / 2) <= OCCUPANCY[1]:
        return mesh, 0

    verts, faces = _split_teeth(np.asarray(mesh.vertices), np.asarray(mesh.faces), center, axle, u, v, root,
                                height * MAX_EDGE)
    rel = verts - center
    px, py, t = rel @ u, rel @ v, rel @ axle
    r = np.hypot(px, py)
    sel = (r > root) & (t >= z0 - 0.02 * lead) & (t <= z1 + 0.02 * lead)
    rs = r[sel]
    theta = np.arctan2(py[sel], px[sel]) % (2 * np.pi)
    s = fold_to(t[sel] - hand * theta / (2 * np.pi) - phase, lead)
    h = np.interp(rs, radii, half)
    p = np.full_like(h, lead / 2)
    d = _capped(flank_mm, (rs - root) / height, h, p)
    use = (h > 1e-9) & (p - h > 1e-9)
    moved = verts.copy()
    moved[np.where(sel)[0]] += np.outer(np.where(use, _moved(s, h, p, d) - s, 0.0), axle)
    out = trimesh.Trimesh(moved, faces, process=False)
    return (out, max(1, round((z1 - z0) / lead))) if _accept(mesh, out, flank_mm) else (mesh, 0)


def _split_face(vs: tuple[int, int, int], mids: tuple[int, int, int]) -> list[tuple[int, int, int]]:
    """One triangle split on whichever of its edges have a midpoint (-1: none), keeping its winding."""
    marked = [i for i in range(3) if mids[i] >= 0]
    if not marked:
        return [vs]
    if len(marked) == 3:
        a, b, c = vs
        ab, bc, ca = mids
        return [(a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca)]
    if len(marked) == 1:
        i = marked[0]
        p, q, r = vs[i], vs[(i + 1) % 3], vs[(i + 2) % 3]
        m = mids[i]
        return [(p, m, r), (m, q, r)]
    j = next(i for i in range(3) if mids[i] < 0)              # the edge left whole
    p, q, r = vs[(j + 1) % 3], vs[(j + 2) % 3], vs[j]
    m1, m2 = mids[(j + 1) % 3], mids[(j + 2) % 3]
    return [(m1, q, m2), (p, m1, m2), (p, m2, r)]


def _split_teeth(verts: np.ndarray, faces: np.ndarray, center: np.ndarray, axle: np.ndarray, u: np.ndarray,
                 v: np.ndarray, root: float, max_edge: float) -> tuple[np.ndarray, np.ndarray]:
    """Split the edges in the teeth (radius above the root) that climb more than ``max_edge`` in radius, over and over."""
    def radius(verts: np.ndarray) -> np.ndarray:
        rel = verts - center
        return np.hypot(rel @ u, rel @ v)
    return _split(verts, faces, radius, root, max_edge)


def _split(verts: np.ndarray, faces: np.ndarray, level: Callable[[np.ndarray], np.ndarray], root: float,
           max_edge: float) -> tuple[np.ndarray, np.ndarray]:
    """Split the edges above ``root`` that climb more than ``max_edge`` in ``level`` (a height for each vertex).

    A face with some of its edges split is cut to match, so the mesh stays closed and no face outside the
    teeth is touched more than its neighbors need.
    """
    limit = MAX_GROWTH * len(faces)          # relative to the part, so a big gear at a big scale is not cut short
    for _ in range(MAX_SPLITS):
        radius = level(verts)
        edges = np.unique(np.sort(np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]]), axis=1),
                          axis=0)
        # only edges that climb the tooth need splitting: the thinning changes with radius, not along the axle
        climb = np.abs(radius[edges[:, 0]] - radius[edges[:, 1]])
        far = np.maximum(radius[edges[:, 0]], radius[edges[:, 1]]) > root
        marked = edges[(climb > max_edge) & far]
        if len(marked) == 0 or len(faces) + 2 * len(marked) > limit:
            break
        # each face's midpoints (-1: none), edge by edge: the marked edges are in order, so each is found by a
        # search on one number per edge
        n = len(verts)
        keys = marked[:, 0].astype(np.int64) * n + marked[:, 1]
        mids = np.full((len(faces), 3), -1, dtype=np.int64)
        for k, (i, j) in enumerate(((0, 1), (1, 2), (2, 0))):
            key = np.minimum(faces[:, i], faces[:, j]).astype(np.int64) * n + np.maximum(faces[:, i], faces[:, j])
            at = np.minimum(np.searchsorted(keys, key), len(keys) - 1)
            hit = keys[at] == key
            mids[hit, k] = n + at[hit]
        verts = np.vstack([verts, (verts[marked[:, 0]] + verts[marked[:, 1]]) / 2])
        # each face in its place, as ``_split_face`` cuts it: a face with no midpoint as it is
        count = (mids >= 0).sum(axis=1) + 1
        start = np.concatenate([[0], np.cumsum(count)[:-1]])
        out = np.empty((int(count.sum()), 3), dtype=np.int64)
        whole = count == 1
        out[start[whole]] = faces[whole]
        cut = np.flatnonzero(~whole)
        for f, vs, ms in zip(cut.tolist(), faces[cut].tolist(), mids[cut].tolist(), strict=True):
            pieces = _split_face((vs[0], vs[1], vs[2]), (ms[0], ms[1], ms[2]))
            out[start[f]:start[f] + len(pieces)] = pieces
        faces = out
    return verts, faces
