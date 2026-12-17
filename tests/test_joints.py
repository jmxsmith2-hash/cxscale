"""Ball sockets and clips: the socket or bore widens by the clearance; the ball and bar are not touched."""

import numpy as np
import pytest
import trimesh

from cxscale.library import fits, joints
from cxscale.library.geometry import hole_axes, sections_for
from cxscale.library.ldraw import fit_kind

from .helpers import make_library

OVERRIDES = {"extra_holes": {}, "abs_holes": {}}
MM = 1.0           # 1 LDU = 1 mm, so LDU numbers below are millimetres
EDGE = 0.1


def cyl(radius: float, length: float, axis: str = "z") -> trimesh.Trimesh:
    c = trimesh.creation.cylinder(radius=radius, height=length, sections=sections_for(radius))
    if axis == "x":
        c.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [0, 1, 0]))
    return c


def diff(*parts: trimesh.Trimesh) -> trimesh.Trimesh:
    return trimesh.boolean.difference(list(parts), engine="manifold")


def socket_block(radius: float = 8.0) -> trimesh.Trimesh:
    """A block with a spherical cavity and a round opening to snap a ball in through (+z)."""
    ball = trimesh.creation.icosphere(subdivisions=4, radius=radius)
    channel = cyl(radius * 0.55, 40)
    channel.apply_translation([0, 0, 20])
    return diff(trimesh.creation.box(extents=[40, 40, 40]), ball, channel)


def clip_block() -> trimesh.Trimesh:
    """A C-clip: an 8 mm wide body (x) with a bore of radius 4 along x and a slit up (+z) too narrow for the bar."""
    body = trimesh.creation.box(extents=[8, 16, 14])
    body.apply_translation([0, 0, -1])
    slit = trimesh.creation.box(extents=[10, 5, 12])
    slit.apply_translation([0, 0, 7])
    return diff(body, cyl(4, 12, "x"), slit)


SOCKET = {"kind": "socket", "c": [0.0, 0.0, 0.0], "a": [0, 1, 0], "x": [1, 0, 0], "z": [0, 0, 1]}
CLIP = {"kind": "clip", "c": [0.0, 0.0, 0.0], "a": [1.0, 0, 0], "x": [0, 1.0, 0], "z": [0, 0, 1.0], "r": 4.0, "len": 8.0}


def test_the_socket_radius_is_measured_from_the_walls():
    assert joints.socket_radius(socket_block(8.0), np.zeros(3), MM) == pytest.approx(8.0, abs=0.05)


@pytest.mark.parametrize("tol", [0.1, 0.2, 0.3])
def test_a_ball_socket_widens_by_the_clearance(tol):
    block = socket_block(8.0)
    cut, done = fits.cut_clearance(block, "x", [SOCKET], MM, tol, OVERRIDES, edge_mm=EDGE)
    assert done["sockets"] == 1 and cut.is_watertight
    assert joints.socket_radius(cut, np.zeros(3), MM) == pytest.approx(8.0 + tol, abs=0.04)


def test_no_socket_is_cut_in_solid_material_or_with_no_walls_around():
    solid = trimesh.creation.box(extents=[40, 40, 40])
    assert fits.cut_clearance(solid, "x", [SOCKET], MM, 0.2, OVERRIDES)[1]["sockets"] == 0
    roomy = diff(trimesh.creation.box(extents=[80, 80, 80]), trimesh.creation.icosphere(subdivisions=3, radius=30))
    assert fits.cut_clearance(roomy, "x", [SOCKET], MM, 0.2, OVERRIDES)[1]["sockets"] == 0


@pytest.mark.parametrize("tol", [0.1, 0.3])
def test_a_clip_bore_widens_by_the_clearance(tol):
    clip = clip_block()
    cut, done = fits.cut_clearance(clip, "x", [CLIP], MM, tol, OVERRIDES, edge_mm=EDGE)
    assert done["clips"] == 1 and cut.is_watertight
    inside = np.array([[0, 0, -(4 + tol / 2)]])         # in the new gap below the bar
    beyond = np.array([[0, 0, -(4 + tol + 0.08)]])      # still wall
    assert clip.contains(inside)[0] and not cut.contains(inside)[0]
    assert clip.contains(beyond)[0] and cut.contains(beyond)[0]
    assert cut.bounds[1][0] - cut.bounds[0][0] == pytest.approx(8.0)       # the clip is no wider or narrower


def test_no_bore_is_cut_in_solid_material():
    solid = trimesh.creation.box(extents=[8, 16, 14])
    assert fits.cut_clearance(solid, "x", [CLIP], MM, 0.2, OVERRIDES, edge_mm=EDGE)[1]["clips"] == 0


def test_the_loader_finds_sockets_and_clip_bores_and_ignores_balls_and_odd_clips(tmp_path):
    lib = make_library(tmp_path / "ld")
    for name in ("joint8socket1.dat", "joint8ball.dat"):
        (lib.root / "p" / name).write_text("0 x\n", encoding="latin-1")
    # a clip primitive: its bar bore is the radius 4, 8 long cylinder (axis -x from (4, 2, 0), as clip6 draws it)
    (lib.root / "p" / "clip6.dat").write_text(
        "0 Clip\n1 16 4 2 0 0 -8 0 4 0 0 0 0 4 5-8cyli.dat\n1 16 0 0 0 3 0 0 0 3 0 0 0 3 3-16cylo.dat\n", encoding="latin-1")
    (lib.root / "p" / "clip4.dat").write_text("0 Roadsign clip\n1 16 -5 -4 2 1.5 0 0 0 8 0 0 0 1.5 2-4cyli.dat\n",
                                              encoding="latin-1")
    (lib.root / "parts" / "holder.dat").write_text(
        "0 Holder\n"
        "1 16 0 0 -20 1 0 0 0 1 0 0 0 1 clip6.dat\n"
        "1 16 0 0 0 1 0 0 0 1 0 0 0 1 clip4.dat\n"
        "1 16 30 4 0 1 0 0 0 1 0 0 0 1 joint8socket1.dat\n"
        "1 16 0 0 0 1 0 0 0 1 0 0 0 1 joint8ball.dat\n"
        "4 16 0 0 0 20 0 0 20 20 0 0 20 0\n", encoding="latin-1")
    _, holes = lib.load_part("holder")
    specs = {s["kind"]: s for s in hole_axes(holes)}
    assert set(specs) == {"clip", "socket"}                       # clip4 has no bar bore; the ball is not a fit
    clip, socket = specs["clip"], specs["socket"]
    assert np.allclose(clip["c"], [0, 2, -20]) and np.allclose(np.abs(clip["a"]), [1, 0, 0])
    assert clip["r"] == pytest.approx(4.0) and clip["len"] == pytest.approx(8.0)
    assert np.allclose(socket["c"], [30, 4, 0])


def test_only_the_named_sockets_and_clip_primitives_count():
    assert fit_kind("joint8socket2.dat") == "socket" and fit_kind("clip14.dat") == "clip"
    assert fit_kind("joint8ball.dat") is None and fit_kind("clipper.dat") is None


def test_a_stated_ball_seat_is_cut_only_where_it_just_skims_the_walls():
    block = trimesh.creation.box(extents=[40, 40, 40])
    seat = trimesh.boolean.difference([block, trimesh.creation.icosphere(subdivisions=4, radius=10)], engine="manifold")
    assert joints.seat_cutter(seat, np.zeros(3), 10.0, 0.2) is not None          # a real seat of radius 10
    jaw = trimesh.creation.box(extents=[12, 12, 12]).apply_translation([0, 0, 7])
    jaws = trimesh.boolean.union([seat, jaw], engine="manifold")
    assert joints.seat_cutter(jaws, np.array([0, 0, -2.0]), 10.0, 0.2) is None   # a wall well inside: refused
    assert joints.seat_cutter(block, np.zeros(3), 10.0, 0.2) is None             # no cavity at all


def test_a_stated_rack_becomes_one_tooth_spec_per_tooth():
    teeth = fits._stated_rack({"first": [-4, 5, 0], "step": [8, 0, 0], "teeth": 3, "up": [0, -2, 0]})
    assert [t["c"].tolist() for t in teeth] == [[-4, 5, 0], [4, 5, 0], [12, 5, 0]]
    assert teeth[0]["a"].tolist() == [0, -1, 0] and teeth[0]["len"] == 5.0 and teeth[0]["r"] == 3.0
    assert fits._stated_rack(None) == []


def test_a_stated_seat_drawn_too_wide_is_built_in_to_its_radius_and_keeps_its_opening():
    """BrickLink Studio's 32475 draws its cavity wider than the stated seat: the walls come in to seat + clearance."""
    block = trimesh.creation.box(extents=(30, 30, 30))
    cavity = trimesh.creation.icosphere(subdivisions=4, radius=11.0)
    mouth = trimesh.creation.cylinder(radius=5.0, height=20.0)
    mouth.apply_translation((0, 0, 12))
    part = trimesh.boolean.difference([block, cavity, mouth], engine="manifold")
    centre = np.zeros(3)
    assert joints.seat_reach(part, centre, 10.0) == pytest.approx(11.0, abs=0.05)
    out = joints.snug_seats(part, [(centre, 10.0)], 0.2)
    assert out.is_watertight and out.volume > part.volume
    assert joints.seat_reach(out, centre, 10.0) == pytest.approx(10.2, abs=0.05)
    up = out.ray.intersects_location([centre], [[0, 0, 1]], multiple_hits=False)[0]
    assert len(up) == 0                                     # straight up is still the way out
    snug = joints.snug_seats(out, [(centre, 10.0)], 0.2)    # already right: left alone
    assert snug.volume == pytest.approx(out.volume)
