"""The scale display: one brick at every whole scale and 3.24x, each its own file, the ones that fit on plates."""

import json
import zipfile

import pytest

from cxscale.core.settings import Settings
from cxscale.core.tolerance import Tolerance
from cxscale.library.build import PartBuilder
from cxscale.outputs import display

from .helpers import PassThroughRemesher, make_library


@pytest.fixture
def builder(tmp_path, monkeypatch):
    monkeypatch.setattr(display, "PART", "cube")      # the stand-in library's 20 LDU cube
    return PartBuilder(library=make_library(tmp_path / "ld"), remesher=PassThroughRemesher())


def test_the_scales_are_the_whole_ones_and_3_24_without_the_half_steps():
    assert display.display_scales() == [1.0, 2.0, 3.0, 3.24, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0]


def test_every_scale_gets_its_own_file_and_the_plates_file_holds_them_all(builder):
    r = display.build_display(Tolerance.NORMAL, "yellow", builder=builder, settings=Settings())
    assert [b.label for b in r.bricks] == ["1x", "2x", "3x", "3.24x", "4x", "5x", "6x", "7x", "8x", "9x", "10x"]
    assert all(b.status == "ok" and b.on_plates for b in r.bricks) and not r.warnings
    out = display.out_folder(Tolerance.NORMAL, "yellow")
    assert r.out_dir == str(out) and out.name == "normal-yellow"
    for b in r.bricks:
        assert (out / b.file_3mf).is_file()
        assert b.dims_mm == pytest.approx([20 * 0.4 * b.scale] * 3, abs=0.05)
    with zipfile.ZipFile(out / display.ALL_FILE) as z:
        model = z.read("3D/3dmodel.model").decode()
    assert model.count("<object ") == 11 and "3.24x" in model and "#F2CD37" in model
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["totals"]["on_plates"] == 11 and manifest["color"] == "yellow"


def test_a_brick_bigger_than_the_bed_keeps_its_file_but_stays_off_the_plates(builder):
    r = display.build_display(Tolerance.TIGHT, "red", builder=builder, settings=Settings(bed_mm=(50, 50, 50)))
    by = {b.label: b for b in r.bricks}
    assert by["4x"].on_plates and by["4x"].fits_bed                       # 32 mm
    assert by["6x"].fits_bed and not by["6x"].on_plates                    # 48 mm: no room for the margins
    assert not by["7x"].fits_bed and not by["7x"].on_plates                # 56 mm
    assert (display.out_folder(Tolerance.TIGHT, "red") / by["10x"].file_3mf).is_file()
    assert any(w.startswith("10x:") and "bigger than" in w for w in r.warnings)
    assert any(w.startswith("6x:") and "edge to edge" in w for w in r.warnings)
    assert r.totals["on_plates"] == 5


def test_an_unknown_colour_is_refused(builder):
    with pytest.raises(ValueError, match="colour"):
        display.build_display(Tolerance.NORMAL, "plaid", builder=builder)


def test_bricks_are_turned_studs_up():
    import numpy as np

    up = display.STUDS_UP[:3, :3] @ np.array([0, -1.0, 0])                 # LDraw's up is -y
    assert up == pytest.approx([0, 0, 1.0])


def test_the_window_refuses_a_bad_colour_or_clearance():
    from fastapi.testclient import TestClient

    from cxscale.app.server import create_app

    client, h = TestClient(create_app()), {"X-CXscale": "1"}
    assert client.post("/api/display", json={"clearance": "normal", "color": "plaid"}, headers=h).status_code == 400
    assert client.post("/api/display", json={"clearance": "wobbly", "color": "red"}, headers=h).status_code == 400
    r = client.post("/api/open", json={"display": "red", "clearance": "normal"}, headers=h)
    assert r.status_code == 404                                            # not built yet


def test_each_brick_has_its_scale_on_its_side_unless_asked_not_to(builder):
    labelled = display.build_display(Tolerance.NORMAL, "red", builder=builder, settings=Settings())
    assert all(b.labelled for b in labelled.bricks) and not labelled.warnings
    plain = display.build_display(Tolerance.NORMAL, "red", builder=builder, settings=Settings(), labels=False)
    assert not any(b.labelled for b in plain.bricks)
