"""What of a part would print in mid-air (``library.overhang``)."""

import numpy as np
import pytest
import trimesh

from cxscale.library import orient
from cxscale.library.overhang import Hanging, hanging


def box(lo, hi):
    return trimesh.creation.box(bounds=[lo, hi])


def joined(*parts):
    return trimesh.boolean.union(list(parts), engine="manifold")


def cut(a, *tools):
    return trimesh.boolean.difference([a, *tools], engine="manifold")


def test_a_brick_and_its_ceiling_print_without_support():
    brick = cut(box((0, 0, 0), (50, 25, 30)), box((5, 5, -1), (45, 20, 25)))
    assert hanging(brick) == Hanging(0.0, 0.0) and not hanging(brick).needs_support


def test_a_bridge_between_two_pillars_is_not_a_cantilever():
    table = joined(box((0, 0, 0), (5, 10, 20)), box((35, 0, 0), (40, 10, 20)), box((0, 0, 20), (40, 10, 24)))
    assert hanging(table).reach_mm < 0.5 and not hanging(table).needs_support


@pytest.mark.parametrize("out, needs", [(4.0, False), (12.0, True)])
def test_a_ledge_held_at_one_end_is_measured(out, needs):
    h = hanging(joined(box((0, 0, 0), (10, 10, 20)), box((10, 0, 15), (10 + out, 10, 20))))
    assert h.reach_mm == pytest.approx(out, abs=0.7) and h.island_mm2 == 0 and h.needs_support is needs


def test_a_ledge_all_round_a_post_is_held_in_its_middle_only():
    mushroom = joined(box((-5, -5, 0), (5, 5, 20)), box((-15, -15, 20), (15, 15, 25)))
    assert hanging(mushroom).reach_mm > 10 and hanging(mushroom).needs_support


def test_a_tip_that_hangs_lower_than_its_arm_begins_in_mid_air():
    arm = joined(box((0, 0, 0), (10, 10, 20)), box((10, 0, 15), (15, 10, 20)), box((13, 0, 10), (15, 10, 16)))
    h = hanging(arm)
    assert h.island_mm2 == pytest.approx(20, abs=1) and h.needs_support
    cone = trimesh.creation.cone(radius=2, height=6, sections=24)           # one that comes to a point
    cone.apply_transform(trimesh.transformations.rotation_matrix(np.pi, [1, 0, 0]))
    cone.apply_translation((13, 5, 16))
    assert hanging(joined(box((0, 0, 0), (10, 10, 20)), box((10, 2, 15), (15, 8, 20)), cone)).island_mm2 > 0


def test_a_finger_that_climbs_a_few_degrees_droops_all_the_same():
    def wedge(rise):
        pts = [(10, 0, 8), (10, 10, 8), (10, 0, 20), (10, 10, 20), (30, 0, 8 + rise), (30, 10, 8 + rise), (30, 0, 20),
               (30, 10, 20)]
        return joined(box((0, 0, 0), (10.5, 10, 20)), trimesh.convex.convex_hull(np.array(pts, dtype=float)))

    assert hanging(wedge(3)).needs_support                      # 8 degrees: 1.3 mm a layer
    assert not hanging(wedge(11.9)).needs_support               # 31 degrees: the slicer prints it
    pts = [(10, 0, 4), (10, 40, 4), (10, 0, 25), (10, 40, 25), (50, 0, 17), (50, 40, 17), (50, 0, 25), (50, 40, 25)]
    long = joined(box((0, 0, 0), (10.5, 40, 25)), trimesh.convex.convex_hull(np.array(pts, dtype=float)))
    assert hanging(long).needs_support                          # 18 degrees, and 40 mm of it


def test_where_it_stands_does_not_matter_and_what_is_no_solid_is_not_looked_at():
    part = joined(box((0, 0, 0), (10, 10, 20)), box((10, 0, 15), (22, 10, 20)))
    moved = part.copy()
    moved.apply_translation((7, -3, 100))
    assert hanging(moved) == hanging(part)
    assert hanging(trimesh.Trimesh(part.vertices, part.faces[:-1], process=False)) is None
    assert hanging(trimesh.Trimesh()) is None


def test_supports_go_by_what_hangs_and_by_the_area_only_where_that_is_not_known():
    steep = (500.0, 100.0, (20.0, 20.0, 20.0))
    flat = (0.0, 100.0, (20.0, 20.0, 20.0))
    assert orient.needs_support(orient.Stance(*steep), 1.0)
    assert not orient.needs_support(orient.Stance(*steep, Hanging()), 1.0)
    assert orient.needs_support(orient.Stance(*flat, Hanging(1.0, 0.0)), 1.0)
    assert orient.needs_support(orient.Stance(*flat, Hanging(0.0, 6.5)), 1.0)


def inverted_slope(degrees, run=40.0, wide=30.0, foot=5.0):
    """An inverted slope brick standing studs up: a foot ``foot`` long, then its underside climbing out at ``degrees``."""
    top = run * np.tan(np.radians(degrees)) + 4.0
    pts = [(0, 0, 0), (0, wide, 0), (foot, 0, 0), (foot, wide, 0), (foot + run, 0, top - 4.0), (foot + run, wide, top - 4.0),
           (0, 0, top), (0, wide, top), (foot + run, 0, top), (foot + run, wide, top)]
    return trimesh.convex.convex_hull(np.array(pts, dtype=float))


@pytest.mark.parametrize("degrees, needs", [(26.0, True), (15.0, True), (35.0, False), (45.0, False)])
def test_a_shallow_slope_underneath_held_all_along_its_foot_needs_support(degrees, needs):
    h = hanging(inverted_slope(degrees))
    assert h.slope_mm == (pytest.approx(40.0, rel=0.02) if degrees < 30 else 0.0)
    assert h.needs_support is needs


def test_a_short_slope_and_the_top_of_a_hole_across_print_without():
    assert not hanging(inverted_slope(26.0, run=10.0)).needs_support              # a bevel: 10 mm out
    block = box((0, 0, 0), (60, 20, 20))
    hole = trimesh.creation.cylinder(radius=4.0, height=30, sections=64)
    hole.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0]))
    hole.apply_translation((30, 10, 10))
    h = hanging(cut(block, hole))
    assert h.slope_mm < 3 and not h.needs_support
    axle = trimesh.creation.cylinder(radius=2.5, height=100, sections=64)          # an axle lying down
    axle.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [0, 1, 0]))
    assert hanging(axle).slope_mm < 3
