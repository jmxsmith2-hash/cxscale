"""Cloth parts (a cape, a skirt) print flat, in TPU, on plates of their own."""

import json
from pathlib import Path

import pytest

from cxscale.library.build import PartBuilder
from cxscale.outputs import bambu
from cxscale.sets.buildinfo import filament_slots
from cxscale.sets.model import SetDef
from cxscale.sets.run import build_set

from .helpers import CUBE, PassThroughRemesher, make_library
from .test_bambu_3mf import extruders, parts

FLAT = CUBE.replace("0 Test Cube", "0 Minifig Cape Cloth\n0 !CATEGORY Sheet Fabric")
FORMED = CUBE.replace("0 Test Cube", "0 Minifig Cape Cloth (Formed)\n0 !CATEGORY Minifig Neckwear")
OLD = CUBE.replace("0 Test Cube", "0 ~Minifig Cape Cloth (Obsolete)\n0 !CATEGORY Obsolete\n"
                                  "0 !HISTORY 2014-12-20 [cwdee] Obsoleted by 50231c01")


def cloth_library(root: Path):
    lib = make_library(root)
    for name, text in {
        "50231": FLAT, "50231c01": FORMED, "522": OLD,
        "38301": CUBE.replace("0 Test Cube", "0 Minifig Cape Cloth Scalloped  6 Points\n0 !CATEGORY Minifig Neckwear"),
        "38301c01": CUBE.replace("0 Test Cube", "0 Minifig Cape Cloth Scalloped  6 Points (Formed)\n"
                                               "0 !CATEGORY Minifig Neckwear"),
        "3815bps3": CUBE.replace("0 Test Cube", "0 Minifig Hips with SW Medium Lavender Cloth Pattern\n"
                                               "0 !CATEGORY Minifig Lower Body"),
        "3815p01": CUBE.replace("0 Test Cube", "0 Minifig Hips with Loincloth Pattern\n0 !CATEGORY Minifig Hipwear"),
        "3815c01": CUBE.replace("0 Test Cube", "0 Minifig Hips and Legs (Formed)\n0 !CATEGORY Minifig Lower Body"),
        "3815": CUBE.replace("0 Test Cube", "0 Minifig Hips\n0 !CATEGORY Minifig Lower Body"),
    }.items():
        (root / "parts" / f"{name}.dat").write_text(text, encoding="latin-1")
    return lib


def test_a_formed_or_obsolete_cape_is_printed_as_its_flat_sheet(tmp_path):
    lib = cloth_library(tmp_path / "ld")
    assert lib.flat_cloth("50231") == "50231"            # flat already
    assert lib.flat_cloth("50231c01") == "50231"         # as it hangs on a figure
    assert lib.flat_cloth("522") == "50231"              # the old formed cape: through the part that replaced it
    assert lib.flat_cloth("38301c01") == "38301"         # a cape LDraw files as neckwear
    assert lib.flat_cloth("3815bps3") is None            # a printed plastic hip, cloth only in its print's name
    assert lib.flat_cloth("3815p01") is None             # "Loincloth" is not cloth
    assert lib.flat_cloth("3815c01") is None and lib.flat_cloth("cube") is None and lib.flat_cloth("nope") is None


def test_a_slot_can_be_the_printers_generic_tpu():
    proj = json.loads(bambu.project_settings(["#05131D", "#05131D"], materials=["PLA", "TPU"], model="P2S"))
    per = len(proj["filament_extruder_variant"]) // 2
    assert proj["filament_type"] == ["PLA", "TPU"]
    assert proj["filament_settings_id"] == ["Generic PLA @BBL P2S", "Generic TPU @BBL P2S"]
    assert proj["filament_ids"] == ["GFL99", "GFU99"]
    assert proj["filament_self_index"] == ["1"] * per + ["2"] * per
    assert proj["nozzle_temperature"][per:] == ["240"] * per and proj["filament_max_volumetric_speed"][per:] == ["3.2"] * per
    for key, value in proj.items():         # every per-filament value as long for the TPU slot as for the PLA one
        if key in json.loads(bambu.project_settings(["#05131D"], model="P2S")) and isinstance(value, list):
            one = json.loads(bambu.project_settings(["#05131D"], model="P2S"))[key]
            assert len(value) in (len(one), 2 * len(one), 4 * len(one)), key
    a1 = json.loads(bambu.project_settings(["#FFFFFF", "#05131D"], materials=["TPU", "PLA"], model="A1"))
    assert a1["filament_settings_id"] == ["Generic TPU @BBL A1", "Generic PLA @BBL A1"]
    assert bambu.has_tpu("P2S") and bambu.has_tpu("A1")
    plain = json.loads(bambu.project_settings(["#05131D", "#05131D"], model="P2S"))
    assert plain["filament_type"] == ["PLA", "PLA"]                         # no materials: PLA, as before


def cape_set():
    return SetDef(id="caped", name="Caped", parts=[{"id": "cube", "qty": 3, "color": "black"},
                                                   {"id": "522", "qty": 1, "color": "black"}])


def test_a_sets_cape_is_built_flat_in_tpu_on_a_plate_of_its_own(tmp_path):
    b = PartBuilder(library=cloth_library(tmp_path / "ld"), remesher=PassThroughRemesher())
    r = build_set(cape_set(), 2, builder=b)
    out = Path(r.out_dir)
    cape = next(p for p in r.parts if p.id == "50231")
    assert cape.material == "TPU" and cape.file_3mf == "black/50231_minifig_cape_cloth_black_tpu_x1.3mf"
    assert next(p for p in r.parts if p.id == "cube").material == "PLA"
    assert any(w.startswith("522: cloth, so built flat as LDraw 50231 (Minifig Cape Cloth)") for w in r.warnings)

    # black PLA and black TPU are two slots; the cape's plate is TPU and its own
    assert [(p.color, p.material, p.file) for p in r.plates] == [
        ("black", "PLA", "plates/black.3mf"), ("black", "TPU", "plates/black_tpu.3mf")]
    assert r.plates[1].parts[0].material == "TPU"
    for f in ("plates/all_colors.3mf", "plates/black_tpu.3mf", cape.file_3mf):
        _, model, proj = parts(out / f)
        assert proj["filament_type"] == ["PLA", "TPU"] and proj["filament_colour"] == ["#05131D", "#05131D"]
    _, model, _ = parts(out / "plates" / "black_tpu.3mf")
    assert set(extruders(model).values()) == {"2"}
    _, model, _ = parts(out / cape.file_3mf)
    assert set(extruders(model).values()) == {"2"}              # its own file on the TPU slot too
    names = {o.get("id"): next(m.get("value") for m in o.findall("metadata") if m.get("key") == "name")
             for o in model.findall("object")}
    assert all(n.endswith("(TPU)") for n in names.values())
    txt = (out / "plates" / "plates.txt").read_text(encoding="utf-8")
    assert "Plate 2 (black, TPU, mini figures) [plates/black_tpu.3mf plate 1]: 1 x 50231 Minifig Cape Cloth" in txt


def test_cloth_has_tpu_slots_last_so_the_pla_colors_keep_theirs():
    s = SetDef(id="x", name="x", parts=[{"id": "cube", "qty": 3, "color": "red"},
                                        {"id": "50231", "qty": 9, "color": "black"},
                                        {"id": "cube", "qty": 1, "color": "black"}])
    slots = filament_slots(s, tpu={"50231"})
    assert [(f.name, f.material) for f in slots] == [("red", "PLA"), ("black", "PLA"), ("black", "TPU")]


def test_printing_counts_the_cape_as_a_tpu_spool_and_reprints_it_in_tpu(tmp_path):
    from cxscale.core.tolerance import Tolerance
    from cxscale.sets import progress, store

    n = Tolerance.NORMAL
    s = cape_set()
    store.save(s)
    b = PartBuilder(library=cloth_library(tmp_path / "ld"), remesher=PassThroughRemesher())
    r = build_set(s, 2, n, builder=b)
    v = progress.view("caped", 2, n)
    assert sorted((c["color"], c["material"], c["pieces"], c["plates"]) for c in v.colors_left) == [
        ("black", "PLA", 3, 1), ("black", "TPU", 1, 1)]                     # two spools, not one black
    assert [p.material for p in v.plates] == ["PLA", "TPU"]
    assert next(c for c in v.colors_left if c["material"] == "TPU")["on_hand"] is None

    shared = progress.share("caped", 2, n, count=1)
    assert sorted(shared.printers[0].colors) == ["black", "black TPU"]          # two spools, not one

    cape = r.plates[1]
    progress.check_off("caped", 2, n, cape.number)
    progress.fail("caped", 2, n, "50231", "black", 1)
    path, own = progress.reprint("caped", 2, n)
    assert own == [] and path is not None
    _, model, proj = parts(path)
    assert proj["filament_type"] == ["TPU"]
    assert all(next(m.get("value") for m in o.findall("metadata") if m.get("key") == "name").endswith("(TPU)")
               for o in model.findall("object"))


# a cape 40 x 30 LDU and 0.3 thick, as LDraw's is (0.24 mm at 2x)
SHEET = "0 Minifig Cape Cloth\n0 !CATEGORY Sheet Fabric\n" + "\n".join(
    "4 16 " + " ".join(f"{40 * x} {0.3 * y} {30 * z}" for x, y, z in quad) for quad in (
        ((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)), ((0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0)),
        ((0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0)), ((1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)),
        ((0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0)), ((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)))) + "\n"


def test_a_thin_sheet_is_stretched_through_its_thin_side_alone():
    import numpy as np
    import trimesh

    from cxscale.sets.pieces import thicken_cloth

    sheet = trimesh.creation.box(extents=[126.2, 0.39, 121.7])
    sheet.apply_translation([5.0, 2.0, -3.0])
    thick = thicken_cloth(sheet, 0.8)
    assert thick is not None and thick.is_watertight
    assert np.allclose(thick.extents, [126.2, 0.8, 121.7]) and np.allclose(thick.bounds[0], sheet.bounds[0])
    assert np.allclose(sheet.extents, [126.2, 0.39, 121.7])                        # (the cached mesh left alone)
    assert thicken_cloth(sheet, 0.3) is None and thicken_cloth(sheet, 0.0) is None


def _cape_thickness(out: Path, file: str) -> float:
    import numpy as np

    from .test_bambu_3mf import NS
    root, _, _ = parts(out / file)
    v = np.array([[float(t.get(k)) for k in "xyz"] for t in root.findall(".//c:vertex", NS)])
    return float((v.max(0) - v.min(0)).min())


def test_a_thin_cape_is_made_as_thick_as_the_setting_and_says_so(tmp_path):
    from cxscale.core.settings import Settings

    lib = cloth_library(tmp_path / "ld")
    (tmp_path / "ld" / "parts" / "50231.dat").write_text(SHEET, encoding="latin-1")
    s = SetDef(id="thin", name="Thin", parts=[{"id": "50231c01", "qty": 1, "color": "black"}])
    b = PartBuilder(library=lib, remesher=PassThroughRemesher())
    r = build_set(s, 2, builder=b, settings=Settings(cloth_min_mm=1.0))
    cape = next(p for p in r.parts if p.id == "50231")
    assert _cape_thickness(Path(r.out_dir), cape.file_3mf) == pytest.approx(1.0, abs=1e-3)
    assert any(w.startswith("50231 Minifig Cape Cloth: cloth 0.24 mm thick, made 1 mm") for w in r.warnings)
    drawn = build_set(s, 2, builder=b, settings=Settings(cloth_min_mm=0.0))           # 0: as LDraw draws it
    assert _cape_thickness(Path(drawn.out_dir), cape.file_3mf) == pytest.approx(0.24, abs=1e-3)
    assert not any("made 1 mm" in w for w in drawn.warnings)
    with pytest.raises(ValueError):
        Settings(cloth_min_mm=3.5)


def test_the_window_keeps_the_cloth_thickness():
    from fastapi.testclient import TestClient

    from cxscale.app.server import create_app
    h = {"X-CXscale": "1"}
    client = TestClient(create_app())
    setup = client.get("/api/state").json()["setup"]
    assert setup["cloth_min_mm"] == 0.8 and setup["cloth_range"] == [0.0, 3.0]
    assert client.put("/api/settings/cloth", json={"mm": 1.2}, headers=h).json() == {"cloth_min_mm": 1.2}
    assert client.get("/api/state").json()["setup"]["cloth_min_mm"] == 1.2
    assert client.put("/api/settings/cloth", json={"mm": 4}, headers=h).status_code == 422
    assert client.put("/api/settings/cloth", json={"mm": 1}).status_code == 403


def test_the_command_line_takes_the_cloth_thickness_for_one_build():
    import argparse

    from cxscale import cli
    assert cli._cloth("1.2") == 1.2 and cli._cloth("0") == 0.0
    for bad in ("4", "-1", "thick"):
        with pytest.raises(argparse.ArgumentTypeError):
            cli._cloth(bad)
