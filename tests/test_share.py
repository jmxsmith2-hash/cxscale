"""What the filament costs, and the plates still to print dealt out between several printers."""

import json

import pytest
from fastapi.testclient import TestClient

from cxscale import cli
from cxscale.app.server import create_app
from cxscale.core import settings as settings_mod
from cxscale.core.tolerance import Tolerance
from cxscale.outputs import estimate
from cxscale.sets import progress, store
from cxscale.sets.run import build_set

from .test_plates import builder, small_set

N = Tolerance.NORMAL
H = {"X-CXscale": "1"}


@pytest.fixture(autouse=True)
def whole_parts():
    settings_mod.save(settings_mod.Settings(split_big=False))


@pytest.fixture
def built(tmp_path):
    s = small_set()
    store.save(s)
    return build_set(s, 1, N, builder=builder(tmp_path))


def test_a_cost_needs_a_spool_price():
    s = settings_mod.Settings()
    assert estimate.cost(500, s) is None and estimate.money(500, s) == ""
    s = settings_mod.Settings(spool_price=20, spool_g=1000, currency="€")
    assert estimate.cost(500, s) == 10.0 and estimate.money(250, s) == " (about €5.00)"


def test_the_spool_price_belongs_to_the_printer():
    s = settings_mod.load()
    s.spool_price = 24.0
    settings_mod.save(s)
    settings_mod.use_printer("A1")              # the first name keeps what you had
    s = settings_mod.use_printer("H2D")         # a new one copies it ...
    s.spool_price, s.spool_g = 30.0, 750.0
    settings_mod.save(s)
    s = settings_mod.use_printer("A1")          # ... and each keeps its own
    assert (s.spool_price, s.spool_g) == (24.0, 1000.0)
    assert (settings_mod.use_printer("H2D").spool_price, settings_mod.load().spool_g) == (30.0, 750.0)


def test_the_tracker_says_what_is_left_costs(built):
    v = progress.view("demo", 1, N)
    assert v.cost_left is None and all(c["cost"] is None for c in v.colors_left)
    s = settings_mod.load()
    s.spool_price, s.currency = 25.0, "£"
    settings_mod.save(s)
    v = progress.view("demo", 1, N)
    assert v.currency == "£" and v.cost_left == pytest.approx(v.filament_g_left * 25 / 1000, abs=0.01)
    assert sum(c["cost"] for c in v.colors_left) == pytest.approx(v.cost_left, abs=0.05)


def test_every_plate_left_goes_to_one_printer_and_sharing_is_sooner(built):
    progress.check_off("demo", 1, N, built.plates[0].number)
    alone = progress.share("demo", 1, N, count=1)
    assert len(alone.printers) == 1 and alone.hours == pytest.approx(alone.hours_alone, abs=0.1)
    two = progress.share("demo", 1, N, count=2)
    dealt = sorted(p.number for pr in two.printers for p in pr.plates)
    assert dealt == sorted(p.number for p in built.plates[1:])           # each plate left, once; the checked one not
    assert len(two.printers) == 2 and two.hours <= alone.hours + 1e-9
    assert two.hours == max(pr.hours for pr in two.printers)
    for pr in two.printers:                                               # each printer's plates, a color at a time
        order = [p.color for p in pr.plates]
        assert order == sorted(order, key=pr.colors.index) and set(pr.colors) == set(order)


def test_a_printer_too_small_for_the_plates_is_left_out(built):
    s = settings_mod.use_printer("Big")
    s = settings_mod.use_printer("Small")
    s.bed_mm = (100.0, 100.0, 100.0)
    settings_mod.save(s)
    v = progress.share("demo", 1, N, printers=["Big", "Small"])
    assert [p.name for p in v.printers] == ["Big"] and "Small" in v.left_out[0]
    with pytest.raises(ValueError, match="no printer"):
        progress.share("demo", 1, N, printers=["Nope"])
    with pytest.raises(ValueError, match="none of those"):
        progress.share("demo", 1, N, printers=["Small"])


def test_a_slower_printer_gets_less(built):
    s = settings_mod.use_printer("Fast")
    s = settings_mod.use_printer("Slow")
    s.flow_mm3_per_s = 1.0
    settings_mod.save(s)
    v = progress.share("demo", 1, N, printers=["Fast", "Slow"])
    fast_alone = progress.share("demo", 1, N, printers=["Fast"])
    took = {p.number: p.hours for p in fast_alone.printers[0].plates}
    fast, slow = v.printers
    times = settings_mod.FLOW / 1.0                                                     # nine times slower
    assert all(p.hours == pytest.approx(took[p.number] * times, abs=0.03) for p in slow.plates)
    assert all(p.hours == pytest.approx(took[p.number], abs=0.01) for p in fast.plates)
    assert v.hours <= fast_alone.hours + 1e-9


def test_the_window_and_the_command_line_share_and_cost(built, capsys):
    c = TestClient(create_app())
    r = c.put("/api/printer", json={"name": "", "spool_price": 19.99, "spool_g": 1000, "currency": "€"}, headers=H)
    assert r.status_code == 200 and r.json()["spool_price"] == 19.99 and r.json()["currency"] == "€"
    ref = {"set": "demo", "scale": 1, "clearance": "normal"}
    assert c.get("/api/progress", params=ref).json()["cost_left"] is not None
    v = c.post("/api/progress/share", json={**ref, "count": 3}, headers=H)
    assert v.status_code == 200 and len(v.json()["printers"]) == 3
    assert c.post("/api/progress/share", json={**ref, "printers": ["Nope"]}, headers=H).status_code == 400
    assert c.post("/api/progress/share", json={**ref, "count": 0}, headers=H).status_code == 422

    with pytest.raises(SystemExit) as e:
        cli.main(["share", "demo", "--scale", "1", "--clearance", "normal", "--count", "2", "--json"])
    assert e.value.code == 0 and len(json.loads(capsys.readouterr().out)["printers"]) == 2
    with pytest.raises(SystemExit) as e:
        cli.main(["share", "demo", "--scale", "1", "--clearance", "normal"])
    assert e.value.code == 2
    with pytest.raises(SystemExit) as e:
        cli.main(["printer", "--spool-price", "22.5", "--spool-g", "800"])
    assert e.value.code == 0 and "€22.50 a 800 g spool" in capsys.readouterr().out
    with pytest.raises(SystemExit) as e:
        cli.main(["progress", "demo", "--scale", "1", "--clearance", "normal"])
    assert e.value.code == 0 and "(about €" in capsys.readouterr().out


def test_each_color_stays_on_one_printer_when_that_keeps_them_even():
    from cxscale.sets.buildinfo import PlateInfo

    todo = [PlateInfo(number=n, color=c, file=f"plates/{c}.3mf", file_plate=k + 1, pieces=1, parts=[])
            for n, (c, k) in enumerate(((c, k) for c in ("red", "blue", "green", "white") for k in range(3)), 1)]
    cost = {p.number: (60.0, 10.0) for p in todo}
    where = progress._deal_by_color(todo, cost, [1.0, 1.0])
    on = [{p.color for p in todo if where[p.number] == i} for i in (0, 1)]
    assert [len(c) for c in on] == [2, 2] and not on[0] & on[1]
    assert max(progress._loads(where, todo, cost, [1.0, 1.0])) == 6 * 60 + progress.SWAP_MINUTES
    lop = {**cost, 1: (900.0, 10.0)}        # one long red plate: the rest of red moves to even them out
    where = progress._deal_by_color(todo, lop, [1.0, 1.0])
    loads = progress._loads(where, todo, lop, [1.0, 1.0])
    assert max(loads) < 900 + 2 * 60 + 2 * progress.SWAP_MINUTES + 1e-6
