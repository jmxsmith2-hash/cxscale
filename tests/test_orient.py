"""Which way up a part prints: studs up for a brick, a bar lying down, the face that shows on the plate, paint kept."""

import numpy as np
import pytest
import trimesh

from cxscale.library import orient
from cxscale.minifigure.figure import UPRIGHT

DOWN_Z = np.array([0.0, 0.0, -1.0])


def to_ldraw(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """A z-up mesh in LDraw's frame (up is -y)."""
    out = mesh.copy()
    out.apply_transform(np.linalg.inv(UPRIGHT))
    return out


def brick() -> tuple[trimesh.Trimesh, np.ndarray]:
    """A 2 x 4 brick: a slab roof on four walls, open underneath, eight studs on top (z up, then LDraw's frame)."""
    parts = [trimesh.creation.box(bounds=[[0, 0, 9.6 - 1.6], [32, 16, 9.6]])]             # the roof
    parts += [trimesh.creation.box(bounds=b) for b in (
        [[0, 0, 0], [32, 1.6, 8]], [[0, 14.4, 0], [32, 16, 8]], [[0, 0, 0], [1.6, 16, 8]], [[30.4, 0, 0], [32, 16, 8]])]
    for i in range(4):
        for j in range(2):
            stud = trimesh.creation.cylinder(radius=2.4, height=1.8, sections=16)
            stud.apply_translation([4 + 8 * i, 4 + 8 * j, 9.6 + 0.9])
            parts.append(stud)
    studs = np.array([orient.LDRAW_UP] * 8)
    return to_ldraw(trimesh.util.concatenate(parts)), studs


def wedge(width: float) -> trimesh.Trimesh:
    """A slope: 16 long on the bottom, a 12 high lip, a 45 degree slope up to a 4 long top, 24 high at the back
    (z = 0 in LDraw's frame, whose front is -z)."""
    side = [(0, 0), (16, 0), (16, 12), (4, 24), (0, 24)]          # (distance from the back, height)
    pts = [(x, -h, -f) for f, h in side for x in (0.0, width)]
    return trimesh.convex_hull_from_points(np.array(pts)) if hasattr(trimesh, "convex_hull_from_points") \
        else trimesh.convex.convex_hull(np.array(pts))


def stood(mesh: trimesh.Trimesh, rotation: np.ndarray) -> trimesh.Trimesh:
    return orient.oriented(mesh, rotation)


def test_an_ordinary_brick_prints_studs_up():
    mesh, studs = brick()
    got = orient.choose(mesh, studs)
    assert got.label == "studs up"
    assert np.allclose(got.rotation, UPRIGHT[:3, :3])
    top = stood(mesh, got.rotation)
    assert top.bounds[1][2] - top.bounds[0][2] == pytest.approx(11.4, abs=1e-6)


def tile() -> trimesh.Trimesh:
    """A 2 x 2 tile: a slab, hollow underneath."""
    return to_ldraw(trimesh.boolean.difference([trimesh.creation.box(bounds=[[0, 0, 0], [16, 16, 3.2]]),
                                                trimesh.creation.box(bounds=[[1.6, 1.6, -1], [14.4, 14.4, 1.6]])],
                                               engine="manifold"))


def test_a_tile_prints_with_the_face_that_shows_on_the_plate():
    got = orient.choose(tile(), [])
    assert got.label == "upside down" and got.rotation @ np.array([0.0, -1.0, 0.0]) == pytest.approx(DOWN_Z)


def test_a_slope_without_studs_does_not_print_hanging_over():
    mesh = wedge(40.0)
    rot = orient.best_rotation(mesh, [])
    sloped = mesh.face_normals @ (np.array([0.0, -1.0, -1.0]) / np.sqrt(2)) > 0.99
    assert ((mesh.face_normals[sloped] @ rot.T)[:, 2] > -1e-6).all()
    flat = stood(mesh, rot)
    assert flat.bounds[0].tolist() == [0.0, 0.0, 0.0]


def test_a_part_with_studs_stands_on_them_up_whatever_hangs():
    """A panel: its studs stick out on an arm that needs support, and it prints studs up all the same."""
    parts = [trimesh.creation.box(bounds=b) for b in ([[0, 0, 0], [16, 1.6, 19]], [[0, 0, 17.4], [16, 8, 19]])]
    for x in (4, 12):
        stud = trimesh.creation.cylinder(radius=2.4, height=1.8, sections=16)
        stud.apply_translation([x, 4, 19.9])
        parts.append(stud)
    got = orient.choose(to_ldraw(trimesh.util.concatenate(parts)), [orient.LDRAW_UP] * 2)
    assert got.label == "studs up"


def bar(long: float = 32.0, r: float = 1.6) -> trimesh.Trimesh:
    return to_ldraw(trimesh.creation.cylinder(radius=r, height=long, sections=32))


def test_a_bar_lies_down_so_that_it_does_not_snap_between_its_layers():
    got = orient.choose(bar(), [], mm=0.4)
    assert got.label == "lying down" and got.stance.size[2] == pytest.approx(3.2, abs=0.05)
    assert orient.choose(bar(8.0, 4.0), [], mm=0.4).label != "lying down"        # as long as it is wide: not a bar
    wide = orient.choose(bar(32.0, 8.0), [], mm=0.4)                               # thicker than any bar
    assert wide.label != "lying down"


def test_a_round_bar_lying_down_gets_a_brim():
    got = orient.choose(bar(), [], mm=0.4)
    assert orient.needs_brim(got.stance)
    assert not orient.needs_brim(orient.stance(trimesh.creation.box(extents=[40, 8, 8]), np.eye(3)))     # flat underneath


def test_holes_stand_up_round_rather_than_lie_oval():
    beam = trimesh.creation.box(extents=[8, 8, 40])            # drawn standing on its end, its holes across
    holes = [{"kind": "round", "a": [0, 0, s], "c": [0, 20 * k, 10 * s]} for k in range(-2, 3) for s in (1, -1)]
    got = orient.choose(to_ldraw(beam), None, holes, 0.4)
    assert abs((got.rotation @ np.array([0.0, 0.0, 1.0]))[2]) == pytest.approx(1.0)
    assert len(orient._fit_axes(holes)) == 5                    # (both ends of a hole are one)


def test_a_wheel_does_not_stand_on_its_tread():
    wheel = trimesh.creation.cylinder(radius=20, height=10, sections=64)          # its axle along z in LDraw's frame
    got = orient.choose(wheel, [], [{"kind": "axle", "a": [0, 0, 1], "c": [0, 0, 0]}], 0.4)
    assert abs((got.rotation @ np.array([0.0, 0.0, 1.0]))[2]) == pytest.approx(1.0)


def test_a_printed_face_does_not_lie_on_supports():
    mesh = trimesh.creation.box(extents=[20, 20, 6])
    front = [int(i) for i in np.flatnonzero(mesh.face_normals[:, 2] < -0.5)]
    got = orient.choose(mesh, [], painted=front)
    assert abs((got.rotation @ np.array([0.0, 0.0, 1.0]))[2]) == pytest.approx(1.0)      # on the plate or on top, not across


def test_the_same_part_always_comes_out_the_same_way():
    mesh, studs = brick()
    a, b = orient.choose(mesh, studs), orient.choose(mesh.copy(), studs)
    assert np.array_equal(a.rotation, b.rotation) and a.score == b.score


def test_a_cube_prints_with_its_top_on_the_plate():
    cube = to_ldraw(trimesh.creation.box(extents=[10, 10, 10]))
    assert orient.choose(cube, []).label == "upside down"               # (its smoothest face is the one on top of the model)


def test_studs_are_read_from_where_the_part_places_them(tmp_path):
    from .helpers import make_library
    lib = make_library(tmp_path / "ld")
    got = orient.stud_axes_of(lib, "cube")                       # one stud primitive, as LDraw places it
    assert got.shape == (1, 3) and np.allclose(got[0], orient.LDRAW_UP)
    assert orient.stud_axes_of(None, "cube").shape == (1, 3)


def test_the_turned_part_keeps_its_faces_in_order_so_paint_still_fits():
    mesh = wedge(40.0)
    painted = [int(i) for i in np.flatnonzero(mesh.face_normals[:, 2] < -0.5)]        # the front faces
    rot = orient.best_rotation(mesh, [])
    flat = stood(mesh, rot)
    assert len(flat.faces) == len(mesh.faces)
    assert np.array_equal(flat.faces, mesh.faces)
    assert np.allclose(flat.face_normals[painted], (mesh.face_normals[painted] @ rot.T), atol=1e-9)
    assert len(painted) > 0


def test_an_inverted_slope_needs_supports_and_a_plain_brick_does_not():
    # a 60 long, 20 deep block whose underside slopes up 20 over 50 (22 degrees from flat), standing on a 10 x 20 foot
    pts = [(0, 0, 0), (10, 0, 0), (0, 20, 0), (10, 20, 0), (0, 0, 20), (60, 0, 20), (0, 20, 20), (60, 20, 20)]
    inverted = trimesh.convex.convex_hull(np.array(pts, dtype=float))
    st = orient.stance(inverted, np.eye(3))
    assert st.support_mm2 == pytest.approx(20 * np.hypot(50, 20), rel=1e-3) and orient.needs_support(st, 1.0)
    plain = orient.stance(trimesh.creation.box(extents=[32, 16, 9.6]), np.eye(3))
    assert plain.support_mm2 == 0 and not orient.needs_support(plain, 1.0)
    mesh, studs = brick()                                   # its ceiling is flat: bridged, not supported
    o = orient.choose(mesh, studs)
    assert o.support_mm2 == 0 and not orient.needs_support(o.stance, 1.0)


def test_a_ball_needs_supports_whichever_way_up():
    ball = trimesh.creation.icosphere(subdivisions=3, radius=10)
    o = orient.choose(ball, None)
    assert orient.needs_support(o.stance, 1.0)
    assert not orient.needs_support(o.stance, 10.0)          # the same area at 10x is a speck (it grows with scale^2)


def test_a_tall_thin_pin_gets_a_brim_and_a_brick_does_not():
    pin = trimesh.creation.cylinder(radius=4, height=32, sections=32)
    assert orient.needs_brim(orient.stance(pin, np.eye(3)))
    lying = orient.stance(pin, trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0])[:3, :3])
    assert not orient.needs_brim(lying) or lying.contact_mm2 < 1      # on its side it rests on a line
    assert not orient.needs_brim(orient.stance(trimesh.creation.box(extents=[32, 16, 9.6]), np.eye(3)))
    assert not orient.needs_brim(orient.stance(trimesh.creation.box(extents=[16, 16, 30]), np.eye(3)))
