"""The parts of a brick that have a clearance of their own since the studs and tubes: the inside walls a stud of the
brick below presses on, thin bars (a lightsaber blade, a hilt's grip), the holes bars go in (a hollow stud's, as far
as it runs) and a hand's grip. Stand-in shapes in LDraw's frame (y down), 1 mm to the LDU."""

import numpy as np
import pytest
import trimesh

from cxscale.library import fits, joints, walls
from cxscale.library.geometry import boolean

MM = 1.0
OVERRIDES: dict = {"extra_holes": {}, "abs_holes": {}}


def box(x0, x1, y0, y1, z0, z1) -> trimesh.Trimesh:
    b = trimesh.creation.box(extents=[x1 - x0, y1 - y0, z1 - z0])
    b.apply_translation([(x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2])
    return b


def upright(r, y0, y1, x=0.0, z=0.0) -> trimesh.Trimesh:
    """A round cylinder from y0 to y1 (LDraw's y, down)."""
    c = trimesh.creation.cylinder(radius=r, height=y1 - y0, sections=128)
    c.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0]))
    c.apply_translation([x, (y0 + y1) / 2, z])
    return c


def stud(x=0.0, z=0.0) -> dict:
    return {"kind": "stud", "c": [x, 0.0, z], "a": [0.0, 1.0, 0.0], "x": [1.0, 0, 0], "z": [0, 0, 1.0], "r": 6.0, "len": 4.0}


def brick_1x1() -> trimesh.Trimesh:
    """A 1 x 1 brick's body: 20 across, 24 tall, walls 4 thick, so a stud (radius 6) touches them all round."""
    return boolean("difference", [box(-10, 10, 0, 24, -10, 10), box(-6, 6, 4, 25, -6, 6)])


def brick_2x2() -> trimesh.Trimesh:
    """A 2 x 2 brick's body, walls 4 thick, with its tube (radius 8, bore 6) in the middle."""
    shell = boolean("difference", [box(-20, 20, 0, 24, -20, 20), box(-16, 16, 4, 25, -16, 16)])
    tube = boolean("difference", [upright(8.0, 3, 24), upright(6.0, 3.5, 25)])
    return boolean("union", [shell, tube])


def reach(mesh, at, toward) -> float:
    """How far from ``at`` the first surface lies, ``toward`` there."""
    d = np.asarray(toward, float) / np.linalg.norm(toward)
    hits = mesh.ray.intersects_location([at], [d])[0]
    return float(np.linalg.norm(hits - np.asarray(at), axis=1).min())


def test_a_stud_goes_under_a_1x1_brick_and_under_each_corner_of_a_2x2_beside_its_tube():
    one = walls.stud_spots(brick_1x1(), [stud()], MM)
    assert [s["c"].tolist() for s in one] == [[0.0, 24.0, 0.0]] and one[0]["top"] >= 4
    tube = {"kind": "tube", "c": [0.0, 4.0, 0.0], "a": [0.0, -1.0, 0.0], "r": 8.0, "len": 20.0}
    four = walls.stud_spots(brick_2x2(), [stud(x, z) for x in (-10, 10) for z in (-10, 10)] + [tube], MM)
    assert sorted((s["c"][0], s["c"][2]) for s in four) == [(-10, -10), (-10, 10), (10, -10), (10, 10)]
    assert all(len(s["tubes"]) == 1 for s in four)


def test_the_studs_below_a_jumper_go_half_a_pitch_from_its_own_stud():
    """A 1 x 2 jumper plate has one stud, in its middle; the two studs of the plate below go at its ends."""
    jumper = boolean("difference", [box(-20, 20, 0, 8, -10, 10), box(-16, 16, 2, 9, -6, 6)])
    spots = walls.stud_spots(jumper, [stud()], MM)
    assert sorted(s["c"][0] for s in spots) == [-10.0, 10.0]


def test_a_part_with_something_sticking_out_keeps_to_its_studs_grid():
    nubbed = boolean("union", [brick_1x1(), box(9, 13, 10, 14, -2, 2)])        # 23 across: no whole number of studs
    assert [s["c"].tolist() for s in walls.stud_spots(nubbed, [stud()], MM)] == [[0.0, 24.0, 0.0]]


def test_a_beams_upright_pin_holes_get_no_spot_of_the_walls():
    """A Technic beam 3 (18 x 58 with its beveled ends, no studs or tubes) with a pin hole through it at each stud: a
    stud below goes into a hole or not at all, and the holes have their own number. The grid, from the beam's middle,
    puts the places on the holes' axes; from its edge it was 1 LDU off, and each hole's mouth was cut lopsided."""
    holes = [h for z in (-20.0, 0.0, 20.0)        # each with a wider mouth at both ends, as LDraw's pin holes have
             for h in (upright(6, -11, 11, z=z), upright(7.5, -11, -8, z=z), upright(7.5, 8, 11, z=z))]
    beam = boolean("difference", [box(-9, 9, -10, 10, -29, 29), *holes])
    stored = [{"kind": "round", "c": [0.0, -10.0, z], "a": [0.0, 1.0, 0.0]} for z in (-20.0, 0.0, 20.0)]
    assert walls.stud_spots(beam, stored, MM) == []
    assert walls._grid_offset(stored, *(beam.bounds / MM)) == (0.0, -20.0)
    assert walls.ease_walls(beam, stored, MM, 0.2)[1] == 0


@pytest.mark.parametrize("hangs", [1.6, 2.0])
def test_a_plate_with_a_clip_hanging_below_it_has_its_stud_place_at_its_own_underside(hangs):
    """A 1 x 1 plate (8 tall) with a clip at its front reaching ``hangs`` below it (4081b, 6019, 63868): the stud
    below goes in from the plate's rim, not from the clip's bottom, and counts once."""
    plate = boolean("difference", [box(-10, 10, 0, 8, -10, 10), box(-6, 6, 4, 9, -6, 6)])
    clipped = boolean("union", [plate, box(-2, 2, 2, 8 + hangs, -24, -10)])
    spots = walls.stud_spots(clipped, [stud()], MM)
    assert [s["c"].tolist() for s in spots] == [[0.0, 8.0, 0.0]] and spots[0]["top"] == 4.0
    assert walls.ease_walls(clipped, [stud()], MM, 0.2)[1] == 1


def test_no_stud_goes_where_the_underside_is_solid():
    assert walls.stud_spots(box(-10, 10, 0, 24, -10, 10), [stud()], MM) == []


@pytest.mark.parametrize("tol", [0.2, -0.2, 0.3])
def test_the_walls_round_a_stud_move_back_by_half_the_clearance_or_in_below_zero(tol):
    part, n = walls.ease_walls(brick_1x1(), [stud()], MM, tol)
    assert n == 1 and part.is_watertight
    for d in ([1, 0, 0], [0, 0, 1], [-1, 0, 0], [0, 0, -1]):
        assert reach(part, [0, 21, 0], d) == pytest.approx(6 + tol / 2, abs=0.01)
    assert reach(part, [0, 21, 0], [1, 0, 1]) == pytest.approx(6 * np.sqrt(2), abs=0.05)   # the corner stays


def test_the_tube_keeps_its_own_clearance_and_only_the_walls_move():
    tube = {"kind": "tube", "c": [0.0, 4.0, 0.0], "a": [0.0, -1.0, 0.0], "r": 8.0, "len": 20.0}
    specs = [stud(x, z) for x in (-10, 10) for z in (-10, 10)] + [tube]
    for tol in (0.3, -0.3):
        part, n = walls.ease_walls(brick_2x2(), specs, MM, tol)
        assert n == 4 and part.is_watertight and len(part.split()) == 1
        assert reach(part, [10, 21, 10], [1, 0, 0]) == pytest.approx(6 + tol / 2, abs=0.01)
        assert reach(part, [0, 21, 0], [1, 0, 0]) == pytest.approx(6.0, abs=0.01)      # the tube's bore
        assert reach(part, [10, 21, 10], [-1, 0, -1]) == pytest.approx(np.hypot(10, 10) - 8, abs=0.02)


def test_an_upright_pin_hole_keeps_its_own_number_and_is_no_spot_of_the_walls():
    hole = {"kind": "round", "c": [0.0, 24.0, 0.0], "a": [0.0, -1.0, 0.0], "x": [1.0, 0, 0], "z": [0, 0, 1.0]}
    assert len(walls.stud_spots(brick_1x1(), [stud()], MM)) == 1
    assert walls.stud_spots(brick_1x1(), [stud(), hole], MM) == []
    across = dict(hole, a=[1.0, 0.0, 0.0])                   # a hole on its side is no place a stud goes in
    assert len(walls.stud_spots(brick_1x1(), [stud(), across], MM)) == 1


def test_the_walls_take_the_tubes_number_unless_given_their_own():
    """A square 1 x 1 has no tube: its walls alone hold the stud, so they fit like the tubes of the rest."""
    part = brick_1x1()
    vol = {}
    for name, own in (("tol", None), ("tubes", {"tubes": 0.3}), ("walls", {"tubes": 0.3, "walls": 0.2}),
                      ("drawn", {"walls": 0.0})):
        cut, done = fits.cut_clearance(part.copy(), "x", [], MM, 0.2, OVERRIDES, joint_mm=own)
        assert done["walls"] == (0 if name == "drawn" else 1) and cut.is_watertight
        vol[name] = cut.volume
    assert vol["drawn"] == pytest.approx(part.volume)
    assert vol["tubes"] < vol["tol"] < part.volume and vol["walls"] == pytest.approx(vol["tol"])


def blade_in_block() -> tuple[trimesh.Trimesh, dict]:
    """A bar (radius 4) standing 30 out of a block it is held in for 10: its spec runs its whole 40."""
    part = boolean("union", [box(-10, 10, 30, 50, -10, 10), upright(4.0, 0, 40)])
    return part, {"kind": "bar", "c": [0.0, 20.0, 0.0], "a": [0.0, 1.0, 0.0], "x": [1.0, 0, 0], "r": 4.0, "len": 40.0}


@pytest.mark.parametrize("tol", [0.1, -0.1])
def test_a_bar_is_made_thinner_where_it_stands_free_and_left_alone_where_it_is_held(tol):
    part, spec = blade_in_block()
    lo, hi = joints.free_span(part, spec, MM)
    assert lo == pytest.approx(-20, abs=0.6) and hi == pytest.approx(10, abs=0.6)
    out, n = joints.ease_bars(part, [spec], MM, tol)
    assert n == 1 and out.is_watertight and len(out.split()) == 1
    for y in (2, 15, 27):
        assert reach(out, [0, y, -20], [0, 0, 1]) == pytest.approx(20 - (4 - tol), abs=0.01)
    assert out.bounds[1][1] == pytest.approx(50) and reach(out, [0, 45, -20], [0, 0, 1]) == pytest.approx(10)


def test_a_cylinder_of_a_bars_size_that_is_a_bore_or_is_held_all_along_is_no_bar():
    bore = boolean("difference", [box(-10, 10, 0, 20, -10, 10), upright(4.0, -1, 21)])
    spec = {"kind": "bar", "c": [0.0, 10.0, 0.0], "a": [0.0, 1.0, 0.0], "r": 4.0, "len": 20.0}
    assert joints.free_span(bore, spec, MM) is None
    assert joints.free_span(box(-10, 10, 0, 20, -10, 10), spec, MM) is None
    assert joints.ease_bars(bore, [spec], MM, 0.1)[1] == 0


def test_a_hollow_studs_bore_is_followed_as_far_as_it_runs_and_widened():
    hilt = boolean("difference", [upright(8.0, 0, 30), upright(4.0, -1, 20)])         # a bore 20 deep from the top
    spec = {"kind": "barhole", "c": [0.0, 2.0, 0.0], "a": [0.0, 1.0, 0.0], "x": [1.0, 0, 0], "r": 4.0, "len": 4.0}
    bore = joints.followed_bore(hilt, spec, MM)
    assert bore is not None and bore["kind"] == "clip"
    assert bore["len"] == pytest.approx(20, abs=0.6) and bore["c"][1] == pytest.approx(10, abs=0.3)
    assert joints.followed_bore(upright(8.0, 0, 30), spec, MM) is None                  # a stud filled in
    out, done = fits.cut_clearance(hilt.copy(), "x", [spec], MM, 0.2, OVERRIDES)
    assert done["barholes"] == 1
    for y in (2, 10, 18):
        assert reach(out, [0, y, 0], [1, 0, 0]) == pytest.approx(4.2, abs=0.01)
    _, done = fits.cut_clearance(hilt.copy(), "x", [spec], MM, 0.2, OVERRIDES, joint_mm={"barhole": 0.0})
    assert done["barholes"] == 0


def test_a_hands_grip_is_widened_by_its_own_number():
    a = np.array([0.0, 0.968148, 0.25038])
    a /= np.linalg.norm(a)
    hand = trimesh.creation.cylinder(radius=7.0, height=12, sections=128)
    bore = trimesh.creation.cylinder(radius=4.0, height=14, sections=128)
    hand = boolean("difference", [hand, bore])
    hand.apply_transform(trimesh.geometry.align_vectors([0, 0, 1], a))
    overrides = dict(OVERRIDES, grips={"h": [{"center": [0, 0, 0], "a": a.tolist(), "r": 4.0, "len": 12.0}]})
    out, done = fits.cut_clearance(hand.copy(), "h", [], MM, 0.2, overrides, joint_mm={"grip": 0.15})
    assert done["grips"] == 1
    side = np.cross(a, [1.0, 0, 0])
    assert reach(out, [0, 0, 0], side) == pytest.approx(4.15, abs=0.01)


# What a stud of the brick below goes into: a tube (right under the part's own stud on a round plate, stud4; between
# the studs on a 2 x 2, when a brick sits half a stud off) or an antistud (a round brick or tile: the bore alone,
# stud4od). It takes the tube holes' share, which is the tubes' unless they have a number of their own.

def round_plate() -> trimesh.Trimesh:
    """A round 1 x 1 plate: a top, a tube (8 round, its bore 6) and a rim round it, open below."""
    top = upright(10.0, 0, 3)
    tube = boolean("difference", [upright(8.0, 2.5, 8), upright(6.0, 2.9, 9)])
    rim = boolean("difference", [upright(10.0, 2.5, 8), upright(9.0, 2.9, 9)])
    return boolean("union", [top, tube, rim])


def tube_at(x: float = 0.0) -> list[dict]:
    return [{"kind": "tube", "c": [0.0, 3.0, 0.0], "a": [0.0, -1.0, 0.0], "x": [1.0, 0, 0], "r": 8.0, "len": 5.0},
            stud(x)]


@pytest.mark.parametrize("tol", [0.2, -0.2])
def test_a_tube_right_under_the_parts_own_stud_has_its_bore_eased_too(tol):
    out, done = fits.cut_clearance(round_plate(), "p", tube_at(), MM, tol, OVERRIDES)
    assert done["tubes"] == done["tubeholes"] == 1 and out.is_watertight and len(out.split()) == 1
    assert reach(out, [0, 6, 0], [1, 0, 0]) == pytest.approx(6 + tol / 2, abs=0.01)       # the bore
    assert reach(out, [0, 6, 0], [0, 0, 1]) == pytest.approx(6 + tol / 2, abs=0.01)


@pytest.mark.parametrize("own,bore", [(None, 6.1), ({"tubehole": 0.3}, 6.15), ({"tubehole": 0.0}, 6.0),
                                      ({"tubes": 0.0}, 6.0), ({"tubes": 0.0, "tubehole": -0.2}, 5.9)])
def test_a_tube_between_studs_has_its_bore_eased_by_the_tube_holes_number(own, bore):
    out, done = fits.cut_clearance(round_plate(), "p", tube_at(10.0), MM, 0.2, OVERRIDES, joint_mm=own)
    assert out.is_watertight and done["tubeholes"] == (0 if bore == 6.0 else 1)
    assert reach(out, [0, 6, 0], [1, 0, 0]) == pytest.approx(bore, abs=0.01)
    outside = 8 - (own or {}).get("tubes", 0.2) / 2                                         # its outside: the tubes'
    assert reach(out, [8.5, 6, 0], [-1, 0, 0]) == pytest.approx(8.5 - outside, abs=0.01)


def test_a_tube_with_an_axle_hole_through_it_keeps_its_bore():
    """A round 2 x 2 brick's middle has an axle hole: a stud has no room in it, so the hole keeps its own number."""
    cross = boolean("union", [box(-6, 6, 2.5, 9, -2, 2), box(-2, 2, 2.5, 9, -6, 6)])
    tube = boolean("difference", [upright(8.0, 2.5, 8), cross])
    part = boolean("union", [upright(10.0, 0, 3), tube, boolean("difference", [upright(10.0, 2.5, 8), upright(9.0, 2.9, 9)])])
    out, done = fits.cut_clearance(part, "p", tube_at(10.0), MM, 0.2, OVERRIDES)
    assert done["tubeholes"] == 0 and out.volume == pytest.approx(part.volume, rel=0.02)


@pytest.mark.parametrize("tubes,radius", [(None, 6.1), (-0.2, 5.9), (0.0, 6.0)])
def test_an_antistud_takes_the_tubes_number(tubes, radius):
    brick = boolean("difference", [upright(10.0, 0, 24), upright(6.0, 20, 25)])
    spec = {"kind": "antistud", "c": [0.0, 20.0, 0.0], "a": [0.0, -1.0, 0.0], "x": [1.0, 0, 0], "r": 6.0, "len": 4.0}
    joints = None if tubes is None else {"tubes": tubes}
    out, done = fits.cut_clearance(brick, "b", [spec], MM, 0.2, OVERRIDES, joint_mm=joints)
    assert out.is_watertight and done["tubeholes"] == (0 if tubes == 0 else 1)
    for y in (21, 23.5):
        assert reach(out, [0, y, 0], [1, 0, 0]) == pytest.approx(radius, abs=0.01)
    assert reach(out, [0, 19.5, 0], [0, -1, 0]) == pytest.approx(19.5, abs=0.01)          # nothing cut above it


def _wheel_pin_plate(mm):
    """A block with a wheel pin standing out of its side along +x, as LDraw draws one (``wpin.dat``): a shaft 4 LDU
    round and 11 long, split down its middle by a slot 1.33 wide, with a lip 4.33 round and 1 long at its tip."""
    shaft = trimesh.creation.cylinder(radius=4 * mm, height=11 * mm, sections=96)
    shaft.apply_translation((0, 0, 5.5 * mm))
    lip = trimesh.creation.cylinder(radius=4.33 * mm, height=1 * mm, sections=96)
    lip.apply_translation((0, 0, 11.5 * mm))
    pin = trimesh.boolean.union([shaft, lip], engine="manifold")
    slot = trimesh.creation.box((1.33 * mm, 20 * mm, 8 * mm))
    slot.apply_translation((0, 0, 8.4 * mm))
    pin = trimesh.boolean.difference([pin, slot], engine="manifold")
    pin.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, (0, 1, 0)))   # z to +x
    block = trimesh.creation.box((20 * mm, 16 * mm, 16 * mm))
    block.apply_translation((-10 * mm + 0.5 * mm, 0, 0))
    part = trimesh.boolean.union([block, pin], engine="manifold")
    # base at x=0, a pointing back into the block: the shaft runs along -a
    spec = {"kind": "wheelpin", "c": [0.0, 0.0, 0.0], "a": [-1.0, 0.0, 0.0], "x": [0.0, 0.0, 1.0], "r": 4.0, "len": 11.0}
    return part, spec


def _radius_at(mesh, x):
    v = mesh.section(plane_origin=(x, 0, 0), plane_normal=(1, 0, 0)).vertices
    return float(np.linalg.norm(v[:, 1:], axis=1).max())


@pytest.mark.parametrize("mm", [0.4, 0.8])
def test_a_wheel_pins_shaft_is_thinned_and_its_lip_left_so_a_wheel_snaps_on_and_turns(mm):
    """LDraw draws a wheel pin's shaft as wide as the wheel's bore. Its shaft is thinned by the whole number all round
    from where it leaves the part to its lip; the lip, which holds the wheel on, and the part stay as they were."""
    from cxscale.library import joints

    part, spec = _wheel_pin_plate(mm)
    out, n = joints.ease_wheel_pins(part, [spec], mm, 0.2)
    assert n == 1 and out.is_watertight
    for x in (2, 5, 9, 10.5):
        assert _radius_at(out, x * mm) == pytest.approx(4 * mm - 0.2, abs=0.01)
    assert _radius_at(out, 11.5 * mm) == pytest.approx(4.33 * mm, abs=0.01)     # the lip
    assert out.bounds[0][0] == pytest.approx(part.bounds[0][0]) and _radius_at(out, -1 * mm) > 7 * mm


def test_a_wheel_pin_is_left_as_drawn_at_zero_or_below_or_where_there_is_none():
    """Below zero the pin would have to grow, which closes the slot it flexes by: it is left. And a wheel pin's place
    with no free pin there (buried in a part) is left too."""
    from cxscale.library import joints

    part, spec = _wheel_pin_plate(0.8)
    for tol in (0.0, -0.1):
        out, n = joints.ease_wheel_pins(part, [spec], 0.8, tol)
        assert n == 0 and out is part
    buried = {**spec, "c": [-12.0, 0.0, 0.0]}       # a base 12 LDU back in the block: its "shaft" is all block
    assert joints.ease_wheel_pins(part, [buried], 0.8, 0.2)[1] == 0


def test_a_wheel_pin_primitive_is_found_with_its_shaft():
    """``wpin.dat`` is a wheel pin; its spec has the shaft's radius and length, from its base along -a to the lip."""
    from cxscale.library.geometry import hole_axes
    from cxscale.library.ldraw import fit_kind

    assert fit_kind("wpin.dat") == "wheelpin" and fit_kind("p\\wpin2.dat") is None
    m = np.eye(4)
    m[:3, 3] = (22, 5, 0)
    m[:3, :3] = [[0, -1, 0], [1, 0, 0], [0, 0, 1]]       # its Y along -x: the shaft runs out along +x
    (spec,) = hole_axes([("wheelpin", m)])
    assert spec["kind"] == "wheelpin" and spec["r"] == 4.0 and spec["len"] == 11.0
    assert np.allclose(spec["c"], (22, 5, 0)) and np.allclose(spec["a"], (-1, 0, 0))
