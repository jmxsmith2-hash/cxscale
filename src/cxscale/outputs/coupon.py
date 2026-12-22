"""A test-fit coupon, at one scale and clearance: a pin and an axle with a block each, a 2x2 plate of studs
with a 2x2 brick top that has a tube, a bar with a C-clip, and a ball with a ball socket.

Print it before a big job. If the pin turns freely, the axle slides without wobble, the cap clicks onto the
studs and holds, the bar snaps into the clip and the ball into the socket, the set will fit. (Gears aren't on
it: print a pair from your set.)
"""

from __future__ import annotations

from typing import cast

import numpy as np
import trimesh

from cxscale.core import settings as settings_mod
from cxscale.core.scale import mm_per_ldu
from cxscale.library import emblem, fits
from cxscale.library.voxel import base_voxel

BLOCK = (28.0, 24.0, 16.0)   # LDU: width, depth, thickness
SHAFT_LEN = 24.0             # LDU
GAP = 6.0                    # LDU between pieces


def _block_with_hole(kind: str, mm: float, tol: float) -> trimesh.Trimesh:
    w, d, t = (v * mm for v in BLOCK)
    block = trimesh.creation.box(extents=[w, d, t])
    hole = fits.CUTTERS[kind](mm, tol, t * 2)
    return trimesh.boolean.difference([block, hole], engine="manifold")


def _shaft(kind: str, mm: float) -> trimesh.Trimesh:
    """The pin or axle at its nominal size: the hole's own profile with no clearance."""
    return fits.CUTTERS[kind](mm, 0.0, SHAFT_LEN * mm)


NO_OVERRIDES: dict = {"extra_holes": {}, "abs_holes": {}}


def _cyl(radius_ldu: float, z0: float, z1: float, mm: float, x: float = 0.0, y: float = 0.0) -> trimesh.Trimesh:
    r = radius_ldu * mm
    c = trimesh.creation.cylinder(radius=r, height=(z1 - z0) * mm, sections=fits.sections_for(r))
    c.apply_translation([x * mm, y * mm, (z0 + z1) / 2 * mm])
    return c


def _box(w: float, d: float, z0: float, z1: float, mm: float) -> trimesh.Trimesh:
    b = trimesh.creation.box(extents=[w * mm, d * mm, (z1 - z0) * mm])
    b.apply_translation([0, 0, (z0 + z1) / 2 * mm])
    return b


def _union(*parts: trimesh.Trimesh) -> trimesh.Trimesh:
    return cast(trimesh.Trimesh, trimesh.boolean.union(list(parts), engine="manifold"))


def _spec(kind: str, x: float, y: float, z: float, up: bool, r: float, length: float) -> dict:
    """A stud or tube at (x, y, z) in LDU. LDraw runs the body along -a; ``up`` is +z here."""
    return {"kind": kind, "c": [x, y, z], "a": [0, 0, -1 if up else 1], "x": [1, 0, 0], "z": [0, 1, 0],
            "r": r, "len": length}


def _stud_plate(mm: float, tol: float, edge: float, svg: str = "", depth: float = emblem.DEPTH_MM) -> trimesh.Trimesh:
    """A 2x2 plate with four studs, studs up, with the stud clearance applied (and the emblem, when ``svg`` is set)."""
    spots = [(sx * 10.0, sy * 10.0) for sx in (-1, 1) for sy in (-1, 1)]
    plate = _union(_box(40, 40, -8, 0, mm), *[_cyl(6, -1, 4, mm, x, y) for x, y in spots])
    specs = [_spec("stud", x, y, 0.0, True, 6.0, 4.0) for x, y in spots]
    plate = fits.cut_clearance(plate, "coupon-studs", specs, mm, tol, NO_OVERRIDES, edge_mm=edge)[0]
    if svg:
        plate = emblem.engrave_studs(plate, specs, mm, emblem.load_outline(svg), depth)[0]
    return plate


def _tube_cap(mm: float, tol: float, edge: float) -> trimesh.Trimesh:
    """A 2x2 brick top with its tube, roof down and open side up, with the tube clearance applied."""
    shell = trimesh.boolean.difference([_box(40, 40, 0, 24, mm), _box(32, 32, 4, 25, mm)], engine="manifold")
    tube = trimesh.boolean.difference([_cyl(8, 3, 24, mm), _cyl(6, 4, 25, mm)], engine="manifold")
    cap = _union(shell, tube)
    specs = [_spec("tube", 0.0, 0.0, 4.0, True, 8.0, 20.0)]
    return fits.cut_clearance(cap, "coupon-tube", specs, mm, tol, NO_OVERRIDES, edge_mm=edge)[0]


def _clip_and_bar(mm: float, tol: float, edge: float) -> list[trimesh.Trimesh]:
    """A C-clip (an 8 wide body, a bore of radius 4 along x, a slit up too narrow for the bar) and its bar."""
    body = _box(8, 16, -8, 6, mm)
    slit = _box(10, 5, 0, 7, mm)
    slit.apply_translation([0, 0, 0])
    bore = trimesh.creation.cylinder(radius=4 * mm, height=12 * mm, sections=fits.sections_for(4 * mm))
    bore.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [0, 1, 0]))
    clip = trimesh.boolean.difference([body, bore, slit], engine="manifold")
    spec = {"kind": "clip", "c": [0.0, 0.0, 0.0], "a": [1.0, 0, 0], "x": [0, 1.0, 0], "z": [0, 0, 1.0],
            "r": 4.0, "len": 8.0}
    clip = fits.cut_clearance(clip, "coupon-clip", [spec], mm, tol, NO_OVERRIDES, edge_mm=edge)[0]
    bar = trimesh.creation.cylinder(radius=4 * mm, height=24 * mm, sections=fits.sections_for(4 * mm))
    return [clip, bar]


def _ball_and_socket(mm: float, tol: float, edge: float) -> list[trimesh.Trimesh]:
    """A block with a spherical socket (a round opening up) and a ball of radius 8 on a stem, nominal. The ball stands
    on its stem's flat end: on its round bottom it would touch the bed on a speck (0.6 mm² at 1x) and come loose."""
    r = 8 * mm
    block = _box(24, 24, -12, 12, mm)
    cavity = trimesh.creation.icosphere(subdivisions=5, radius=r)
    opening = _cyl(4.4, 0, 24, mm)
    socket = trimesh.boolean.difference([block, cavity, opening], engine="manifold")
    spec = {"kind": "socket", "c": [0.0, 0.0, 0.0], "a": [0, 1.0, 0], "x": [1.0, 0, 0], "z": [0, 0, 1.0]}
    socket = fits.cut_clearance(socket, "coupon-socket", [spec], mm, tol, NO_OVERRIDES, edge_mm=edge)[0]
    ball = trimesh.creation.icosphere(subdivisions=5, radius=r)
    ball.apply_translation([0, 0, r])
    stem = _cyl(4, -2, 8, mm)
    stem.apply_translation([0, 0, r])
    ball = cast(trimesh.Trimesh, trimesh.boolean.union([ball, stem], engine="manifold"))
    ball.apply_transform(trimesh.transformations.rotation_matrix(np.pi, [1, 0, 0]))     # the stem's end down
    ball.apply_translation([0, 0, -ball.bounds[0][2]])
    return [socket, ball]


def make(scale: float, tol_mm: float) -> trimesh.Trimesh:
    """One mesh: the ten pieces in a row (see the top of this file); z = 0 is the bed."""
    mm = mm_per_ldu(scale)
    st = settings_mod.load()
    edge = base_voxel(st, scale)
    svg = st.emblem_svg if emblem.applies(scale, st.emblem_svg, st.emblem_min_scale) else ""
    pieces = [_block_with_hole("round", mm, tol_mm), _shaft("round", mm),
              _block_with_hole("axle", mm, tol_mm), _shaft("axle", mm),
              _stud_plate(mm, tol_mm, edge, svg, st.emblem_depth_mm), _tube_cap(mm, tol_mm, edge),
              *_clip_and_bar(mm, tol_mm, edge), *_ball_and_socket(mm, tol_mm, edge)]
    x = 0.0
    placed = []
    for m in pieces:
        m = m.copy()
        ext = m.bounds[1] - m.bounds[0]
        m.apply_translation([x - m.bounds[0][0], -m.bounds[0][1], -m.bounds[0][2]])
        x += ext[0] + GAP * mm
        placed.append(m)
    out = cast(trimesh.Trimesh, trimesh.util.concatenate(placed))
    out.apply_translation(-out.bounds[0] * np.array([1.0, 1.0, 1.0]))
    return out
