"""A clearance for each part of a brick, in mm: on the printer at each scale and in a set, the set's first."""

import json

import pytest
from fastapi.testclient import TestClient

from cxscale import cli
from cxscale.app.server import create_app
from cxscale.core import settings as st
from cxscale.core import tolerance
from cxscale.core.paths import home
from cxscale.core.tolerance import Tolerance, check_fit
from cxscale.library import fits
from cxscale.sets import store

from .test_press_fit import (
    EDGE,
    MM,
    OVERRIDES,
    gear,
    stud_plate,
    stud_spec,
    tooth_specs,
    tube_roof,
    tube_spec,
    width_at,
)

H = {"X-CXscale": "1"}


def _cli(capsys, *argv) -> tuple[int, str]:
    with pytest.raises(SystemExit) as e:
        cli.main(list(argv))
    return e.value.code, capsys.readouterr().out


def test_a_part_takes_any_number_of_mm_in_the_range_or_a_preset():
    assert check_fit("tight") == 0.1 and check_fit(Tolerance.LOOSE) == 0.3 and check_fit("0.123") == 0.12
    assert check_fit(-0.3) == -0.3 and check_fit("0.07 mm") == 0.07 and str(check_fit("-0")) == "0.0"
    for bad in ("0.31", -0.5, "wobbly", ""):
        with pytest.raises(ValueError):
            check_fit(bad)
    with pytest.raises(ValueError, match="part of a brick"):
        st.set_fit([2], "gears", 0.1)


def test_settings_saved_with_preset_names_are_read_as_mm_and_the_studs_number_goes_to_the_tubes_too():
    (home() / "settings.json").write_text(json.dumps({
        "printer": "A", "joint_clearance_by_scale": {"2x": {"studs": "tight", "pin": "easy"}},
        "printers": {"A": {"joint_clearance_by_scale": {"2x": {"studs": "tight", "pin": "easy"}}}}}), encoding="utf-8")
    s = st.load()
    assert s.joint_clearances(2) == {"studs": 0.1, "pin": 0.15, "tubes": 0.1}
    assert s.printers["A"].joint_clearance_by_scale["2x"] == {"studs": 0.1, "pin": 0.15, "tubes": 0.1}
    st.save(s)                                               # and saved again as mm, the studs alone mean the studs
    assert st.set_fit([2], "studs", 0.05).joint_clearances(2) == {"studs": 0.05, "pin": 0.15, "tubes": 0.1}


def test_the_printer_keeps_a_number_for_each_part_and_one_for_all_forgets_only_the_tested_ones():
    st.use_printer("P2S PLA")
    st.set_fit([2, 3], "walls", 0.12)
    st.set_fit([2], "pin", "easy")
    assert st.load().joint_clearances(2) == {"walls": 0.12, "pin": 0.15}
    st.set_fit([2], "bar", 0.05)
    st.set_clearance(2, Tolerance.TIGHT)                     # a fit test's one number for every joint
    assert st.load().joint_clearances(2) == {"bar": 0.05}    # (it doesn't touch a bar)
    assert st.set_fit([2], "bar", None).joint_clearances(2) == {} and "2x" not in st.load().joint_clearance_by_scale
    assert st.load().joint_clearances(3) == {"walls": 0.12}


def test_a_sets_own_number_comes_before_the_printers_and_one_scale_before_every_scale(tmp_path):
    from .test_plates import small_set

    store.save(small_set())
    st.set_fit([1], "tubes", 0.3)
    st.set_fit([1], "pin", 0.25)
    s = store.set_fit("demo", "tubes", 0.12)
    s = store.set_fit("demo", "tubes", 0.05, 1)
    s = store.set_fit("demo", "bar", "snug")
    assert s.fits == {"tubes": 0.12, "bar": 0.05} and s.fits_by_scale == {"1x": {"tubes": 0.05}}
    printer = st.load().joint_clearances(1)
    assert s.fits_for(1, printer) == {"tubes": 0.05, "pin": 0.25, "bar": 0.05}
    assert s.fits_for(2, printer) == {"tubes": 0.12, "pin": 0.25, "bar": 0.05}
    s = store.set_fit("demo", "tubes", None, 1)
    assert s.fits_by_scale == {} and store.get("demo").fits_for(1, printer)["tubes"] == 0.12
    with pytest.raises(ValueError):
        store.set_fit("demo", "tubes", 0.5)


def test_combined_sets_keep_a_scales_part_numbers_where_every_set_agrees(tmp_path):
    from .test_plates import small_set

    one = small_set().model_copy(update={"id": "one", "fits": {"tubes": 0.12},
                                         "fits_by_scale": {"1x": {"walls": 0.1}, "2x": {"pin": 0.25}}})
    two = small_set().model_copy(update={"id": "two", "fits_by_scale": {"1x": {"walls": 0.1}, "2x": {"pin": 0.1}}})
    store.save(one)
    store.save(two)
    both = store.combine("both", ["one", "two"])
    assert both.fits == {"tubes": 0.12} and both.fits_by_scale == {"1x": {"walls": 0.1}}
    assert store.get("both").fits_by_scale == {"1x": {"walls": 0.1}}


def test_a_set_build_cuts_each_part_with_the_sets_number_first(tmp_path):
    from cxscale.sets.run import build_set

    from .test_plates import builder, small_set

    st.use_printer("P2S PLA")
    st.set_fit([1], "pin", 0.25)
    st.set_fit([1], "teeth", 0.3)
    s = small_set().model_copy(update={"fits": {"teeth": 0.12, "walls": 0.1}})
    b = builder(tmp_path)
    r = build_set(s, 1, builder=b)
    assert r.clearance == "normal" and r.joint_clearances == {"walls": 0.1, "pin": 0.25, "teeth": 0.12}
    assert "-walls0.1-pin0.25-teeth0.12-" in str(b.part_dir(1, Tolerance.NORMAL, r.joint_clearances))
    loose = build_set(s, 1, Tolerance.LOOSE, builder=b)      # a clearance given: the printer's pins are left out
    assert loose.clearance == "loose" and loose.joint_clearances == {"walls": 0.1, "teeth": 0.12}


def test_the_command_line_build_with_a_clearance_keeps_the_sets_own_part_numbers(tmp_path, capsys, monkeypatch):
    from cxscale.sets import run

    from .test_plates import builder, small_set

    st.use_printer("P2S PLA")
    st.set_fit([1], "pin", 0.25)
    store.save(small_set().model_copy(update={"fits": {"tubes": 0.12}}))
    b = builder(tmp_path)
    real = run.build_set
    monkeypatch.setattr(run, "build_set", lambda *a, **k: real(*a, **{**k, "builder": b}))
    code, out = _cli(capsys, "build", "demo", "--scale", "1", "--clearance", "tight", "--no-plates", "--no-instructions")
    assert code == 0 and "clearance tight (0.1 mm, tubes 0.12 mm)" in out


def test_a_number_of_mm_for_a_whole_set_says_it_is_for_one_part(capsys):
    from .test_plates import small_set

    store.save(small_set())
    with pytest.raises(SystemExit) as e:
        cli.main(["clearance", "demo", "0.12"])
    err = capsys.readouterr().err
    assert e.value.code == 2 and "--part tubes" in err and store.get("demo").tolerance == Tolerance.NORMAL
    with pytest.raises(SystemExit):
        cli.main(["clearance", "demo", "huge"])
    assert "--part" not in capsys.readouterr().err        # (not a number: just the presets)


def test_the_window_sets_a_parts_number_in_a_set_and_on_the_printer(tmp_path):
    from .test_plates import small_set

    store.save(small_set())
    c = TestClient(create_app())
    r = c.put("/api/sets/demo/part-fit", json={"joint": "barhole", "mm": 0.18}, headers=H)
    assert r.status_code == 200 and r.json()["fits"] == {"barhole": 0.18}
    r = c.put("/api/sets/demo/part-fit", json={"joint": "grip", "mm": "loose", "scale": 3.24}, headers=H)
    assert r.json()["fits_by_scale"] == {"3.24x": {"grip": 0.3}}
    assert c.put("/api/sets/demo/part-fit", json={"joint": "grip", "mm": 1}, headers=H).status_code == 400
    assert c.put("/api/sets/nope/part-fit", json={"joint": "grip", "mm": 0.1}, headers=H).status_code == 404
    st.set_fit([2], "studs", 0.05)          # 2x has the studs' own: every scale leaves it
    r = c.put("/api/printer/part-fit", json={"scale": 3, "joint": "studs", "mm": 0.08, "every": True}, headers=H)
    per = r.json()["printer"]["joint_clearance_by_scale"]
    assert r.status_code == 200 and per["3x"] == per["10x"] == {"studs": 0.08} and per["2x"] == {"studs": 0.05}
    r = c.put("/api/printer/part-fit", json={"scale": 3, "joint": "studs", "mm": None}, headers=H)
    assert "3x" not in r.json()["printer"]["joint_clearance_by_scale"]


def test_the_command_line_sets_a_parts_number(capsys):
    from .test_plates import small_set

    store.save(small_set())
    code, out = _cli(capsys, "clearance", "demo", "0.07", "--part", "tubes")
    assert code == 0 and "tubes under bricks get 0.07 mm a wall for every scale" in out
    assert store.get("demo").fits == {"tubes": 0.07}
    code, _ = _cli(capsys, "clearance", "demo", "clear", "--part", "tubes")
    assert code == 0 and store.get("demo").fits == {}
    code, _ = _cli(capsys, "clearance", "demo", "0.07")      # the clearance for the rest is still a preset
    assert code == 2
    code, _ = _cli(capsys, "printer", "clearance", "0.11", "--scale", "2", "--joint", "walls")
    assert code == 0 and st.load().joint_clearances(2) == {"walls": 0.11}


def test_the_studs_and_the_tubes_are_cut_each_with_its_own_number():
    plate, roof = stud_plate(), tube_roof()
    both = fits.cut_clearance(plate.copy(), "x", [stud_spec()], MM, -0.2, OVERRIDES, edge_mm=EDGE)[0]
    own = fits.cut_clearance(plate.copy(), "x", [stud_spec()], MM, -0.2, OVERRIDES, edge_mm=EDGE,
                             joint_mm={"tubes": -0.1})[0]
    assert own.volume == pytest.approx(both.volume)          # a stud takes the studs' number, not the tubes'
    t1 = fits.cut_clearance(roof.copy(), "x", [tube_spec()], MM, -0.2, OVERRIDES, edge_mm=EDGE)[0]
    t2 = fits.cut_clearance(roof.copy(), "x", [tube_spec()], MM, -0.2, OVERRIDES, edge_mm=EDGE,
                            joint_mm={"tubes": -0.1})[0]
    assert t2.volume < t1.volume                              # thickened less


def test_gear_teeth_take_their_own_number():
    g = gear()
    base, _ = fits.cut_clearance(g.copy(), "g", tooth_specs(), 1.0, -0.1, OVERRIDES)
    own, _ = fits.cut_clearance(g.copy(), "g", tooth_specs(), 1.0, -0.1, OVERRIDES, joint_mm={"teeth": -0.3})
    assert width_at(own, 12.5) - width_at(base, 12.5) == pytest.approx(0.2, abs=0.03)


def test_every_part_has_a_name_and_a_default():
    assert set(tolerance.JOINT_NAMES) == set(tolerance.JOINTS)
    assert set(tolerance.TESTED_JOINTS) <= set(tolerance.JOINTS)
    assert tolerance.default_mm("bar", Tolerance.LOOSE) == 0
    assert tolerance.default_mm("walls", Tolerance.LOOSE) == 0.3                  # the walls follow the tubes
    assert tolerance.default_mm("walls", Tolerance.LOOSE, {"tubes": 0.12}) == 0.12
    assert tolerance.default_mm("tubehole", Tolerance.LOOSE) == 0.3                # and so do the tubes' holes
    assert tolerance.default_mm("tubehole", Tolerance.LOOSE, {"tubes": -0.1}) == -0.1
    assert tolerance.default_mm("barhole", Tolerance.LOOSE) == 0.3
    assert tolerance.default_mm("neck", Tolerance.ZERO, {"minifigure": 0.1}) == 0.1
    assert tolerance.default_mm("neck", Tolerance.ZERO) == tolerance.MIN_FIGURE_MM
