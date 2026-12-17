"""Racks, worms and gears drawn without tooth primitives: the same flank move as a gear's, along a line or the axle."""

import numpy as np
import pytest
import trimesh

from cxscale.library import fits, gears, measure
from cxscale.library.geometry import hole_axes
from cxscale.library.ldraw import fit_kind

from .helpers import make_library

PITCH, HEIGHT, ROOT_HALF, WIDE = 8.0, 5.0, 3.0, 20.0        # LDraw's rack tooth, with 1 LDU = 1 mm
UP, ALONG = np.array([0.0, 0.0, 1.0]), np.array([1.0, 0.0, 0.0])


def rack(teeth: int = 6) -> tuple[trimesh.Trimesh, list[dict]]:
    """A bar with ``teeth`` trapezoid teeth standing on it along x, and the tooth primitives that would draw them."""
    def tooth(x: float) -> trimesh.Trimesh:
        outline = [(-ROOT_HALF, -0.5), (ROOT_HALF, -0.5), (ROOT_HALF, 0), (ROOT_HALF / 3, HEIGHT), (-ROOT_HALF / 3, HEIGHT),
                   (-ROOT_HALF, 0)]                          # sunk half a millimeter into the bar
        corners = [(x + dx, y, z) for dx, z in outline for y in (-WIDE / 2, WIDE / 2)]
        return trimesh.Trimesh(corners).convex_hull
    where = (np.arange(teeth) - (teeth - 1) / 2) * PITCH
    bar = trimesh.creation.box(extents=[teeth * PITCH, WIDE, 6])
    bar.apply_translation([0, 0, -3])
    mesh = trimesh.boolean.union([bar, *(tooth(x) for x in where)], engine="manifold")
    specs = [{"kind": "rack", "c": [x, 0.0, 0.0], "a": UP.tolist(), "x": ALONG.tolist(), "z": [0.0, 1.0, 0.0],
              "len": HEIGHT, "r": ROOT_HALF} for x in where]
    return mesh, specs


def rack_widths(mesh: trimesh.Trimesh, specs: list[dict]) -> np.ndarray:
    where = [s["c"][0] for s in specs]
    return measure.rack_half_widths(mesh, np.array(specs[0]["c"]), UP, ALONG, PITCH, np.linspace(0.3, 0.95, 6) * HEIGHT,
                                    np.array([-6.0, 0.0, 6.0]), (min(where) - PITCH / 2, max(where) + PITCH / 2))


@pytest.mark.parametrize("flank", [0.05, 0.15, -0.05])
def test_a_racks_flanks_move_by_the_amount_along_the_whole_tooth(flank):
    mesh, specs = rack()
    eased, teeth = gears.ease_rack(mesh, specs, flank)
    assert teeth == 6 and eased.is_watertight
    assert rack_widths(mesh, specs) - rack_widths(eased, specs) == pytest.approx(flank, abs=0.005)
    assert (eased.volume < mesh.volume) == (flank > 0)
    assert eased.bounds == pytest.approx(mesh.bounds, abs=1e-6)          # the bar, the tips and the ends stay put


def test_a_rack_is_left_alone_when_it_is_not_one():
    mesh, specs = rack()
    assert gears.ease_rack(mesh, specs[:1], 0.1) == (mesh, 0)             # one tooth: no pitch to go by
    assert gears.ease_rack(mesh, specs, 0.0) == (mesh, 0)
    uneven = [dict(s, c=[s["c"][0] + (2.0 if i == 2 else 0.0), 0.0, 0.0]) for i, s in enumerate(specs)]
    assert gears.ease_rack(mesh, uneven, 0.1)[1] == 0


def test_a_rack_with_teeth_on_two_sides_has_each_row_eased_and_a_lone_tooth_left():
    top, specs = rack()
    under = top.copy()
    turn = trimesh.transformations.rotation_matrix(np.pi, [1, 0, 0], [0, 0, -3])       # the same teeth, underneath
    under.apply_transform(turn)
    both = trimesh.boolean.union([top, under], engine="manifold")
    below = [dict(s, c=[s["c"][0], 0.0, -6.0], a=[0.0, 0.0, -1.0]) for s in specs]
    lone = dict(specs[0], c=[0.0, 0.0, 0.0], a=[0.0, 1.0, 0.0])                         # faces a way of its own
    eased, teeth = gears.ease_rack(both, [*specs, *below, lone], 0.1)
    assert teeth == 12 and eased.is_watertight
    assert rack_widths(both, specs) - rack_widths(eased, specs) == pytest.approx(0.1, abs=0.005)
    flipped = eased.copy()
    flipped.apply_transform(turn)                                                        # bring the lower row up to measure it
    assert rack_widths(both, specs) - rack_widths(flipped, specs) == pytest.approx(0.1, abs=0.005)


def test_the_clearance_step_eases_a_rack_by_half_the_clearance_on_each_flank():
    mesh, specs = rack()
    cut, done = fits.cut_clearance(mesh, "x", specs, 1.0, 0.2, {"extra_holes": {}, "abs_holes": {}}, edge_mm=0.1)
    assert done["teeth"] == 6 and cut.is_watertight
    assert rack_widths(mesh, specs) - rack_widths(cut, specs) == pytest.approx(0.2 * fits.SURFACE_SHARE, abs=0.005)


def ring_rack(teeth: int = 4) -> tuple[trimesh.Trimesh, list[dict]]:
    """A rod along z with ``teeth`` rings for teeth (radius 4 to 10, 3 half-wide at the root and 1 at the tip), and the
    tooth specs that state them, with a plain stub of rod past the last ring."""
    profile = [(0, -6), (4, -6)]
    for c in np.arange(teeth) * PITCH:
        profile += [(4, c - 3), (10, c - 1), (10, c + 1), (4, c + 3)]
    profile += [(4, teeth * PITCH + 6), (0, teeth * PITCH + 6)]
    mesh = trimesh.creation.revolve(np.array(profile, float), sections=96)
    entry = {"round": True, "first": [0, 0, 0], "step": [0, 0, 8], "teeth": teeth, "root": 4.0, "height": 6.0}
    return mesh, fits._stated_rack(entry)


def ring_widths(mesh: trimesh.Trimesh, teeth: int, mm: float = 1.0) -> np.ndarray:
    """Half the width of the rings between the end ones (their outer sides are not flanks) at a few radii, for a rod
    drawn ``mm`` millimeters to the LDU."""
    return measure.rack_half_widths(mesh, np.zeros(3), np.array([1.0, 0, 0]), np.array([0, 0, 1.0]), PITCH * mm,
                                    np.array([6.5, 8.0, 9.0]) * mm, np.array([0.0]),
                                    ((PITCH / 2) * mm, ((teeth - 1) * PITCH - PITCH / 2) * mm))


@pytest.mark.parametrize("flank", [0.1, -0.1])
def test_a_round_racks_ring_flanks_move_by_the_amount_measured_from_the_axis(flank):
    mesh, specs = ring_rack()
    eased, teeth = gears.ease_rack(mesh, specs, flank)
    assert teeth == 4 and eased.is_watertight and (eased.volume < mesh.volume) == (flank > 0)
    assert ring_widths(mesh, 4) - ring_widths(eased, 4) == pytest.approx(flank, abs=0.01)
    assert eased.bounds == pytest.approx(mesh.bounds, abs=1e-6)          # the rod and the tips stay put
    far = np.asarray(mesh.vertices)[:, 2] > 3 * PITCH + 3.5                # beyond the last ring: not a flank
    assert np.asarray(eased.vertices)[:len(mesh.vertices)][far] == pytest.approx(np.asarray(mesh.vertices)[far])


def test_a_stated_round_rack_stands_its_rings_on_the_axis_with_their_root_radius():
    teeth = fits._stated_rack({"round": True, "first": [-28, 0, 0], "step": [8, 0, 0], "teeth": 3, "root": 4,
                               "height": 6, "root_half": 3})
    assert [t["c"].tolist() for t in teeth] == [[-28, 0, 0], [-20, 0, 0], [-12, 0, 0]]
    assert teeth[0]["root"] == 4.0 and teeth[0]["len"] == 6.0 and teeth[0]["x"].tolist() == [1, 0, 0]
    assert abs(teeth[0]["a"] @ teeth[0]["x"]) < 1e-9                         # "up" is any way across the axis
    assert fits.load_overrides()["racks"]["2790a"]["round"] is True


def test_the_clearance_step_eases_a_round_racks_rings_in_millimeters():
    mesh, _ = ring_rack()
    stated = {"round": True, "first": [0, 0, 0], "step": [0, 0, 8], "teeth": 4, "root": 4.0, "height": 6.0}
    overrides = {"extra_holes": {}, "abs_holes": {}, "racks": {"ring": stated}}
    small = mesh.copy().apply_scale(0.5)
    cut, done = fits.cut_clearance(small, "ring", [], 0.5, 0.2, overrides, edge_mm=0.1)
    assert done["teeth"] == 4 and cut.is_watertight                           # the override is scaled by mm per LDU
    assert ring_widths(small, 4, 0.5) - ring_widths(cut, 4, 0.5) == pytest.approx(0.2 * fits.SURFACE_SHARE, abs=0.01)


def test_ldraws_rack_tooth_becomes_a_fit_with_its_height_and_width(tmp_path):
    assert fit_kind("toothr.dat") == "rack" and fit_kind("s\\TOOTHR.DAT") == "rack" and fit_kind("toothl.dat") is None
    lib = make_library(tmp_path / "ld")
    (lib.root / "p" / "toothr.dat").write_text("0 Single Tooth for Gear Racks\n", encoding="latin-1")
    (lib.root / "parts" / "rack.dat").write_text(
        "0 Rack\n" + "".join(f"1 16 {x} -1 0 1 0 0 0 -1 0 0 0 1 toothr.dat\n" for x in (-12, -4, 4, 12))
        + "4 16 0 0 0 20 0 0 20 20 0 0 20 0\n", encoding="latin-1")
    specs = hole_axes(lib.load_part("rack")[1])
    assert [s["kind"] for s in specs] == ["rack"] * 4
    assert specs[0]["len"] == 5.0 and specs[0]["r"] == 3.0
    assert specs[0]["a"].tolist() == [0.0, -1.0, 0.0] and specs[0]["x"].tolist() == [1.0, 0.0, 0.0]   # up, in LDraw, is -y


# -- a worm --------------------------------------------------------------------------------------------------

LEAD, ROOT, TIP = 8.0, 7.0, 12.0


def worm(turns: float = 4.0, hand: int = 1) -> trimesh.Trimesh:
    """A shaft with a trapezoid thread wound around it: 2.6 wide at the root (radius 7), 1 at the tip (radius 12)."""
    steps = int(turns * 48)
    profile = np.array([(ROOT - 0.5, -1.3), (TIP, -0.5), (TIP, 0.5), (ROOT - 0.5, 1.3)])        # (radius, along the axle)
    theta = np.linspace(0, 2 * np.pi * turns, steps + 1)
    z0 = hand * LEAD * theta / (2 * np.pi) - hand * LEAD * turns / 2
    ring = np.stack([np.stack([r * np.cos(theta), r * np.sin(theta), z0 + dz], axis=1) for r, dz in profile], axis=1)
    verts = ring.reshape(-1, 3)
    faces = []
    for i in range(steps):
        for k in range(4):
            a, b, c, d = 4 * i + k, 4 * i + (k + 1) % 4, 4 * (i + 1) + (k + 1) % 4, 4 * (i + 1) + k
            faces += [(a, b, c), (a, c, d)]
    faces += [(0, 2, 1), (0, 3, 2), (4 * steps, 4 * steps + 1, 4 * steps + 2), (4 * steps, 4 * steps + 2, 4 * steps + 3)]
    thread = trimesh.Trimesh(verts, np.array(faces), process=True)
    trimesh.repair.fix_normals(thread)
    if thread.volume < 0:
        thread.invert()
    shaft = trimesh.creation.cylinder(radius=ROOT, height=LEAD * turns + 8, sections=96)
    return trimesh.boolean.union([shaft, thread], engine="manifold")


def thread_widths(mesh: trimesh.Trimesh, lead: float) -> np.ndarray:
    """Half the thread's width along the axle at a few radii, over the middle turns."""
    axle = np.array([0.0, 0.0, 1.0])
    u, v = measure.frame(axle)
    angles = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    span = (-LEAD, LEAD)
    phase, agree = measure.worm_phase(measure.worm_crossings(mesh, np.zeros(3), axle, u, v, lead, 11.6, angles, span), lead)
    assert agree > 0.8
    out = []
    for radius in (8.5, 9.5, 10.5, 11.5):
        found = np.concatenate(measure.worm_crossings(mesh, np.zeros(3), axle, u, v, lead, radius, angles, span))
        out.append(np.median(np.abs(measure.fold(found - phase, abs(lead)))))
    return np.array(out)


@pytest.mark.parametrize("hand", [1, -1])            # a right-hand thread, and a left-hand one
@pytest.mark.parametrize("flank", [0.1, -0.05])
def test_a_worms_flanks_move_along_the_axle_whichever_way_it_winds(flank, hand):
    mesh = worm(hand=hand)
    eased, turns = gears.ease_worm(mesh, np.zeros(3), np.array([0.0, 0.0, 1.0]), LEAD, ROOT, flank)
    assert turns == 4 and eased.is_watertight
    assert thread_widths(mesh, hand * LEAD) - thread_widths(eased, hand * LEAD) == pytest.approx(flank, abs=0.01)
    at = np.asarray(eased.vertices)
    assert np.hypot(at[:, 0], at[:, 1]).max() == pytest.approx(TIP, abs=1e-6)     # nothing moves outwards


def test_a_shaft_with_no_thread_of_that_lead_is_left_alone():
    plain = trimesh.creation.cylinder(radius=ROOT, height=40, sections=96)
    assert gears.ease_worm(plain, np.zeros(3), np.array([0.0, 0.0, 1.0]), LEAD, ROOT, 0.1) == (plain, 0)
    mesh = worm()
    assert gears.ease_worm(mesh, np.zeros(3), np.array([0.0, 0.0, 1.0]), LEAD * 1.37, ROOT, 0.1)[1] == 0   # the wrong lead
    assert gears.ease_worm(mesh, np.zeros(3), np.array([0.0, 0.0, 1.0]), LEAD, ROOT, 0.0) == (mesh, 0)


# -- gears and worms stated in the overrides -------------------------------------------------------------------

def test_the_12_tooth_bevel_gear_and_the_worms_are_stated_in_the_overrides():
    over = fits.load_overrides()
    assert over["gears"]["6589"]["teeth"] == 12 and {"4716", "27938", "15457"} <= set(over["worms"])
    roots = np.array(fits._stated_gear(over["gears"]["6589"]))
    assert roots.shape == (12, 3) and np.linalg.norm(roots[:, :2], axis=1) == pytest.approx(10.0)
    assert roots[0] == pytest.approx([10.0, 0.0, 3.0]) and roots[3] == pytest.approx([0.0, 10.0, 3.0])
    assert fits._stated_gear(None) == []
    frame = gears.gear_frame(roots)
    assert frame is not None and abs(frame[1] @ [0, 0, 1]) == pytest.approx(1.0)
