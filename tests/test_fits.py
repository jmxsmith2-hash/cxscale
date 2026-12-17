import numpy as np
import pytest
import trimesh

from cxscale.library import fits

OVERRIDES = {"extra_holes": {}, "abs_holes": {}}
SPEC = {"kind": "round", "c": [0, 0, 0], "a": [0, 0, 1], "x": [1, 0, 0], "z": [0, 1, 0]}


def plate_with_hole(mm: float, kind: str = "round") -> trimesh.Trimesh:
    """A 30 x 30 x 10 LDU block with the nominal hole through it (what the remesh step hands over)."""
    block = trimesh.creation.box(extents=[30 * mm, 30 * mm, 10 * mm])
    hole = fits.CUTTERS[kind](mm, 0.0, 30 * mm)
    return trimesh.boolean.difference([block, hole], engine="manifold")


@pytest.mark.parametrize("tol", [0.05, 0.1, 0.2, 0.3])
@pytest.mark.parametrize("mm", [0.4, 2.0, 4.0])
def test_round_hole_grows_by_the_clearance_on_each_wall(mm, tol):
    part = plate_with_hole(mm)
    cut, done = fits.cut_clearance(part, "x", [SPEC], mm, tol, OVERRIDES, ease=False)     # the bore alone
    n = done["holes"]
    assert n == 1
    r0, r1 = fits.HOLE_RADIUS_LDU * mm, fits.HOLE_RADIUS_LDU * mm + tol
    removed = part.volume - cut.volume
    assert removed == pytest.approx(np.pi * (r1**2 - r0**2) * 10 * mm, rel=0.06)
    assert cut.is_watertight


def test_zero_clearance_leaves_a_part_that_is_already_exact_as_it_is():
    part = plate_with_hole(2.0)
    cut, done = fits.cut_clearance(part, "x", [SPEC], 2.0, 0.0, OVERRIDES)
    assert cut.volume == pytest.approx(part.volume, rel=1e-3) and cut.is_watertight


def test_axle_hole_grows_too():
    mm = 2.0
    part = plate_with_hole(mm, "axle")
    spec = dict(SPEC, kind="axle")
    cut, done = fits.cut_clearance(part, "x", [spec], mm, 0.3, OVERRIDES)
    n = done["holes"]
    assert n == 1 and cut.volume < part.volume


def test_a_solid_shaft_is_not_cut():
    """LDraw reuses axlehol* to build solid axles; material on the axis means no hole."""
    shaft = trimesh.creation.cylinder(radius=10, height=30)
    cut, done = fits.cut_clearance(shaft, "x", [SPEC], 0.8, 0.2, OVERRIDES)
    n = done["holes"]
    assert n == 0 and cut.volume == pytest.approx(shaft.volume)


def test_a_scallop_on_the_edge_is_not_cut():
    """Free space on the axis, but not enclosed: not a real hole."""
    block = trimesh.creation.box(extents=[20, 20, 20])
    edge = dict(SPEC, c=[10.0, 0, 0])   # on the block's face
    cut, done = fits.cut_clearance(block, "x", [edge], 0.8, 0.2, OVERRIDES)
    n = done["holes"]
    assert n == 0


def test_an_open_mesh_is_left_alone():
    open_mesh = trimesh.Trimesh(vertices=[[0, 0, 0], [1, 0, 0], [0, 1, 0]], faces=[[0, 1, 2]])
    cut, done = fits.cut_clearance(open_mesh, "x", [SPEC], 0.8, 0.2, OVERRIDES)
    n = done["holes"]
    assert n == 0 and cut is open_mesh


def test_a_stated_hole_is_cut_when_the_primitives_miss_it():
    mm = 2.0
    part = plate_with_hole(mm)           # holes run along z, the block's shortest side
    overrides = {"extra_holes": {"p1": [["round", "shortest", [0.0]]]}, "abs_holes": {}}
    cut, done = fits.cut_clearance(part, "p1", [], mm, 0.2, overrides)
    n = done["holes"]
    assert n == 1 and cut.volume < part.volume


def test_builtin_overrides_load():
    o = fits.load_overrides()
    assert "32005" in o["extra_holes"] and "11272" in o["abs_holes"]


@pytest.mark.parametrize("radius", [2.4, 8.0, 24.0, 50.0])
def test_cutter_circles_stay_within_a_hundredth_of_a_mm_of_round(radius):
    n = fits.sections_for(radius)
    assert radius * (1 - np.cos(np.pi / n)) <= fits.SAG_MM * 1.001 or n == fits.SECTIONS


# -- tubes the remesh lost -------------------------------------------------------------------------------------

def _cup():
    """A brick-like cup 40 x 40 x 20, open underneath, its ceiling at z 8: no tube inside."""
    outer = trimesh.creation.box((40, 40, 20))
    cavity = trimesh.creation.box((36, 36, 20))
    cavity.apply_translation((0, 0, -2))
    return fits.boolean("difference", [outer, cavity])


TUBE = {"kind": "tube", "c": [0.0, 0.0, 6.0], "a": [0.0, 0.0, 1.0], "r": 8.0, "len": 16.0}   # runs down to z -10


def test_a_tube_the_solid_lost_is_put_back_up_to_the_ceiling():
    cup = _cup()
    out, n = fits.restore_tubes(cup, [TUBE], 1.0)
    assert n == 1 and out.is_watertight and len(out.split()) == 1
    assert out.contains([[7, 0, 0], [0, 7, -9], [-7, 0, 7.5]]).all()       # its wall, bottom to ceiling
    assert not out.contains([[0, 0, 0], [0, 0, -9], [9.5, 0, 0]]).any()   # its bore, and the air around it
    assert out.bounds.tolist() == cup.bounds.tolist()                     # nothing outside the part
    assert fits.restore_tubes(out, [TUBE], 1.0)[1] == 0                   # there now: left alone


def test_a_tube_that_is_there_or_not_a_plain_tube_is_left_alone():
    cup = _cup()
    with_tube = fits.restore_tubes(cup, [TUBE], 1.0)[0]
    assert fits.restore_tubes(with_tube, [TUBE], 1.0)[1] == 0
    for other in ({**TUBE, "kind": "stud"}, {**TUBE, "arc": [[1, 0, 0], [0, 1, 0], 3.1]}, {**TUBE, "r": 6.0}):
        assert fits.restore_tubes(cup, [other], 1.0) == (cup, 0)
    solid = trimesh.creation.box((40, 40, 20))                             # no cavity: the tube was never free
    assert fits.restore_tubes(solid, [TUBE], 1.0)[1] == 0
