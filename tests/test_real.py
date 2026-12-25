"""The real LDraw library and Blender. Run with ``pytest -m real`` (a minute or two)."""

import pytest

from cxscale.core import settings
from cxscale.core.tolerance import Tolerance
from cxscale.library.build import PartBuilder

pytestmark = pytest.mark.real


@pytest.fixture
def builder():
    if settings.ldraw_dir() is None or settings.blender_path() is None:
        pytest.skip("LDraw or Blender not found")
    return PartBuilder()


@pytest.mark.smoke
@pytest.mark.parametrize("scale", [1.0, 3.5])
def test_a_five_hole_beam_scales_and_gets_all_its_holes(builder, scale):
    r = builder.build(["32316"], scale, Tolerance.NORMAL)[0]
    assert r.status == "ok" and r.watertight and r.holes_cleared == 5
    # 14.4 x 16 x 78.4 mm at 2x (1x: 18 x 20 x 98 LDU)
    assert r.dims_mm == pytest.approx([18 * 0.4 * scale, 20 * 0.4 * scale, 98 * 0.4 * scale], abs=0.1 * scale)


def test_a_looser_clearance_removes_more(builder):
    tight = builder.build(["32316"], 2, Tolerance.TIGHT)[0]
    loose = builder.build(["32316"], 2, Tolerance.LOOSE)[0]
    assert loose.volume_mm3 < tight.volume_mm3


def test_a_part_with_a_stated_hole_gets_it(builder):
    assert builder.build(["32005"], 2, Tolerance.NORMAL)[0].holes_cleared == 2   # 6L link: an eye at each end


@pytest.mark.smoke
def test_a_brick_gets_its_studs_and_tubes_eased(builder):
    r = builder.build(["3001"], 2, Tolerance.NORMAL)[0]          # 2 x 4 brick: 8 studs, 3 tubes underneath
    assert r.status == "ok" and r.watertight
    assert (r.studs_eased, r.tubes_eased) == (8, 3)


def test_a_looser_clearance_takes_more_off_studs_and_tubes(builder):
    tight = builder.build(["3001"], 2, Tolerance.TIGHT)[0]
    loose = builder.build(["3001"], 2, Tolerance.LOOSE)[0]
    assert loose.volume_mm3 < tight.volume_mm3


@pytest.mark.smoke
@pytest.mark.parametrize("pid", ["3941", "4032a"])           # round 2 x 2 brick, round 2 x 2 plate
def test_round_parts_get_their_studs_and_center_tube_eased(builder, pid):
    tight = builder.build([pid], 2, Tolerance.TIGHT)[0]
    loose = builder.build([pid], 2, Tolerance.LOOSE)[0]
    assert tight.status == "ok" and loose.watertight
    assert (tight.studs_eased, tight.tubes_eased) == (loose.studs_eased, loose.tubes_eased) == (4, 1)
    assert loose.volume_mm3 < tight.volume_mm3


def test_a_plate_with_one_stud_and_no_tube(builder):
    r = builder.build(["3024"], 3.5, Tolerance.NORMAL)[0]
    assert (r.studs_eased, r.tubes_eased) == (1, 0)


@pytest.mark.parametrize("pid,teeth", [("3647", 8), ("4019", 16), ("32198", 20), ("3649", 40)])
def test_gears_get_every_tooth_eased(builder, pid, teeth):
    tight = builder.build([pid], 2, Tolerance.TIGHT)[0]
    loose = builder.build([pid], 2, Tolerance.LOOSE)[0]
    assert tight.status == loose.status == "ok" and loose.watertight
    assert (tight.teeth_eased, loose.teeth_eased) == (teeth, teeth)
    assert loose.volume_mm3 < tight.volume_mm3


@pytest.mark.parametrize("pid", ["61252", "6019", "4085a", "4085c", "11476", "30237"])
def test_clip_parts_get_their_bar_bore_widened(builder, pid):
    tight = builder.build([pid], 2, Tolerance.TIGHT)[0]
    loose = builder.build([pid], 2, Tolerance.LOOSE)[0]
    assert tight.status == "ok" and loose.watertight
    assert (tight.clips_eased, loose.clips_eased) == (1, 1)
    assert loose.volume_mm3 < tight.volume_mm3


@pytest.mark.parametrize("pid,places", [("3001", 8), ("3004", 2), ("3005", 1), ("3024", 1), ("3039", 4), ("3069b", 2),
                                        ("3794b", 2), ("87580", 4), ("15573", 2),      # (jumpers: their studs are off the grid)
                                        ("4162", 8), ("85984", 2),                     # (a long tile, a slope: no studs on top)
                                        ("4081b", 1), ("6019", 1), ("63868", 2)])      # (a clip hanging below the plate)
def test_the_inside_walls_move_back_where_a_stud_goes_by_the_tubes_number(builder, pid, places):
    drawn = builder.build([pid], 2, Tolerance.NORMAL, joints={"walls": 0.0})[0]
    eased = builder.build([pid], 2, Tolerance.NORMAL)[0]
    looser = builder.build([pid], 2, Tolerance.NORMAL, joints={"tubes": 0.3})[0]
    assert drawn.walls_eased == 0 and (eased.walls_eased, eased.status) == (places, "ok") and eased.watertight
    assert looser.volume_mm3 < eased.volume_mm3 < drawn.volume_mm3 and looser.walls_eased == places
    assert (eased.studs_eased, eased.tubes_eased) == (drawn.studs_eased, drawn.tubes_eased)


@pytest.mark.parametrize("pid,holes", [("32524", 7), ("32140", 6)])
def test_a_beams_pin_holes_are_left_to_the_pin_number_by_the_inside_walls(builder, pid, holes):
    """A studless beam has no underside a stud presses on, only pin holes a stud could go into, which have the pin
    number: the walls' easing, off the grid by 1 LDU on its beveled ends, cut each hole's mouth lopsided."""
    loose = builder.build([pid], 2, Tolerance.NORMAL, joints={"tubes": 0.3, "walls": 0.3})[0]
    plain = builder.build([pid], 2, Tolerance.NORMAL, joints={"walls": 0.0})[0]
    assert (loose.walls_eased, loose.holes_cleared, loose.status) == (0, holes, "ok") and loose.watertight
    assert loose.volume_mm3 == pytest.approx(plain.volume_mm3, abs=0.05)


@pytest.mark.parametrize("pid,pins", [("4600", 2), ("4624", 0)])
def test_a_wheel_pins_shaft_is_thinned_up_to_its_lip(builder, pid, pins):
    """The plate's two wheel pins lose the wheel pin number off their shafts and keep their lips; the wheel that
    goes on them has no pin of its own."""
    import numpy as np
    import trimesh

    r = builder.build([pid], 2, Tolerance.NORMAL)[0]
    drawn = builder.build([pid], 2, Tolerance.NORMAL, joints={"wheelpin": 0.0})[0]
    assert r.status == "ok" and r.watertight and r.wheelpins_eased == pins and drawn.wheelpins_eased == 0
    if pins:
        m = trimesh.load(r.file)
        mid = m.bounds.mean(axis=0)

        def radius(x):
            v = m.section(plane_origin=(x, 0, 0), plane_normal=(1, 0, 0)).vertices[:, 1:]
            return float(np.linalg.norm(v - (v.min(axis=0) + v.max(axis=0)) / 2, axis=1).max())
        for side in (1, -1):
            assert radius(mid[0] + side * 22) == pytest.approx(3.2 - 0.2, abs=0.03)     # 4 LDU at 2x, less 0.2
            assert radius(mid[0] + side * 26.8) == pytest.approx(3.47, abs=0.03)        # the lip, 4.33 LDU
        assert drawn.volume_mm3 - r.volume_mm3 > 2 * 0.2 * 2 * np.pi * 3.1 * 6     # more than 6 mm of each shaft


@pytest.mark.parametrize("pid,bores", [("3003", 1), ("3001", 3), ("3941", 1), ("2357", 0)])
def test_each_tube_hole_a_stud_has_room_in_is_widened_by_the_tubes_share(builder, pid, bores):
    """A 2 x 2's tube between its studs, a 2 x 4's three, a round 2 x 2's short tube under its axle hole; a corner
    brick's solid posts have none."""
    import numpy as np
    import trimesh

    drawn = builder.build([pid], 3, Tolerance.NORMAL, joints={"tubehole": 0.0})[0]
    r = builder.build([pid], 3, Tolerance.NORMAL)[0]
    assert r.status == "ok" and r.watertight and drawn.tubeholes_eased == 0 and r.tubeholes_eased == bores
    if pid in ("3003", "3941"):                                 # the tube is in the middle
        m = trimesh.load(r.file)
        c = -np.array(r.corner_mm)
        c[1] = m.bounds[1][1] - 2 * 1.2
        near = [np.linalg.norm(m.ray.intersects_location([c], [[np.cos(a), 0, np.sin(a)]])[0] - c, axis=1).min()
                for a in np.radians([30, 60, 120, 150, 210, 240, 300, 330])]       # (between an axle hole's arms)
        assert np.mean(near) == pytest.approx(6 * 1.2 + 0.1, abs=0.01)


@pytest.mark.parametrize("pid", ["4073", "3062b", "98138"])      # round 1 x 1 plate (a tube), brick and tile (antistuds)
def test_a_round_1x1_opens_where_the_stud_below_goes_in_by_the_tubes_share(builder, pid):
    import numpy as np
    import trimesh

    r = builder.build([pid], 3, Tolerance.NORMAL)[0]
    assert r.status == "ok" and r.watertight and r.tubeholes_eased == 1
    m = trimesh.load(r.file)
    c = np.array([0.0, 0.0, 0.0]) - np.array(r.corner_mm)
    c[1] = m.bounds[1][1] - 2 * 1.2                           # 2 LDU up into it from below, at 3x
    near = [np.linalg.norm(m.ray.intersects_location([c], [[np.cos(a), 0, np.sin(a)]])[0] - c, axis=1).min()
            for a in np.linspace(0, 2 * np.pi, 12, endpoint=False)]
    assert np.mean(near) == pytest.approx(6 * 1.2 + 0.1, abs=0.01)      # 7.2 mm and half of Normal's 0.2


def test_a_lightsaber_hilt_takes_a_blade_in_each_end_and_a_hand_holds_it(builder):
    hilt, blade, hand = builder.build(["64567a", "30374", "3820"], 3, Tolerance.NORMAL, joints={"bar": 0.1})
    assert (hilt.barholes_eased, hilt.bars_eased) == (2, 1)      # a hollow stud each end, and the grip between
    assert blade.bars_eased == 1 and hand.grips_eased == 1
    assert hilt.watertight and blade.watertight and hand.watertight
    drawn = builder.build(["30374"], 3, Tolerance.NORMAL)[0]
    assert drawn.bars_eased == 0 and blade.volume_mm3 < drawn.volume_mm3


@pytest.mark.parametrize("pid", ["14419", "14704", "63082", "98263"])
def test_ball_socket_parts_get_their_cavity_widened(builder, pid):
    tight = builder.build([pid], 2, Tolerance.TIGHT)[0]
    loose = builder.build([pid], 2, Tolerance.LOOSE)[0]
    assert tight.status == "ok" and loose.watertight
    assert (tight.sockets_eased, loose.sockets_eased) == (1, 1)
    assert loose.volume_mm3 < tight.volume_mm3


def test_every_stud_of_a_brick_gets_the_emblem_and_keeps_its_fit(tmp_path):
    from .test_emblem import C_AND_BAR

    if settings.ldraw_dir() is None or settings.blender_path() is None:
        pytest.skip("LDraw or Blender not found")
    svg = tmp_path / "logo.svg"
    svg.write_text(C_AND_BAR, encoding="utf-8")
    marked = PartBuilder(settings=settings.Settings(emblem_svg=str(svg)))
    r = marked.build(["3001"], 3.24, Tolerance.NORMAL)[0]
    plain = PartBuilder().build(["3001"], 3.24, Tolerance.NORMAL)[0]
    assert r.status == "ok" and r.watertight and r.studs_engraved == 8
    assert (r.studs_eased, r.tubes_eased) == (plain.studs_eased, plain.tubes_eased) == (8, 3)
    assert r.volume_mm3 < plain.volume_mm3 and plain.studs_engraved == 0
    assert r.dims_mm == plain.dims_mm
    assert marked.build(["3024"], 1.0, Tolerance.NORMAL)[0].studs_engraved == 1      # every scale gets it now


def test_a_sets_minifigure_goes_together_with_room_at_every_joint(builder):
    """Set 8017's way: hips and legs split from 73200b-f1, built at zero clearance; every joint still clears."""
    import numpy as np
    import trimesh

    from cxscale.core.scale import mm_per_ldu
    from cxscale.library.geometry import load_mesh
    from cxscale.minifigure import body
    from cxscale.sets import minifigures

    scale, tol = 2.0, Tolerance.ZERO
    slot = {"973": "torso", "3818": "arm_right", "3819": "arm_left", "3820": "hand_left", "3815b": "hips",
            "3816c": "leg_right", "3817c": "leg_left", "3626c": "head"}
    res = {r.pid: r for r in builder.build(list(slot), scale, tol)}
    out, cut_for, warnings = minifigures.cut_joints(res, builder, scale, tol)
    assert not warnings
    assert set(cut_for["973"]) == {"3818", "3819", "3815b"} and cut_for["3626c"] == ["973"]
    assert cut_for["3817c"] == cut_for["3816c"] == ["3815b"] and cut_for["3818"] == ["3820"]
    mm, place = mm_per_ldu(scale), body.placements()

    def placed(pid, which, at=None):
        m = load_mesh(which[pid].file).copy()
        p = place[at or slot[pid]].copy()
        p[:3, 3] *= mm
        return m.apply_transform(p @ trimesh.transformations.translation_matrix(which[pid].corner_mm))

    for sock, plugs in cut_for.items():
        assert out[sock].watertight
        for plug in plugs:
            at = next(p for s, p in body.JOINTS if s == slot[sock] and p in minifigures.slots_of(res[plug].name, plug))

            def overlap(which, sock=sock, plug=plug, at=at):
                return trimesh.boolean.intersection([placed(sock, which), placed(plug, res, at)],
                                                    engine="manifold")

            # the uncut parts go into each other (the head's neck into the torso by 0.06 mm3 now the solids are
            # refined onto LDraw's surface: the voxel remesh's bulge made it more; a leg into the hips by 0.018 mm3
            # now the legs are exact, within 0.002% of their voxel volume)
            assert overlap(res).volume > 0.01, (sock, plug)
            # what is left is only where faces touch (an arm's side on the torso, the hips on a leg's round top):
            # LDraw draws them a hair into each other and the cut leaves them alone, so no part gets the other's
            # outline carved into it. That is a film, never anything that goes in.
            left = overlap(out)
            if len(left.faces):
                film = np.abs(trimesh.proximity.signed_distance(placed(sock, out), left.sample(4000)))
                assert film.max() < 0.08, (sock, plug, film.max())


@pytest.mark.smoke
# a round 2 x 2 brick (reinforced) and a connector, refined all the way; and an arrow shaft, 123 mm long at 2x, whose
# refine (LDraw's 2024 shape of it, with Blender 4.0) has a round that would open a crack: it is undone, and from then
# on only edges more than ``bl_remesh.REFINE_FAR`` (10) refine distances off are split, by design (0.003 mm no print
# shows). The library CI uses draws the old shaft, which refines all the way, and meets the closer bound as well.
@pytest.mark.parametrize(("pid", "reach"), [("6143", 1.5), ("10197", 1.5), ("32133", 10)])
def test_a_voxel_solid_lies_on_ldraws_surface_to_a_few_microns(builder, pid, reach):
    """The solid Blender makes is refined onto LDraw's surface (bl_remesh ``crease`` and ``refine``): almost all of it
    within ``reach`` refine distances, and its sharp edges and curves within five hundredths of a millimeter at 2x."""
    import json

    import numpy as np
    import trimesh

    from cxscale.core.scale import mm_per_ldu
    from cxscale.library.geometry import load_mesh, weld

    assert builder.make_solids([pid], 2.0)[0].status == "ok"
    wt = builder.watertight_dir()
    meta = json.loads((wt / f"{pid}.meta.json").read_text())
    if meta["solid"] == "exact":    # this LDraw library draws it closed (BrickLink Studio's 6143 is), so no Blender
        pytest.skip(f"{pid} is exact with this LDraw library: there is no voxel solid to measure")
    assert meta["solid"] == "voxel"
    tris, _ = builder.library.load_part(builder.library.resolve_part(pid))
    v, f = weld(tris)
    ldraw = trimesh.Trimesh(v * mm_per_ldu(meta["scale"]), f, process=False)
    points, _ = trimesh.sample.sample_surface(load_mesh(wt / f"{pid}.stl"), 20000, seed=1)
    off = trimesh.proximity.closest_point(ldraw, points)[1] / (meta["scale"] / 2)     # as at 2x
    refine = builder.settings.remesh_refine_mm_per_scale * 2
    # 32133's last half percent: 0.0155 mm with Ubuntu's Blender 4.0, 0.045 with Blender 5.3 on Windows (0.028 with
    # BrickLink Studio's library), and its 95th percentile 0.0025, a quarter of a micron past the refine distance; with
    # LDraw's 2024 shaft, 0.026 and 0.0061: all far under a layer
    assert np.percentile(off, 95) <= refine * reach and np.percentile(off, 99.5) <= 0.05


@pytest.mark.parametrize(("pid", "sockets"), [("47325", 1), ("47296", 2), ("61053", 2), ("61054", 2)])
def test_the_open_ball_sockets_are_made_by_winding_number_and_eased(builder, pid, sockets):
    """Blender's remesh left these open (47325 at 1,850 mm³ at 2x): made by winding number (library/winding.py)."""
    r = builder.build([pid], 2, Tolerance.NORMAL)[0]
    assert r.status == "ok" and r.watertight and r.solid == "winding"
    assert r.sockets_eased == sockets


def test_a_hand_clicks_into_a_printed_arm_and_turns_there(builder):
    """The hand's post gets a barb (``minifigure.wrist``) and the arm's bore a groove for it: seated, the hand
    touches nothing and turns; pulled out, the barb has to squeeze past the bore's mouth. As LDraw draws it, it
    slides out."""
    import numpy as np
    import trimesh

    from cxscale.core.scale import mm_per_ldu
    from cxscale.library.geometry import load_mesh, manifold
    from cxscale.minifigure import body
    from cxscale.sets import minifigures

    scale, tol = 3.24, Tolerance.NORMAL
    res = {r.pid: r for r in builder.build(["3818", "3820"], scale, tol)}
    out, cut_for, warnings = minifigures.cut_joints(res, builder, scale, tol)
    assert not warnings and cut_for["3818"] == ["3820"] and out["3820"].file != res["3820"].file
    mm, place = mm_per_ldu(scale), body.placements()

    def placed(r, slot):
        p = place[slot].copy()
        p[:3, 3] *= mm
        return manifold(load_mesh(r.file).copy().apply_transform(
            p @ trimesh.transformations.translation_matrix(r.corner_mm)))

    arm = placed(out["3818"], "arm_right")
    out_along = place["hand_right"][:3, :3] @ np.array([0.0, 0.0, -1.0]) * mm    # the post's way out of the arm
    for hand, holds in ((placed(out["3820"], "hand_right"), True), (placed(res["3820"], "hand_right"), False)):
        assert (arm ^ hand).volume() < 0.03          # (at most a film where the cuff lies on the arm's end)
        caught = max((arm ^ hand.translate(tuple(out_along * d))).volume() for d in np.arange(0.5, 8, 0.5))
        assert (caught > 1.0) if holds else (caught < 0.05), caught
