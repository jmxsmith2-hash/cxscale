"""Printers (each with its bed, AMS and fit-tested clearances) and the fit test that fills them in."""

import json
import re
import zipfile

import numpy as np
import pytest
import shapely
import trimesh
from fastapi.testclient import TestClient

from cxscale import cli
from cxscale.app.server import create_app
from cxscale.core import settings as st
from cxscale.core.scale import mm_per_ldu
from cxscale.core.tolerance import Tolerance
from cxscale.outputs import fittest
from cxscale.sets import store
from cxscale.sets.model import SetDef, SetPart

H = {"X-CXscale": "1"}


# -- printers ------------------------------------------------------------------------------------------------

def test_a_new_printer_copies_the_one_in_use_without_its_fit_tests():
    st.use_printer("First")
    s = st.load()
    s.bed_mm, s.ams_slots = (300.0, 300.0, 300.0), 8
    s.clearance_by_scale = {"2x": Tolerance.TIGHT}
    st.save(s)
    s = st.use_printer("H2D PETG")
    assert s.printer == "H2D PETG" and s.bed_mm == (300.0, 300.0, 300.0) and s.ams_slots == 8
    assert s.clearance_by_scale == {}


def test_switching_printers_swaps_bed_ams_and_clearances_and_keeps_each():
    st.use_printer("P2S PLA")
    st.set_clearance(2, Tolerance.TIGHT)
    s = st.use_printer("Big")
    s.bed_mm = (350.0, 320.0, 325.0)
    st.save(s)
    st.set_clearance(2, Tolerance.LOOSE)
    s = st.use_printer("P2S PLA")
    assert s.bed_mm == (256.0, 256.0, 256.0) and s.clearance_by_scale == {"2x": Tolerance.TIGHT}
    s = st.use_printer("Big")
    assert s.bed_mm == (350.0, 320.0, 325.0) and s.clearance_by_scale == {"2x": Tolerance.LOOSE}
    assert set(st.load().printers) == {"P2S PLA", "Big"}


def test_the_printer_in_use_cannot_be_removed():
    st.use_printer("A")
    st.use_printer("B")
    with pytest.raises(ValueError):
        st.remove_printer("B")
    with pytest.raises(KeyError):
        st.remove_printer("nope")
    assert set(st.remove_printer("A").printers) == {"B"}


def test_a_printer_needs_a_name():
    with pytest.raises(ValueError):
        st.use_printer("   ")


def test_a_bad_scale_is_refused():
    with pytest.raises(ValueError):
        st.set_clearance(2.25, Tolerance.TIGHT)


def test_the_set_comes_first_then_the_printer_then_the_sets_default():
    s = SetDef(id="t", name="t", parts=[SetPart(id="3001")], tolerance=Tolerance.LOOSE,
               tolerance_by_scale={"3x": Tolerance.SNUG})
    printer = {"2x": Tolerance.TIGHT, "3x": Tolerance.EASY}
    assert s.tolerance_for(3, printer) == Tolerance.SNUG       # the set's own choice there
    assert s.tolerance_for(2, printer) == Tolerance.TIGHT      # the printer's fit test
    assert s.tolerance_for(4, printer) == Tolerance.LOOSE      # the set's clearance for every scale
    assert s.tolerance_for(2) == Tolerance.LOOSE


# -- the fit test ----------------------------------------------------------------------------------------------

def _objects(path) -> list[str]:
    with zipfile.ZipFile(path) as z:
        model = z.read("3D/3dmodel.model").decode()
    return re.findall(r'<object id="\d+"[^>]*name="([^"]*)"', model)


def test_a_fit_test_has_each_joint_once_per_number_and_its_partners_once():
    r = fittest.make(1, [Tolerance.TIGHT, Tolerance.NORMAL, Tolerance.LOOSE])
    assert r.clearances == ["tight", "normal", "loose"] and r.joints == list(fittest.DEFAULT_ROWS)
    numbered = [p for p in r.pieces if p.number]
    hold = len(fittest.HOLD_LADDER)         # the pin hold row is numbered by its own ladder
    assert len(numbered) == 3 * 9 + hold and all(p.labeled for p in numbered)
    assert sorted(p.joint for p in r.pieces if p.number is None) == ["axle", "ball", "bar", "hip bar", "minifigure pin",
                                                                     "neck post", "pin", "pin hold hole"]
    names = _objects(r.file_3mf)
    assert len(names) == 3 * 9 + hold + 8
    assert any(n.startswith("2 pin hole (normal") for n in names)
    guide = (fittest.out_folder(1) / fittest.GUIDE_FILE).read_text()
    assert "2  normal  0.2 mm" in guide and "--pick N" in guide


def test_only_the_chosen_joints_are_made_and_the_plan_matches():
    plan = fittest.plan(3.24, None, ["studs", "pin"])
    r = fittest.make(3.24, chosen=["studs", "pin"])
    assert r.joints == ["studs", "pin"] and len(r.pieces) == plan["pieces"] == 5 * 3 + 1
    assert r.filament_g == pytest.approx(plan["filament_g"], rel=0.05)
    with pytest.raises(ValueError):
        fittest.joints(["gears"])


def test_a_looser_number_has_a_wider_hole():
    mm = mm_per_ldu(2)
    vols = [fittest._beam_hole("round", mm, t.mm, 0.0).volume for t in fittest.LADDER]
    assert vols == sorted(vols, reverse=True)


def test_the_ladder_needs_two_to_eight_clearances_and_runs_tight_to_loose():
    assert fittest.ladder([Tolerance.LOOSE, Tolerance.SNUG]) == [Tolerance.SNUG, Tolerance.LOOSE]
    with pytest.raises(ValueError):
        fittest.ladder([Tolerance.NORMAL, Tolerance.NORMAL])


def test_picking_a_number_keeps_it_for_the_printer_and_builds_use_it():
    st.use_printer("P2S PLA")
    fittest.make(2, [Tolerance.SNUG, Tolerance.TIGHT, Tolerance.EASY], chosen=["pin"])
    assert fittest.pick(2, 2) == Tolerance.TIGHT
    assert st.load().clearance_by_scale == {"2x": Tolerance.TIGHT}
    assert store.get("42233-6").tolerance_for(2, st.load().clearance_by_scale) == Tolerance.TIGHT
    with pytest.raises(ValueError):
        fittest.pick(2, 4)
    with pytest.raises(LookupError):
        fittest.pick(5, 1)


# -- window and command line -----------------------------------------------------------------------------------

def test_the_window_switches_printers_and_shows_where_a_clearance_comes_from():
    c = TestClient(create_app())
    r = c.put("/api/printer", json={"name": "H2D", "bed_mm": [350, 320, 325], "ams_slots": 8}, headers=H)
    assert r.status_code == 200 and r.json()["name"] == "H2D" and r.json()["bed_mm"] == [350, 320, 325]
    assert c.put("/api/printer/clearance", json={"scale": 3.24, "clearance": "easy"}, headers=H).status_code == 200
    state = c.get("/api/state").json()
    assert state["printer"]["clearance_by_scale"] == {"3.24x": "easy"}
    ex = next(x for x in state["sets"] if x["id"] == "42233-6")
    assert ex["grid"]["3.24x"] == "easy" and ex["grid_from"]["3.24x"] == "printer"
    assert ex["grid_from"]["2x"] == "default"
    assert c.put("/api/printer", json={"name": "x", "ams_slots": 0}, headers=H).status_code == 422
    assert c.delete("/api/printers/H2D", headers=H).status_code == 400


def test_the_window_plans_makes_and_picks_a_fit_test():
    c = TestClient(create_app())
    info = c.get("/api/fit-test", params={"scale": 1, "joints": "pin,clip"}).json()
    assert info["fit_test"] is None and info["plan"]["pieces"] == 5 * 2 + 2
    r = c.post("/api/fit-test", json={"scale": 1, "joints": ["pin"], "clearances": ["tight", "normal"]}, headers=H)
    assert r.status_code == 200 and r.json()["clearances"] == ["tight", "normal"]
    assert c.get("/api/fit-test", params={"scale": 1}).json()["fit_test"]["joints"] == ["pin"]
    r = c.post("/api/fit-test/pick", json={"scale": 1, "number": 2}, headers=H)
    assert r.json()["clearance"] == "normal" and r.json()["printer"]["clearance_by_scale"] == {"1x": "normal"}
    assert c.post("/api/fit-test/pick", json={"scale": 1, "number": 9}, headers=H).status_code == 400


def _cli(capsys, *argv) -> tuple[int, str]:
    with pytest.raises(SystemExit) as e:
        cli.main(list(argv))
    return e.value.code, capsys.readouterr().out


def test_the_command_line_printer_and_fit_test(capsys):
    code, out = _cli(capsys, "printer", "use", "P2S PLA", "--bed", "256x256x256", "--ams", "4")
    assert code == 0 and "* P2S PLA" in out
    code, out = _cli(capsys, "fit-test", "--scale", "1", "--joints", "pin", "--plan", "--json")
    assert code == 0 and json.loads(out)["pieces"] == 6
    code, out = _cli(capsys, "fit-test", "--scale", "1", "--joints", "pin", "--clearances", "tight,easy")
    assert code == 0 and "1  tight" in out
    code, out = _cli(capsys, "fit-test", "--scale", "1", "--pick", "2")
    assert code == 0 and "easy" in out
    code, out = _cli(capsys, "printer", "--json")
    assert json.loads(out)["printers"]["P2S PLA"]["clearance_by_scale"] == {"1x": "easy"}


def test_naming_the_printer_you_have_been_using_keeps_its_fit_tests():
    st.set_clearance(2, Tolerance.TIGHT)
    assert st.use_printer("P2S PLA").clearance_by_scale == {"2x": Tolerance.TIGHT}
    assert st.use_printer("Other").clearance_by_scale == {}


def test_a_fit_test_is_picked_for_the_printer_it_was_made_for():
    st.use_printer("A")
    fittest.make(1, [Tolerance.TIGHT, Tolerance.NORMAL], chosen=["pin"])
    st.use_printer("B")
    with pytest.raises(ValueError, match="made for A"):
        fittest.pick(1, 1)
    st.use_printer("A")
    assert fittest.pick(1, 1) == Tolerance.TIGHT


def test_a_printer_name_with_spaces_round_it_can_be_forgotten():
    st.use_printer("A")
    st.use_printer("B")
    assert set(st.remove_printer(" A ").printers) == {"B"}


# -- a clearance for each joint --------------------------------------------------------------------------------

def test_a_number_picked_for_one_joint_is_kept_beside_the_one_for_all():
    st.use_printer("P2S PLA")
    fittest.make(2, [Tolerance.SNUG, Tolerance.TIGHT, Tolerance.EASY], chosen=["studs", "pin"])
    assert fittest.pick(2, 2) == Tolerance.TIGHT
    assert fittest.pick(2, 3, "pin") == Tolerance.EASY
    s = st.load()
    assert s.clearance_by_scale == {"2x": Tolerance.TIGHT} and s.joint_clearances(2) == {"pin": 0.15}
    with pytest.raises(ValueError, match="no axle joint"):
        fittest.pick(2, 1, "axle")
    fittest.pick(2, 1)                  # one number for everything again forgets the joint's own
    assert st.load().joint_clearances(2) == {} and st.load().clearance_by_scale == {"2x": Tolerance.SNUG}


def test_a_joints_own_clearance_belongs_to_its_printer():
    st.use_printer("A")
    st.set_clearance(2, Tolerance.EASY, "studs")
    st.use_printer("B")
    assert st.load().joint_clearances(2) == {}
    assert st.use_printer("A").joint_clearances(2) == {"studs": 0.15, "tubes": 0.15}     # the fit test's pair
    with pytest.raises(ValueError):
        st.set_clearance(2, Tolerance.EASY, "gears")


def test_each_joint_is_cut_with_its_own_clearance():
    from cxscale.library import fits
    from cxscale.outputs import coupon

    mm = mm_per_ldu(2)
    block = coupon._block_with_hole("round", mm, 0.0)
    spec = {"kind": "round", "c": [0.0, 0.0, 0.0], "a": [0.0, 0.0, 1.0], "x": [1.0, 0.0, 0.0], "z": [0.0, 1.0, 0.0]}
    # the same hole: cut at the pin's own clearance it is wider than at the clearance for the rest
    base = fits.cut_clearance(block.copy(), "t", [spec], mm, 0.1, coupon.NO_OVERRIDES)[0]
    own = fits.cut_clearance(block.copy(), "t", [spec], mm, 0.1, coupon.NO_OVERRIDES, joint_mm={"pin": 0.3})[0]
    other = fits.cut_clearance(block.copy(), "t", [spec], mm, 0.1, coupon.NO_OVERRIDES, joint_mm={"axle": 0.3})[0]
    assert own.volume < base.volume and other.volume == pytest.approx(base.volume)


def test_the_mix_names_the_parts_folder_and_describes_the_build():
    from cxscale.core import tolerance

    mix = {"pin": 0.15, "studs": 0.2, "ball": 0.2}
    assert tolerance.joint_mix(Tolerance.NORMAL, mix) == {"pin": 0.15}
    assert tolerance.mix_tag(Tolerance.NORMAL, mix) == "-pin0.15"
    assert tolerance.mix_tag(Tolerance.NORMAL, {"pin": 0.2}) == ""
    assert tolerance.mix_tag(Tolerance.NORMAL, {"neck": 0.3, "hips": 0.15}) == "-hips0.15-neck0.3"
    assert tolerance.describe(Tolerance.TIGHT, mix) == "tight (studs 0.2 mm, pin 0.15 mm, ball 0.2 mm)"
    # bars are as drawn without a number, so the clearance for the rest is a number of their own; the walls follow
    # the tubes, so only a number apart from theirs is
    assert tolerance.mix_tag(Tolerance.NORMAL, {"walls": 0.2, "bar": 0.0}) == ""
    assert tolerance.mix_tag(Tolerance.NORMAL, {"bar": 0.2, "walls": 0.0}) == "-walls0-bar0.2"
    assert tolerance.mix_tag(Tolerance.NORMAL, {"tubes": 0.1, "walls": 0.1, "tubehole": 0.1}) == "-tubes0.1"
    assert tolerance.mix_tag(Tolerance.NORMAL, {"tubes": 0.1, "tubehole": 0.2}) == "-tubes0.1-tubehole0.2"
    # a figure's joints get at least 0.2 mm: at zero, 0.2 is no number of their own, and 0 is
    assert tolerance.mix_tag(Tolerance.ZERO, {"minifigure": 0.2}) == ""
    assert tolerance.mix_tag(Tolerance.ZERO, {"minifigure": 0.0}) == "-minifigure0"


@pytest.mark.parametrize("kind", ["minifigure", "hips", "neck"])
def test_the_minifigure_sockets_get_the_clearance_round_their_plug(kind):
    import numpy as np

    mm = mm_per_ldu(3)
    r, block, depth = fittest.MINIFIGURE_PLUGS[kind]
    m = fittest._minifigure_socket(mm, 0.2, kind)
    z = (block[2] - 4) * mm
    ang = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    dirs = np.c_[np.cos(ang), np.sin(ang), 0 * ang]
    hits = m.ray.intersects_location(np.tile([0, 0, z], (24, 1)), dirs, multiple_hits=False)[0]
    gap = np.linalg.norm(hits[:, :2], axis=1) - r * mm
    assert m.is_watertight and gap.min() > 0.18 and gap.max() < 0.21
    plug = fittest._minifigure_pin(mm, kind)
    assert plug.is_watertight and plug.extents[0] == pytest.approx((2 * r + 5) * mm)     # its foot


def test_a_minifigure_number_is_kept_whatever_it_is():
    from cxscale.sets import minifigures

    assert minifigures.joint_mm(Tolerance.TIGHT) == minifigures.MIN_JOINT_MM
    assert minifigures.joint_mm(Tolerance.TIGHT, {"minifigure": 0.05}) == 0.05
    assert minifigures.joint_note(Tolerance.TIGHT, {"minifigure": 0.05}) is None


def test_the_hips_and_neck_have_their_own_number_or_the_minifigure_one():
    from cxscale.minifigure import body
    from cxscale.sets import minifigures

    old = {"minifigure": 0.05}                      # kept before the hips and neck were on the fit test
    assert {minifigures.joint_mm(Tolerance.TIGHT, old, j) for j in ("minifigure", "hips", "neck")} == {0.05}
    own = {"minifigure": 0.05, "hips": 0.3}
    assert minifigures.joint_mm(Tolerance.TIGHT, own, "hips") == 0.3
    assert minifigures.joint_mm(Tolerance.TIGHT, own, "neck") == 0.05
    assert minifigures.joint_mm(Tolerance.TIGHT, {"neck": 0.15}, "minifigure") == minifigures.MIN_JOINT_MM
    # every joint of a figure is one of the three
    assert {minifigures.JOINT_OF.get(pair, "minifigure") for pair in body.JOINTS} == {"minifigure", "hips", "neck"}
    assert set(minifigures.JOINT_OF) <= set(body.JOINTS)


def test_the_window_and_command_line_pick_for_one_joint(capsys):
    c = TestClient(create_app())
    c.post("/api/fit-test", json={"scale": 1, "joints": ["pin", "ball"], "clearances": ["tight", "normal"]}, headers=H)
    r = c.post("/api/fit-test/pick", json={"scale": 1, "number": 2, "joint": "ball"}, headers=H)
    assert r.status_code == 200 and r.json()["printer"]["joint_clearance_by_scale"] == {"1x": {"ball": 0.2}}
    code, out = _cli(capsys, "fit-test", "--scale", "1", "--pick", "1", "--joint", "pin")
    assert code == 0 and "the pin joint" in out
    code, out = _cli(capsys, "printer")
    assert "1x ball 0.2 mm pin 0.1 mm" in out


def test_a_set_build_uses_the_printers_joint_clearances_unless_told_one(tmp_path):
    from cxscale.sets.run import build_set

    from .test_plates import builder, small_set

    st.use_printer("P2S PLA")
    st.set_clearance(1, Tolerance.TIGHT)
    st.set_clearance(1, Tolerance.EASY, "pin")
    b = builder(tmp_path)
    r = build_set(small_set(), 1, builder=b)
    assert r.clearance == "tight" and r.joint_clearances == {"pin": 0.15}
    assert b.is_cached("cube", 1, Tolerance.TIGHT, {"pin": 0.15})
    assert "-pin0.15-" in str(b.part_dir(1, Tolerance.TIGHT, {"pin": 0.15}))
    told = build_set(small_set(), 1, Tolerance.NORMAL, builder=b)       # a clearance given is for every joint
    assert told.clearance == "normal" and told.joint_clearances == {}


# -- Technic pins and axles apart from the studs ---------------------------------------------------------------

def test_technic_pins_and_axles_get_a_clearance_apart_from_the_studs():
    st.use_printer("P2S PLA")
    s = st.set_technic([3.24, 2], Tolerance.EASY)
    assert s.joint_clearances(3.24) == {"pin": 0.15, "axle": 0.15} == s.joint_clearances(2)
    s = st.set_technic([2], None)                     # back to the studs' clearance there
    assert s.joint_clearances(2) == {} and "2x" not in s.joint_clearance_by_scale
    assert st.load().joint_clearances(3.24) == {"pin": 0.15, "axle": 0.15}


def test_the_window_sets_technic_clearance_at_one_scale_or_every_scale_without_its_own():
    c = TestClient(create_app())
    st.set_clearance(2, Tolerance.LOOSE, "pin")       # 2x has its own (a fit test's): every scale leaves it
    r = c.put("/api/printer/technic-clearance", json={"scale": 3, "clearance": "easy", "every": True}, headers=H)
    per = r.json()["printer"]["joint_clearance_by_scale"]
    assert r.status_code == 200 and per["3x"] == per["10x"] == {"pin": 0.15, "axle": 0.15}
    assert per["2x"] == {"pin": 0.3}
    r = c.put("/api/printer/technic-clearance", json={"scale": 3, "clearance": None}, headers=H)
    assert "3x" not in r.json()["printer"]["joint_clearance_by_scale"]
    assert c.put("/api/printer/technic-clearance", json={"scale": 3, "clearance": "wobbly"}, headers=H).status_code == 400


def test_the_command_line_sets_technic_clearance(capsys):
    code, _ = _cli(capsys, "printer", "clearance", "easy", "--scale", "3.24", "--joint", "technic")
    assert code == 0 and st.load().joint_clearances(3.24) == {"pin": 0.15, "axle": 0.15}


def test_a_set_with_its_own_clearance_still_gets_the_printers_technic_clearance(tmp_path):
    from cxscale.sets.run import build_set

    from .test_plates import builder, small_set

    st.use_printer("P2S PLA")
    st.set_technic([1], Tolerance.EASY)
    s = small_set().model_copy(update={"tolerance_by_scale": {"1x": Tolerance.FIRM}})
    r = build_set(s, 1, builder=builder(tmp_path))
    assert r.clearance == "firm" and r.joint_clearances == {"pin": 0.15, "axle": 0.15}


NEW_ROWS = ["tubes", "tubehole", "walls", "teeth", "barhole", "grip"]


def test_the_parts_with_their_own_number_have_rows_too_tried_on_the_numbers_in_use_now():
    st.use_printer("P2S PLA")
    st.set_clearance(1, Tolerance.TIGHT, "studs")            # the studs and tubes fit at 0.1 mm
    st.set_fit([1], "bar", 0.05)
    r = fittest.make(1, [Tolerance.TIGHT, Tolerance.NORMAL], chosen=NEW_ROWS)
    assert r.joints == NEW_ROWS and r.partner_mm == {"studs": 0.1, "bar": 0.05, "pin": 0.2}
    numbered = sorted(p.joint for p in r.pieces if p.number == 1)
    assert numbered == ["bar hole", "gear", "gear", "hand grip", "tube cap", "tube hole", "wall cup"]
    assert all(p.labeled for p in r.pieces if p.number)
    assert sorted(p.joint for p in r.pieces if p.number is None) == [
        "1 x 1 stud", "1 x 1 stud for the tube holes", "blade", "gear board", "hilt", "stud plate for the tube caps"]
    guide = (fittest.out_folder(1) / fittest.GUIDE_FILE).read_text()
    assert "Cut with your studs number now (0.1 mm)" in guide and "wall cup N" in guide
    fittest.pick(1, 2, "walls")
    fittest.pick(1, 1, "teeth")
    assert st.load().joint_clearances(1) == {"studs": 0.1, "tubes": 0.1, "bar": 0.05, "walls": 0.2, "teeth": 0.1}
    fittest.pick(1, 2)                                       # one number for all: the bar keeps its own
    assert st.load().joint_clearances(1) == {"bar": 0.05}


def test_the_new_rows_pieces_are_cut_by_their_number():
    from cxscale.library import fits

    mm = mm_per_ldu(2)
    for piece in (fittest._tube_hole, fittest._wall_cup, fittest._gear, fittest._bar_hole, fittest._grip):
        vols = [piece(mm, t, 0.05).volume for t in (-0.1, 0.0, 0.2)]
        assert vols == sorted(vols, reverse=True) and vols[0] > vols[1] > vols[2], piece.__name__
    root = fittest.GEAR_PITCH_R - fittest.GEAR_DED
    plain = trimesh.creation.extrude_polygon(shapely.affinity.scale(fittest._gear_outline(), mm, mm, origin=(0, 0)), 3.2)
    teeth = [{"kind": "tooth", "c": [root * np.cos(a), root * np.sin(a), 0.0]} for a in np.arange(8) * np.pi / 4]
    assert fits.cut_clearance(plain, "g", teeth, mm, 0.1, {"extra_holes": {}, "abs_holes": {}})[1]["teeth"] == 8
    numbered, ok = fittest._number(fittest._on_bed(fittest._gear(mm, 0.2, 0.05)), "gear", 3)
    assert ok and numbered.is_watertight and len(numbered.split()) == 1
    assert fittest.plan(1, None, NEW_ROWS)["pieces"] == 7 * 5 + 6            # (two gears a number; a partner a row)


def test_a_tube_hole_piece_has_only_the_hole_inside_its_tube_cut():
    mm = mm_per_ldu(1)
    drawn, wide, narrow = (fittest._tube_hole(mm, t, 0.0) for t in (0.0, 0.2, -0.2))
    assert drawn.is_watertight and wide.is_watertight and narrow.is_watertight
    up = (fittest.THIN + 4.0) * mm                    # in the hole, up from its open end (the piece lies open side up)
    for piece, r in ((drawn, 6 * mm), (wide, 6 * mm + 0.1), (narrow, 6 * mm - 0.1)):
        hits = piece.ray.intersects_location([[0, 0, up]], [[1, 0, 0]])[0]
        assert np.linalg.norm(hits - [0, 0, up], axis=1).min() == pytest.approx(r, abs=0.01)
        out = piece.ray.intersects_location([[20 * mm, 0, up]], [[-1, 0, 0]])[0]
        assert 20 * mm - np.linalg.norm(out - [20 * mm, 0, up], axis=1).min() == pytest.approx(8 * mm, abs=0.01)
