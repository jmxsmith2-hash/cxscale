"""A project for another Bambu Lab printer carries that printer's own presets, not the P2S's."""

import json
import zipfile

import pytest
import trimesh
from fastapi.testclient import TestClient

from cxscale import cli
from cxscale.app.server import create_app
from cxscale.core import settings as st
from cxscale.outputs import bambu
from cxscale.outputs.threemf import Filament, Plate, mesh_block

H = {"X-CXscale": "1"}
COLOURS = ["#C91A09", "#FFFFFF", "#05131D"]


def proj(model=None, colours=COLOURS, **kw):
    return json.loads(bambu.project_settings(colours, model=model, **kw))


def test_the_bambu_printers_are_known_with_their_beds():
    models = bambu.models()
    assert {"A1", "A1 mini", "P1S", "P2S", "X1 Carbon", "H2S"} <= set(models)
    assert {"H2D", "H2D Pro", "H2C", "X2D"} <= set(models)                 # two nozzles
    assert models["A1 mini"] == (180, 180, 180) and models["H2S"][:2] == (340, 320)
    assert models["H2D"] == (350, 320, 325)


def test_the_p2s_project_is_the_saved_one():
    assert proj("P2S") == proj() == proj("not a printer")
    assert proj("P2S")["printer_settings_id"] == bambu._template()["base"]["printer_settings_id"]


@pytest.mark.parametrize("model", sorted(bambu.models()))
def test_each_printers_project_names_its_own_presets_and_is_whole(model):
    p = bambu._printers()[model]
    out = proj(model)
    n = len(COLOURS)
    assert out["printer_model"] == f"Bambu Lab {model}"
    assert out["printer_settings_id"] == p["machine"] and out["print_settings_id"] == p["process"]
    assert out["filament_settings_id"] == [p["filament"]] * n
    assert out["print_compatible_printers"] == [p["machine"]]
    per = p["variants_per_filament"]
    assert out["filament_self_index"] == [str(i + 1) for i in range(n) for _ in range(per)]
    assert len(out["filament_extruder_variant"]) == n * per
    assert set(out["filament_extruder_variant"]) <= set(out["printer_extruder_variant"])
    assert len(out["print_extruder_variant"]) == len(out["print_extruder_id"])
    kinds = out.get("extruder_nozzle_volume_type") or out["nozzle_volume_type"]   # a rack's hotends, or its one nozzle
    assert all(k in ",".join(out["extruder_variant_list"]) for k in kinds)          # nozzles it has
    assert set(p["changes"]) <= set(bambu._template()["base"])     # nothing Bambu Studio wouldn't save
    assert set(out) == set(proj("P2S"))


def test_an_a1_mini_gets_its_own_gcode_bed_and_toolhead():
    out = proj("A1 mini")
    p2s = proj("P2S")
    assert out["machine_start_gcode"] != p2s["machine_start_gcode"]
    assert out["printable_area"] == ["0x0", "180x0", "180x180", "0x180"] and out["printable_height"] == "180"
    assert bambu.by_object_limits("A1 mini") != bambu.by_object_limits("P2S")
    assert bambu.bed_mm_saved("A1 mini") == (180, 180)


def test_the_bed_picks_the_printer_when_only_one_has_it():
    assert bambu.model_for_bed((180, 180, 180)) == "A1 mini"
    assert bambu.model_for_bed((340, 320, 340)) == "H2S"
    assert bambu.model_for_bed((256, 256, 256)) == ""           # most of them
    assert bambu.model_for_bed((350, 320, 325)) == ""           # an H2D or an H2D Pro


def test_the_printer_in_use_decides_the_project(tmp_path):
    s = st.load()
    s.bambu_model, s.bed_mm = "X1 Carbon", (256.0, 256.0, 250.0)
    st.save(s)
    assert bambu.printer_model() == "X1 Carbon"
    with Plate(tmp_path / "p.3mf", "T", [Filament("red", "#C91A09")]) as plate:
        plate.add(mesh_block(trimesh.creation.box((20, 20, 10))), "block", 1)
    with zipfile.ZipFile(tmp_path / "p.3mf") as z:
        out = json.loads(z.read("Metadata/project_settings.config"))
    assert out["printer_settings_id"] == "Bambu Lab X1 Carbon 0.4 nozzle" and out["printable_height"] == "250"
    s.bambu_model = ""
    st.save(s)
    assert bambu.printer_model() == "P2S"


def test_the_window_sets_the_printer_and_its_bed():
    c = TestClient(create_app())
    r = c.put("/api/printer", json={"name": "Little", "bambu_model": "A1 mini"}, headers=H)
    assert r.status_code == 200
    v = r.json()
    assert v["bambu_model"] == v["bambu_model_used"] == "A1 mini" and v["bed_mm"] == [180, 180, 180]
    assert "P1S" in v["bambu_models"]
    r = c.put("/api/printer", json={"name": "Little", "bambu_model": "Not a printer"}, headers=H)
    assert r.status_code == 400
    v = c.put("/api/printer", json={"name": "Little", "bambu_model": ""}, headers=H).json()
    assert v["bambu_model"] == "" and v["bambu_model_used"] == "A1 mini"     # its bed still says so


def test_the_command_line_sets_the_printer(capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["printer", "--model", "P1S"])
    assert e.value.code == 0 and "Bambu Lab P1S, bed 256 x 256 x 250 mm" in capsys.readouterr().out
    assert st.load().bambu_model == "P1S"
    with pytest.raises(SystemExit) as e:
        cli.main(["printer", "--model", "none", "--bed", "256x256x256"])
    assert e.value.code == 0 and st.load().bambu_model == ""


def test_switching_printers_switches_the_model():
    st.use_printer("Mini")
    s = st.load()
    s.bambu_model = "A1 mini"
    st.save(s)
    st.use_printer("Big")
    assert st.load().bambu_model == "A1 mini"           # a new printer starts as a copy
    s = st.load()
    s.bambu_model = "H2S"
    st.save(s)
    assert st.use_printer("Mini").bambu_model == "A1 mini"


def test_the_h3cs_rack_is_written_as_bambu_studio_saves_it():
    """A project saved from Bambu Studio for the H3C (2026-11-28): nine hotends on one extruder, the eighth a TPU one."""
    out = proj("H3C")
    assert out["extruder_nozzle_count"] == ["9"] and out["extruder_nozzle_slot"] == [str(i) for i in range(9)]
    assert out["extruder_nozzle_diameter"] == ["0.4"] * 9
    assert out["extruder_nozzle_volume_type"].index("TPU285") == 7 and out["nozzle_volume_type"] == ["Hybrid"]
    assert out["extruder_nozzle_stats_new"] == ["Standard#8|TPU285#1"]
    n = len(COLOURS)
    assert len(out["filament_is_mixed"]) == 1 and len(out["filament_colour"]) == n      # said once, not per filament
    for key in ("extruder_nozzle_count", "extruder_nozzle_volume_type"):
        assert key not in proj("P2S") or proj("P2S")[key] != out[key]                  # the P2S has no rack


def test_other_nozzles_have_their_own_presets():
    out = proj("P2S", nozzle=0.8)
    assert out["printer_settings_id"] == "Bambu Lab P2S 0.8 nozzle"
    assert out["print_settings_id"].endswith("@BBL P2S 0.8 nozzle") and out["layer_height"] == "0.4"
    assert out["nozzle_diameter"] == ["0.8"] and out["print_compatible_printers"] == ["Bambu Lab P2S 0.8 nozzle"]
    assert set(out) == set(proj("P2S"))
    fine = proj("P2S", nozzle=0.2)
    assert fine["filament_settings_id"] == ["Generic PLA @BBL P2S 0.2 nozzle"] * len(COLOURS)
    assert float(fine["layer_height"]) < 0.2
    assert proj("P2S", nozzle=0.4) == proj("P2S")
    assert bambu.nozzles("P2S") == [0.2, 0.4, 0.6, 0.8]


@pytest.mark.parametrize("model", sorted(bambu.models()))
def test_every_nozzle_a_printer_has_makes_a_whole_project(model):
    for n in bambu.nozzles(model):
        out = proj(model, nozzle=n)
        assert out["nozzle_diameter"][0] == f"{n:g}" and f"{n:g} nozzle" in out["printer_settings_id"]
        assert set(out) == set(proj(model))
        assert len(out["filament_settings_id"]) == len(COLOURS)


def test_the_nozzle_is_a_setting_of_the_printer_and_rejects_odd_sizes():
    assert st.check_nozzle(0.6) == 0.6 and st.check_nozzle("0.8") == 0.8
    with pytest.raises(ValueError):
        st.check_nozzle(0.5)
    st.use_printer("Fine")
    s = st.load()
    s.nozzle_mm = 0.2
    st.save(s)
    st.use_printer("Coarse")
    s = st.load()
    s.nozzle_mm = 0.8
    st.save(s)
    assert st.use_printer("Fine").nozzle_mm == 0.2 and bambu.nozzle_mm() == 0.2
    assert st.use_printer("Coarse").nozzle_mm == 0.8


def test_the_window_and_command_line_set_the_nozzle(capsys, tmp_path):
    c = TestClient(create_app())
    v = c.put("/api/printer", json={"name": "Mine", "bambu_model": "P2S", "nozzle_mm": 0.8}, headers=H).json()
    assert v["nozzle_mm"] == 0.8 and v["nozzles"]["P2S"] == [0.2, 0.4, 0.6, 0.8]
    assert c.put("/api/printer", json={"name": "Mine", "nozzle_mm": 0.5}, headers=H).status_code == 400
    with Plate(tmp_path / "p.3mf", "T", [Filament("red", "#C91A09")]) as plate:
        plate.add(mesh_block(trimesh.creation.box((20, 20, 10))), "block", 1)
    with zipfile.ZipFile(tmp_path / "p.3mf") as z:
        assert json.loads(z.read("Metadata/project_settings.config"))["nozzle_diameter"] == ["0.8"]
    with pytest.raises(SystemExit) as e:
        cli.main(["printer", "--nozzle", "0.6"])
    assert e.value.code == 0 and "0.6 mm nozzle" in capsys.readouterr().out
    assert st.load().nozzle_mm == 0.6
    with pytest.raises(SystemExit):
        cli.main(["printer", "--nozzle", "0.5"])


def _halves(project: dict, n: int) -> None:
    """Every per-filament setting has the same values for each of the ``n`` filaments (they're all Generic PLA)."""
    for k in bambu._template()["filament"]:
        if k in bambu.ONCE or k == "filament_colour":
            continue
        v = project[k]
        assert len(v) % n == 0, k
        assert all(v[i * len(v) // n:(i + 1) * len(v) // n] == v[:len(v) // n] for i in range(n)), k


@pytest.mark.parametrize("model", ["H2D", "H2D Pro", "X2D"])
def test_a_two_nozzle_printer_gets_both_extruders_as_bambu_studio_saved_them(model):
    """From a project Bambu Studio 02.09.01.70 saved for the H2D with two filaments (2026-11-28)."""
    out = proj(model)
    n = len(COLOURS)
    assert out["nozzle_diameter"] == ["0.4", "0.4"] and out["extruder_nozzle_diameter"] == ["0.4", "0.4"]
    assert out["extruder_nozzle_count"] == ["1", "1"] and out["extruder_ams_count"] == ["1#0|4#1", "1#0|4#0"]
    assert out["filament_map_mode"] == "Auto For Flush" and out["filament_map"] == ["1"] * n   # Bambu Studio regroups
    assert len(out["flush_volumes_matrix"]) == 2 * n * n                  # each extruder its own
    assert out["flush_volumes_matrix"][:n * n] == out["flush_volumes_matrix"][n * n:]
    assert len(out["filament_extruder_variant"]) == n * bambu._printers()[model]["variants_per_filament"]
    _halves(out, n)


def test_the_h2cs_rack_is_its_right_nozzle():
    """From a project Bambu Studio saved for the H2C: a nozzle on the left, a rack of six on the right."""
    out = proj("H2C")
    assert out["extruder_nozzle_count"] == ["1", "6"] and out["extruder_nozzle_slot"] == [str(i) for i in range(7)]
    assert out["extruder_nozzle_stats"] == ["Standard#1", "Standard#6"]
    assert proj("H2C", nozzle=0.8)["extruder_nozzle_diameter"] == ["0.8"] * 7
    assert proj("H2D", nozzle=0.6)["extruder_nozzle_diameter"] == ["0.6"] * 2
    _halves(out, len(COLOURS))


@pytest.mark.parametrize("model", ["P2S", "A1 mini", "X1 Carbon"])
def test_every_project_prints_parts_at_their_own_height_and_size(model):
    p = proj(model)
    assert p["precise_z_height"] == "1" and p["precise_outer_wall"] == "1"


def test_the_bed_temperature_setting_sets_every_plate_type_for_every_filament():
    before = proj("P2S", materials=["PLA", "TPU"])
    assert before["textured_plate_temp"][0] == "55"           # Generic PLA's own, unless it is set
    s = st.load()
    s.bed_temp_c = 30
    st.save(s)
    for model in ("P2S", "H2D", "A1 mini"):
        out = proj(model, materials=["PLA", "TPU"])
        for key in bambu.BED_TEMP_KEYS:
            assert out[key] == ["30"] * len(out[key]), (model, key)
        assert out["filament_dev_chamber_drying_bed_temperature"] == proj(model, materials=["PLA", "TPU"], bed_temp=None)[
            "filament_dev_chamber_drying_bed_temperature"]        # (drying is not printing)
    assert proj("P2S", bed_temp=60)["hot_plate_temp_initial_layer"] == ["60"] * len(before["hot_plate_temp_initial_layer"])
    with pytest.raises(ValueError):
        st.Settings(bed_temp_c=200)
