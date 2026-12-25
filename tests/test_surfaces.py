"""Studs and tubes: each loses half the clearance from its outside, so a stud in a tube gets the whole gap."""

import numpy as np
import pytest
import trimesh

from cxscale.library import fits, measure
from cxscale.library.geometry import hole_axes

from .helpers import make_library

OVERRIDES = {"extra_holes": {}, "abs_holes": {}}
MM = 1.0        # 1 LDU = 1 mm, so LDU numbers below are millimeters
EDGE = 0.1


def cyl(r: float, z0: float, z1: float) -> trimesh.Trimesh:
    c = trimesh.creation.cylinder(radius=r, height=z1 - z0, sections=fits.sections_for(r))
    c.apply_translation([0, 0, (z0 + z1) / 2])
    return c


def box(x: float, y: float, z0: float, z1: float) -> trimesh.Trimesh:
    b = trimesh.creation.box(extents=[x, y, z1 - z0])
    b.apply_translation([0, 0, (z0 + z1) / 2])
    return b


def union(*parts: trimesh.Trimesh) -> trimesh.Trimesh:
    return trimesh.boolean.union(list(parts), engine="manifold")


def stud_spec(z: float = 0.0, kind: str = "stud") -> dict:
    """A stud standing up from the plane z: LDraw puts the body along -a, so a points down."""
    return {"kind": kind, "c": [0, 0, z], "a": [0, 0, -1], "x": [1, 0, 0], "z": [0, 1, 0], "r": 6.0, "len": 4.0}


def tube_spec(z: float = 0.0) -> dict:
    """A tube hanging down from the underside at z."""
    return {"kind": "tube", "c": [0, 0, z], "a": [0, 0, 1], "x": [1, 0, 0], "z": [0, 1, 0], "r": 8.0, "len": 20.0}


def stud_plate() -> trimesh.Trimesh:
    return union(box(40, 40, -8, 0), cyl(6, -1, 4))


def tube_roof() -> trimesh.Trimesh:
    tube = trimesh.boolean.difference([cyl(8, -20, 1), cyl(6, -21, 0)], engine="manifold")
    return union(box(40, 40, 0, 4), tube)


@pytest.mark.parametrize("tol", [0.1, 0.2, 0.3])
def test_a_stud_loses_half_the_clearance_from_its_outside(tol):
    part = stud_plate()
    cut, done = fits.cut_clearance(part, "x", [stud_spec()], MM, tol, OVERRIDES, edge_mm=EDGE)
    assert done == {"holes": 0, "studs": 1, "tubes": 0, "teeth": 0, "sockets": 0, "clips": 0, "barholes": 0, "grips": 0, "bars": 0, "wheelpins": 0, "walls": 0, "tubeholes": 0,
                    "pins": 0, "mouths": 0, "roofs": 0, "reliefs": 0}
    t = tol * fits.SURFACE_SHARE
    assert part.volume - cut.volume == pytest.approx(np.pi * (36 - (6 - t) ** 2) * (4 - EDGE), rel=0.06)
    assert cut.is_watertight


@pytest.mark.parametrize("tol", [0.1, 0.3])
def test_a_tube_loses_half_the_clearance_from_its_outside(tol):
    part = tube_roof()
    cut, done = fits.cut_clearance(part, "x", [tube_spec()], MM, tol, OVERRIDES, edge_mm=EDGE,
                                   joint_mm={"tubehole": 0.0})          # (its hole has a number of its own)
    assert done == {"holes": 0, "studs": 0, "tubes": 1, "teeth": 0, "sockets": 0, "clips": 0, "barholes": 0, "grips": 0, "bars": 0, "wheelpins": 0, "walls": 0, "tubeholes": 0,
                    "pins": 0, "mouths": 0, "roofs": 0, "reliefs": 0}
    t = tol * fits.SURFACE_SHARE
    assert part.volume - cut.volume == pytest.approx(np.pi * (64 - (8 - t) ** 2) * (20 - EDGE), rel=0.06)
    assert cut.is_watertight


def one_by_two_roof() -> trimesh.Trimesh:
    """The underside of a 1 x 2 brick: a roof, its two long walls 2 LDU clear of the post, and the post (radius 4)."""
    walls = [box(40, 2, -20, 4).apply_translation([0, y, 0]) for y in (-7, 7)]
    return union(box(40, 16, 0, 4), *walls, cyl(4, -20, 1))


@pytest.mark.parametrize("tol", [0.1, 0.3])
def test_the_post_under_a_1xn_brick_loses_half_the_clearance_like_a_tube(tol):
    part = one_by_two_roof()
    spec = dict(tube_spec(), kind="post", r=4.0)
    cut, done = fits.cut_clearance(part, "x", [spec], MM, tol, OVERRIDES, edge_mm=EDGE)
    assert done["tubes"] == 1 and cut.is_watertight
    t = tol * fits.SURFACE_SHARE
    assert part.volume - cut.volume == pytest.approx(np.pi * (16 - (4 - t) ** 2) * (20 - EDGE), rel=0.06)
    r = cut.section(plane_origin=[0, 0, -10], plane_normal=[0, 0, 1]).bounds
    walls_intact = r[1][1] - r[0][1]
    assert walls_intact == pytest.approx(16, abs=1e-6)          # the walls are not touched


def test_the_gap_between_a_stud_and_a_tube_is_the_whole_clearance():
    tol = 0.2
    stud = fits.cut_clearance(stud_plate(), "x", [stud_spec()], MM, tol, OVERRIDES, edge_mm=EDGE)[0]
    tube = fits.cut_clearance(tube_roof(), "x", [tube_spec()], MM, tol, OVERRIDES, edge_mm=EDGE)[0]
    stud_r = stud.section(plane_origin=[0, 0, 2], plane_normal=[0, 0, 1]).bounds
    tube_r = tube.section(plane_origin=[0, 0, -10], plane_normal=[0, 0, 1]).bounds
    stud_radius = (stud_r[1][0] - stud_r[0][0]) / 2
    tube_radius = (tube_r[1][0] - tube_r[0][0]) / 2
    assert (6 - stud_radius) + (8 - tube_radius) == pytest.approx(tol, abs=0.02)


def test_a_part_with_both_gets_both_and_stays_closed():
    part = union(box(40, 40, 0, 4), cyl(6, 3, 8),
                 trimesh.boolean.difference([cyl(8, -20, 1), cyl(6, -21, 0)], engine="manifold"))
    cut, done = fits.cut_clearance(part, "x", [stud_spec(4.0), tube_spec()], MM, 0.2, OVERRIDES, edge_mm=EDGE)
    assert done == {"holes": 0, "studs": 1, "tubes": 1, "teeth": 0, "sockets": 0, "clips": 0, "barholes": 0, "grips": 0, "bars": 0, "wheelpins": 0, "walls": 0, "tubeholes": 1,
                    "pins": 0, "mouths": 0, "roofs": 0, "reliefs": 0} and cut.is_watertight


def test_a_stud_that_is_not_there_is_left_alone():
    plain = box(40, 40, -8, 0)
    cut, done = fits.cut_clearance(plain, "x", [stud_spec()], MM, 0.2, OVERRIDES, edge_mm=EDGE)
    assert done["studs"] == 0 and cut.volume == pytest.approx(plain.volume)


def test_a_stud_with_a_wall_hugging_it_is_not_cut():
    """Material just outside the stud: cutting would carve the wall."""
    wall = trimesh.boolean.difference([cyl(9, 0, 6), cyl(6.2, -1, 7)], engine="manifold")
    part = union(box(40, 40, -8, 0), cyl(6, -1, 4), wall)
    cut, done = fits.cut_clearance(part, "x", [stud_spec()], MM, 0.2, OVERRIDES, edge_mm=EDGE)
    assert done["studs"] == 0 and cut.volume == pytest.approx(part.volume)


def test_the_studs_of_round_parts_and_the_other_plain_variants_are_studs_and_tubes():
    from cxscale.library.ldraw import fit_kind

    for name in ("stud.dat", "stud2.dat", "stud10.dat", "STUD10.DAT", "stud15.dat", "stud6a.dat", "stud-logo4.dat",
                 "stud2-logo.dat", "studa.dat", "s\\studel.dat"):
        assert fit_kind(name) == "stud", name
    for name in ("stud4.dat", "STUD4A.dat", "stud16.dat", "stud22a.dat"):
        assert fit_kind(name) == "tube", name
    for name in ("stud3.dat", "STUD3A.dat"):
        assert fit_kind(name) == "post", name                # the solid post under 1 x N bricks
    for name in ("stud4f1n.dat", "STUD4F2S.dat", "s\\stud4f5n.dat"):
        assert fit_kind(name) == "ftube", name               # a tube with fillets: its webs are left alone
    assert fit_kind("stud4s.dat") == "stube" and fit_kind("S\\stud4s2.dat") == "stube2"     # sloped tubes
    for name in ("stud7.dat", "STUD7A.dat"):
        assert fit_kind(name) == "dstud", name               # the open large stud
    assert fit_kind("stud20.dat") == "dstud11"               # the closed large stud, 11 long
    for name in ("stud8.dat", "s\\stud8a.dat"):
        assert fit_kind(name) == "dtube", name               # the tube under a large brick
    for name in ("1-4stud4.dat", "2-4stud4.dat", "2-4STUD4A.dat", "3-4stud4.dat", "1-8stud4.dat", "1-16stud4.dat",
                 "3-16stud4.dat"):
        assert fit_kind(name) == "htube", name               # a half tube: an arc of a tube
    for name in ("stud4o.dat", "STUD4OD.dat", "s\\stud4oda.dat"):
        assert fit_kind(name) == "antistud", name            # a stud's room with no tube round it (a round 1 x 1)
    for name in ("stud4hlf.dat", "stud11.dat", "stud27.dat", "studx.dat", "stud2s.dat"):
        assert fit_kind(name) is None, name                 # the other large shapes, sliced tubes


def round_plate() -> trimesh.Trimesh:
    """A round 2 x 2 plate, studs up: a disc of radius 20, four studs that reach just past its rim, a tube underneath."""
    studs = []
    for x, y in ((10, 10), (10, -10), (-10, 10), (-10, -10)):
        s = cyl(6, -1, 4)
        s.apply_translation([x, y, 0])
        studs.append(s)
    tube = trimesh.boolean.difference([cyl(8, -12, -7), cyl(6, -13, -6)], engine="manifold")
    return union(cyl(20, -8, 0), *studs, tube)


def test_a_round_plate_gets_its_four_studs_and_its_tube_eased():
    studs = [dict(stud_spec(), c=[x, y, 0]) for x, y in ((10, 10), (10, -10), (-10, 10), (-10, -10))]
    tube = {"kind": "tube", "c": [0, 0, -8], "a": [0, 0, 1], "x": [1, 0, 0], "z": [0, 1, 0], "r": 8.0, "len": 4.0}
    cut, done = fits.cut_clearance(round_plate(), "x", [*studs, tube], MM, 0.2, OVERRIDES, edge_mm=EDGE)
    assert (done["studs"], done["tubes"]) == (4, 1) and cut.is_watertight
    for s in studs:
        d = measure.post_radii(cut, np.array(s["c"], float) + [0, 0, 2.5], np.array([0, 0, 1.0]), 7.5)
        assert np.abs(d - (6 - 0.2 * fits.SURFACE_SHARE)).max() < 0.02
    d = measure.post_radii(cut, np.array([0, 0, -10.5]), np.array([0, 0, 1.0]), 10.0)
    assert np.abs(d - (8 - 0.2 * fits.SURFACE_SHARE)).max() < 0.02


def test_ldraw_stud_and_tube_references_become_fits_with_their_real_size(tmp_path):
    lib = make_library(tmp_path / "ld")
    (lib.root / "p" / "stud.dat").write_text("0 Stud\n", encoding="latin-1")
    (lib.root / "p" / "stud4.dat").write_text("0 Stud Tube Open\n", encoding="latin-1")
    (lib.root / "parts" / "brick.dat").write_text(
        "0 Brick\n"
        "1 16 0 0 0 1 0 0 0 1 0 0 0 1 stud.dat\n"
        "1 16 0 4 0 1 0 0 0 -5 0 0 0 1 stud4.dat\n"
        "1 16 20 4 0 1 0 0 0 -5 0 0 0 1 stud3.dat\n"          # the solid post under a 1 x N brick
        "4 16 0 0 0 20 0 0 20 20 0 0 20 0\n", encoding="latin-1")
    tris, holes = lib.load_part("brick")
    by_kind = {s["kind"]: s for s in hole_axes(holes)}
    assert set(by_kind) == {"stud", "tube", "post"}
    assert by_kind["post"]["r"] == 4.0 and by_kind["post"]["len"] == 20.0
    assert by_kind["stud"]["r"] == 6.0 and by_kind["stud"]["len"] == 4.0
    assert by_kind["tube"]["r"] == 8.0 and by_kind["tube"]["len"] == 20.0
    assert by_kind["tube"]["a"].tolist() == [0.0, -1.0, 0.0]   # the body runs along -a: down, in LDraw's +y


def filleted_roof() -> trimesh.Trimesh:
    """A roof with a tube hanging from it and a 3 LDU thick web along +X joining the tube to a wall 14 LDU away."""
    web = box(14, 3, -20, 1)
    web.apply_translation([8 + 7 - 1, 0, 0])
    wall = box(2, 30, -20, 4)
    wall.apply_translation([8 + 14 - 1 + 1, 0, 0])
    tube = trimesh.boolean.difference([cyl(8, -20, 1), cyl(6, -21, 0)], engine="manifold")
    return union(box(60, 40, 0, 4), tube, web, wall)


@pytest.mark.parametrize("tol", [0.1, 0.3])
def test_a_filleted_tube_is_eased_but_not_its_web(tol):
    part = filleted_roof()
    spec = dict(tube_spec(), kind="ftube", fillets=[[1.0, 0.0, 0.0]])
    cut, done = fits.cut_clearance(part, "x", [spec], MM, tol, OVERRIDES, edge_mm=EDGE, joint_mm={"tubehole": 0.0})
    assert done["tubes"] == 1 and cut.is_watertight
    t = tol * fits.SURFACE_SHARE
    # the free outside, at angles away from the web, is r - t
    axis = np.array([0, 0, 1.0])
    d = measure.post_radii(cut, np.array([0, 0, -10.0]), axis, 10.0)
    ring = measure._ring(axis, measure.RAYS)
    away = ring @ np.array([1.0, 0, 0]) < np.cos(np.radians(40))
    assert away.sum() > 30 and np.abs(d[away] - (8 - t)).max() < 0.03
    # the web is untouched, and so is the tube where it meets it
    web = box(6, 3, -15, -5)
    web.apply_translation([11, 0, 0])
    assert cut.intersection(web, engine="manifold").volume == pytest.approx(web.volume, rel=1e-6)
    assert cut.contains([[8.2, 1.4, -10], [8.2, -1.4, -10], [8.0 - t / 2, 0, -10]]).all()
    # what was removed is the ring around the other 300 degrees or so, not the whole of it
    full = np.pi * (64 - (8 - t) ** 2) * (20 - EDGE)
    assert 0.75 * full < part.volume - cut.volume < 0.95 * full


SLOPE_H = 4.0       # the height of a sloped tube at its axis (LDU); the wall runs 0 to 2 x this across it


def under_slant(kind: str) -> trimesh.Trimesh:
    """Everything below the slope's underside: z <= H (1 - x / 8), and for a stud4s2 also z <= H."""
    n = np.array([SLOPE_H / 8, 0, 1.0])
    m = trimesh.geometry.align_vectors([0, 0, 1], n / np.linalg.norm(n))
    m[:3, 3] = n / np.linalg.norm(n) * (SLOPE_H / np.linalg.norm(n) - 50)
    below = trimesh.creation.box(extents=[100, 100, 100], transform=m)
    if kind == "stube2":
        below = trimesh.boolean.intersection([below, box(100, 100, -50, SLOPE_H)], engine="manifold")
    return below


def sloped_tube_part(kind: str) -> trimesh.Trimesh:
    """An open tube standing on z = 0 and up to the underside of a 3 mm thick slope, which it meets along the slant."""
    below = under_slant(kind)
    hollow = trimesh.boolean.difference([cyl(8, -10, 3 * SLOPE_H), cyl(6, -11, 3 * SLOPE_H + 1)], engine="manifold")
    tube = trimesh.boolean.intersection([hollow, below], engine="manifold")
    lifted = below.copy()
    lifted.apply_translation([0, 0, 3])
    roof = trimesh.boolean.intersection([trimesh.boolean.difference([box(40, 40, -10, 40), below], engine="manifold"),
                                         lifted], engine="manifold")
    return union(tube, roof)


def sloped_spec(kind: str) -> dict:
    """The tube grows from the plane z = 0 up (+z): LDraw's -a."""
    return {"kind": kind, "c": [0, 0, 0], "a": [0, 0, -1], "x": [1, 0, 0], "z": [0, 1, 0], "r": 8.0, "len": SLOPE_H}


@pytest.mark.parametrize("kind", ["stube", "stube2"])
@pytest.mark.parametrize("tol", [0.1, 0.3])
def test_a_sloped_tube_loses_its_share_along_its_slant_and_the_slope_is_not_cut(kind, tol):
    part = sloped_tube_part(kind)
    assert part.is_watertight
    cut, done = fits.cut_clearance(part, "x", [sloped_spec(kind)], MM, tol, OVERRIDES, edge_mm=EDGE)
    assert done["tubes"] == 1 and cut.is_watertight
    target = 8 - tol * fits.SURFACE_SHARE
    ang = np.linspace(0, 2 * np.pi, 72, endpoint=False)
    ring = np.stack([np.cos(ang), np.sin(ang), 0 * ang], axis=1)
    for z in (0.5, 1.0, 1.5):
        tall = ring[SLOPE_H * (1 - 1.25 * ring[:, 0]) > z + 0.3]    # directions where the ray starts under the slope
        if kind == "stube2":
            tall = ring[(SLOPE_H * (1 - 1.25 * ring[:, 0]) > z + 0.3) | (ring[:, 0] < 0)]
        assert len(tall) > 10
        d = measure.post_radii_along(cut, np.array([0, 0, z]), tall, 10.0)
        assert np.abs(d - target).max() < 0.02
    # the slope above the slant is whole: all of it still there, around the tube and across the bore
    above = trimesh.boolean.difference([box(100, 100, -50, 50), under_slant(kind)], engine="manifold")
    kept = trimesh.boolean.intersection([cut, above], engine="manifold").volume
    # (to a ten-thousandth of a mm^3: manifold3d 4's booleans round a little differently from 3's, 3e-5 here;
    # cutting even a 0.01 mm skin off a square mm of the slope would be a hundred times that)
    assert kept == pytest.approx(trimesh.boolean.intersection([part, above], engine="manifold").volume, abs=1e-4)
    assert part.volume - cut.volume < np.pi * (64 - target**2) * 2 * SLOPE_H      # only the tube's skin went


def test_a_sloped_tube_is_taken_from_its_primitive_name_and_matrix(tmp_path):
    lib = make_library(tmp_path / "ld")
    (lib.root / "p" / "stud4s.dat").write_text("0 Stud Tube Open Sloped\n", encoding="latin-1")
    (lib.root / "p" / "stud4s2.dat").write_text("0 Stud Tube Open 0.500 Sloped\n", encoding="latin-1")
    (lib.root / "parts" / "slope.dat").write_text(
        "0 Slope\n"
        "1 16 0 18 -30 0 0 1 0 4 0 -1 0 0 stud4s.dat\n"
        "1 16 20 8 -30 0 0 1 0 2.5 0 -1 0 0 stud4s2.dat\n"
        "4 16 0 0 0 20 0 0 20 20 0 0 20 0\n", encoding="latin-1")
    _, holes = lib.load_part("slope")
    by_kind = {s["kind"]: s for s in hole_axes(holes)}
    assert set(by_kind) == {"stube", "stube2"}
    assert by_kind["stube"]["r"] == 8.0 and by_kind["stube"]["len"] == 4.0
    assert by_kind["stube2"]["len"] == 2.5
    assert by_kind["stube"]["a"].tolist() == [0.0, 1.0, 0.0] and by_kind["stube"]["x"].tolist() == [0.0, 0.0, -1.0]


@pytest.mark.parametrize("kind, r, length", [("dstud", 12.0, 11.0), ("dstud11", 12.0, 11.0)])
@pytest.mark.parametrize("tol", [0.1, 0.3])
def test_a_large_stud_loses_half_the_clearance_from_its_outside(kind, r, length, tol):
    part = union(box(60, 60, -8, 0), cyl(r, -1, length))
    spec = dict(stud_spec(kind=kind), r=r, len=length)
    cut, done = fits.cut_clearance(part, "x", [spec], MM, tol, OVERRIDES, edge_mm=EDGE)
    assert done["studs"] == 1 and cut.is_watertight
    d = measure.post_radii(cut, np.array([0, 0, length / 2]), np.array([0, 0, 1.0]), r * 1.3)
    assert np.abs(d - (r - tol * fits.SURFACE_SHARE)).max() < 0.03


@pytest.mark.parametrize("tol", [0.1, 0.3])
def test_a_large_tube_loses_half_the_clearance_from_its_outside(tol):
    tube = trimesh.boolean.difference([cyl(16, -40, 1), cyl(14, -41, 0)], engine="manifold")
    part = union(box(80, 80, 0, 4), tube)
    spec = dict(tube_spec(), kind="dtube", r=16.0, len=40.0)
    cut, done = fits.cut_clearance(part, "x", [spec], MM, tol, OVERRIDES, edge_mm=EDGE)
    assert done["tubes"] == 1 and cut.is_watertight
    d = measure.post_radii(cut, np.array([0, 0, -24.0]), np.array([0, 0, 1.0]), 20.0)
    assert np.abs(d - (16 - tol * fits.SURFACE_SHARE)).max() < 0.03


def arc_part(sweep: float, wall: bool) -> trimesh.Trimesh:
    """A roof with the arc of a tube hanging from it, from +X round toward +Y (z up is the tube's length: it hangs
    down to z = -20), and, when ``wall``, a plate flush against the arc's radial end face so that cutting past the arc
    would carve it."""
    tube = trimesh.boolean.difference([cyl(8, -20, 1), cyl(6, -21, 0)], engine="manifold")
    n = int(np.ceil(sweep / (np.pi / 2)))
    keep = []
    for i in range(n):
        a0, a1 = sweep * i / n, sweep * (i + 1) / n
        pts = [[0, 0, z] for z in (-30, 5)] + [[20 * np.cos(t), 20 * np.sin(t), z] for t in (a0, a1) for z in (-30, 5)]
        keep.append(trimesh.convex.convex_hull(np.array(pts)))
    arc = trimesh.boolean.intersection([tube, trimesh.boolean.union(keep, engine="manifold")], engine="manifold")
    parts = [box(60, 60, 0, 4), arc]
    if wall:         # a slab filling the other half-plane beyond the end face at angle sweep, 2 LDU thick, 20 LDU deep
        slab = box(20, 2, -20, 0)
        slab.apply_translation([10, -1, 0])
        parts.append(slab)
    return union(*parts)


@pytest.mark.parametrize("sweep, wall", [(np.pi, False), (np.pi / 2, False), (3 * np.pi / 2, False), (np.pi / 2, True)])
@pytest.mark.parametrize("tol", [0.1, 0.3])
def test_a_half_tube_loses_its_share_along_its_arc_only(sweep, wall, tol):
    part = arc_part(sweep, wall)
    assert part.is_watertight
    spec = dict(tube_spec(), kind="htube", arc=[[1.0, 0, 0], [0, 1.0, 0], sweep])
    cut, done = fits.cut_clearance(part, "x", [spec], MM, tol, OVERRIDES, edge_mm=EDGE)
    assert done["tubes"] == 1 and cut.is_watertight
    ang = np.linspace(0.15 * sweep, 0.85 * sweep, 5)
    dirs = np.stack([np.cos(ang), np.sin(ang), 0 * ang], axis=1)
    d = measure.post_radii_along(cut, np.array([0, 0, -10.0]), dirs, 12.0)
    assert np.abs(d - (8 - tol * fits.SURFACE_SHARE)).max() < 0.03
    if wall:    # the slab beside the arc is whole
        away = box(3, 2, -19, -1)          # the slab where a ring cut all the way around would have reached into it
        away.apply_translation([7.5, -1, 0])
        assert cut.intersection(away, engine="manifold").volume == pytest.approx(away.volume, rel=1e-6)
    else:       # the empty side is empty still
        assert not cut.contains([[-7.0, -7.0, -10.0]]).any() or sweep > np.pi


def test_half_tubes_and_large_studs_are_taken_from_their_primitive_names_and_matrices(tmp_path):
    lib = make_library(tmp_path / "ld")
    for name in ("stud7", "stud8", "stud20", "2-4stud4", "3-4stud4"):
        (lib.root / "p" / f"{name}.dat").write_text("0 Primitive\n", encoding="latin-1")
    (lib.root / "parts" / "large.dat").write_text(
        "0 Large brick\n"
        "1 16 0 0 0 1 0 0 0 2.75 0 0 0 1 stud7.dat\n"
        "1 16 0 4 0 1 0 0 0 -10 0 0 0 1 stud8.dat\n"
        "1 16 40 0 0 1 0 0 0 1 0 0 0 1 stud20.dat\n"
        "1 16 0 4 40 0 0 1 0 -1 0 -1 0 0 2-4stud4.dat\n"
        "1 16 0 4 40 -1 0 0 0 -1 0 0 0 1 3-4stud4.dat\n"
        "4 16 0 0 0 20 0 0 20 20 0 0 20 0\n", encoding="latin-1")
    _, holes = lib.load_part("large")
    specs = hole_axes(holes)
    by_kind = {s["kind"]: s for s in specs}
    assert set(by_kind) == {"dstud", "dtube", "dstud11", "htube"}
    assert by_kind["dstud"]["r"] == 12.0 and by_kind["dstud"]["len"] == 11.0
    assert by_kind["dtube"]["r"] == 16.0 and by_kind["dtube"]["len"] == 40.0
    assert by_kind["dstud11"]["r"] == 12.0 and by_kind["dstud11"]["len"] == 11.0
    halves = sorted(s["arc"][2] for s in specs if s["kind"] == "htube")
    assert halves == pytest.approx([np.pi, 1.5 * np.pi])         # two arcs at one place are two tubes, not a duplicate
    half = next(s for s in specs if s["kind"] == "htube" and s["arc"][2] == pytest.approx(np.pi))
    assert half["arc"][0] == [0.0, 0.0, -1.0] and half["arc"][1] == [1.0, 0.0, 0.0]     # from the primitive's +X to its +Z
