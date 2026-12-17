"""Technic pins shaped to print (``library/pins.py``): a lip a set number of mm proud of the hole, a collar that
seats, a fillet where pins snap, laid down solid; holes that print round; and the pin hold setting and fit test row."""

import json

import numpy as np
import pytest
import trimesh
from fastapi.testclient import TestClient

from cxscale import cli
from cxscale.app.server import create_app
from cxscale.core import settings as st
from cxscale.core.scale import mm_per_ldu
from cxscale.core.tolerance import GRIP_MM, check_grip, grip_tag
from cxscale.library import pins
from cxscale.outputs import bambu, fittest

H = {"X-CXscale": "1"}
SCALES = (1.0, 3.24, 10.0)


def _rmax(mesh, y: float) -> float:
    """The widest the pin is at ``y`` along its axis (its own frame: the axis is y)."""
    v = np.asarray(mesh.section(plane_origin=[0, y, 0], plane_normal=[0, 1, 0]).vertices)
    return float(np.hypot(v[:, 0], v[:, 2]).max())


def _rmin(mesh, y: float) -> float:
    v = np.asarray(mesh.section(plane_origin=[0, y, 0], plane_normal=[0, 1, 0]).vertices)
    return float(np.hypot(v[:, 0], v[:, 2]).min())


def _lip(mesh, mm: float) -> float:
    return max(_rmax(mesh, -(fittest.TIP - t) * mm) for t in np.linspace(0.05, 2.5, 40))


# -- the pin end ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("scale", SCALES)
def test_the_lip_stands_the_hold_proud_of_the_hole_and_never_past_ldraws(scale):
    mm = mm_per_ldu(scale)
    for tol, grip in ((0.2, 0.12), (0.3, 0.05), (0.1, 0.2)):
        pin = fittest._test_pin(mm, tol, grip, lie=False)
        assert pin.is_watertight
        want = min(pins.SHAFT_LDU * mm + tol + grip, fittest.LIP[0] * mm)       # LDraw's own lip at most
        assert _lip(pin, mm) == pytest.approx(want, abs=0.02)


def test_at_1x_the_lip_is_as_ldraw_draws_it():
    mm = mm_per_ldu(1)
    assert _lip(fittest._test_pin(mm, 0.2, 0.12, lie=False), mm) <= fittest.LIP[0] * mm + 1e-3


@pytest.mark.parametrize("scale", SCALES)
def test_the_collar_is_smaller_than_its_recess_by_the_clearance(scale):
    mm = mm_per_ldu(scale)
    for tol in (0.0, 0.2, 0.3):
        pin = fittest._test_pin(mm, tol, GRIP_MM, lie=False)
        gap = max(tol, pins.COLLAR_GAP_MM)
        assert _rmax(pin, -1 * mm) == pytest.approx(fittest.RECESS[0] * mm - gap, abs=0.01)


@pytest.mark.parametrize("scale", SCALES)
def test_the_shaft_wall_and_slot_are_kept_and_a_fillet_meets_the_collar(scale):
    mm = mm_per_ldu(scale)
    tol = 0.2
    pin = fittest._test_pin(mm, tol, GRIP_MM, lie=False)
    hole = pins.SHAFT_LDU * mm + tol
    assert _rmax(pin, -10 * mm) == pytest.approx(fittest.SHAFT * mm, abs=0.01)      # nothing thinner
    assert _rmin(pin, -10 * mm) == pytest.approx(fittest.HOLLOW * mm, abs=0.01)
    slot = pin.section(plane_origin=[0, -15 * mm, 0], plane_normal=[0, 1, 0])
    assert len(slot.to_2D()[0].polygons_full) == 2                                    # two prongs
    front = -2 * mm + max(tol, pins.COLLAR_GAP_MM)                                    # the collar's front
    assert _rmax(pin, front - 0.1) > fittest.SHAFT * mm + 0.1                          # the fillet
    for y in np.linspace(-(fittest.TIP - fittest.LIP[1] - 0.5) * mm, front - 0.01, 30):
        assert _rmax(pin, y) <= hole + 1e-3                                           # it all goes in the hole,
                                                                                     # the fillet too


def test_a_pin_end_drawn_by_hand_is_shaped_from_the_overrides():
    """61184 (pin 1/2 with bar 2L, 8017's guns) draws its pin end without connect.dat: the overrides place one."""
    stated = fittest.fits.load_overrides()["pin_ends"]["61184"]
    (spec,) = fittest.fits.stated_pin_ends(stated)
    assert spec["kind"] == "pin" and spec["prim"] == "connect" and pins.ends([spec]) == [spec]
    assert np.allclose(spec["a"], [1.0, 0.0, 0.0]) and np.allclose(spec["c"], [0.0, 0.0, 0.0])
    assert np.allclose(spec["z"], [0.0, 1.0, 0.0]) or np.allclose(spec["z"], [0.0, -1.0, 0.0])   # the slot is across Y


# -- laid down, solid -----------------------------------------------------------------------------------------

PIN = {"kind": "pin", "prim": "connect", "c": [0.0, 0.0, 0.0], "a": [1.0, 0.0, 0.0], "x": [0.0, 0.0, -1.0],
       "z": [0.0, 1.0, 0.0], "rs": 1.0, "n": 1.0}
OTHER_END = {**PIN, "a": [-1.0, 0.0, 0.0], "x": [0.0, 0.0, 1.0]}
AXLE = {"kind": "axle", "c": [0.0, 0.0, 0.0], "a": [-1.0, 0.0, 0.0], "x": [0.0, 1.0, 0.0], "z": [0.0, 0.0, -1.0]}


def test_a_loose_pin_lies_with_its_slots_open_to_the_plate():
    down = pins.lie_down("Technic Pin", [PIN, OTHER_END])
    assert down is not None and abs(float(down @ PIN["x"])) == pytest.approx(1.0)     # in the slot's plane
    rot = pins.lying_rotation(down, [PIN, OTHER_END])
    assert np.linalg.det(rot) == pytest.approx(1.0) and rot @ down == pytest.approx([0, 0, -1])
    assert abs(rot[0] @ PIN["a"]) == pytest.approx(1.0)                                # along the plate


def test_an_axle_pin_lies_with_its_cross_turned_45_degrees():
    down = pins.lie_down("Technic Axle Pin", [PIN, AXLE])
    assert down is not None
    assert abs(float(down @ AXLE["x"])) == pytest.approx(np.sqrt(0.5)) == abs(float(down @ AXLE["z"]))


def test_the_way_a_pin_lies_follows_its_slot_not_its_primitives_axes():
    mm = mm_per_ldu(3.24)
    pin = fittest._test_pin(mm, 0.2, GRIP_MM, lie=False)        # its slot is thin along z
    told = {**fittest.CONNECT, "x": [0.0, 0.0, 1.0], "z": [1.0, 0.0, 0.0]}  # a primitive whose axes say otherwise
    assert abs(pins.lie_down("Technic Pin", [told])[2]) == pytest.approx(1.0)              # by its axes alone
    assert abs(pins.lie_down("Technic Pin", [told], pin, mm)[0]) == pytest.approx(1.0)     # by the slot it has


@pytest.mark.parametrize("name, stored", [
    ("Technic Pin 1/2", [PIN, {"kind": "stud", "c": [0, 0, 0], "a": [0, 1, 0]}]),    # a stud on it
    ("Technic Pin Joiner Round", [PIN]),                                              # not a loose pin
    ("Brick 1 x 2 with Pin", [PIN]),
    ("Technic Pin", [PIN, {**PIN, "c": [0.0, 10.0, 0.0], "a": [-1.0, 0.0, 0.0]}]),     # ends not on one line
])
def test_other_parts_stand_as_they_are_chosen(name, stored):
    assert pins.lie_down(name, stored) is None


def test_a_laid_pin_rests_on_a_flat_and_keeps_its_prongs_apart():
    mm = mm_per_ldu(3.24)
    pin = fittest._test_pin(mm, 0.2, GRIP_MM)
    assert pin.is_watertight
    bottom = pin.bounds[0][2]
    shaft_bottom = -fittest.SHAFT * mm                  # where the round shaft would touch the plate, unflattened
    assert bottom > shaft_bottom + 0.1
    near = pin.section(plane_origin=[pin.bounds[0][0] + 1.0, 0, 0], plane_normal=[1, 0, 0])
    assert len(near.to_2D()[0].polygons_full) == 2      # the slot open top to bottom: prongs side by side


def test_pins_and_axles_print_solid_and_a_brick_with_a_pin_gets_walls():
    solid = {"wall_loops": str(bambu.STRONG_WALLS), "sparse_infill_density": "100%"}
    assert bambu.strength_settings("Technic Pin with Friction and Slots", 2) == solid
    assert bambu.strength_settings("Technic Axle  4", 0) == solid
    assert bambu.strength_settings("Technic Brick 1 x 2 with Pin", 1) == {"wall_loops": str(bambu.STRONG_WALLS)}
    assert bambu.strength_settings("Technic Pin Joiner Round", 0) == {}
    assert bambu.strength_settings("Brick 2 x 4", 0) == {}


# -- holes ----------------------------------------------------------------------------------------------------

def _top(mesh, mm: float) -> float:
    """How high the hole through the beam slice reaches, above its axis, halfway along."""
    sec = mesh.section(plane_origin=[0, 0, 0], plane_normal=[1, 0, 0])
    v = np.asarray(sec.vertices)
    inner = v[np.hypot(v[:, 1], v[:, 2] - fittest.BEAM / 2 * mm) < fittest.BEAM / 2 * mm * 0.9]
    return float(inner[:, 2].max() - fittest.BEAM / 2 * mm)


def test_a_hole_on_its_side_gets_a_pointed_top_and_a_standing_one_does_not():
    mm, tol = mm_per_ldu(3.24), 0.2
    r = pins.SHAFT_LDU * mm + tol
    lying = fittest._beam_hole("round", mm, tol, 0.0)
    standing = fittest._beam_hole("round", mm, tol, 0.0, up=np.array([1.0, 0.0, 0.0]))
    assert _top(lying, mm) > r + 0.2
    assert _top(standing, mm) == pytest.approx(r, abs=0.02)


def _bore_r(hole, mm, x, centre):
    v = np.asarray(hole.section(plane_origin=[x, 0, 0], plane_normal=[1, 0, 0]).vertices)
    d = np.hypot(v[:, 1] - centre[0], v[:, 2] - centre[1])
    return float(d[d < fittest.RECESS[0] * mm - 0.05].max())


def test_the_edge_a_pins_lip_hooks_behind_is_kept_square():
    """A bevel there lets the lip slide back out as easily as it went in."""
    mm, tol = mm_per_ldu(3.24), 0.2
    centre = (0.0, fittest.BEAM / 2 * mm)
    floor = (fittest.BEAM / 2 - fittest.RECESS[1]) * mm         # the recess floor: where the bore ends
    for up in (np.array([1.0, 0.0, 0.0]), np.array([0.0, 0.0, 1.0])):     # standing and on its side
        hole = fittest._beam_hole("round", mm, tol, 0.0, up=up)
        assert _bore_r(hole, mm, floor - 0.05, centre) == pytest.approx(_bore_r(hole, mm, 0.0, centre), abs=0.02)


def test_only_a_mouth_on_the_plate_is_bevelled():
    mm, tol = mm_per_ldu(3.24), 0.2
    r = pins.SHAFT_LDU * mm + tol
    block = trimesh.creation.box(extents=[10 * mm, 30 * mm, 30 * mm])
    block.apply_translation([5 * mm, 0, 0])                     # from x = 0 (the plate) to 10 LDU
    spec = {"kind": "round", "c": np.zeros(3), "a": np.array([1.0, 0, 0]), "x": np.array([0, 1.0, 0]),
            "z": np.array([0, 0, 1.0])}
    bore = trimesh.creation.cylinder(radius=r, height=40 * mm, sections=128)
    bore.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [0, 1.0, 0]))
    bored = fittest.fits.subtract(block, [bore])[0]
    eased, done = fittest.fits.ease_holes(bored, [spec], [tol], mm, 10 * mm, up=np.array([1.0, 0, 0]))
    assert done["mouths"] == 1
    assert _bore_r(eased, mm, 0.05, (0.0, 0.0)) > r + 0.1      # on the plate: bevelled
    assert _bore_r(eased, mm, 10 * mm - 0.05, (0.0, 0.0)) == pytest.approx(r, abs=0.02)   # the top: square


def test_an_axle_hole_gets_its_corners_notched():
    mm, tol = mm_per_ldu(3.24), 0.2
    plain = fittest.coupon._box(fittest.BEAM, fittest.BEAM, 0, fittest.BEAM, mm).volume
    eased = fittest._beam_hole("axle", mm, tol, 0.0)
    nominal = fittest.fits.CUTTERS["axle"](mm, tol, fittest.BEAM * mm).volume
    assert plain - eased.volume > nominal          # more taken out than the widened cross alone


# -- the setting, the window and the command line --------------------------------------------------------------

def test_the_pin_hold_is_part_of_the_parts_folder_name():
    assert grip_tag(0.12) == "-g0.12"
    with pytest.raises(ValueError):
        check_grip(0.9)


def test_a_fit_tested_hold_wins_at_its_scale():
    st.set_pin_grip([], 0.18)
    st.set_pin_grip([3.24], 0.08, tested=True)
    s = st.load()
    assert s.pin_grip(3.24) == 0.08 and s.pin_grip(2) == 0.18
    st.set_pin_grip([3.24], None, tested=True)
    assert st.load().pin_grip(3.24) == 0.18


def test_the_fit_test_hold_row_is_numbered_and_picked():
    r = fittest.make(1, chosen=["hold"])
    assert r.joints == ["hold"] and r.holds_mm == list(fittest.HOLD_LADDER)
    numbered = [p for p in r.pieces if p.number]
    assert len(numbered) == len(fittest.HOLD_LADDER) and all(p.labelled for p in numbered)
    assert [p.joint for p in r.pieces if p.number is None] == ["pin hold hole"]
    guide = (fittest.out_folder(1) / fittest.GUIDE_FILE).read_text()
    assert "pull it out 5 times" in guide and "--joint hold" in guide
    assert fittest.pick_hold(1, 3) == fittest.HOLD_LADDER[2]
    assert st.load().pin_grip(1) == fittest.HOLD_LADDER[2]
    with pytest.raises(ValueError):
        fittest.pick_hold(1, 9)
    with pytest.raises(ValueError):
        fittest.pick(1, 1, "hold")


def test_the_window_sets_and_picks_the_pin_hold():
    c = TestClient(create_app())
    r = c.put("/api/printer/pin-hold", json={"scale": 2, "grip": 0.08}, headers=H)
    assert r.status_code == 200 and st.load().pin_grip(2) == 0.08
    assert c.put("/api/printer/pin-hold", json={"scale": 2, "grip": 0.9}, headers=H).status_code == 400
    assert "hold" in c.get("/api/fit-test", params={"scale": 1}).json()["joints"]
    c.post("/api/fit-test", json={"scale": 1, "joints": ["hold"], "clearances": ["tight", "normal"]}, headers=H)
    r = c.post("/api/fit-test/pick", json={"scale": 1, "number": 2, "joint": "hold"}, headers=H)
    assert r.status_code == 200 and r.json()["hold_mm"] == fittest.HOLD_LADDER[1]


def _cli(capsys, *argv) -> tuple[int, str]:
    with pytest.raises(SystemExit) as e:
        cli.main(list(argv))
    return e.value.code, capsys.readouterr().out


def test_the_command_line_sets_and_picks_the_pin_hold(capsys):
    code, _ = _cli(capsys, "printer", "pin-hold", "strong")
    assert code == 0 and st.load().pin_grip(2) == 0.18
    code, _ = _cli(capsys, "printer", "pin-hold", "0.9")
    assert code == 2
    code, _ = _cli(capsys, "fit-test", "--scale", "1", "--joints", "hold")
    assert code == 0
    code, out = _cli(capsys, "fit-test", "--scale", "1", "--pick", "1", "--joint", "hold", "--json")
    assert code == 0 and json.loads(out)["hold_mm"] == fittest.HOLD_LADDER[0]
