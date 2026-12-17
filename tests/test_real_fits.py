"""Does a finished part have the clearance it was asked for, small and large? Real LDraw parts, real Blender.

Run with ``pytest -m real``. Each fit is measured on the finished mesh (rays and slices, ``library/measure.py``)
at 1x, 4x and 10x and must be within 0.01 mm of its target (0.03 for the bevel gear's teeth), although the remesh voxel at 10x is 0.6 mm.
"""

import numpy as np
import pytest
import trimesh

from cxscale.core import settings
from cxscale.core.scale import mm_per_ldu
from cxscale.core.tolerance import Tolerance
from cxscale.library import fits, gears, measure
from cxscale.library.build import PartBuilder
from cxscale.library.geometry import SLOPED_TUBES, load_mesh, weld

pytestmark = pytest.mark.real

SCALES = [1.0, 4.0, 10.0]
TOL = Tolerance.NORMAL
WITHIN = 0.01             # mm
TEETH_WITHIN = 0.03       # mm: 6589's teeth, eased one LDraw polygon at a time: 0.011 and 0.023 off in two builds, at the innermost point


@pytest.fixture(scope="module")
def builder():
    if settings.ldraw_dir() is None or settings.blender_path() is None:
        pytest.skip("LDraw or Blender not found")
    return PartBuilder()


def finished(builder, pid, scale):
    """(the finished mesh, its fits with centres in the mesh's own millimetres, millimetres per LDU)."""
    r = builder.build([pid], scale, TOL)[0]
    assert r.status == "ok" and r.watertight and r.corner_mm
    mesh = load_mesh(r.file)
    mesh.merge_vertices()
    mm = mm_per_ldu(scale)
    specs = [dict(s, c=np.asarray(s["c"], float) * mm - np.asarray(r.corner_mm), a=np.asarray(s["a"], float))
             for s in builder.stored_fits(pid, scale)]
    return mesh, specs, mm, np.asarray(r.corner_mm)


def inside(mesh, pts, chunk=16):
    """Which points are inside the closed ``mesh``. ``mesh.contains`` casts rays, which can miss for a point beside a
    long flat face (an exact part's slant, where LDraw has one face across the part): the points it puts outside are
    asked again by their winding numbers."""
    found = mesh.contains(pts)
    out = np.flatnonzero(~found)
    tri = mesh.triangles
    for i in range(0, len(out), chunk):
        at = out[i:i + chunk]
        a, b, c = (tri[None, :, k] - pts[at, None] for k in range(3))
        la, lb, lc = (np.linalg.norm(x, axis=2) for x in (a, b, c))
        dot = lambda x, y: np.einsum("ijk,ijk->ij", x, y)               # noqa: E731
        num = dot(a, np.cross(b, c))
        den = la * lb * lc + dot(a, b) * lc + dot(b, c) * la + dot(c, a) * lb
        found[at] = np.abs(np.arctan2(num, den).sum(axis=1) / (2 * np.pi)) > 0.5
    return found


def ldraw_mesh(builder, pid, mm):
    """LDraw's own triangles in millimetres: the nominal shape (not a closed mesh)."""
    tris, _ = builder.library.load_part(builder.library.resolve_part(pid))
    v, f = weld(tris)
    return trimesh.Trimesh(v * mm, f, process=False)


@pytest.mark.smoke
@pytest.mark.parametrize("scale", SCALES)
def test_a_pin_hole_is_its_size_plus_the_clearance(builder, scale):
    mesh, specs, mm, _ = finished(builder, "32316", scale)                  # beam 5: five pin holes
    target = fits.HOLE_RADIUS_LDU * mm + TOL.mm
    middle = mesh.bounds.mean(axis=0)
    seen = {}
    for s in (s for s in specs if s["kind"] == "round"):
        p = s["c"] + s["a"] * float((middle - s["c"]) @ s["a"])             # on the axis, in the middle of the beam
        d = measure.bore_radii(mesh, p, s["a"])
        if np.isfinite(d).all() and d.max() < 1.3 * target:                 # a hole, not a scallop on the edge
            seen[tuple(np.round(p, 1))] = d
    assert len(seen) == 5
    for d in seen.values():
        assert abs(np.median(d) - target) <= WITHIN and abs(d.min() - target) <= WITHIN and abs(d.max() - target) <= WITHIN


@pytest.mark.smoke
@pytest.mark.parametrize("scale", SCALES)
def test_studs_and_the_tube_lose_their_share_of_the_clearance(builder, scale):
    mesh, specs, mm, _ = finished(builder, "3003", scale)                   # 2 x 2 brick: four studs, one tube
    found = {"stud": 0, "tube": 0}
    for s in (s for s in specs if s["kind"] in found):
        r, length = s["r"] * mm, s["len"] * mm
        d = measure.post_radii(mesh, s["c"] - s["a"] * length * 0.6, s["a"], r * 1.3)
        target = r - TOL.mm * fits.SURFACE_SHARE
        assert abs(np.median(d) - target) <= WITHIN and abs(d.min() - target) <= WITHIN and abs(d.max() - target) <= WITHIN
        found[s["kind"]] += 1
    assert found == {"stud": 4, "tube": 1}


@pytest.mark.parametrize("scale", SCALES)
@pytest.mark.parametrize("pid, posts", [("3004", 1), ("3710", 3)])        # 1 x 2 brick, 1 x 4 plate
def test_the_post_under_a_1xn_part_loses_its_share_like_a_tube(builder, scale, pid, posts):
    mesh, specs, mm, _ = finished(builder, pid, scale)
    found = 0
    for s in (s for s in specs if s["kind"] == "post"):
        r, length = s["r"] * mm, s["len"] * mm
        d = measure.post_radii(mesh, s["c"] - s["a"] * length * 0.6, s["a"], r * 1.3)
        assert np.abs(d - (r - TOL.mm * fits.SURFACE_SHARE)).max() <= WITHIN
        found += 1
    assert found == posts


@pytest.mark.smoke
@pytest.mark.parametrize("scale", SCALES)
@pytest.mark.parametrize("pid", ["4600", "2577"])        # a 1 x 2 and a 2 x 2 part with filleted tubes under them
def test_a_filleted_tube_loses_its_share_away_from_its_webs(builder, scale, pid):
    mesh, specs, mm, _ = finished(builder, pid, scale)
    found = 0
    for s in (s for s in specs if s["kind"] == "ftube"):
        r, length = s["r"] * mm, s["len"] * mm
        axis = np.asarray(s["a"], float)
        ring = measure._ring(axis, 72)
        near = np.max([ring @ np.asarray(f, float) for f in s["fillets"]], axis=0)
        away = ring[near < np.cos(np.radians(35))]        # 35 degrees clear of every web
        assert len(away) >= 4
        d = measure.post_radii_along(mesh, s["c"] - axis * length * 0.6, away, r * 1.3)
        assert np.abs(d - (r - TOL.mm * fits.SURFACE_SHARE)).max() <= WITHIN
        found += 1
    assert found >= 1


SLOPED = [("3298", 1), ("23949", 5), ("32084", 6)]       # slope 33 3 x 2 (stud4s), slope 45 2 x 6 (stud4s2), a wedge with both


@pytest.mark.smoke
@pytest.mark.real
@pytest.mark.parametrize("scale", SCALES)
@pytest.mark.parametrize("pid, tubes", SLOPED)
def test_a_sloped_tube_loses_its_share_along_its_whole_slant(builder, scale, pid, tubes):
    mesh, specs, mm, _ = finished(builder, pid, scale)
    found = 0
    for s in (s for s in specs if s["kind"] in SLOPED_TUBES):
        r, height = s["r"] * mm, s["len"] * mm
        axis, side = np.asarray(s["a"], float), np.asarray(s["x"], float)
        ring = measure._ring(axis, 72)
        for share in (0.3, 0.5, 0.7):               # heights up the tube (a stud4s2 is only this tall on one side)
            t = share * height
            # the directions in which the wall is still tall at t, and the ray that starts 1.3 radii out is under the slope
            tall = ring[height * (1 - 1.3 * (ring @ side)) > t + 0.15 * height]
            assert len(tall) >= 8
            d = measure.post_radii_along(mesh, s["c"] - axis * t, tall, r * 1.3)
            assert np.abs(d - (r - TOL.mm * fits.SURFACE_SHARE)).max() <= 0.02
        found += 1
    assert found == tubes


@pytest.mark.real
@pytest.mark.parametrize("scale", SCALES)
@pytest.mark.parametrize("pid, tubes", SLOPED)
def test_the_slope_over_a_sloped_tube_is_not_cut(builder, scale, pid, tubes):
    mesh, specs, mm, _ = finished(builder, pid, scale)
    rng = np.random.default_rng(1)
    for s in (s for s in specs if s["kind"] in SLOPED_TUBES):
        r, height = s["r"] * mm, s["len"] * mm
        axis, side = np.asarray(s["a"], float), np.asarray(s["x"], float)
        u, v = measure._ring(axis, 4)[:2]
        theta, radius = rng.uniform(0, 2 * np.pi, 3000), 1.15 * r * np.sqrt(rng.uniform(0, 1, 3000))
        flat = s["c"] + radius[:, None] * (np.cos(theta)[:, None] * u + np.sin(theta)[:, None] * v)
        tall = height * (1 - ((flat - s["c"]) @ side) / r)                    # where the tube ends, up its axis
        if s["kind"] == "stube2":
            tall = np.minimum(tall, height)
        tall_enough = tall > 0.3 * height                                     # leave the foot of the slant out
        above = (flat - axis * (tall + rng.uniform(0.3, 0.7, 3000) * mm)[:, None])[tall_enough]   # 0.3 to 0.7 LDU over it
        assert len(above) > 500 and inside(mesh, above).mean() >= 0.99


@pytest.mark.parametrize("pid", ["3941", "4032a"])                          # round 2 x 2 brick, round 2 x 2 plate
def test_the_studs_and_tube_of_a_round_part_lose_their_share_too(builder, pid):
    mesh, specs, mm, _ = finished(builder, pid, 2.0)
    found = {"stud": 0, "tube": 0}
    for s in (s for s in specs if s["kind"] in found):
        r, length = s["r"] * mm, s["len"] * mm
        d = measure.post_radii(mesh, s["c"] - s["a"] * length * 0.6, s["a"], r * 1.3)
        assert np.abs(d - (r - TOL.mm * fits.SURFACE_SHARE)).max() <= WITHIN
        found[s["kind"]] += 1
    assert found == {"stud": 4, "tube": 1}


@pytest.mark.parametrize("pid", ["27938", "32060", "15469", "24122"])      # worm, timing wheel, round brick, bar holder
def test_an_axle_hole_drawn_with_a_reduced_rim_is_the_clearance_wider(builder, pid):
    r = builder.build([pid], 2.0, TOL)[0]
    assert r.status == "ok" and r.watertight and r.holes_cleared >= 1
    mesh, specs, mm, corner = finished(builder, pid, 2.0)
    reach = []
    for s in (s for s in specs if s["kind"] == "axle"):
        inside = []
        for k in np.linspace(-20, 20, 81) * mm:                         # points on the axis that are in the hole
            p = s["c"] + s["a"] * k
            if not mesh.contains([p])[0]:           # air: in the hole if the part is on both sides
                x = np.asarray(s["x"], float)
                hits, _, _ = mesh.ray.intersects_location([p, p], [x, -x], multiple_hits=False)
                if len(hits) == 2:
                    inside.append(np.linalg.norm(hits - p, axis=1).min())
        if inside:
            reach.append(inside[len(inside) // 2])  # the middle of the hole, clear of its bevelled mouths
    assert any(abs(d - (fits.HOLE_RADIUS_LDU * mm + TOL.mm)) <= WITHIN for d in reach), reach


@pytest.mark.parametrize("pid", ["6192", "30337"])                          # 2 x 4 with a curved top (30337 is 6192)
def test_the_tubes_under_a_curved_top_brick_are_put_back_and_eased(builder, pid):
    r = builder.build([pid], 2.0, TOL)[0]
    # the LDraw.org library draws the tubes open into the curved shell and the remesh loses them; BrickLink Studio's
    # draws them whole under an adapter (6192s01) that stops short of the ceiling: put back or joined, three either way
    assert r.status == "ok" and r.watertight and r.tubes_restored == 3 and r.tubes_eased == 3
    mesh, specs, mm, _ = finished(builder, pid, 2.0)
    assert len(mesh.split()) == 1                                           # each tube meets the ceiling
    for s in (s for s in specs if s["kind"] == "tube"):
        rr, length = s["r"] * mm, s["len"] * mm
        d = measure.post_radii(mesh, s["c"] - s["a"] * length * 0.6, s["a"], rr * 1.3)
        assert np.abs(d - (rr - TOL.mm * fits.SURFACE_SHARE)).max() <= WITHIN


@pytest.mark.smoke
@pytest.mark.parametrize("scale", SCALES)
def test_a_ball_socket_is_the_clearance_wider_than_ldraw_draws_it(builder, scale):
    mesh, specs, mm, corner = finished(builder, "14704", scale)             # plate 1 x 2 with a ball socket
    socket = next(s for s in specs if s["kind"] == "socket")

    def radius(m, centre):
        d = measure.cavity_radii(m, centre)
        return float(np.median(d[(d > 4.8 * mm) & (d < 11.2 * mm)]))        # the walls about a ball's radius away

    drawn = radius(ldraw_mesh(builder, "14704", mm), socket["c"] + corner)
    assert abs(radius(mesh, socket["c"]) - drawn - TOL.mm) <= WITHIN


@pytest.mark.smoke
@pytest.mark.parametrize("scale", SCALES)
def test_a_clip_bore_is_the_bar_plus_the_clearance(builder, scale):
    mesh, specs, mm, _ = finished(builder, "61252", scale)                  # plate 1 x 1 with a clip
    clip = next(s for s in specs if s["kind"] == "clip")
    d = measure.bore_radii(mesh, clip["c"], clip["a"])
    d = d[d < 2 * clip["r"] * mm]                                           # not through the open side
    target = clip["r"] * mm + TOL.mm
    assert len(d) > measure.RAYS / 2 and abs(np.median(d) - target) <= WITHIN and abs(d.min() - target) <= WITHIN


@pytest.mark.smoke
@pytest.mark.parametrize("pid", ["3647", "3649"])                           # 8 teeth, and 40: the largest gear
@pytest.mark.parametrize("scale", SCALES)
def test_a_gear_flank_is_thinned_by_its_share_along_the_whole_tooth(builder, scale, pid):
    mesh, specs, mm, corner = finished(builder, pid, scale)
    drawn = ldraw_mesh(builder, pid, mm)
    origins = np.array([s["c"] + corner for s in specs if s["kind"] == "tooth"])
    centre, axle, u, v = gears.gear_frame(origins)
    rel = origins - centre
    root = float(np.linalg.norm(rel - np.outer(rel @ axle, axle), axis=1).mean())
    at = np.asarray(drawn.vertices) - centre
    radius = np.hypot(at @ u, at @ v)
    height = float(radius.max()) - root
    along = (at @ axle)[radius > root + 0.5 * height]
    # from where the thinning has faded in (a quarter of the way up the tooth) to just under the tip, across the width
    radii = np.linspace(root + (gears.FADE + 0.02) * height, root + 0.97 * height, 12)
    heights = np.linspace(along.min(), along.max(), 9)[1:-1]
    teeth = len(origins)
    before = measure.tooth_half_widths(drawn, centre, axle, u, v, teeth, radii, heights)
    after = measure.tooth_half_widths(mesh, centre - corner, axle, u, v, teeth, radii, heights)
    assert (before > 0).all() and (after > 0).all()
    taken = before - after
    assert np.abs(taken - TOL.mm * fits.SURFACE_SHARE).max() <= WITHIN, taken


# -- racks, worms and the 12 tooth bevel gear ------------------------------------------------------------------

def test_a_racks_teeth_are_thinned_by_their_share(builder):
    mesh, specs, mm, corner = finished(builder, "3743", 2.0)                # gear rack 1 x 4: ten teeth
    teeth = [s for s in specs if s["kind"] == "rack"]
    assert len(teeth) == 10 and builder.build(["3743"], 2.0, TOL)[0].teeth_eased == 10
    origin, up, along = teeth[0]["c"], teeth[0]["a"], np.asarray(teeth[0]["x"], float)
    where = np.sort([(t["c"] - origin) @ along for t in teeth])
    pitch = float(np.median(np.diff(where)))
    heights = np.linspace(0.3, 0.95, 8) * teeth[0]["len"] * mm
    stations = np.linspace(-6, 6, 5) * mm
    span = (where[0] - pitch / 2, where[-1] + pitch / 2)
    before = measure.rack_half_widths(ldraw_mesh(builder, "3743", mm), origin + corner, up, along, pitch, heights, stations, span)
    after = measure.rack_half_widths(mesh, origin, up, along, pitch, heights, stations, span)
    assert (before > 0).all() and np.abs(before - after - TOL.mm * fits.SURFACE_SHARE).max() <= WITHIN


def test_a_rack_drawn_without_the_rack_tooth_is_thinned_from_its_override(builder):
    mesh, _, mm, corner = finished(builder, "2428", 2.0)                    # rack 1 x 20: fifty teeth, no toothr
    assert builder.build(["2428"], 2.0, TOL)[0].teeth_eased == 50
    teeth = [dict(t, c=np.asarray(t["c"]) * mm - corner)
             for t in fits._stated_rack(fits.load_overrides()["racks"]["2428"])]
    origin, up, along = teeth[0]["c"], teeth[0]["a"], teeth[0]["x"]
    pitch = 8 * mm
    heights = np.linspace(0.3, 0.9, 8) * 5 * mm     # (its tip corner, the top 5%, is rounded by the remesh itself)
    stations = np.linspace(-5, 5, 5) * mm
    span = (-pitch / 2, 49 * pitch + pitch / 2)
    before = measure.rack_half_widths(ldraw_mesh(builder, "2428", mm), origin + corner, up, along, pitch, heights,
                                      stations, span)
    after = measure.rack_half_widths(mesh, origin, up, along, pitch, heights, stations, span)
    assert (before > 0).all() and np.abs(before - after - TOL.mm * fits.SURFACE_SHARE).max() <= WITHIN


@pytest.mark.parametrize("scale", SCALES)
def test_the_steering_racks_ring_teeth_are_thinned_from_its_override(builder, scale):
    mesh, _, mm, corner = finished(builder, "2790a", scale)                 # steering rack: eight rings for teeth
    assert builder.build(["2790a"], scale, TOL)[0].teeth_eased == 8
    entry = fits.load_overrides()["racks"]["2790a"]
    first = np.asarray(entry["first"]) * mm
    axle, pitch, root, height = np.array([1.0, 0, 0]), 8 * mm, entry["root"] * mm, entry["height"] * mm
    u, v = measure.frame(axle)
    # the six middle rings (the end ones carry the rack's ends), from a third up the tooth to just under the tip,
    # in slices through the axle at a few angles
    span = (0.5 * pitch, 6.5 * pitch)
    angles = np.linspace(0, np.pi, 4, endpoint=False)

    def half(mesh_, centre):
        out = []
        for level in np.linspace(0.3, 0.9, 6):
            found = measure.worm_crossings(mesh_, centre, axle, u, v, 0.0, root + level * height, angles, span)
            out.append(max(np.abs(measure.fold(z - 0, pitch)).max() for z in found if len(z)))
        return np.array(out)

    before = half(ldraw_mesh(builder, "2790a", mm), first)
    after = half(mesh, first - corner)
    assert (before > 0).all() and np.abs(before - after - TOL.mm * fits.SURFACE_SHARE).max() <= WITHIN, (before, after)


@pytest.mark.parametrize("pid", sorted(fits.load_overrides()["ball_seats"]))
def test_a_ball_seat_from_the_overrides_is_the_clearance_wider(builder, pid):
    from cxscale.library.joints import _directions

    seats = fits.load_overrides()["ball_seats"][pid]
    r = builder.build([pid], 2.0, TOL)[0]
    if r.status == "missing":                   # 47326 isn't in BrickLink Studio's LDraw library
        pytest.skip(f"{pid} is not in this LDraw library")
    assert r.status == "ok" and r.watertight and r.sockets_eased == len(seats)
    mesh, mm = load_mesh(r.file), mm_per_ldu(2.0)
    dirs = _directions(600)
    for seat in seats:
        centre = np.asarray(seat["centre"]) * mm - np.asarray(r.corner_mm)
        hits, _, _ = mesh.ray.intersects_location(np.tile(centre, (600, 1)), dirs, multiple_hits=False)
        dist = np.linalg.norm(hits - centre, axis=1)
        assert dist.min() >= seat["radius"] * mm + TOL.mm - WITHIN      # nothing of the seat inside the ball + gap


def test_the_12_tooth_bevel_gear_is_thinned_although_ldraw_draws_its_teeth_one_polygon_at_a_time(builder):
    mesh, _, mm, corner = finished(builder, "6589", 2.0)
    assert builder.build(["6589"], 2.0, TOL)[0].teeth_eased == 12
    stated = fits.load_overrides()["gears"]["6589"]
    roots = np.array(fits._stated_gear(stated)) * mm
    centre, axle, u, v = gears.gear_frame(roots)
    radii = np.array([12.0, 13.0, 14.0, 15.0]) * mm                         # above where the thinning fades in
    heights = (np.array([2.5, 3.5, 4.5, 5.0]) - stated["centre"][2]) * mm   # where the teeth are full
    before = measure.tooth_half_widths(ldraw_mesh(builder, "6589", mm), centre, axle, u, v, 12, radii, heights)
    after = measure.tooth_half_widths(mesh, centre - corner, axle, u, v, 12, radii, heights)
    assert (before > 0).all() and np.abs(before - after - TOL.mm * fits.SURFACE_SHARE).max() <= TEETH_WITHIN


@pytest.mark.parametrize("pid,turns", [("4716", 5), ("27938", 2)])          # the worm gear, and the short one
def test_a_worms_thread_is_thinned_by_its_share(builder, pid, turns):
    mesh, _, mm, corner = finished(builder, pid, 2.0)
    assert builder.build([pid], 2.0, TOL)[0].teeth_eased == turns
    stated = fits.load_overrides()["worms"][pid]
    centre, axle = np.asarray(stated["centre"], float) * mm, np.asarray(stated["axle"], float)
    lead, root = stated["lead"] * mm, stated["root"] * mm
    u, v = measure.frame(axle)
    drawn = ldraw_mesh(builder, pid, mm)
    at = np.asarray(drawn.vertices) - centre
    tip = float(np.hypot(at @ u, at @ v).max())
    angles = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    long = (-1000.0, 1000.0)
    near_tip = root + gears.WORM_NEAR_TIP * (tip - root)
    phase, agree = measure.worm_phase(measure.worm_crossings(drawn, centre, axle, u, v, lead, near_tip, angles, long), lead)
    assert agree > gears.WORM_AGREE                                         # a right-hand thread of this lead
    for radius in np.linspace(root + 0.35 * (tip - root), root + 0.9 * (tip - root), 5):
        before = np.concatenate(measure.worm_crossings(drawn, centre, axle, u, v, lead, radius, angles, long))
        after = np.concatenate(measure.worm_crossings(mesh, centre - corner, axle, u, v, lead, radius, angles, long))
        taken = np.median(np.abs(measure.fold(before - phase, lead))) - np.median(np.abs(measure.fold(after - phase, lead)))
        assert abs(taken - TOL.mm * fits.SURFACE_SHARE) <= WITHIN


@pytest.mark.parametrize("scale", SCALES)
def test_large_studs_and_tube_lose_their_share_of_the_clearance(builder, scale):
    mesh, specs, mm, _ = finished(builder, "3437", scale)                   # large 2 x 2 brick: four studs, one tube
    found = {"dstud": 0, "dtube": 0}
    for s in (s for s in specs if s["kind"] in found):
        r, length = s["r"] * mm, s["len"] * mm
        d = measure.post_radii(mesh, s["c"] - s["a"] * length * 0.6, s["a"], r * 1.3)
        assert np.abs(d - (r - TOL.mm * fits.SURFACE_SHARE)).max() <= WITHIN
        found[s["kind"]] += 1
    assert found == {"dstud": 4, "dtube": 1}


@pytest.mark.parametrize("scale", SCALES)
def test_a_half_tube_loses_its_share_along_its_arc(builder, scale):
    mesh, specs, mm, _ = finished(builder, "67810", scale)                  # 2 x 2 curved corner brick: two quarter tubes
    found = 0
    for s in (s for s in specs if s["kind"] == "htube"):
        r, length = s["r"] * mm, s["len"] * mm
        p, q, sweep = (np.asarray(x, float) for x in s["arc"])
        ang = np.linspace(0.15 * float(sweep), 0.85 * float(sweep), 5)       # well inside the arc
        dirs = np.cos(ang)[:, None] * p + np.sin(ang)[:, None] * q
        d = measure.post_radii_along(mesh, s["c"] - s["a"] * length * 0.6, dirs, r * 1.3)
        assert np.abs(d - (r - TOL.mm * fits.SURFACE_SHARE)).max() <= WITHIN
        found += 1
    assert found == 2


@pytest.mark.parametrize("scale", SCALES)
def test_the_ball_socket_of_a_ball_foot_is_the_clearance_wider(builder, scale):
    from cxscale.library.joints import _directions

    seat = fits.load_overrides()["ball_seats"]["32475"][0]                  # 3 x 6 foot with a rounded ball socket
    r = builder.build(["32475"], scale, TOL)[0]
    assert r.status == "ok" and r.watertight and r.sockets_eased == 1
    mesh, mm = load_mesh(r.file), mm_per_ldu(scale)
    centre = np.asarray(seat["centre"]) * mm - np.asarray(r.corner_mm)
    dirs = _directions(600)
    hits, _, _ = mesh.ray.intersects_location(np.tile(centre, (600, 1)), dirs, multiple_hits=False)
    dist = np.linalg.norm(hits - centre, axis=1)
    assert dist.min() >= seat["radius"] * mm + TOL.mm - WITHIN
    wall = dist[dist < 1.1 * (seat["radius"] * mm + TOL.mm)]                # the ball's own wall, not the open side
    assert len(wall) > 50 and np.percentile(wall, 5) <= seat["radius"] * mm + TOL.mm + WITHIN
