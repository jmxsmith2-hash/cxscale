"""Fits: finding the holes, studs and tubes in a part and giving them the clearance you picked.

Order matters (it cost a bug once): REPAIR FIRST, THEN CLEARANCE. Detection uses point-in-mesh
tests, which only mean something on a closed mesh. LDraw parts are never closed as assembled, so
the part is voxel-remeshed in Blender first (library/remesh.py) and only then cut here.

Pin holes ("round") and axle holes ("axle") are widened by the full clearance. Studs and the tubes
under bricks lose half of it each from their outside (a stud and a tube always meet, so the gap is
the whole clearance whichever parts they come from), gear teeth lose half off each flank, and ball sockets and clip bores widen by the whole clearance (joints.py). A new fit is
a new entry in ``CUTTERS`` (a hole) or ``SURFACE_KINDS`` (a surface) and a rule that produces candidates
for it. Parts whose holes LDraw does not expose as primitives are listed in
``data/fit_overrides.json`` (and in ``~/.cxscale/fit_overrides.json``, which wins).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import trimesh

from cxscale.core.paths import DATA, home
from cxscale.core.tolerance import FOLLOWS, OFF_BY_DEFAULT
from cxscale.library import gears, interference, joints, measure, pins, walls
from cxscale.library.geometry import (  # noqa: F401 - re-exported
    SAG_MM,
    SECTIONS,
    SLOPED_TUBES,
    SURFACE_RADIUS_LDU,
    boolean,
    sections_for,
    subtract,
    tube,
)

HOLE_RADIUS_LDU = 6.0     # pin/axle hole radius
AXLE_ARM_LDU = 2.0        # half-width of the axle cross
RING_EXTRA_LDU = 0.5      # how far outside the bore the "is it enclosed?" ring is sampled
ENCLOSED_SHARE = 0.75     # share of the ring that must be inside material for a real hole
SURFACE_KINDS = {"stud": "studs", "tube": "tubes", "post": "tubes", "ftube": "tubes",
                 "stube": "tubes", "stube2": "tubes", "dstud": "studs", "dstud11": "studs", "dtube": "tubes",
                 "htube": "tubes"}   # fit kind -> its count in the result (a 1 x N post, a filleted, sloped, large and half tube are tubes)
SURFACE_SHARE = 0.5       # the clearance is split between the stud and the tube it meets
SURFACE_MARGIN_LDU = 1.0  # how far outside a stud or tube the cutter reaches (air only)
SURFACE_WALL_AT = 0.875   # where, as a share of the radius, the wall of a stud or tube is sampled
WALL_AT = {"dtube": 0.9375}   # (a large tube's wall is 14 to 16 thick: halfway is 15, not 14)


def load_overrides() -> dict[str, Any]:
    """Built-in overrides with your own (``~/.cxscale/fit_overrides.json``) merged over them, part by part."""
    merged: dict[str, Any] = {"extra_holes": {}, "abs_holes": {}, "gears": {}, "worms": {}, "racks": {},
                              "ball_seats": {}, "pin_ends": {}, "grips": {}}
    for path in (DATA / "fit_overrides.json", home() / "fit_overrides.json"):
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for key in merged:
            merged[key].update(data.get(key, {}))
    return merged


def _round_cutter(mm: float, tol: float, length: float) -> trimesh.Trimesh:
    r = HOLE_RADIUS_LDU * mm + tol
    return trimesh.creation.cylinder(radius=r, height=length, sections=sections_for(r))


def _axle_cutter(mm: float, tol: float, length: float) -> trimesh.Trimesh:
    """A plus clipped to the disc, both enlarged by the clearance."""
    r = HOLE_RADIUS_LDU * mm + tol
    arm = AXLE_ARM_LDU * mm + tol
    plus = boolean("union", [trimesh.creation.box(extents=[2 * r, 2 * arm, length]),
                             trimesh.creation.box(extents=[2 * arm, 2 * r, length])])
    disc = trimesh.creation.cylinder(radius=r, height=length, sections=sections_for(r))
    return boolean("intersection", [plus, disc])


CUTTERS: dict[str, Callable[[float, float, float], trimesh.Trimesh]] = {
    "round": _round_cutter,
    "axle": _axle_cutter,
}


def cutter(spec: dict, mm: float, tol: float, length: float) -> trimesh.Trimesh:
    """An oversized cutter for one hole, placed so its local z is the hole axis."""
    m = CUTTERS[spec["kind"]](mm, tol, length)
    r = np.eye(4)
    r[:3, 0], r[:3, 1], r[:3, 2] = spec["x"], spec["z"], spec["a"]
    r[:3, 3] = spec["c"]
    m.apply_transform(r)
    return m


def _frame(axis: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    t = np.array([1.0, 0, 0]) if abs(axis[0]) < 0.9 else np.array([0, 1.0, 0])
    x = np.cross(axis, t)
    x /= np.linalg.norm(x)
    return x, np.cross(axis, x)


def _abs_specs(entries: list, mm: float) -> list[dict]:
    out = []
    for kind, c, a in entries:
        a = np.array(a, float)
        a /= np.linalg.norm(a)
        x, z = _frame(a)
        out.append({"kind": kind, "c": (np.array(c, float) * mm).tolist(), "a": a.tolist(),
                    "x": x.tolist(), "z": z.tolist()})
    return out


def stated_pin_ends(entries: list) -> list[dict]:
    """Pin ends LDraw draws by hand rather than with a pin primitive (``pin_ends`` in the overrides), each given as
    the primitive it matches (``prim``, one of ``pins.PIN_ENDS``) and where it is placed: ``at``, the 12 numbers of an
    LDraw type 1 line (x y z, then the matrix a to i), in LDU. They come out as ``geometry.hole_axes`` gives a pin end."""
    from cxscale.library.geometry import hole_axes

    placed = []
    for e in entries:
        v = [float(t) for t in e["at"]]
        m = np.eye(4)
        m[:3, 3] = v[:3]
        m[:3, :3] = np.array(v[3:12]).reshape(3, 3)
        placed.append((f"pin:{e['prim']}", m))
    return [{k: (v.tolist() if hasattr(v, "tolist") else v) for k, v in h.items()} for h in hole_axes(placed)]


def _extra_specs(entries: list, mesh: trimesh.Trimesh, mm: float) -> list[dict]:
    """Holes stated outright: an axis ("shortest"/"mid"/"longest") and offsets along the part's length, in LDU."""
    out = []
    ext = mesh.bounds[1] - mesh.bounds[0]
    center = mesh.bounds.mean(axis=0)
    order = np.argsort(ext)
    axmap = {"shortest": order[0], "mid": order[1], "longest": order[2]}
    for kind, which, offsets in entries:
        ai = axmap[which]
        a = np.zeros(3)
        a[ai] = 1.0
        along = order[2] if ai != order[2] else order[1]
        x = np.zeros(3)
        x[along] = 1.0
        z = np.cross(a, x)
        for off in offsets:
            out.append({"kind": kind, "c": (center + x * off * mm).tolist(), "a": a.tolist(),
                        "x": x.tolist(), "z": z.tolist(), "trusted": True})
    return out


def scaled_specs(specs: list[dict], mm: float) -> list[dict]:
    """Hole specs from the LDU-space primitives, centers moved to millimeters."""
    return [dict(s, c=(np.asarray(s["c"]) * mm)) for s in specs]


def validated(specs: list[dict], mesh: trimesh.Trimesh, mm: float) -> list[dict]:
    """Keep the holes that are real: in free space, and (unless trusted) enclosed by material."""
    centroid = mesh.bounds.mean(axis=0)
    # Candidates arrive once per hole END, and beamhol* scallops look like holes too. Collapse them to
    # distinct AXIS LINES and test each at the point nearest the centroid: a center on a face is a coin flip.
    lines: dict[tuple, dict] = {}
    for h in specs:
        c, a = np.asarray(h["c"], float), np.asarray(h["a"], float)
        p = c + a * float((centroid - c) @ a)
        key = (h["kind"], tuple(np.round(np.abs(a), 2)), tuple(np.round(p, 1)))
        lines.setdefault(key, dict(h, c=p))
    cand = list(lines.values())
    if not cand:
        return []
    inside = mesh.contains([h["c"] for h in cand])
    ring_r = (HOLE_RADIUS_LDU + RING_EXTRA_LDU) * mm
    keep = []
    for h, ins in zip(cand, inside, strict=True):
        if ins:
            continue                       # material at the axis: a shaft, not a hole
        if h.get("trusted"):
            keep.append(h)
            continue
        # a beamhol* scallop is a notch on the EDGE, so its axis is free space too; a real hole is enclosed
        c, a = np.asarray(h["c"], float), np.asarray(h["a"], float)
        u, v = _frame(a)
        ang = np.linspace(0, 2 * np.pi, 16, endpoint=False)
        ring = c + ring_r * (np.cos(ang)[:, None] * u + np.sin(ang)[:, None] * v)
        if mesh.contains(ring).mean() >= ENCLOSED_SHARE:
            keep.append(h)
    return keep


def candidates(pid: str, mesh: trimesh.Trimesh, stored: list[dict], mm: float, overrides: dict) -> list[dict]:
    """Everything that might be a hole: the primitives LDraw gave, plus the overrides for this part."""
    return (scaled_specs(stored, mm)
            + _extra_specs(overrides["extra_holes"].get(pid, []), mesh, mm)
            + _abs_specs(overrides["abs_holes"].get(pid, []), mm))


def _surface_geometry(spec: dict, mm: float) -> tuple[np.ndarray, np.ndarray, float, float]:
    """(start center, direction the body runs, outer radius, length), in millimeters."""
    a = np.asarray(spec["a"], float)
    return np.asarray(spec["c"], float) * mm, -a, float(spec["r"]) * mm, float(spec["len"]) * mm


def validated_surfaces(specs: list[dict], mesh: trimesh.Trimesh, mm: float) -> list[dict]:
    """Keep the studs and tubes that are really there and have free air around them.

    The wall of the stud or tube must be material halfway along it, and a ring just outside must be
    mostly air: otherwise the cut would carve into something else (a neighboring wall or rib).
    """
    keep = []
    for s in specs:
        c, d, r, length = _surface_geometry(s, mm)
        mid = c + d * length / 2
        u, v = _frame(d)
        ang = np.linspace(0, 2 * np.pi, 32 if s.get("fillets") else 16, endpoint=False)
        ring = np.cos(ang)[:, None] * u + np.sin(ang)[:, None] * v
        if "arc" in s:                          # a half tube: only its arc is there, a little in from each end
            p, q, sweep = (np.asarray(s["arc"][0], float), np.asarray(s["arc"][1], float), float(s["arc"][2]))
            ang = np.linspace(interference.ARC_MARGIN, sweep - interference.ARC_MARGIN, 7)
            ring = np.cos(ang)[:, None] * p + np.sin(ang)[:, None] * q
        for f in s.get("fillets", []):          # the web beside a fillet is material, not air: leave its sector out
            ring = ring[ring @ np.asarray(f, float) < np.cos(interference.FILLET_HALF_ANGLE)]
        if s["kind"] in SLOPED_TUBES:           # a sloped tube is only tall halfway up on the side its slant leaves
            ring = ring[ring @ np.asarray(s["x"], float) <= interference.SLANT_PROBE]
        wall = mesh.contains(mid + ring * r * WALL_AT.get(s["kind"], SURFACE_WALL_AT)).mean()
        air = 1.0 - mesh.contains(mid + ring * (r + SURFACE_MARGIN_LDU * mm / 2)).mean()
        if wall >= ENCLOSED_SHARE and air >= ENCLOSED_SHARE:
            keep.append(s)
    return keep


TUBE_BORE_LDU = 6.0        # a System tube's bore (stud4, stud4a): 6 inside, 8 outside
TUBE_PROBES = (0.25, 0.5, 0.75)   # where along a tube ``restore_tubes`` looks for its wall


STUD_BORES = ("tube", "ftube", "stube", "stube2")   # tubes with a stud's room inside them (radius 6 of their 8) ...
ANTISTUD = "antistud"      # ... and a stud's room with no tube round it (its radius is the bore's)
STUD_IN_LDU = 4.5          # how far up a stud of the brick below reaches into a tube's bore (4, and a little room)
BORE_STEP_LDU = 0.5        # ... looked at in steps of this from the tube's open end
BORE_LEAST_LDU = 2.0       # a bore with less room for a stud than this is not where a stud goes
BORE_FREE_AT = 0.9         # nothing may stand within this share of the bore's radius ...
BORE_WALL_AT = 0.5         # ... and the tube's wall must stand this far (LDU) outside it, all round


def _bore_radius(spec: dict, mm: float) -> float:
    r = float(spec["r"]) * mm
    return r if spec["kind"] == ANTISTUD else r * TUBE_BORE_LDU / SURFACE_RADIUS_LDU["tube"]


def _stud_room(mesh: trimesh.Trimesh, spec: dict, mm: float) -> float:
    """How far (mm) up into a tube or antistud from its open end a stud has room, inside its wall; 0 when none."""
    c, d, r, length = _surface_geometry(spec, mm)
    rb = _bore_radius(spec, mm)
    end = c + d * length
    u, v = _frame(d)
    ang = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    ring = np.cos(ang)[:, None] * u + np.sin(ang)[:, None] * v
    room = 0.0
    for h in np.arange(BORE_STEP_LDU, STUD_IN_LDU + 1e-6, BORE_STEP_LDU) * mm:
        q = end - d * h
        if mesh.contains(np.vstack([q, q + ring * rb * BORE_FREE_AT])).any():
            break
        room = float(h)
    if room < BORE_LEAST_LDU * mm:
        return 0.0
    q = end - d * min(room, BORE_LEAST_LDU * mm)
    return room if mesh.contains(q + ring * (rb + BORE_WALL_AT * mm)).mean() >= ENCLOSED_SHARE else 0.0


def ease_stud_bores(mesh: trimesh.Trimesh, tubes: list[dict], mm: float, t: float) -> tuple[trimesh.Trimesh, int]:
    """Widen the bore of each tube and each antistud by ``t`` mm (narrow it below zero), from its open end as far as a
    stud reaches: a stud goes into it under a round 1 x 1 plate or a jumper's middle, or when a brick sits half a stud
    off (the tube's hole's share of that fit: the stud takes the other half). A bore a stud has no room in (an axle
    hole through it, a tube too short) is left alone. Returns (mesh, bores eased)."""
    if t == 0 or not mesh.is_watertight:
        return mesh, 0
    tools = []
    for s in tubes:
        if s["kind"] != ANTISTUD and s["kind"] not in STUD_BORES:
            continue
        room = _stud_room(mesh, s, mm)
        if not room:
            continue
        c, d, r, length = _surface_geometry(s, mm)
        rb = _bore_radius(s, mm)
        end = c + d * length
        below = SURFACE_MARGIN_LDU * mm if t > 0 else 0.0            # a cutter starts in the air past the end
        height = room + below
        if t > 0:
            tool = trimesh.creation.cylinder(radius=rb + t, height=height, sections=sections_for(rb + t))
        else:
            tool = tube(rb + BORE_WALL_AT * mm, rb + t, height, height * 2)
        x, z = _frame(d)
        m = np.eye(4)
        m[:3, 0], m[:3, 1], m[:3, 2] = x, z, d
        m[:3, 3] = end + d * below - d * height / 2
        tool.apply_transform(m)
        tools.append(tool)
    if not tools:
        return mesh, 0
    out, ok = subtract(mesh, tools) if t > 0 else interference.union(mesh, tools)
    return (out, len(tools)) if ok and out.is_watertight else (mesh, 0)


def restore_tubes(mesh: trimesh.Trimesh, specs: list[dict], mm: float) -> tuple[trimesh.Trimesh, int]:
    """Put back each plain tube LDraw draws under a brick that the solid has lost altogether.

    The curved-top brick 6192 (30337) draws its tubes open at the top and reaching up into the curved shell, whose
    inside surface crosses the tube wall; the voxel remesh, which takes inside and outside from the nearest
    surface's facing, reads the wall as empty and leaves no tube at all. A tube is put back only when none of its
    wall is there (no point of it a quarter, half or three quarters along) and it stood free in the brick's
    cavity (its bore and a ring just outside it are air). It runs from its open end up until it meets the part,
    as a real tube meets the ceiling, and no further than the part's own outline (its convex hull), so it never
    shows outside.

    BrickLink Studio's LDraw library draws those tubes whole instead, under an adapter (``6192s01``) whose top
    follows the curve in straight slopes: the part comes out exact, but each tube stops a fifth of a millimeter (at
    2x) short of the ceiling and touches it only along a line, so it would print all but loose. A tube that is
    there but is a body of its own, apart from the part's biggest, is joined up to the ceiling the same way.
    Returns (mesh, how many were put back or joined); the mesh is unchanged when the union fails."""
    if not mesh.is_watertight:
        return mesh, 0
    tools = []
    bodies = mesh.split(only_watertight=False)
    main = max(bodies, key=lambda b: b.volume) if len(bodies) > 1 else None
    span = float(np.linalg.norm(mesh.extents))
    for s in specs:
        if s["kind"] != "tube" or "arc" in s or s.get("fillets") or abs(float(s["r"]) - 8.0) > 1e-6:
            continue
        c, d, r, length = _surface_geometry(s, mm)
        bore = TUBE_BORE_LDU * mm
        u, v = _frame(d)
        ang = np.linspace(0, 2 * np.pi, 16, endpoint=False)
        ring = np.cos(ang)[:, None] * u + np.sin(ang)[:, None] * v
        along = [c + d * length * f for f in TUBE_PROBES]
        wall = np.vstack([p + ring * (r + bore) / 2 for p in along])
        free = np.vstack([np.array(along), *[p + ring * (r + SURFACE_MARGIN_LDU * mm) for p in along]])
        if mesh.contains(free).any():
            continue
        if mesh.contains(wall).any():
            if main is None or not mesh.contains(wall).all() or main.contains(wall).any():
                continue            # there, and part of the whole (or only partly there): left as it is
        end = c + d * length                    # the tube's open end, at the bottom of the brick
        ring_solid = tube(r, bore, span, span * 2)
        x, z = _frame(-d)
        m = np.eye(4)
        m[:3, 0], m[:3, 1], m[:3, 2] = x, z, -d
        m[:3, 3] = end - d * span / 2         # it runs ``span`` from the open end back up into the part
        ring_solid.apply_transform(m)
        tools.append(ring_solid)
    if not tools:
        return mesh, 0
    try:
        inside = boolean("intersection", [boolean("union", tools), mesh.convex_hull])
    except Exception:  # noqa: BLE001 - the boolean engine raises plain exceptions; leave the part as it is
        return mesh, 0
    out, ok = interference.union(mesh, [inside])
    if not ok or len(out.split(only_watertight=False)) > len(mesh.split(only_watertight=False)):
        return mesh, 0          # failed, or a tube that meets nothing: left out rather than printed loose
    return out, len(tools)


def surface_cutter(spec: dict, mm: float, tol: float, edge_mm: float) -> trimesh.Trimesh:
    """A ring that takes ``tol`` mm off the outside of a stud or tube.

    It starts one voxel (``edge_mm``) along from the base so it never touches the surface the stud
    stands on, and runs past the free end into air.
    """
    c, d, r, length = _surface_geometry(spec, mm)
    start, length = interference.slant_extent(spec, max(edge_mm, 0.0), length, edge_mm)
    cut_len = length - start + edge_mm + SURFACE_MARGIN_LDU * mm
    ring = tube(r + SURFACE_MARGIN_LDU * mm, r - tol, cut_len, cut_len * 2)
    x, z = _frame(d)
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2] = x, z, d
    m[:3, 3] = c + d * (start + cut_len / 2)
    ring.apply_transform(m)
    ring = interference.trim_to_slant(ring, spec, c, d, mm)
    ring = interference.within_arc(ring, spec, c, d, r + SURFACE_MARGIN_LDU * mm + 1.0, length)
    return interference.without_fillets(ring, spec, c, d, r + SURFACE_MARGIN_LDU * mm + 1.0, length)


def _center(entry: dict) -> Any:
    """An entry's ``center``: your own fit_overrides.json may spell it ``centre``, as CXscale once did."""
    return entry["center"] if "center" in entry else entry["centre"]


def _stated_gear(entry: dict | None) -> list[np.ndarray]:
    """The tooth roots (LDU) of a gear that LDraw draws without tooth primitives, from its entry in the overrides:
    ``teeth`` of them on the circle of radius ``root`` round ``center``, square to ``axle``, one toward ``first``."""
    if not entry:
        return []
    center, axle = np.asarray(_center(entry), float), np.asarray(entry["axle"], float)
    axle = axle / np.linalg.norm(axle)
    u = np.asarray(entry["first"], float)
    u = u - axle * (u @ axle)
    u = u / np.linalg.norm(u)
    v = np.cross(axle, u)
    turn = 2 * np.pi * np.arange(int(entry["teeth"])) / int(entry["teeth"])
    return list(center + float(entry["root"]) * (np.outer(np.cos(turn), u) + np.outer(np.sin(turn), v)))


def _stated_rack(entry: dict | None) -> list[dict]:
    """The teeth of a rack LDraw draws without its rack tooth, from its entry in the overrides: ``teeth`` of them
    from ``first`` (a tooth's root, LDU) every ``step``, pointing ``up``; each like a placed ``toothr.dat``,
    ``height`` high and ``root_half`` wide either side at its root (5 and 3, the rack tooth's own).

    A ``round`` rack (the steering rack 2790a) has rings for teeth: ``first`` is then the middle of the first ring
    on the rack's axis, ``root`` the radius the rings stand on, and there is no ``up``."""
    if not entry:
        return []
    first, step = np.asarray(entry["first"], float), np.asarray(entry["step"], float)
    x = step / np.linalg.norm(step)
    if entry.get("round"):
        up = measure.frame(x)[0]                       # a ring has no one way up: any way across the axis will do
        extra = {"root": float(entry["root"])}
    else:
        up = np.asarray(entry["up"], float)
        up = up / np.linalg.norm(up)
        extra = {}
    return [{"kind": "rack", "c": first + i * step, "a": up, "x": x, "z": np.cross(up, x),
             "len": float(entry.get("height", 5.0)), "r": float(entry.get("root_half", 3.0)), **extra}
            for i in range(int(entry["teeth"]))]


def _hole_tool(spec: dict, mm: float, span: float) -> interference.Tool:
    return lambda d: cutter(spec, mm, d, span)


HOLE_JOINTS = {"round": "pin", "axle": "axle"}      # a hole's kind -> the fit test's joint it is (core.tolerance.JOINTS)

# -- holes that print round and take a pin easily --------------------------------------------------------------------
WALL_PROBE_MM = (0.05, 0.25)   # a hole's wall is looked for this far outside the bore as cut (from, to)
MIN_WALL_MM = 0.3              # a stretch of wall shorter than this along the hole is a rib or a speck: no mouth
SIDEWAYS = 0.35                # a hole printed with its axis within about 20 degrees of level gets a pointed top
ROOF_MAX_MM = 0.4              # the flat top of a pointed hole sits this far above the bore: half a LDU, at most this
RELIEF_MAX_MM = 0.3            # the round notch in each inside corner of an axle hole: an eighth of the cross's arm, at most this
BED_COS = 0.9                  # a mouth looking down more steeply than this ...
BED_MM = 0.3                   # ... and this close to the bottom of the part opens on the plate
FOOT_MM = 0.2                  # how far such a mouth is beveled: the first layer's squeeze, no more
UPPER_SHARE = 0.25             # ... none in a corner higher than this share of the radius above the middle of one on its side


def wall_stretches(mesh: trimesh.Trimesh, spec: dict, mm: float, tol: float, span: float) -> list[tuple[float, float]]:
    """Where along a hole (mm from its center ``c``, along ``a``) there is wall around the bore as cut, merged into
    runs; a hollow brick's hole has two (its front and back walls), a beam's one. Each run's ends are mouths."""
    inner = cutter(spec, mm, tol + WALL_PROBE_MM[0], span)
    outer = cutter(spec, mm, tol + WALL_PROBE_MM[1], span)
    try:
        zone = boolean("difference", [outer, inner])
        walls = boolean("intersection", [mesh, zone])
    except Exception:  # noqa: BLE001 - the boolean engine raises plain exceptions: no mouths found
        return []
    if not len(walls.faces):
        return []
    c, a = np.asarray(spec["c"], float), np.asarray(spec["a"], float)
    runs = sorted(interference._stretches(walls, c, a))
    merged: list[list[float]] = []
    for lo, hi in runs:
        if merged and lo <= merged[-1][1] + 1e-3:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])
    return [(lo, hi) for lo, hi in merged if hi - lo >= MIN_WALL_MM]


def _along(solid: trimesh.Trimesh, center: np.ndarray, axis: np.ndarray, x: np.ndarray, t: float) -> trimesh.Trimesh:
    """``solid`` (made around Z) placed with its Z along ``axis`` and its origin ``t`` mm along it from ``center``."""
    z = axis / np.linalg.norm(axis)
    xx = x - z * float(x @ z)
    xx /= max(float(np.linalg.norm(xx)), 1e-12)
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = xx, np.cross(z, xx), z, center + z * t
    solid.apply_transform(m)
    return solid


def _countersink(r: float, lead: float) -> trimesh.Trimesh:
    """A cone that bevels a bore of radius ``r`` by ``lead`` at 45 degrees: its mouth at z = 0, the bore along -Z."""
    line = np.array([(0.0, -lead - 0.02), (r - 0.02, -lead - 0.02), (r + lead + 0.02, 0.02), (0.0, 0.02),
                     (0.0, -lead - 0.02)])
    return trimesh.creation.revolve(line, sections=sections_for(r + lead))


def _axle_countersink(r: float, arm: float, lead: float) -> trimesh.Trimesh:
    """The lead-in at an axle hole's mouth: ``_countersink``, kept to the cross. A round one would also cut the four
    corners of the face down to the lead's depth, which leaves them standing in a round dish."""
    long = r + lead + 0.5
    arms = [trimesh.convex.convex_hull(np.array(
        [((u, v, z) if along_x else (v, u, z))
         for half, z in ((arm - 0.02, -lead - 0.02), (arm + lead + 0.02, 0.02))
         for u in (-long, long) for v in (-half, half)])) for along_x in (True, False)]
    return boolean("intersection", [boolean("union", arms), _countersink(r, lead)])


def _roof(r: float, roof: float, start: float, end: float) -> trimesh.Trimesh:
    """The point over a sideways bore of radius ``r``: 45 degree sides from where they touch the circle, cut flat
    ``roof`` above it; a prism from ``start`` to ``end`` along Z, its up along +Y."""
    k = r / np.sqrt(2.0)
    h = r + roof
    top = max(k - (h - k), 0.0)
    outline = [(-k, k - 0.05), (k, k - 0.05), (top, h), (-top, h)]
    pts = [(u, v, z) for u, v in outline for z in (start, end)]
    return trimesh.convex.convex_hull(np.array(pts, dtype=float))


def _reliefs(r: float, arm: float, relief: float, start: float, end: float, lift: np.ndarray | None = None
             ) -> list[trimesh.Trimesh]:
    """A thin round notch in each of the eight inside corners of an axle hole (where a side of the cross meets the
    circle), from ``start`` to ``end`` along Z: a printed corner fills in and would hold the axle's corner off. In a
    hole printed on its side (``lift``: the way up, in X and Y) the corners above the middle get none: a notch there
    cuts the ceiling over an arm of the cross off from the wall beside it, and it would start in mid-air. The notches
    below point their tops up at 45 degrees."""
    reach = float(np.sqrt(max(r * r - arm * arm, 0.0)))
    ring = [(relief * np.cos(t), relief * np.sin(t)) for t in np.linspace(0.0, 2 * np.pi, 12, endpoint=False)]
    if lift is not None:
        ring.append((float(lift[0]) * relief * np.sqrt(2.0), float(lift[1]) * relief * np.sqrt(2.0)))
    out = []
    for u, v in ((reach, arm), (arm, reach)):
        for su in (-1.0, 1.0):
            for sv in (-1.0, 1.0):
                if lift is not None and su * u * float(lift[0]) + sv * v * float(lift[1]) > UPPER_SHARE * r:
                    continue
                pts = [(su * u + p, sv * v + q, z) for p, q in ring for z in (start, end)]
                out.append(trimesh.convex.convex_hull(np.array(pts, dtype=float)))
    return out


def ease_holes(mesh: trimesh.Trimesh, specs: list[dict], tols: list[float], mm: float, span: float,
               up: np.ndarray | None = None) -> tuple[trimesh.Trimesh, dict[str, int]]:
    """Make each hole print round and take a pin easily, without changing where it holds the pin:

    - a pin hole's mouths (each end of each run of wall, ``wall_stretches``) stay square: a pin's lip hooks behind
      them, and a bevel there would let it slide out as easily as it went in. Only a mouth that opens on the plate
      (standing the part with ``up``) is beveled, by ``FOOT_MM`` at 45 degrees, as the first layer's squeeze would
      otherwise close it. An axle hole's mouths, which nothing hooks behind, are beveled by ``pins.lead_mm`` along the cross;
    - a round hole that prints lying on its side (its axis within about 20 degrees of level, standing the part with
      ``up``, in the part's frame, upward) gets a pointed top: a bridge over a round hole sags, a 45 degree roof
      doesn't, and the pin still rests on the round lower part;
    - an axle hole gets a notch in each inside corner (pointed up at 45 degrees in one on its side).

    Returns (mesh, counts of ``mouths``, ``roofs`` and ``reliefs``). A tool that fails is left out."""
    done = {"mouths": 0, "roofs": 0, "reliefs": 0}
    lead = pins.lead_mm(mm)
    bottom = float((np.asarray(mesh.vertices) @ up).min()) if up is not None else 0.0
    tools: list[trimesh.Trimesh] = []
    for spec, tol in zip(specs, tols, strict=True):
        runs = wall_stretches(mesh, spec, mm, tol, span)
        if not runs:
            continue
        c, a, x = (np.asarray(spec[k], float) for k in ("c", "a", "x"))
        r = HOLE_RADIUS_LDU * mm + tol
        for lo, hi in runs:
            for t, way in ((hi, a), (lo, -a)):
                size = lead
                if spec["kind"] == "round":
                    on_plate = (up is not None and float(way @ up) < -BED_COS
                                and float((c + a * t) @ up) - bottom < BED_MM)
                    if not on_plate:
                        continue
                    size = min(lead, FOOT_MM)
                bevel = (_axle_countersink(r, AXLE_ARM_LDU * mm + tol, size) if spec["kind"] == "axle"
                         else _countersink(r, size))
                tools.append(_along(bevel, c + a * t, way, x, 0.0))
                done["mouths"] += 1
            if spec["kind"] == "round" and up is not None and abs(float(a @ up)) < SIDEWAYS:
                lift = up - a * float(a @ up)
                lift /= np.linalg.norm(lift)
                side = np.cross(lift, a)            # the roof's own X, so that its Y (cross(a, side)) is ``lift``
                tools.append(_along(_roof(r, min(ROOF_MAX_MM, 0.5 * mm), lo - 0.02, hi + 0.02), c, a, side, 0.0))
                done["roofs"] += 1
            if spec["kind"] == "axle":
                arm = AXLE_ARM_LDU * mm + tol
                relief = min(RELIEF_MAX_MM, arm / 8)
                lift2 = None
                if up is not None and abs(float(a @ up)) < SIDEWAYS:     # up in the notches' own X and Y (``_along``)
                    xx = x - a * float(x @ a)
                    xx /= np.linalg.norm(xx)
                    lift2 = np.array([float(up @ xx), float(up @ np.cross(a, xx))])
                    lift2 /= max(float(np.linalg.norm(lift2)), 1e-12)
                tools += [_along(t, c, a, x, 0.0) for t in _reliefs(r, arm, relief, lo - 0.02, hi + 0.02, lift2)]
                done["reliefs"] += 1
    if not tools:
        return mesh, {k: 0 for k in done}
    cut, ok = subtract(mesh, tools)
    return (cut, done) if ok and cut.is_watertight else (mesh, {k: 0 for k in done})


def cut_clearance(mesh: trimesh.Trimesh, pid: str, stored: list[dict], mm: float, tol: float,
                  overrides: dict | None = None, edge_mm: float = 0.0, joint_mm: dict[str, float] | None = None,
                  grip: float = pins.GRIP_MM, up: np.ndarray | None = None, ease: bool = True
                  ) -> tuple[trimesh.Trimesh, dict[str, int]]:
    """Apply the clearance. Returns (mesh, what was done): ``holes``, ``studs``, ``tubes``, ``teeth``, ``sockets`` and ``clips`` counts.

    Each hole wall moves out by ``tol`` mm. Studs and tubes each lose ``tol * SURFACE_SHARE`` mm of radius,
    so a stud in a tube leaves a gap of ``tol`` whichever parts they come from; gear teeth lose the same off
    each flank (library/gears.py), and so do rack teeth and a worm's thread, so two meshing gears have ``tol`` of backlash. Ball sockets and clip bores widen
    by ``tol`` and the ball or bar stays nominal (library/joints.py). Below zero everything goes the other way: holes
    narrow and studs, tubes and teeth thicken (library/interference.py). An open mesh is left alone.

    A hole's and a stud's size is then made exact: the remesh leaves holes a little wide and studs a little thin, and
    whatever is still on the wrong side of ``nominal +/- tol`` is built up to it.

    ``joint_mm`` gives some parts a clearance of their own, in mm (``{"pin": 0.15}``; the names are
    core.tolerance.JOINTS): studs, the tubes and posts, the holes inside tubes, pin holes, axle holes, gear teeth,
    clip bores, ball sockets. The rest get ``tol``, but for those that are as LDraw draws them without a number
    (``OFF_BY_DEFAULT``) and the holes inside tubes and the inside walls, which take the tubes' number (``FOLLOWS``).

    Then each hole's mouths are beveled, a round hole printed on its side (``up``: the way up the part prints, in
    its own frame; None: not known, no pointed tops) gets a pointed top, and an axle hole notched corners
    (``ease_holes``; not without ``ease``, which leaves each hole its bore alone); and each Technic pin end gets a lip ``grip`` mm proud of a pin hole cut with this clearance, a
    smaller collar and a fillet (``pins.shape``). Their counts are ``mouths``, ``roofs``, ``reliefs`` and ``pins``.
    """
    own = joint_mm or {}

    def at(joint: str) -> float:
        if joint in own:
            return own[joint]
        return 0.0 if joint in OFF_BY_DEFAULT else at(FOLLOWS[joint]) if joint in FOLLOWS else tol

    done = {"holes": 0, "studs": 0, "tubes": 0, "teeth": 0, "sockets": 0, "clips": 0, "pins": 0, "mouths": 0,
            "roofs": 0, "reliefs": 0, "barholes": 0, "grips": 0, "bars": 0, "walls": 0, "tubeholes": 0,
            "wheelpins": 0}
    if not mesh.is_watertight:
        return mesh, done
    overrides = overrides or load_overrides()
    hole_stored = [s for s in stored if s["kind"] in CUTTERS]
    specs = validated(candidates(pid, mesh, hole_stored, mm, overrides), mesh, mm)
    if specs:
        span = float(np.linalg.norm(mesh.bounds[1] - mesh.bounds[0])) + 10.0
        hole_tol = [at(HOLE_JOINTS[s["kind"]]) for s in specs]
        ok = True
        widen = [cutter(s, mm, t, span) for s, t in zip(specs, hole_tol, strict=True) if t > 0]
        if widen:
            mesh, ok = subtract(mesh, widen)
        for target in dict.fromkeys(hole_tol):      # each clearance's bores are brought in to it together
            bores = [(_hole_tool(s, mm, span), np.asarray(s["c"], float), np.asarray(s["a"], float),
                      np.asarray(s["x"], float)) for s, t in zip(specs, hole_tol, strict=True) if t == target]
            mesh, _ = interference.fill_bores(mesh, bores, target, edge_mm)
        done["holes"] = len(specs) if ok else 0
        if ease and mesh.is_watertight:
            mesh, mouths = ease_holes(mesh, specs, hole_tol, mm, span, up)
            done.update(mouths)
    pin_stored = stored + stated_pin_ends(overrides.get("pin_ends", {}).get(pid, []))
    if mesh.is_watertight and pins.ends(pin_stored):
        mesh, done["pins"] = pins.shape(mesh, pin_stored, mm, at("pin"), grip)
    if mesh.is_watertight and at("walls") != 0:      # the inside walls a stud of the brick below presses on (tubes apart)
        mesh, done["walls"] = walls.ease_walls(mesh, stored, mm, at("walls"))
    surfaces = validated_surfaces([s for s in stored if s["kind"] in SURFACE_KINDS], mesh, mm) if mesh.is_watertight else []
    if surfaces:
        ok = True
        share = [at(SURFACE_KINDS[s["kind"]]) * SURFACE_SHARE for s in surfaces]     # a stud's, or a tube's
        cut = [surface_cutter(s, mm, t, edge_mm) for s, t in zip(surfaces, share, strict=True) if t > 0]
        if cut:
            mesh, ok = subtract(mesh, cut)
        if mesh.is_watertight:
            rings = [interference.fatten_surface(s, mm, -t, edge_mm, _frame) for s, t in zip(surfaces, share, strict=True)]
            mesh, built = interference.union(mesh, rings)
            ok = ok and built
        if ok:
            for s in surfaces:
                done[SURFACE_KINDS[s["kind"]]] += 1
    # inside each tube, where a stud of the brick below can go (a round 1 x 1 plate's, half a stud off), and an antistud
    stud_holes = [s for s in surfaces if s["kind"] in STUD_BORES] + [s for s in stored if s["kind"] == ANTISTUD]
    if stud_holes and mesh.is_watertight:
        mesh, done["tubeholes"] = ease_stud_bores(mesh, stud_holes, mm, at("tubehole") * SURFACE_SHARE)
    teeth = [np.asarray(s["c"], float) * mm for s in stored if s["kind"] == "tooth"]
    teeth += [c * mm for c in _stated_gear(overrides.get("gears", {}).get(pid))]
    tooth_tol = at("teeth")
    if teeth and mesh.is_watertight and tooth_tol != 0:
        mesh, done["teeth"] = gears.ease_teeth(mesh, [t.tolist() for t in teeth], tooth_tol * SURFACE_SHARE)
    rack = [dict(s, c=np.asarray(s["c"], float) * mm, **{k: float(s[k]) * mm for k in ("len", "r", "root") if k in s})
            for s in stored + _stated_rack(overrides.get("racks", {}).get(pid)) if s["kind"] == "rack"]
    if rack and mesh.is_watertight and tooth_tol != 0:
        mesh, eased = gears.ease_rack(mesh, rack, tooth_tol * SURFACE_SHARE)
        done["teeth"] += eased
    worm = overrides.get("worms", {}).get(pid)
    if worm and mesh.is_watertight and tooth_tol != 0:
        mesh, eased = gears.ease_worm(mesh, np.asarray(_center(worm), float) * mm, np.asarray(worm["axle"], float),
                                      float(worm["lead"]) * mm, float(worm["root"]) * mm, tooth_tol * SURFACE_SHARE)
        done["teeth"] += eased
    seats = [{"kind": "socket", "c": list(map(float, _center(e))), "seat": float(e["radius"])}
             for e in overrides.get("ball_seats", {}).get(pid, [])]
    sockets = [s for s in stored if s["kind"] == "socket"] + seats
    clips = [s for s in stored if s["kind"] == "clip"]
    if at("ball") == at("clip"):
        mesh, joined = joints.ease_joints(mesh, sockets + clips, mm, at("ball"), edge_mm)
        done.update(joined)
    else:
        mesh, joined = joints.ease_joints(mesh, sockets, mm, at("ball"), edge_mm)
        done["sockets"] = joined["sockets"]
        mesh, joined = joints.ease_joints(mesh, clips, mm, at("clip"), edge_mm)
        done["clips"] = joined["clips"]
    # the holes bars go into (a hollow stud's, followed as far as the bore runs) and a hand's grip, cut as clips are
    followed = [joints.followed_bore(mesh, s, mm) for s in stored if s["kind"] == "barhole"] if mesh.is_watertight else []
    bar_holes: list[dict] = [s for s in followed if s is not None]
    grips = [_grip_spec(e) for e in overrides.get("grips", {}).get(pid, [])]
    for key, specs, joint in (("barholes", bar_holes, "barhole"), ("grips", grips, "grip")):
        if specs and mesh.is_watertight:
            mesh, joined = joints.ease_joints(mesh, specs, mm, at(joint), edge_mm)
            done[key] = joined["clips"]
    bars = [s for s in stored if s["kind"] == "bar"]
    if bars and mesh.is_watertight:
        mesh, done["bars"] = joints.ease_bars(mesh, bars, mm, at("bar"))
    wheel_pins = [s for s in stored if s["kind"] == "wheelpin"]
    if wheel_pins and mesh.is_watertight:
        mesh, done["wheelpins"] = joints.ease_wheel_pins(mesh, wheel_pins, mm, at("wheelpin"))
    return mesh, done


def _grip_spec(entry: dict) -> dict:
    """A hand's grip from the overrides (``grips``: its middle ``c`` and axis ``a`` in LDU, its bar's radius ``r`` and
    the length ``len`` to widen along it) as a clip's bore."""
    a = np.asarray(entry["a"], float)
    a /= np.linalg.norm(a)
    x, _ = _frame(a)
    return {"kind": "clip", "c": list(map(float, _center(entry))), "a": a.tolist(), "x": x.tolist(),
            "r": float(entry.get("r", 4.0)), "len": float(entry["len"])}
