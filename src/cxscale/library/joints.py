"""Ball sockets and clips: widen the cavity that holds a ball, and the bore that holds a bar.

Both are the socket side of a fit whose other half (a ball, a bar) is a plain shape on some other part, and
the clearance goes entirely on the socket, like a pin hole: the ball or bar stays at its real size.

* A **ball socket** is a spherical cavity centered on the origin of ``joint8socket1.dat`` / ``joint8socket2.dat``.
  Its radius is measured from the repaired mesh (rays from the center; the first wall each one meets), and the
  cavity is widened to that radius plus the clearance. The ball (``joint8ball.dat``, radius 8 LDU) is not touched.
* A **clip** (``clip2.dat``, ``clip6.dat`` ...) holds a 4 LDU bar in a bore the clip primitive itself draws as a
  cylinder of radius 4 and length 8. The loader finds that cylinder and the bore is widened by the clearance.

A candidate is only cut if it is really there: the cavity center must be free space, and the walls must be
found around it. Sockets and bores that are open on one side (a slit to snap the ball or bar in) are fine.
"""

from __future__ import annotations

import numpy as np
import trimesh

from cxscale.library import interference
from cxscale.library.geometry import SAG_MM, boolean, sections_for, subtract, tube, volume

BALL_LDU = 8.0            # the ball (and so the socket cavity) is about this radius
RAYS = 240                # directions the cavity radius is measured in
MIN_HIT_SHARE = 0.35      # share of those that must meet a wall at about the ball's radius
MAX_SPREAD = 0.15         # and the walls may differ by this share of the radius (std / mean)
CLIP_RING_AT = 1.25       # where, as a share of the bore radius, material is looked for around a clip bore
CLIP_MATERIAL = 0.30      # a clip is open on one side: this share of the ring must be material


def _directions(n: int) -> np.ndarray:
    """``n`` directions spread evenly over a sphere (a Fibonacci spiral)."""
    i = np.arange(n) + 0.5
    phi = np.arccos(1 - 2 * i / n)
    theta = np.pi * (1 + 5**0.5) * i
    return np.column_stack([np.cos(theta) * np.sin(phi), np.sin(theta) * np.sin(phi), np.cos(phi)])


def socket_radius(mesh: trimesh.Trimesh, center: np.ndarray, mm: float, ball_ldu: float = BALL_LDU) -> float | None:
    """The radius of the spherical cavity at ``center`` (mm) for a ball of about ``ball_ldu``, or None when there
    isn't one."""
    if mesh.contains([center])[0]:
        return None
    dirs = _directions(RAYS)
    hits, _, _ = mesh.ray.intersects_location(np.tile(center, (RAYS, 1)), dirs, multiple_hits=False)
    if len(hits) == 0:
        return None
    dist = np.linalg.norm(hits - center, axis=1)
    nominal = ball_ldu * mm
    wall = dist[(dist > 0.6 * nominal) & (dist < 1.4 * nominal)]
    if len(wall) < MIN_HIT_SHARE * RAYS:
        return None
    radius = float(np.median(wall))
    if float(np.std(wall)) > MAX_SPREAD * radius:
        return None
    return radius


def _sphere(center: np.ndarray, radius: float) -> trimesh.Trimesh:
    k = next((k for k in range(3, 7) if radius * (1 - np.cos(np.radians(63.4 / 2**k) / 2)) <= SAG_MM), 6)
    s = trimesh.creation.icosphere(subdivisions=k, radius=radius)
    s.apply_translation(center)
    return s


SEAT_SHELL = 1.5          # a stated seat's cut may take at most this many times a thin shell's worth of material


def seat_cutter(mesh: trimesh.Trimesh, center: np.ndarray, radius: float, tol: float) -> trimesh.Trimesh | None:
    """The sphere that widens a ball seat stated in the overrides (``ball_seats``: a socket LDraw draws from plain
    shapes, with nothing to find it by): ``radius`` + ``tol`` at ``center`` (mm). Only where the seat is: its center
    must be free space, and the cut must only skim the walls the ball rests on, no more material than a shell
    ``tol`` thick over the whole sphere (a jaw or a wall that reaches inside the ball's radius would be carved)."""
    if mesh.contains([center])[0]:
        return None
    tool = _sphere(center, radius + tol)
    taken = boolean("intersection", [mesh, tool])
    shell = 4 * np.pi * radius**2 * tol
    return tool if volume(taken) <= SEAT_SHELL * shell else None


SNUG_SLACK_MM = 0.02      # a stated seat whose nearest walls are further than this past radius + clearance is built up


def seat_reach(mesh: trimesh.Trimesh, center: np.ndarray, radius: float) -> float | None:
    """How far the nearest of a stated seat's walls are from its center (mm), among the walls met around it about
    ``radius`` away (what a ball rests on), or None when too few are met to tell."""
    dirs = _directions(RAYS)
    hits, _, _ = mesh.ray.intersects_location(np.tile(center, (RAYS, 1)), dirs, multiple_hits=False)
    if len(hits) == 0:
        return None
    dist = np.linalg.norm(hits - center, axis=1)
    wall = dist[(dist > 0.6 * radius) & (dist < 1.4 * radius)]
    return float(wall.min()) if len(wall) >= MIN_HIT_SHARE * RAYS else None


SNUG_DEPTH = 3            # the walls swept in reach this many times the gap past the nearest one


def _snug_fill(mesh: trimesh.Trimesh, center: np.ndarray, reach: float, want: float) -> trimesh.Trimesh | None:
    """What fills a seat's cavity from its walls in to a true sphere of ``want``: the walls within a few gaps of the
    nearest (``reach``) are copied inwards, step by step about the center, until the copies reach past ``want``,
    and what they sweep is cut back to the sphere. Only where there are walls: an opening stays open."""
    outer = reach + SNUG_DEPTH * (reach - want)
    near = boolean("difference", [_sphere(center, outer), _sphere(center, reach * 0.999)])
    walls = boolean("intersection", [mesh, near]) if near is not None else None
    if walls is None or volume(walls) <= 0:
        return None
    copies = []
    for k in np.linspace(want / reach * 0.99, 1.0, SNUG_DEPTH + 1):      # each copy overlaps the next
        c = walls.copy()
        m = np.eye(4)
        m[:3, :3] *= k
        m[:3, 3] = center * (1 - k)
        copies.append(c.apply_transform(m))
    swept = boolean("union", copies)
    shell = boolean("difference", [_sphere(center, outer), _sphere(center, want)])
    return boolean("intersection", [swept, shell]) if swept is not None and shell is not None else None


def snug_seats(mesh: trimesh.Trimesh, seats: list[tuple[np.ndarray, float]], tol: float) -> trimesh.Trimesh:
    """Build each stated seat's walls in to its radius + ``tol`` where the part draws it wider: BrickLink Studio's
    LDraw library draws the ball foot 32475's cavity at 13.2 LDU, LDraw.org's at the stated 12.8, and a cut only
    ever widens, so the socket came out loose (0.45 mm at 4x). ``seats`` are (center, radius) in mm."""
    fills = []
    for center, radius in seats:
        reach = seat_reach(mesh, center, radius)
        want = radius + tol
        if reach is not None and reach > want + SNUG_SLACK_MM:
            fill = _snug_fill(mesh, center, reach, want)
            if fill is not None:
                fills.append(fill)
    if not fills:
        return mesh
    out, ok = interference.union(mesh, fills)
    return out if ok else mesh


def clip_ok(mesh: trimesh.Trimesh, spec: dict, mm: float) -> bool:
    """Is there a bore here: free space on the axis, material around it at a few places along it?"""
    c = np.asarray(spec["c"], float) * mm
    a = np.asarray(spec["a"], float)
    if mesh.contains([c])[0]:
        return False
    u = np.cross(a, [1.0, 0, 0] if abs(a[0]) < 0.9 else [0, 1.0, 0])
    u /= np.linalg.norm(u)
    v = np.cross(a, u)
    ang = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    ring = np.cos(ang)[:, None] * u + np.sin(ang)[:, None] * v
    reach = float(spec["r"]) * mm * CLIP_RING_AT
    along = float(spec["len"]) * mm * 0.3
    shares = [mesh.contains(c + a * s + ring * reach).mean() for s in (-along, 0.0, along)]
    return float(np.mean(shares)) >= CLIP_MATERIAL


def clip_cutter(spec: dict, mm: float, tol: float, edge_mm: float) -> trimesh.Trimesh:
    """A cylinder through the bore, ``tol`` wider than the bar, a voxel longer than the clip at each end."""
    r = float(spec["r"]) * mm + tol
    cyl = trimesh.creation.cylinder(radius=r, height=float(spec["len"]) * mm + 2 * edge_mm, sections=sections_for(r))
    a = np.asarray(spec["a"], float)
    x = np.asarray(spec["x"], float)
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2] = x, np.cross(a, x), a
    m[:3, 3] = np.asarray(spec["c"], float) * mm
    cyl.apply_transform(m)
    return cyl


def ease_joints(mesh: trimesh.Trimesh, stored: list[dict], mm: float, tol: float, edge_mm: float
                ) -> tuple[trimesh.Trimesh, dict[str, int]]:
    """Widen the ball sockets and clip bores (narrow them when ``tol`` is negative). Returns (mesh, ``sockets`` and ``clips`` counts)."""
    done = {"sockets": 0, "clips": 0}
    if not mesh.is_watertight:
        return mesh, done
    if tol == 0:
        return mesh, done
    if tol < 0:
        return _narrow(mesh, stored, mm, -tol, edge_mm)
    tools: list[trimesh.Trimesh] = []
    kinds: list[str] = []
    seats: list[tuple[np.ndarray, float]] = []
    for s in stored:
        if s["kind"] == "socket" and "seat" in s:
            center = np.asarray(s["c"], float) * mm
            tool = seat_cutter(mesh, center, float(s["seat"]) * mm, tol)
            if tool is not None:
                tools.append(tool)
                kinds.append("sockets")
                seats.append((center, float(s["seat"]) * mm))
        elif s["kind"] == "socket":
            radius = socket_radius(mesh, np.asarray(s["c"], float) * mm, mm)
            if radius:
                tools.append(_sphere(np.asarray(s["c"], float) * mm, radius + tol))
                kinds.append("sockets")
        elif s["kind"] == "clip" and clip_ok(mesh, s, mm):
            tools.append(clip_cutter(s, mm, tol, edge_mm))
            kinds.append("clips")
    if tools:
        mesh, ok = subtract(mesh, tools)
        if ok:
            for k in kinds:
                done[k] += 1
            if seats and mesh.is_watertight:
                mesh = snug_seats(mesh, seats, tol)
    return mesh, done


def _clip_tool(spec: dict, mm: float, edge_mm: float) -> interference.Tool:
    return lambda d: clip_cutter(spec, mm, d, edge_mm)


def _narrow(mesh: trimesh.Trimesh, stored: list[dict], mm: float, shrink: float, edge_mm: float
            ) -> tuple[trimesh.Trimesh, dict[str, int]]:
    """The press-fit side: ball sockets and clip bores ``shrink`` mm smaller (the ball and bar stay as they are)."""
    done = {"sockets": 0, "clips": 0}
    rings: list[trimesh.Trimesh] = []
    kinds: list[str] = []
    bores = []
    for s in stored:
        if s["kind"] == "socket":
            center = np.asarray(s["c"], float) * mm
            radius = socket_radius(mesh, center, mm, float(s.get("seat", BALL_LDU)))
            ring = interference.fatten_sphere(mesh, center, radius, shrink) if radius else None
            if ring is not None:
                rings.append(ring)
                kinds.append("sockets")
        elif s["kind"] == "clip" and clip_ok(mesh, s, mm):
            bores.append((_clip_tool(s, mm, edge_mm), np.asarray(s["c"], float) * mm,
                          np.asarray(s["a"], float), np.asarray(s["x"], float)))
    if rings:
        mesh, ok = interference.union(mesh, rings)
        if ok:
            for k in kinds:
                done[k] += 1
    if bores:
        mesh, done["clips"] = interference.fill_bores(mesh, bores, -shrink, edge_mm)
    return mesh, done


# -- the holes bars go into, and the bars themselves -------------------------------------------------------------------

BORE_REACH_LDU = 40.0     # how far into a part a bar's bore is followed past the hollow stud that starts it ...
BORE_STEP_LDU = 0.5       # ... in steps of this, while its axis is free and its wall is round it
BAR_RING_AT = 1.15        # where, as a share of its radius, the air round a free-standing bar is looked for
BAR_FREE = 0.35           # ... and at most this share of that ring may be material, all along it
BAR_STEP_LDU = 0.5        # how finely along a bar the free stretch is looked for ...
BAR_LEAST_LDU = 4.0       # ... and the least of it that is thinned (a bar's end in a part's body is left alone)
BAR_MARGIN_LDU = 0.5      # how far outside a bar the cutter that thins it reaches (air only)


def _ring(a: np.ndarray) -> np.ndarray:
    u = np.cross(a, [1.0, 0, 0] if abs(a[0]) < 0.9 else [0, 1.0, 0])
    u /= np.linalg.norm(u)
    v = np.cross(a, u)
    ang = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    return np.cos(ang)[:, None] * u + np.sin(ang)[:, None] * v


def followed_bore(mesh: trimesh.Trimesh, spec: dict, mm: float) -> dict | None:
    """A hollow stud's bar bore (``spec``: its cylinder, ``a`` pointing into the part) made as long as the bore runs:
    on into the part while its axis is free and a wall stands round it (a lightsaber hilt's runs on past its stud). A
    clip-like spec (``clip_cutter``); None when there is no bore (the stud is filled in)."""
    a = np.asarray(spec["a"], float)
    c = np.asarray(spec["c"], float) * mm
    half = float(spec["len"]) * mm / 2
    ring = _ring(a) * float(spec["r"]) * mm * CLIP_RING_AT
    if mesh.contains([c])[0]:
        return None
    end = c + a * half
    reach = 0.0
    while reach < BORE_REACH_LDU * mm:
        q = end + a * (reach + BORE_STEP_LDU * mm)
        if mesh.contains([q])[0] or mesh.contains(q + ring).mean() < CLIP_MATERIAL:
            break
        reach += BORE_STEP_LDU * mm
    length = 2 * half + reach
    top = c - a * half
    x = np.asarray(spec.get("x", _ring(a)[0]), float)
    return {"kind": "clip", "c": ((top + a * length / 2) / mm).tolist(), "a": a.tolist(), "x": x.tolist(),
            "r": float(spec["r"]), "len": length / mm}


def free_span(mesh: trimesh.Trimesh, spec: dict, mm: float) -> tuple[float, float] | None:
    """Where a bar stands free (material on its axis, air round it), as the longest such stretch's ends along ``a``
    from its middle (mm). None when no stretch is ``BAR_LEAST_LDU`` long: a bar held all along, or no bar here."""
    a = np.asarray(spec["a"], float)
    c = np.asarray(spec["c"], float) * mm
    half = float(spec["len"]) * mm / 2
    step = BAR_STEP_LDU * mm
    at = np.arange(-half + step / 2, half, step)
    if not len(at):
        return None
    ring = _ring(a) * float(spec["r"]) * mm * BAR_RING_AT
    centers = c + at[:, None] * a
    held = mesh.contains(centers)
    air = mesh.contains((centers[:, None, :] + ring[None]).reshape(-1, 3)).reshape(len(at), -1).mean(axis=1)
    free = held & (air <= BAR_FREE)
    best: tuple[float, float] | None = None
    start = None
    for i, ok in enumerate([*free, False]):
        if ok and start is None:
            start = i
        elif not ok and start is not None:
            lo, hi = at[start] - step / 2, at[i - 1] + step / 2
            if hi - lo >= BAR_LEAST_LDU * mm - 1e-9 and (best is None or hi - lo > best[1] - best[0]):
                best = (float(lo), float(hi))
            start = None
    return best


def _bar_tool(spec: dict, span: tuple[float, float], mm: float, tol: float) -> trimesh.Trimesh:
    """A ring that takes ``tol`` mm off a bar's side over ``span`` (a cylinder that much wider, below zero)."""
    r = float(spec["r"]) * mm
    length = span[1] - span[0]
    if tol > 0:
        tool = tube(r + BAR_MARGIN_LDU * mm, r - tol, length, length * 2)
    else:
        tool = trimesh.creation.cylinder(radius=r - tol, height=length, sections=sections_for(r - tol))
    a = np.asarray(spec["a"], float)
    x = np.asarray(spec.get("x", _ring(a)[0]), float)
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2] = x, np.cross(a, x), a
    m[:3, 3] = np.asarray(spec["c"], float) * mm + a * (span[0] + span[1]) / 2
    tool.apply_transform(m)
    return tool


WHEEL_PIN_INSIDE = 0.6     # where, as a share of its radius, a wheel pin's material is looked for (its slot runs down
WHEEL_PIN_HELD = 0.5       # its middle, so not on its axis), and at least this share of that ring must be material


def wheel_pin_span(mesh: trimesh.Trimesh, spec: dict, mm: float) -> tuple[float, float] | None:
    """Where a wheel pin's shaft stands free, as distances from its base towards its tip (mm): the free stretch that
    runs to the shaft's end, where the lip starts. None when the shaft isn't free there (no pin, or it is buried)."""
    a = np.asarray(spec["a"], float)
    c = np.asarray(spec["c"], float) * mm
    end = float(spec["len"]) * mm
    step = BAR_STEP_LDU * mm
    at = np.arange(step / 2, end, step)
    if not len(at):
        return None
    r = float(spec["r"]) * mm
    centers = c - at[:, None] * a
    rings = _ring(a)
    held = mesh.contains((centers[:, None, :] + rings[None] * r * WHEEL_PIN_INSIDE).reshape(-1, 3))
    air = mesh.contains((centers[:, None, :] + rings[None] * r * BAR_RING_AT).reshape(-1, 3))
    free = ((held.reshape(len(at), -1).mean(axis=1) >= WHEEL_PIN_HELD)
            & (air.reshape(len(at), -1).mean(axis=1) <= BAR_FREE))
    if not free[-1]:
        return None
    i = len(at) - 1
    while i > 0 and free[i - 1]:
        i -= 1
    lo = float(at[i] - step / 2)
    return (lo, end) if end - lo >= BAR_LEAST_LDU * mm / 2 - 1e-9 else None


def ease_wheel_pins(mesh: trimesh.Trimesh, specs: list[dict], mm: float, tol: float) -> tuple[trimesh.Trimesh, int]:
    """Thin each wheel pin's shaft by ``tol`` mm all round, from where it stands free up to its snap lip, which is left
    as LDraw draws it so the wheel still snaps on and stays. LDraw draws the shaft as wide as a wheel's bore (4 LDU), so
    printed, a wheel would grip it and not turn. Nothing is done at zero or below: the pin is split down its middle, and
    thickening it would close the slot that lets it flex. Returns (mesh, pins)."""
    if tol <= 0 or not mesh.is_watertight:
        return mesh, 0
    tools = []
    for s in specs:
        span = wheel_pin_span(mesh, s, mm)
        if span is None:
            continue
        a = np.asarray(s["a"], float)
        down = {**s, "a": (-a).tolist(), "c": s["c"]}       # _bar_tool runs along +a from c: point it at the tip
        tools.append(_bar_tool(down, span, mm, tol))
    if not tools:
        return mesh, 0
    out, ok = subtract(mesh, tools)
    return (out, len(tools)) if ok else (mesh, 0)


def ease_bars(mesh: trimesh.Trimesh, specs: list[dict], mm: float, tol: float) -> tuple[trimesh.Trimesh, int]:
    """Thin bars by ``tol`` mm all round (thicken them below zero) over the stretch each stands free. Returns (mesh, bars)."""
    if tol == 0 or not mesh.is_watertight:
        return mesh, 0
    spans = [(s, free_span(mesh, s, mm)) for s in specs]
    bars = [(s, span) for s, span in spans if span is not None]
    if not bars:
        return mesh, 0
    tools = [_bar_tool(s, span, mm, tol) for s, span in bars]
    out, ok = subtract(mesh, tools) if tol > 0 else interference.union(mesh, tools)
    return (out, len(bars)) if ok else (mesh, 0)
