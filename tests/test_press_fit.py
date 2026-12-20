"""Negative clearance, the other side of zero: holes narrow, studs fatten, teeth fatten, sockets and bores narrow."""

import numpy as np
import pytest
import trimesh

from cxscale.core.tolerance import PRESET_MM, Tolerance
from cxscale.library import fits, joints

from .test_gears import OVERRIDES, N, gear, tooth_specs, width_at
from .test_joints import CLIP, SOCKET, clip_block, socket_block
from .test_surfaces import EDGE, MM, box, cyl, stud_plate, stud_spec, tube_roof, tube_spec, union

SPEC = {"kind": "round", "c": [0.0, 0.0, 0.0], "a": [0, 0, 1], "x": [1, 0, 0], "z": [0, 1, 0]}
R0 = fits.HOLE_RADIUS_LDU        # 6 mm at 1 LDU = 1 mm


def plate(thick: float = 10.0) -> trimesh.Trimesh:
    block = trimesh.creation.box(extents=[40, 40, thick])
    return trimesh.boolean.difference([block, fits.CUTTERS["round"](MM, 0.0, 30)], engine="manifold")


def two_walls() -> trimesh.Trimesh:
    """Two 4 mm plates 12 mm apart (air between), joined at one side, one hole through both."""
    a, b = trimesh.creation.box(extents=[40, 40, 4]), trimesh.creation.box(extents=[40, 40, 4])
    a.apply_translation([0, 0, -8])
    b.apply_translation([0, 0, 8])
    web = trimesh.creation.box(extents=[4, 40, 20])
    web.apply_translation([18, 0, 0])
    part = trimesh.boolean.union([a, b, web], engine="manifold")
    return trimesh.boolean.difference([part, fits.CUTTERS["round"](MM, 0.0, 60)], engine="manifold")


def test_the_presets_run_as_far_either_side_of_zero():
    mm = [t.mm for t in Tolerance]
    assert mm == [-0.3, -0.2, -0.15, -0.1, -0.05, 0.0, 0.05, 0.1, 0.15, 0.2, 0.3]
    assert sorted(-m for m in mm if m < 0) == [m for m in mm if m > 0]        # a mirror: Jam for Loose, and so on
    assert PRESET_MM[Tolerance.PRESS] == -0.05 and Tolerance("firm").mm == -0.1 and Tolerance("jam").mm == -0.3


@pytest.mark.parametrize("tol", [-0.05, -0.1, -0.2, -0.3])
def test_a_pin_hole_narrows_by_the_clearance_on_each_wall(tol):
    part = plate()
    cut, done = fits.cut_clearance(part, "x", [SPEC], MM, tol, OVERRIDES, edge_mm=EDGE, ease=False)
    assert done["holes"] == 1 and cut.is_watertight and len(cut.split(only_watertight=False)) == 1
    g = -tol
    assert cut.volume - part.volume == pytest.approx(np.pi * (R0**2 - (R0 - g) ** 2) * 10, rel=0.08)
    inside = np.array([[R0 - g / 2, 0, 0]])
    assert not part.contains(inside)[0] and cut.contains(inside)[0]
    assert not cut.contains(np.array([[R0 - g - 0.05, 0, 0]]))[0]


def test_only_the_walls_are_thickened_not_the_air_between_them():
    part = two_walls()
    cut, done = fits.cut_clearance(part, "x", [dict(SPEC, trusted=True)], MM, -0.1, OVERRIDES, edge_mm=EDGE, ease=False,
                                   joint_mm={"walls": 0.0})       # (a stud would fit in the slot between them)
    assert done["holes"] == 1 and cut.is_watertight
    added = cut.volume - part.volume
    assert added == pytest.approx(np.pi * (R0**2 - (R0 - 0.1) ** 2) * 8, rel=0.1)       # two walls of 4 mm, not 20
    assert cut.contains(np.array([[R0 - 0.05, 0, 8.0]]))[0]                                # the wall is narrowed
    assert not cut.contains(np.array([[R0 - 0.05, 0, 0.0]]))[0]                            # the air gap stays empty


def test_an_axle_hole_narrows_too():
    spec = dict(SPEC, kind="axle")
    block = trimesh.creation.box(extents=[40, 40, 10])
    part = trimesh.boolean.difference([block, fits.CUTTERS["axle"](MM, 0.0, 30)], engine="manifold")
    cut, done = fits.cut_clearance(part, "x", [spec], MM, -0.1, OVERRIDES, edge_mm=EDGE)
    assert done["holes"] == 1 and cut.is_watertight
    assert cut.volume > part.volume
    arm = fits.AXLE_ARM_LDU
    assert part.contains(np.array([[0, 0, 0]]))[0] is np.False_ and cut.contains(np.array([[arm - 0.05, arm + 1, 0]]))[0]


@pytest.mark.parametrize("tol", [-0.1, -0.2, -0.3])
def test_a_stud_gets_fatter_by_half_the_clearance(tol):
    part = stud_plate()
    cut, done = fits.cut_clearance(part, "x", [stud_spec()], MM, tol, OVERRIDES, edge_mm=EDGE)
    assert done["studs"] == 1 and cut.is_watertight
    t = -tol * fits.SURFACE_SHARE
    assert cut.volume - part.volume == pytest.approx(np.pi * ((6 + t) ** 2 - 36) * (4 - EDGE), rel=0.08)


def test_a_tube_gets_fatter_too():
    part = tube_roof()
    cut, done = fits.cut_clearance(part, "x", [tube_spec()], MM, -0.1, OVERRIDES, edge_mm=EDGE,
                                   joint_mm={"tubehole": 0.0})          # (its hole has a number of its own)
    assert done["tubes"] == 1 and cut.is_watertight
    assert cut.volume - part.volume == pytest.approx(np.pi * ((8.05) ** 2 - 64) * (20 - EDGE), rel=0.1)


@pytest.mark.parametrize("tol", [-0.1, -0.2, -0.3])
def test_each_tooth_flank_moves_out_by_half_the_clearance(tol):
    g = gear()
    cut, done = fits.cut_clearance(g, "g", tooth_specs(), 1.0, tol, OVERRIDES)
    assert done["teeth"] == N and cut.is_watertight
    assert width_at(cut, 12.5) - width_at(g, 12.5) == pytest.approx(-tol, abs=0.03)
    assert cut.volume > g.volume


@pytest.mark.parametrize("tol", [-0.1, -0.3])
def test_a_ball_socket_narrows(tol):
    block = socket_block(8.0)
    cut, done = fits.cut_clearance(block, "x", [SOCKET], MM, tol, OVERRIDES, edge_mm=EDGE)
    assert done["sockets"] == 1 and cut.is_watertight
    assert joints.socket_radius(cut, np.zeros(3), MM) == pytest.approx(8.0 + tol, abs=0.04)
    assert cut.contains(np.array([[0, 0, 19.0]]))[0] is np.False_          # the round opening is still open
    assert not cut.contains(np.array([[0, 0, 12.0]]))[0]


@pytest.mark.parametrize("tol", [-0.1, -0.3])
def test_a_clip_bore_narrows(tol):
    clip = clip_block()
    cut, done = fits.cut_clearance(clip, "x", [CLIP], MM, tol, OVERRIDES, edge_mm=EDGE)
    inside = np.array([[0, 0, -(4 + tol / 2)]])                            # in the new wall, half way through it
    assert done["clips"] == 1 and cut.is_watertight
    assert cut.contains(inside)[0] and not clip.contains(inside)[0]
    assert not cut.contains(np.array([[0, 0, 7.0]]))[0]                    # the slit is not filled
    assert cut.bounds[1][0] - cut.bounds[0][0] == pytest.approx(8.0)



def stud_plate_with(radius: float) -> trimesh.Trimesh:
    """A stud plate whose stud the remesh has left a little thin, like a real one."""
    return union(box(40, 40, -8, 0), cyl(radius, -1, 4))


@pytest.mark.parametrize("tol", [0.0, 0.05, 0.1])
def test_a_stud_the_remesh_left_thin_is_built_up_to_its_size(tol):
    """Zero is the original size: a stud 0.1 mm thin comes back to 6 mm, and a small clearance is measured from there."""
    part = stud_plate_with(5.9)
    cut, done = fits.cut_clearance(part, "x", [stud_spec()], MM, tol, OVERRIDES, edge_mm=EDGE)
    assert done["studs"] == 1 and cut.is_watertight
    target = 6.0 - tol * fits.SURFACE_SHARE
    on = np.array([[target - 0.03, 0, 2.0]])
    off = np.array([[target + 0.03, 0, 2.0]])
    assert cut.contains(on)[0] and not cut.contains(off)[0]


@pytest.mark.parametrize("tol", [0.0, 0.05])
def test_a_hole_the_remesh_left_wide_is_brought_back_to_its_size(tol):
    block = trimesh.creation.box(extents=[40, 40, 10])
    part = trimesh.boolean.difference([block, fits.CUTTERS["round"](MM, 0.09, 30)], engine="manifold")   # 0.09 wide
    cut, done = fits.cut_clearance(part, "x", [SPEC], MM, tol, OVERRIDES, edge_mm=EDGE, ease=False)
    assert done["holes"] == 1 and cut.is_watertight and len(cut.split(only_watertight=False)) == 1
    assert not cut.contains(np.array([[R0 + tol - 0.03, 0, 0]]))[0] and cut.contains(np.array([[R0 + tol + 0.03, 0, 0]]))[0]
