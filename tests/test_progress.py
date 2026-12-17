"""Tracking a big set's printing: plates checked off, what is left, and reprinting just the pieces that failed."""

import zipfile

import pytest

from cxscale.core.tolerance import Tolerance
from cxscale.sets import progress, store
from cxscale.sets.run import build_set

from .test_plates import builder, small_set

N = Tolerance.NORMAL


@pytest.fixture(autouse=True)
def parts_too_big_stay_whole():
    """These tests are about parts too big for the bed left whole (cutting them is tests/test_split.py)."""
    from cxscale.core import settings as settings_mod

    settings_mod.save(settings_mod.Settings(split_big=False))


@pytest.fixture
def built(tmp_path):
    s = small_set()
    store.save(s)
    r = build_set(s, 1, N, builder=builder(tmp_path))
    return r


def test_nothing_is_tracked_before_a_build():
    with pytest.raises(progress.NotBuilt) as e:
        progress.view("demo", 1, N)
    assert e.value.command == f"cxscale build demo --scale 1 --clearance {N.value}"


def test_the_command_line_says_how_to_build_what_isnt_built(capsys):
    from cxscale import cli

    store.save(small_set())
    with pytest.raises(SystemExit) as e:
        cli.main(["progress", small_set().id, "--scale", "1.5"])
    err = capsys.readouterr().err
    assert e.value.code == 2 and "build it first" in err
    assert f"cxscale build {small_set().id} --scale 1.5 --clearance " in err


def test_a_fresh_build_has_everything_left(built):
    v = progress.view("demo", 1, N)
    assert v.plates_left == len(built.plates) and v.pieces_printed == 0
    assert v.pieces_left == v.pieces_on_plates == built.accounting["on_plates"]
    assert v.filament_g_left > 0 and v.hours_left >= 0
    assert v.too_big == []


def test_pieces_too_big_for_the_bed_are_listed_with_their_own_file(tmp_path):
    store.save(small_set())
    build_set(small_set(), 2, N, builder=builder(tmp_path))
    big = progress.view("demo", 2, N).too_big
    assert [(t["id"], t["count"]) for t in big] == [("huge", 2)] and big[0]["file"].endswith(".3mf")


def test_ticking_a_plate_counts_its_pieces_and_unticking_takes_them_back(built):
    first = built.plates[0]
    v = progress.check_off("demo", 1, N, first.number)
    assert v.plates[0].done and v.plates_left == len(built.plates) - 1
    assert v.pieces_printed == first.pieces and v.pieces_left == v.pieces_on_plates - first.pieces
    assert progress.check_off("demo", 1, N, first.number).pieces_printed == first.pieces     # twice is once
    v = progress.check_off("demo", 1, N, first.number, done=False)
    assert v.pieces_printed == 0 and not v.plates[0].done
    with pytest.raises(ValueError):
        progress.check_off("demo", 1, N, 99)


def test_a_failed_piece_goes_on_the_reprint_list_and_its_file(built):
    plate = next(p for p in built.plates if any(x.id == "cube" for x in p.parts))
    with pytest.raises(ValueError):                           # not off the printer yet
        progress.fail("demo", 1, N, "cube", plate.color)
    progress.check_off("demo", 1, N, plate.number)
    v = progress.fail("demo", 1, N, "cube", plate.color, 2)
    assert v.failed == [{"id": "cube", "color": plate.color, "piece": "", "name": v.failed[0]["name"],
                         "count": 2}]
    assert v.pieces_left == v.pieces_on_plates - plate.pieces + 2
    path, own = progress.reprint("demo", 1, N)
    assert own == [] and path is not None and path.name == "reprint.3mf"
    with zipfile.ZipFile(path) as z:
        model = z.read("3D/3dmodel.model").decode()
    assert model.count("<item ") == 2                         # two copies of the cube, nothing else
    assert progress.view("demo", 1, N).reprint_file == str(path)
    v = progress.reprinted("demo", 1, N)
    assert v.failed == [] and v.pieces_left == v.pieces_on_plates - plate.pieces and not path.exists()
    with pytest.raises(ValueError):
        progress.reprint("demo", 1, N)


def test_a_rebuild_with_other_plates_keeps_the_pieces_printed(built, tmp_path):
    for p in built.plates:
        progress.check_off("demo", 1, N, p.number)
    again = build_set(small_set(), 1, N, builder=builder(tmp_path / "again"), gap_mm=20)    # wider gaps: a new layout
    v = progress.view("demo", 1, N)
    assert v.plates_left == 0 and len(v.plates) == len(again.plates)


def test_reset_forgets_it(built):
    progress.check_off("demo", 1, N, built.plates[0].number)
    progress.reset("demo", 1, N)
    assert progress.view("demo", 1, N).pieces_printed == 0


def test_the_window_and_the_command_line_track_a_build(built, capsys):
    import json

    from fastapi.testclient import TestClient

    from cxscale import cli
    from cxscale.app.server import create_app

    c, h = TestClient(create_app()), {"X-CXscale": "1"}
    ref = {"set": "demo", "scale": 1, "clearance": "normal"}
    assert c.get("/api/progress", params={**ref, "scale": 3}).status_code == 404       # not built there
    plate = built.plates[0]
    v = c.put("/api/progress/plate", json={**ref, "number": plate.number}, headers=h).json()
    assert v["plates"][0]["done"]
    part = plate.parts[0].id
    r = c.post("/api/progress/failed", json={**ref, "id": part, "color": plate.color}, headers=h)
    assert r.json()["failed"][0]["count"] == 1
    r = c.post("/api/progress/reprint", json=ref, headers=h).json()
    assert r["file"].endswith("reprint.3mf") and r["progress"]["reprint_file"] == r["file"]
    assert c.post("/api/progress/reprinted", json=ref, headers=h).json()["failed"] == []
    assert c.delete("/api/progress", params=ref, headers=h).json()["pieces_printed"] == 0

    with pytest.raises(SystemExit) as e:
        cli.main(["progress", "demo", "--scale", "1", "--clearance", "normal", "--done", str(plate.number), "--json"])
    assert e.value.code == 0 and json.loads(capsys.readouterr().out)["pieces_printed"] == plate.pieces


def test_unticking_a_plate_with_a_failed_piece_puts_everything_back(built):
    plate = next(p for p in built.plates if any(x.id == "cube" for x in p.parts))
    progress.check_off("demo", 1, N, plate.number)
    progress.fail("demo", 1, N, "cube", plate.color)
    v = progress.check_off("demo", 1, N, plate.number, done=False)
    assert v.pieces_printed == 0 and v.failed == [] and v.pieces_left == v.pieces_on_plates


def test_left_never_counts_more_than_the_plates_hold_after_a_rebuild(built, tmp_path):
    plate = next(p for p in built.plates if any(x.id == "cube" for x in p.parts))
    progress.check_off("demo", 1, N, plate.number)
    progress.fail("demo", 1, N, "cube", plate.color)
    build_set(small_set(), 1, N, builder=builder(tmp_path / "again"), gap_mm=20)
    v = progress.view("demo", 1, N)
    assert v.pieces_left == v.pieces_on_plates - v.pieces_printed and v.pieces_printed == plate.pieces - 1


def test_a_part_the_set_no_longer_has_drops_off_the_lists(built, tmp_path):
    plate = next(p for p in built.plates if any(x.id == "bar" for x in p.parts))
    progress.check_off("demo", 1, N, plate.number)
    progress.fail("demo", 1, N, "bar", plate.color)
    s = small_set()
    s.parts = [p for p in s.parts if p.id != "bar"]
    store.save(s)
    build_set(s, 1, N, builder=builder(tmp_path / "again"))
    v = progress.view("demo", 1, N)
    assert v.failed == [] and v.pieces_left == v.pieces_on_plates - v.pieces_printed
    with pytest.raises(ValueError):
        progress.reprint("demo", 1, N)


def test_the_filament_left_is_broken_down_by_color(built):
    v = progress.view("demo", 1, N)
    assert v.colors_left and {c["color"] for c in v.colors_left} == {p.color for p in v.plates}
    assert sum(c["grams"] for c in v.colors_left) == pytest.approx(v.filament_g_left, abs=0.1 * len(v.colors_left))
    assert sum(c["pieces"] for c in v.colors_left) == v.pieces_left
    assert all(c["hex"].startswith("#") and c["plates"] >= 1 for c in v.colors_left)
    first = v.plates[0]
    after = progress.check_off("demo", 1, N, first.number)
    left = {c["color"]: c for c in after.colors_left}
    before = {c["color"]: c for c in v.colors_left}
    assert after.pieces_left == v.pieces_left - first.pieces
    assert left.get(first.color, {"plates": 0})["plates"] == before[first.color]["plates"] - 1
    assert all(p.color in left for p in after.plates if not p.done)


def test_the_command_line_lists_the_colors_still_to_load(built, capsys):
    from cxscale import cli
    with pytest.raises(SystemExit):
        cli.main(["progress", "demo", "--scale", "1", "--clearance", "normal"])
    assert "still to load: " in capsys.readouterr().out


def test_the_list_of_sets_says_how_far_the_print_is(built):
    from fastapi.testclient import TestClient

    from cxscale.app.server import create_app

    assert progress.printing("demo") is None and progress.printing("nosuch") is None
    progress.view("demo", 1, N)                                   # looked at, nothing checked: still nothing
    assert progress.printing("demo") is None
    progress.check_off("demo", 1, N, built.plates[0].number)
    total = len(built.plates)
    assert progress.printing("demo") == {"scale": 1.0, "scale_label": "1x", "clearance": "normal", "done": 1,
                                         "total": total}
    state = TestClient(create_app()).get("/api/state", headers={"X-CXscale": "1"}).json()
    assert next(s for s in state["sets"] if s["id"] == "demo")["printing"]["done"] == 1
    progress.check_off("demo", 1, N, built.plates[0].number, done=False)
    assert progress.printing("demo") is None
