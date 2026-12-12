"""The scale for a size you want: from how big the model is, the scales nearest a width, depth or height in cm."""

import json

import pytest
from fastapi.testclient import TestClient

from cxscale import cli
from cxscale.app.server import create_app
from cxscale.sets import importers, preview, store

from .test_preview_stock import lib  # noqa: F401  (the fixture: a tiny LDraw library and a 100 mm bed)

TWO = ("0 Two\n1 4 0 0 0 1 0 0 0 1 0 0 0 1 cube.dat\n0 STEP\n"
       "1 1 40 -20 0 1 0 0 0 1 0 0 0 1 cube.dat\n0 STEP\n")     # 24 mm wide, 8 deep, 16 tall at 1x


@pytest.fixture
def two(lib):  # noqa: F811
    s = importers.from_text(TWO, "two", "", "two.ldr")
    store.save(s)
    return s


def test_a_size_a_scale_makes_exactly_is_that_scale_alone():
    got = preview.scale_for([24.0, 8.0, 16.0], "height", 40.0)        # 2.5 x 16 mm
    assert got.exact == 2.5 and [(o.scale, o.off_by) for o in got.options] == [(2.5, 0.0)] and not got.note
    assert got.options[0].model_mm == [60.0, 20.0, 40.0]
    assert [o.label for o in preview.scale_for([24.0, 8.0, 16.0], "width", 77.76).options] == ["3.24x"]


def test_between_scales_gives_the_one_under_and_the_one_over_the_closer_first():
    got = preview.scale_for([24.0, 8.0, 16.0], "height", 38.0)        # 2.375x: 2.5x is 5% over, 2x 16% under
    assert [o.scale for o in got.options] == [2.5, 2.0]
    assert got.options[0].off_by == pytest.approx(0.0526, abs=1e-4) and got.options[1].off_by < 0
    tie = preview.scale_for([24.0, 8.0, 16.0], "height", 36.0)        # 2.25x: as far from each, the smaller first
    assert [o.scale for o in tie.options] == [2.0, 2.5]


def test_past_the_smallest_or_biggest_scale_says_so():
    small = preview.scale_for([24.0, 8.0, 16.0], "height", 10.0)
    assert [o.scale for o in small.options] == [1.0] and "smallest" in small.note
    big = preview.scale_for([24.0, 8.0, 16.0], "height", 500.0)
    assert [o.scale for o in big.options] == [10.0] and "biggest" in big.note


def test_a_size_that_cannot_be_scaled_is_refused():
    with pytest.raises(ValueError, match="more than 0"):
        preview.scale_for([24.0, 8.0, 16.0], "height", 0)
    with pytest.raises(ValueError, match="width, depth or height"):
        preview.scale_for([24.0, 8.0, 16.0], "length", 10)
    with pytest.raises(ValueError, match="flat"):
        preview.scale_for([24.0, 0.0, 16.0], "depth", 10)


def test_cli_fit_finds_the_scale_for_a_height(two, capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["fit", "two", "--height", "3.8"])
    out = capsys.readouterr().out
    assert e.value.code == 0
    first, second = out.splitlines()[:2]
    assert first.startswith("for 3.8 cm tall: 2.5x makes it 4.0 cm (5% over); 2x makes it 3.2 cm (16% under)")
    assert second.startswith("two at 2.5x")                          # the fit, at the closest scale
    with pytest.raises(SystemExit):
        cli.main(["fit", "two", "--width", "7.776cm", "--json"])
    data = json.loads(capsys.readouterr().out)
    assert data["scale"] == 3.24 and data["scale_for"]["options"][0]["off_by"] == pytest.approx(0, abs=0.01)


def test_cli_fit_wants_a_model_and_one_size(lib, capsys):  # noqa: F811
    store.save(importers.from_text("Part,Color,Quantity\ncube,14,3\n", "demo", "Demo", "d.csv"))
    with pytest.raises(SystemExit) as e:
        cli.main(["fit", "demo", "--height", "30"])
    assert e.value.code == 2 and "no model to size" in capsys.readouterr().err
    with pytest.raises(SystemExit) as e:
        cli.main(["fit", "demo", "--height", "30", "--scale", "2"])
    assert e.value.code == 2                                          # one or the other
    with pytest.raises(SystemExit) as e:
        cli.main(["fit", "demo", "--height", "-3"])
    assert e.value.code == 2 and "more than 0" in capsys.readouterr().err


def test_the_window_asks_for_a_size_too(two):
    c = TestClient(create_app())
    r = c.get("/api/sets/two/fit?height=4")
    assert r.status_code == 200 and r.json()["scale"] == 2.5
    assert [o["label"] for o in r.json()["scale_for"]["options"]] == ["2.5x"]
    assert "scale_for" not in c.get("/api/sets/two/fit?scale=2").json()
    assert c.get("/api/sets/two/fit").status_code == 400                    # neither
    assert c.get("/api/sets/two/fit?scale=2&height=4").status_code == 400    # both
    assert c.get("/api/sets/two/fit?height=0").status_code == 400


def test_cli_fit_by_size_without_ldraw_says_it_needs_it(capsys, monkeypatch):
    from cxscale.core import settings as settings_mod

    store.save(importers.from_text(TWO, "two", "", "two.ldr"))
    monkeypatch.setattr(settings_mod, "ldraw_dir", lambda *a, **k: None)
    with pytest.raises(SystemExit) as e:
        cli.main(["fit", "two", "--height", "30"])
    err = capsys.readouterr().err
    assert e.value.code == 2 and "needs the LDraw library" in err      # not the fit at 2x, as if no size were asked
