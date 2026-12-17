"""Arms and hands without flats (``library.smooth``): the outside comes out round, what fits stays exact."""

import math

import manifold3d
import numpy as np
import pytest
import trimesh

from cxscale.library import smooth
from cxscale.library.geometry import manifold, mesh_of

MM = 1.296          # a LDU at 3.24x
M = manifold3d.Manifold


def drawn_arm() -> M:
    """A right arm as LDraw draws it: the upper arm in flats, the forearm in sixteen, the hole, a pin with its bore."""
    upper = M.hull_points(smooth._upper_arm()).trim_by_plane((-1.0, 0.0, 0.0), 0.0)
    down, end = smooth.DOWN, smooth.SLEEVE
    forearm = M.cylinder(25.0, smooth.FOREARM_R, smooth.FOREARM_R, 16)
    a = down
    u = np.array([1.0, 0.0, 0.0])
    forearm = forearm.transform(np.column_stack([u, np.cross(a, u), a, end - 25 * a]))
    on, normal = smooth._mitre()
    forearm = forearm.trim_by_plane(tuple(normal), float(on @ normal) - 0.6).trim_by_plane((-1.0, 0.0, 0.0), 0.0)
    arm = (upper + forearm) - smooth._cylinder(smooth.HOLE_R, end - 15 * down, end + down)
    pin = smooth._cylinder(5.0, np.zeros(3), np.array([7.0, 0.0, 0.0]))
    return (arm + pin) - smooth._cylinder(2.0, np.array([-3.0, 0.0, 0.0]), np.array([8.0, 0.0, 0.0]))


def drawn_hand() -> M:
    """A hand as LDraw draws it: an eight sided cuff, a grip of half a tube and two fingers, the post."""
    a = smooth.GRIP_ALONG / np.linalg.norm(smooth.GRIP_ALONG)
    long = float(np.linalg.norm(smooth.GRIP_ALONG))
    wrist = -smooth.GRIP_OPEN
    x = np.array([1.0, 0.0, 0.0])
    frame = np.column_stack([x, a, wrist, smooth.GRIP])
    tube = smooth._cylinder(6.0, smooth.GRIP, smooth.GRIP + smooth.GRIP_ALONG)
    half = tube ^ M.cube((14.0, long, 7.0)).translate((-7.0, 0.0, 0.0)).transform(frame)
    fingers = M()
    for side in (-1.0, 1.0):
        lo, hi = sorted((3.5 * side, 6.0 * side))
        pts = [(px, t, -reach) for px in (lo, hi) for t, reach in ((0.0, 0.4), (long, 4.4))]
        pts += [(px, t, 0.0) for px in (lo, hi) for t in (0.0, long)]
        fingers += M.hull_points(np.array(pts)).transform(frame)
    grip = (half + fingers) - smooth._cylinder(4.0, smooth.GRIP - a, smooth.GRIP + smooth.GRIP_ALONG + a)
    cuff = M.cylinder(5.0, 3.0, 3.0, 8).translate((0.0, 0.0, -5.0)).rotate((0.0, 0.0, 22.5))
    cuff = cuff.trim_by_plane((0.0, 0.9681, -0.2522), -2.5)
    post = M.cylinder(13.0, 2.5, 2.5, 16)
    return grip + cuff + post


def in_mm(solid: M) -> trimesh.Trimesh:
    return mesh_of(solid.scale((MM,) * 3))


def spread(mesh: trimesh.Trimesh, at: np.ndarray, axis: np.ndarray, centre: np.ndarray, outside: float,
           off_face: float = -1.0, above: float = -99.0) -> np.ndarray:
    """The radii (LDU) round ``centre`` of the outline more than ``outside`` from it, cut across ``axis`` at ``at``
    (and at least ``off_face`` from x = 0, and above ``above`` in y)."""
    cut = mesh.section(plane_origin=at * MM, plane_normal=axis)
    p = cut.vertices / MM
    r = p - centre
    r = np.linalg.norm(r - np.outer(r @ axis, axis), axis=1)
    return r[(r > outside) & (np.abs(p[:, 0]) >= off_face) & (p[:, 1] > above)]


def test_only_arms_and_hands():
    assert smooth.wanted("Minifig Arm Left") and smooth.wanted("Minifig Hand") and smooth.wanted("~Minifigure, Arm Right")
    assert not any(smooth.wanted(n) for n in ("Minifig Hand Truck", "Minifig Torso", "Arm Piece", "Minifig Armour Plate"))


@pytest.mark.parametrize("left", [False, True])
def test_an_arm_comes_out_round_and_keeps_what_fits(left):
    arm = drawn_arm()
    if left:
        arm = arm.mirror((1.0, 0.0, 0.0))
    made = smooth.smoothed(in_mm(arm), MM)
    assert made is not None and made.is_watertight
    v = made.vertices / MM * ([-1.0, 1.0, 1.0] if left else 1.0)        # (seen as the right arm)
    flip = np.array([-1.0, 1.0, 1.0]) if left else np.ones(3)
    # nothing comes past the side against the torso but the pin
    assert v[np.hypot(v[:, 1], v[:, 2]) > 5.05][:, 0].max() <= 1e-4
    # the forearm is round (but where it lies flat against the torso): the sixteen flats it was made of are 0.1 out
    middle = smooth.SLEEVE - 6 * smooth.DOWN
    r = spread(made, middle * flip, smooth.DOWN * flip, middle * flip, 3.0, off_face=3.0)
    assert r.max() - r.min() < 0.06
    # the hand's hole is exact, all the way down
    for deep in (1.0, 7.0, 14.0):
        at = smooth.SLEEVE - deep * smooth.DOWN
        hole = spread(made, at * flip, smooth.DOWN * flip, at * flip, 0.0)
        hole = hole[hole < 3.0]
        assert len(hole) and hole == pytest.approx(smooth.HOLE_R, abs=0.01)
    # the pin is the part's own
    pin = manifold(made) ^ smooth._cylinder(6.0, np.array([0.2, 0.0, 0.0]) * flip, np.array([9.0, 0.0, 0.0]) * flip).scale((MM,) * 3)
    assert pin.volume() == pytest.approx(math.pi * (25 - 4) * 6.8 * MM ** 3, rel=0.01)
    assert made.volume == pytest.approx(arm.volume() * MM ** 3, rel=smooth.APART)


def test_a_hand_comes_out_round_and_keeps_its_grip_and_post():
    hand = drawn_hand()
    made = smooth.smoothed(in_mm(hand), MM)
    assert made is not None and made.is_watertight
    v = made.vertices / MM
    # the cuff is round (its eight flats were 0.23 in; the one under it stays), and ends flat where the post starts
    r = spread(made, np.array([0.0, 0.0, -1.0]), np.array([0.0, 0.0, 1.0]), np.zeros(3), 2.55, above=-2.0)
    assert r.max() - r.min() < 0.06 and r.max() < 3.02
    assert v[np.hypot(v[:, 0], v[:, 1]) > 2.6][:, 2].max() <= 1e-4
    # the post and the grip's bore are exact
    post = spread(made, np.array([0.0, 0.0, 6.0]), np.array([0.0, 0.0, 1.0]), np.zeros(3), 0.0)
    assert post == pytest.approx(smooth.POST_R, abs=0.01)
    a = smooth.GRIP_ALONG / np.linalg.norm(smooth.GRIP_ALONG)
    at = smooth.GRIP + 5 * a
    cut = made.section(plane_origin=at * MM, plane_normal=a).vertices / MM - at
    bore = np.linalg.norm(cut, axis=1)[(cut @ smooth.GRIP_OPEN < 0) & (np.linalg.norm(cut, axis=1) < 5.0)]
    assert len(bore) > 20 and bore == pytest.approx(smooth.GRIP_R, abs=0.01)       # (on the wrist's side of the gap)
    # and nothing is left in the gap between the fingers
    gap = M.cube((6.8, 9.0, 6.0)).translate((-3.4, 1.0, 0.5))
    gap = gap.transform(np.column_stack([np.array([1.0, 0.0, 0.0]), a, smooth.GRIP_OPEN, smooth.GRIP])).scale((MM,) * 3)
    assert (manifold(made) ^ gap).volume() < 1e-6


def test_any_other_shape_or_no_solid_is_left():
    box = trimesh.creation.box(bounds=[[0, 0, 0], [10, 20, 12]])
    assert smooth.smoothed(box, MM) is None
    arm = in_mm(drawn_arm())
    assert smooth.smoothed(trimesh.Trimesh(arm.vertices, arm.faces[:-1], process=False), MM) is None
