"""The arm's shoulder pin, made so that it can be pushed into a printed torso (``minifigure.knob``)."""

import numpy as np
import pytest
import trimesh

from cxscale.core.scale import mm_per_ldu
from cxscale.library.geometry import manifold
from cxscale.minifigure import knob


def turned(points, mm):
    """(radius, x) points in LDU turned around x."""
    return knob._along_x(knob._revolved(points, mm), False)


def arm(mm, barb=5.5, left=False):
    """An arm like LDraw's: a block, and a pin of 5 round with a barb and a bore of 2."""
    pin = turned([(0, -0.5), (5, -0.5), (5, 2), (barb, 3.5), (barb, 5), (4, 7), (0, 7)], mm)
    bore = turned([(0, -3), (2, -3), (2, 8), (0, 8)], mm)
    block = trimesh.creation.box(bounds=np.array([(-10, -6, -6), (0, 20, 6)], float) * mm)
    made = (manifold(block) + pin) - bore
    if left:
        made = made.mirror((1.0, 0.0, 0.0))
    box = made.bounding_box()
    corner = np.array(box[:3])
    got = made.translate(tuple(-corner)).to_mesh()
    return trimesh.Trimesh(got.vert_properties, got.tri_verts, process=False), corner


def wall(mm, gap, left=False):
    """The torso's wall, 2 thick, with the pin's hole."""
    plate = trimesh.creation.box(bounds=np.array([(0.001, -12, -12), (2, 12, 12)], float) * mm)
    made = manifold(plate) - turned([(0, -1), (5 + gap / mm, -1), (5 + gap / mm, 3), (0, 3)], mm)
    return made.mirror((1.0, 0.0, 0.0)) if left else made


def bite(mesh, corner, mm, gap, left=False):
    """The deepest the pin reaches past the hole's edge on its way out."""
    solid, worst = manifold(mesh).translate(tuple(corner)), 0.0
    for d in np.arange(0, 8, 0.25) * mm:
        both = solid.translate((d if left else -d, 0.0, 0.0)) ^ wall(mm, gap, left)
        if both.volume() > 1e-4:
            v = both.to_mesh().vert_properties
            x = np.abs(v[:, 0])
            pin = (x > 0.02) & (np.hypot(v[:, 1], v[:, 2]) < 7 * mm)
            if pin.any():
                worst = max(worst, float(np.hypot(v[pin, 1], v[pin, 2]).max()) - (5 * mm + gap))
    return worst


@pytest.mark.parametrize("left", [False, True])
@pytest.mark.parametrize("scale, gap", [(1.0, 0.2), (3.24, 0.2), (3.24, 0.3), (6.0, 0.1)])
def test_the_barb_goes_through_the_hole_with_a_tenth_to_spring_back(scale, gap, left):
    mm = mm_per_ldu(scale)
    mesh, corner = arm(mm, left=left)
    made = knob.printable(mesh, corner, mm, gap, left)
    assert made is not None and made.is_watertight and made.body_count == 1
    assert bite(made, corner, mm, gap, left) <= knob.SNAP_MM + 0.01
    if scale > 3:
        assert bite(mesh, corner, mm, gap, left) > 0.3                  # as LDraw draws it
        assert bite(made, corner, mm, gap, left) > 0.05                 # and it still holds
    assert np.allclose(made.bounds[0 if left else 1][0], mesh.bounds[0 if left else 1][0], atol=0.01)


def test_the_rest_of_the_arm_is_left_alone_and_the_pin_is_in_fingers():
    mm = mm_per_ldu(3.24)
    mesh, corner = arm(mm)
    made = manifold(knob.printable(mesh, corner, mm, 0.2, False)).translate(tuple(corner))
    was = manifold(mesh).translate(tuple(corner))
    body = manifold(trimesh.creation.box(bounds=np.array([(-30, -30, -30), (0.3, 30, 30)], float) * mm))
    assert (made ^ body).volume() == pytest.approx((was ^ body).volume(), rel=1e-4)
    assert len(made.rotate((0.0, -90.0, 0.0)).slice(3.0 * mm).decompose()) == 4     # (LDraw's has a quarter left out: three)


def test_another_kind_of_arm_is_left_as_it_is():
    mm = mm_per_ldu(3.24)
    plain, corner = arm(mm, barb=5.0)
    assert knob.printable(plain, corner, mm, 0.2, False) is None
    assert knob.printable(*arm(mm), mm, 0.2, True) is None              # its pin is on the other side
    mesh, corner = arm(mm)
    assert knob.printable(trimesh.Trimesh(mesh.vertices, mesh.faces[:-1], process=False), corner, mm, 0.2, False) is None
    assert knob.barb_radius(0.4, 0.3) == knob.BARB_R                    # never more than LDraw draws
