"""Negative clearance: the other side of zero. Holes get smaller and studs get fatter, for a press fit.

A positive clearance cuts material away. A negative one has to add it, and only where the wall is:
filling a whole pin hole along its axis would also fill the air between the two walls of a hollow brick.
So each hole's walls are found first (the material in a thin zone at the target size), and the ring that
narrows the hole is only built over those stretches of the axis.

The same step also repairs the remesh's error: it leaves studs up to about half a voxel too thin and holes
too wide, which a small clearance (Zero, Snug) would otherwise inherit. After any clearance is cut, whatever is
still on the wrong side of the target is built up to it, so each size is the original size plus or minus the
clearance, however coarse the voxel.

Each ring reaches into the wall by about the remesh's accuracy, so it fuses with the real wall.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
import trimesh

from cxscale.library.geometry import SLOPED_TUBES, boolean, tube, volume

Tool = Callable[[float], trimesh.Trimesh]       # a hole's tool at nominal size plus the given amount (mm)


UNION_NOISE = 1e-6   # a union that adds nothing can come back this much smaller (a share) from rounding alone


def union(mesh: trimesh.Trimesh, parts: list[trimesh.Trimesh]) -> tuple[trimesh.Trimesh, bool]:
    """``mesh`` plus the parts. Returns (result, True), or (mesh, False) when the boolean fails or shrinks it (by more
    than rounding: a 2 x 4 brick at 3x, whose rings all lie inside its walls, came back 0.0006 mm3 smaller, and its
    studs and tubes, cut, were counted as not)."""
    if not parts:
        return mesh, False
    try:
        out = boolean("union", [mesh, *parts])
    except Exception:  # noqa: BLE001 - the boolean engine raises plain exceptions; keep the part as it was
        return mesh, False
    if out.is_watertight and volume(out) >= volume(mesh) * (1 - UNION_NOISE):
        return out, True
    return mesh, False


def _boolean(kind: str, parts: list[trimesh.Trimesh]) -> trimesh.Trimesh | None:
    try:
        out = boolean(kind, parts)
    except Exception:  # noqa: BLE001
        return None
    return out if len(out.faces) else None


def _stretches(walls: trimesh.Trimesh, center: np.ndarray, axis: np.ndarray) -> list[tuple[float, float]]:
    """Where along the axis there is wall: one (start, end) for each separate piece of ``walls``."""
    out = []
    for piece in walls.split(only_watertight=False):
        t = (np.asarray(piece.vertices) - center) @ axis
        out.append((float(t.min()), float(t.max())))
    return out


def _slab(center: np.ndarray, axis: np.ndarray, x: np.ndarray, start: float, end: float, side: float
          ) -> trimesh.Trimesh:
    box = trimesh.creation.box(extents=[side, side, end - start])
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2] = x, np.cross(axis, x), axis
    m[:3, 3] = center + axis * (start + end) / 2
    box.apply_transform(m)
    return box


def narrow_bore(mesh: trimesh.Trimesh, tool: Tool, center: np.ndarray, axis: np.ndarray, x: np.ndarray,
                target: float, edge_mm: float) -> trimesh.Trimesh | None:
    """The ring that brings a hole in to ``target`` mm from its nominal size, over its walls only; None if none is needed.

    The remesh leaves a hole up to about half a voxel too wide, so after a clearance is cut (or for zero, or a press
    fit) any wall still beyond the target is built up to it. Where the wall is already at the target there is
    no material in the ring's zone and nothing is added.
    """
    reach = 1.5 * max(edge_mm, 0.0) + 0.02
    core = tool(target)
    zone = _boolean("difference", [tool(max(target, 0.0) + reach), core])
    if zone is None:
        return None
    walls = _boolean("intersection", [mesh, zone])
    if walls is None:
        return None
    stretches = _stretches(walls, center, axis)
    if not stretches:
        return None
    side = float(np.max(zone.extents)) * 2 + 1.0
    slabs = [_slab(center, axis, x, a, b, side) for a, b in stretches]
    slab = slabs[0] if len(slabs) == 1 else _boolean("union", slabs)
    return None if slab is None else _boolean("intersection", [zone, slab])


def fill_bores(mesh: trimesh.Trimesh, bores: list[tuple[Tool, np.ndarray, np.ndarray, np.ndarray]], target: float,
               edge_mm: float) -> tuple[trimesh.Trimesh, int]:
    """Bring every bore (``(tool, center, axis, x)``) in to ``target`` mm from nominal. Returns (mesh, bores built up)."""
    rings = [r for r in (narrow_bore(mesh, t, c, a, x, target, edge_mm) for t, c, a, x in bores) if r is not None]
    out, ok = union(mesh, rings)
    return (out, len(rings)) if ok else (mesh, 0)


def fatten_sphere(mesh: trimesh.Trimesh, center: np.ndarray, radius: float, shrink: float
                  ) -> trimesh.Trimesh | None:
    """The shell that makes a spherical cavity of ``radius`` ``shrink`` mm smaller, where its wall is.

    The wall (the material just outside ``radius``, twice ``shrink`` deep) is copied inwards by scaling it about
    the center: radius ``radius`` goes to ``radius - shrink``, and the outer face still lands outside ``radius``,
    so the copy overlaps the wall it grows from. An open side (a slit) stays open.
    """
    ball = trimesh.creation.icosphere(subdivisions=4, radius=radius + 2 * shrink)
    ball.apply_translation(center)
    inner = trimesh.creation.icosphere(subdivisions=4, radius=radius - 0.01)
    inner.apply_translation(center)
    shell = _boolean("difference", [ball, inner])
    walls = _boolean("intersection", [mesh, shell]) if shell is not None else None
    if walls is None:
        return None
    k = (radius - shrink) / radius
    m = np.eye(4)
    m[:3, :3] *= k
    m[:3, 3] = center * (1 - k)
    walls.apply_transform(m)
    return walls


FILLET_HALF_ANGLE = np.radians(30.0)   # the sector around a web that a cutter or ring leaves alone (the web itself is +-22.5 deg)


def without_fillets(ring: trimesh.Trimesh, spec: dict, center: np.ndarray, axis: np.ndarray, reach: float,
                    length: float) -> trimesh.Trimesh:
    """``ring`` (round ``center`` and ``axis``, out to ``reach``) with the sector around each of the spec's webs removed."""
    out = ring
    for f in spec.get("fillets", []):
        f = np.asarray(f, float)
        w = np.cross(axis, f)
        far = 2.0 * reach
        pts = []
        for z in (-1.0, length + 1.0):
            base = center + axis * z
            pts += [base] + [base + far * (np.cos(s * FILLET_HALF_ANGLE) * f + np.sin(s * FILLET_HALF_ANGLE) * w)
                             for s in (-1.0, 1.0)]
        wedge = trimesh.convex.convex_hull(np.array(pts))
        out = boolean("difference", [out, wedge])
    return out


ARC_MARGIN = np.radians(5.0)     # a half tube is checked this far in from each end of its arc: the end meets a wall or a neighbor


def within_arc(ring: trimesh.Trimesh, spec: dict, center: np.ndarray, axis: np.ndarray, reach: float,
               length: float) -> trimesh.Trimesh:
    """``ring`` (round ``center`` and ``axis``, out to ``reach``) cut down to the arc of a half tube, and left whole for
    any other surface. The cut is made exactly on the radial faces where the tube's wall ends."""
    if "arc" not in spec:
        return ring
    u, v, sweep = np.asarray(spec["arc"][0], float), np.asarray(spec["arc"][1], float), float(spec["arc"][2])
    pieces = []
    steps = int(np.ceil(sweep / (np.pi / 2) - 1e-9))        # wedges of at most 90 degrees: each is convex
    far = 2.5 * reach
    for i in range(steps):
        a0, a1 = sweep * i / steps, sweep * (i + 1) / steps
        pts = []
        for z in (-1.0, length + 1.0):
            base = center + axis * z
            pts += [base] + [base + far * (np.cos(t) * u + np.sin(t) * v) for t in (a0, a1)]
        pieces.append(trimesh.convex.convex_hull(np.array(pts)))
    wedge = pieces[0] if len(pieces) == 1 else boolean("union", pieces)
    return boolean("intersection", [ring, wedge])


SLANT_REACH = {"stube": 2.0, "stube2": 1.0}   # the longest a sloped tube's wall runs, as a multiple of its ``len``
SLANT_OVERLAP = 2.0       # voxels a sloped tube's ring reaches back into the plain tube it grows from (cut the same there)
SLANT_GAP_MM = 0.01       # a ring stops this short of the slope's underside: faces right on the slant make the union drop material
SLANT_PROBE = 0.4         # a sloped tube is checked on the side of its axis where it is still tall: up to this share of the radius


def slant_extent(spec: dict, start: float, length: float, edge_mm: float) -> tuple[float, float]:
    """Where along a surface's axis a ring for it starts and ends (mm). A sloped tube's ring starts a little back
    into the plain tube below it, and runs to the longest its wall gets: ``trim_to_slant`` cuts it to the slant."""
    if spec["kind"] in SLOPED_TUBES:
        return -SLANT_OVERLAP * edge_mm, length * SLANT_REACH[spec["kind"]]
    return start, length


def trim_to_slant(piece: trimesh.Trimesh, spec: dict, center: np.ndarray, axis: np.ndarray, mm: float
                  ) -> trimesh.Trimesh:
    """``piece`` (a ring around a sloped tube) with what lies beyond the slanted end cut off.

    The wall of a stud4s is ``len * (1 - x)`` tall at x (a share of the radius, along the part's own X): a plane
    through the tube's slanted end. A stud4s2 is also no taller than ``len``, where x < 0. Other surfaces pass through.
    """
    if spec["kind"] not in SLOPED_TUBES:
        return piece
    side = np.asarray(spec["x"], float)
    height, radius = float(spec["len"]) * mm, float(spec["r"]) * mm
    slant = axis + height / radius * side
    planes: list[tuple[np.ndarray, float]] = [(slant / np.linalg.norm(slant), float(height / np.linalg.norm(slant)))]
    if spec["kind"] == "stube2":
        planes.append((axis, height))
    big = 4.0 * (float(np.linalg.norm(piece.extents)) + height)
    for n, offset in planes:        # keep what is on the near side of each plane: a big box with that plane as its top
        m = trimesh.geometry.align_vectors([0.0, 0.0, 1.0], n)
        m[:3, 3] = center + n * (offset - SLANT_GAP_MM - big / 2)
        piece = boolean("intersection", [piece, trimesh.creation.box(extents=[big] * 3, transform=m)])
    return piece


def fatten_surface(spec: dict, mm: float, offset: float, edge_mm: float, frame: Callable[[np.ndarray], tuple[
        np.ndarray, np.ndarray]]) -> trimesh.Trimesh:
    """A ring that builds a stud or tube up to ``offset`` mm from its nominal radius, from one voxel above its base.

    It reaches a little inside the wall (a voxel and a half, the remesh's accuracy, plus 0.02 mm) so it fuses with
    it without reaching the bore of a hollow tube. Where the wall is already thicker than the target the ring lies
    inside it and adds nothing.
    """
    a = np.asarray(spec["a"], float)
    c, d, r, length = np.asarray(spec["c"], float) * mm, -a, float(spec["r"]) * mm, float(spec["len"]) * mm
    start, length = slant_extent(spec, max(edge_mm, 0.0), length, edge_mm)
    run = length - start
    outer_r = r + offset
    depth = 1.5 * edge_mm + 0.02
    inner_r = outer_r - depth if offset < 0 else r - depth
    ring = tube(outer_r, inner_r, run, run * 2)
    x, z = frame(d)
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2] = x, z, d
    m[:3, 3] = c + d * (start + run / 2)
    ring.apply_transform(m)
    ring = trim_to_slant(ring, spec, c, d, mm)
    ring = within_arc(ring, spec, c, d, r + offset + 1.0, length)
    return without_fillets(ring, spec, c, d, r + offset + 1.0, length)
