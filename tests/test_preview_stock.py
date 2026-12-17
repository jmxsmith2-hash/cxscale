"""Before building (the parts too big for the bed, the model's size) and the filament on hand."""

import json

import pytest
from fastapi.testclient import TestClient

from cxscale import cli
from cxscale.app.server import create_app
from cxscale.core import settings as settings_mod
from cxscale.core.tolerance import Tolerance
from cxscale.library.build import PartBuilder
from cxscale.sets import importers, preview, progress, store
from cxscale.sets.run import build_set

from .helpers import PassThroughRemesher, make_library

H = {"X-CXscale": "1"}
CUBE_MM = 20 * 0.4          # the test cube is 20 LDU on a side: 8 mm at 1x


@pytest.fixture
def lib(tmp_path):
    library = make_library(tmp_path / "ld")
    st = settings_mod.load()
    st.ldraw_dir = str(library.root)
    st.bed_mm = (100.0, 100.0, 100.0)
    settings_mod.save(st)
    return library


def test_a_part_bigger_than_the_bed_is_said_before_building(lib):
    s = importers.from_text("Part,Color,Quantity\ncube,14,3\n", "demo", "Demo", "d.csv")
    store.save(s)
    fits = preview.preview(s, 10)                    # 80 mm on a 100 mm bed
    assert fits.oversize == [] and fits.parts == 1 and fits.from_build == "" and fits.model_mm is None
    big = preview.preview(s, 10, settings_mod.load().model_copy(update={"bed_mm": (70.0, 70.0, 100.0)}))
    assert [(o.id, o.copies, o.how) for o in big.oversize] == [("cube", 3, "cut")]
    assert big.oversize[0].dims_mm == [CUBE_MM * 10] * 3
    assert preview._how([110.0, 20.0, 20.0], (100.0, 100.0, 100.0), True, True) == "across"   # along the diagonal
    assert preview._how([110.0, 20.0, 120.0], (100.0, 100.0, 100.0), True, True) == "cut"     # too tall that way
    assert preview._how([20.0, 20.0, 110.0], (100.0, 100.0, 100.0), False, True) == "across"  # LDraw's: laid down
    own = preview.preview(s, 10, settings_mod.load().model_copy(update={"bed_mm": (70.0, 70.0, 100.0), "split_big": False}))
    assert own.oversize[0].how == "own"
    missing = importers.from_text("Part,Color,Quantity\nnosuch,1,1\n", "m", "M", "m.csv")
    assert preview.preview(missing, 2).unknown == ["nosuch"]


def test_a_built_part_is_sized_as_the_build_stood_it(lib, tmp_path):
    s = importers.from_text("Part,Color,Quantity\ncube,14,1\n", "demo", "Demo", "d.csv")
    store.save(s)
    build_set(s, 2, Tolerance.NORMAL, builder=PartBuilder(library=lib, remesher=PassThroughRemesher()))
    p = preview.preview(s, 4)
    assert p.from_build == "2x-normal" and p.oversize == []


def test_the_model_size_comes_from_where_its_file_puts_the_pieces(lib):
    s = importers.from_text("0 Two\n1 4 0 0 0 1 0 0 0 1 0 0 0 1 cube.dat\n0 STEP\n"
                            "1 1 40 -20 0 1 0 0 0 1 0 0 0 1 cube.dat\n0 STEP\n", "two", "", "two.ldr")
    store.save(s)
    m = preview.preview(s, 1).model_mm
    assert m == pytest.approx([60 * 0.4, 20 * 0.4, 40 * 0.4], abs=0.11)      # wide (x), deep (z), tall (y)


def test_cli_and_window_say_what_fits(lib, capsys):
    store.save(importers.from_text("Part,Color,Quantity\ncube,14,3\n", "demo", "Demo", "d.csv"))
    st = settings_mod.load()
    st.bed_mm = (70.0, 70.0, 100.0)
    settings_mod.save(st)
    with pytest.raises(SystemExit) as e:
        cli.main(["fit", "demo", "--scale", "10"])
    out = capsys.readouterr().out
    assert e.value.code == 0 and "1 part too big to lie straight" in out and "cut into pieces that fit" in out
    r = TestClient(create_app()).get("/api/sets/demo/fit?scale=10")
    assert r.status_code == 200 and r.json()["oversize"][0]["how"] == "cut"
    assert TestClient(create_app()).get("/api/sets/demo/fit?scale=11").status_code == 400
    assert TestClient(create_app()).get("/api/sets/nope/fit?scale=2").status_code == 404


def test_fit_without_ldraw_says_nothing_could_be_sized_not_that_it_all_fits(capsys, monkeypatch):
    store.save(importers.from_text("Part,Color,Quantity\ncube,14,3\n", "demo", "Demo", "d.csv"))
    monkeypatch.setattr(settings_mod, "ldraw_dir", lambda *a: None)
    with pytest.raises(SystemExit) as e:
        cli.main(["fit", "demo"])
    out = capsys.readouterr().out
    assert e.value.code == 0 and "no part could be sized" in out and "cxscale setup" in out
    assert "every part fits" not in out


def test_cli_filament_keeps_count(capsys):
    def run(*argv):
        with pytest.raises(SystemExit) as e:
            cli.main(["filament", *argv, "--json"])
        return e.value.code, capsys.readouterr()
    assert run("Red", "1000")[0] == 0
    assert run("red", "+1000")[0] == 0
    code, out = run("red", "-250")
    assert code == 0 and json.loads(out.out) == {"red": 1750.0}
    assert run("Light Bluish Gray", "300")[0] == 0
    assert settings_mod.load().filament_on_hand == {"red": 1750.0, "light-bluish-gray": 300.0}
    assert run("red", "0")[0] == 0 and "red" not in settings_mod.load().filament_on_hand
    assert run("mauve", "10")[0] == 2
    assert run("red")[0] == 2


def test_the_tracker_says_what_to_buy(lib):
    s = importers.from_text("Part,Color,Quantity\ncube,14,3\ncube,4,2\n", "demo", "Demo", "d.csv")
    store.save(s)
    build_set(s, 2, Tolerance.NORMAL, builder=PartBuilder(library=lib, remesher=PassThroughRemesher()))
    st = settings_mod.load()
    st.spool_g = 1.0                               # tiny spools, so the test cube's few grams need several
    st.filament_on_hand = {"yellow": 0.5, "red": 1000.0}
    settings_mod.save(st)
    left = {c["color"]: c for c in progress.view("demo", 2, Tolerance.NORMAL).colors_left}
    y, r = left["yellow"], left["red"]
    assert y["on_hand"] == 0.5 and y["short_g"] == pytest.approx(y["grams"] - 0.5, abs=0.06)
    assert y["spools_to_buy"] >= 1 and r["short_g"] == 0 and r["spools_to_buy"] == 0
    st.filament_on_hand = {}
    settings_mod.save(st)
    assert progress.view("demo", 2, Tolerance.NORMAL).colors_left[0]["on_hand"] is None


def test_the_window_keeps_the_filament_on_hand():
    client = TestClient(create_app())
    r = client.put("/api/filament", headers=H, json={"color": "Dark Bluish Gray", "grams": 750})
    assert r.status_code == 200 and r.json()["filament_on_hand"] == {"dark-bluish-gray": 750.0}
    assert client.get("/api/state", headers=H).json()["printer"]["filament_on_hand"] == {"dark-bluish-gray": 750.0}
    assert client.put("/api/filament", headers=H, json={"color": "dark-bluish-gray", "grams": None}).json() == {"filament_on_hand": {}}
    assert client.put("/api/filament", headers=H, json={"color": "mauve", "grams": 1}).status_code == 400
    assert client.put("/api/filament", headers=H, json={"color": "red", "grams": -5}).status_code == 422
