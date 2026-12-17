"""A set's past builds, the estimate worked out from them, its parts list, and renaming it."""

import json
import math
import os

import pytest
from fastapi.testclient import TestClient

from cxscale import cli
from cxscale.app.server import create_app
from cxscale.core import settings as settings_mod
from cxscale.core.paths import builds_dir, sets_dir
from cxscale.core.tolerance import Tolerance
from cxscale.library.build import PartBuilder
from cxscale.sets import history, importers, store
from cxscale.sets.buildinfo import out_folder
from cxscale.sets.run import build_set

from .helpers import PassThroughRemesher, make_library

H = {"X-CXscale": "1"}


@pytest.fixture
def demo(tmp_path):
    s = importers.from_text("Part,Color,Quantity\ncube,14,3\n", "demo", "Demo", "p.csv", importers.ImportReport())
    store.save(s)
    return s


@pytest.fixture
def built(tmp_path, demo):
    """The demo set built at 2x (normal) and at 3x (tight), with a stand-in for Blender."""
    builder = PartBuilder(library=make_library(tmp_path / "ld"), remesher=PassThroughRemesher())
    two = build_set(demo, 2, Tolerance.NORMAL, builder=builder)
    three = build_set(demo, 3, Tolerance.TIGHT, builder=builder)
    later = os.stat(out_folder("demo", 3, Tolerance.TIGHT) / "manifest.json").st_mtime + 60
    os.utime(out_folder("demo", 2, Tolerance.NORMAL) / "manifest.json", (later, later))    # 2x is the newest
    return two, three


def test_past_builds_list_each_build_newest_first(built):
    two, three = built
    builds = history.past_builds("demo")
    assert [b.folder for b in builds] == ["2x-normal", "3x-tight"]
    b = builds[0]
    assert (b.scale, b.clearance, b.draft, b.parts, b.parts_total, b.failed, b.pieces) == (2, "normal", False, 1, 1, 0, 3)
    assert b.filament_g == two.totals["filament_g"] > 0 and b.plates == len(two.plates)
    assert history.built_count("demo") == 2 and history.built_count("nope") == 0


def test_a_past_build_comes_back_whole_and_only_from_the_sets_own_folders(built):
    two, _ = built
    again = history.past_build("demo", "2x-normal")
    assert again is not None and again.model_dump() == two.model_dump()
    for bad in ("../demo/2x-normal", "2x-normal/..", "", "x", "2x-normal-draft"):
        assert history.past_build("demo", bad) is None, bad
    assert history.past_build("../x", "2x-normal") is None


def test_unreadable_and_stray_folders_are_left_out(built):
    (builds_dir() / "demo" / "4x-normal").mkdir()
    (builds_dir() / "demo" / "4x-normal" / "manifest.json").write_text("{not json", encoding="utf-8")
    (builds_dir() / "demo" / "notes").mkdir()
    (builds_dir() / "demo" / "notes" / "manifest.json").write_text("{}", encoding="utf-8")
    assert [b.folder for b in history.past_builds("demo")] == ["2x-normal", "3x-tight"]


def test_the_estimate_is_measured_between_two_builds(built):
    two, three = built
    g2, g3 = two.totals["filament_g"], three.totals["filament_g"]
    same = history.estimate("demo", 3)
    assert same is not None and same.exact and same.from_folder == "3x-tight"
    assert same.filament_g == g3
    up = history.estimate("demo", 6)          # 3x is nearer than 2x; the growth is measured between them
    assert up is not None and not up.exact and (up.from_folder, up.also_from) == ("3x-tight", "2x-normal")
    k = math.log(g3 / g2) / math.log(1.5)
    assert 1.5 <= up.power_g <= 3.0 and up.power_g == pytest.approx(min(max(k, 1.5), 3.0), abs=0.01)
    assert up.filament_g == pytest.approx(g3 * 2 ** up.power_g, rel=0.01)
    between = history.estimate("demo", 2.5)   # either side: the same curve from both
    assert between is not None and between.also_from
    assert between.filament_g == pytest.approx(g2 * 1.25 ** between.power_g, rel=0.01)
    assert history.estimate("nope", 2) is None


def test_with_one_build_the_estimate_goes_with_the_cube_of_the_scale(built):
    two, _ = built
    history.remove_build("demo", "3x-tight")
    down = history.estimate("demo", 1)
    assert down is not None and down.from_folder == "2x-normal" and down.also_from == ""
    assert down.filament_g == pytest.approx(two.totals["filament_g"] / 8, abs=0.05)     # kept to 0.1 g


def test_the_window_works_the_estimate_out_as_the_command_does(tmp_path):
    """builds.js's estimateAt and history.estimate, on the same builds."""
    import random
    import shutil
    import subprocess

    from cxscale.app.jobs import STATIC

    node = shutil.which("node")
    if node is None:
        pytest.skip("needs node")
    rnd = random.Random(7)
    cases = []
    for _ in range(60):
        builds = []
        for i, sc in enumerate(rnd.sample([1, 1.5, 2, 3, 3.24, 4, 5, 7.5, 10], rnd.randint(1, 4))):
            builds.append({"folder": f"{sc}x-normal", "scale": sc, "scale_label": f"{sc}x", "clearance": "normal",
                           "clearance_mm": 0.2, "draft": rnd.random() < 0.3, "built_at": 1000 + i,
                           "parts": 3, "parts_total": 3, "failed": 0, "pieces": 3, "plates": 1,
                           "filament_g": round(rnd.uniform(0.5, 3) * sc ** rnd.uniform(2, 3), 1),
                           "hours": round(rnd.uniform(0.1, 1) * sc ** rnd.uniform(2, 3), 1)})
        cases.append({"builds": builds, "at": rnd.choice([1, 2, 2.5, 3.5, 6, 8, 10]), "draft": rnd.random() < 0.5})
    script = (f"const fs = require('fs'); const vm = require('vm'); "
              f"vm.runInThisContext(fs.readFileSync({json.dumps(str(STATIC / 'js' / 'builds.js'))}, 'utf8')); "
              f"const cases = JSON.parse(fs.readFileSync(0, 'utf8')); "
              f"console.log(JSON.stringify(cases.map(c => {{ const e = estimateAt(c.builds, c.at, c.draft); "
              f"return e && [e.grams, e.hours, e.from.folder, e.also ? e.also.folder : '']; }})));")
    got = json.loads(subprocess.run([node, "-e", script], input=json.dumps(cases), capture_output=True, text=True,
                                    check=True).stdout)
    for case, js in zip(cases, got, strict=True):
        pb = [history.PastBuild(**b) for b in case["builds"]]
        orig = history.past_builds
        history.past_builds = lambda _id, pb=pb: pb
        try:
            py = history.estimate("x", case["at"], case["draft"])
        finally:
            history.past_builds = orig
        assert py is not None and js is not None
        assert (js[2], js[3]) == (py.from_folder, py.also_from), case
        assert js[0] == pytest.approx(py.filament_g, abs=0.06, rel=0.002), case
        assert js[1] == pytest.approx(py.hours, abs=0.06, rel=0.002), case


def test_no_estimate_from_a_build_with_a_part_missing(tmp_path, demo):
    out = out_folder("demo", 2, Tolerance.NORMAL)
    out.mkdir(parents=True)
    manifest = {"set_id": "demo", "set_name": "Demo", "scale": 2, "scale_label": "2x", "clearance": "normal",
                "clearance_mm": 0.2, "mm_per_ldu": 0.8, "out_dir": str(out), "bed_mm": [256, 256, 256],
                "parts": [{"id": "cube", "name": "Cube", "color": "yellow", "qty": 3, "status": "failed"}],
                "missing": [], "warnings": [], "totals": {"parts": 0, "pieces": 0, "filament_g": 0, "hours": 0}}
    (out / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert [b.failed for b in history.past_builds("demo")] == [1]
    assert history.estimate("demo", 2) is None


def test_renaming_a_set_keeps_everything_else(demo):
    s = store.rename("demo", "  My   demo ", "for the shelf")
    assert (s.name, s.notes) == ("My demo", "for the shelf")
    again = store.get("demo")
    assert (again.name, again.notes, again.parts) == ("My demo", "for the shelf", demo.parts)
    assert store.rename("demo", notes="").name == "My demo"
    for bad in ("", "   ", "x" * (store.NAME_MAX + 1)):
        with pytest.raises(ValueError):
            store.rename("demo", bad)
    with pytest.raises(store.UnknownSet):
        store.rename("nope", "x")


def test_where_a_set_comes_from(demo):
    assert store.origin("demo") == "own" and store.origin("42233-6") == "builtin"
    store.rename("42233-6", "My excavator")
    assert store.origin("42233-6") == "changed" and (sets_dir() / "42233-6.json").is_file()
    assert store.delete("42233-6") and store.origin("42233-6") == "builtin"
    assert store.get("42233-6").name != "My excavator"


@pytest.fixture
def client():
    return TestClient(create_app())


def test_the_window_lists_builds_and_shows_one_again(client, built):
    two, _ = built
    s = next(x for x in client.get("/api/state").json()["sets"] if x["id"] == "demo")
    assert s["builds"] == 2 and s["origin"] == "own"
    rows = client.get("/api/sets/demo/builds").json()
    assert [r["folder"] for r in rows] == ["2x-normal", "3x-tight"]
    r = client.get("/api/sets/demo/builds/2x-normal")
    assert r.status_code == 200 and r.json()["totals"] == two.totals
    for bad in ("2x-loose", "%2e%2e", "2x-normal%2f..", "x"):
        assert client.get(f"/api/sets/demo/builds/{bad}").status_code == 404, bad
    assert client.get("/api/sets/nope/builds").json() == []


def test_the_window_renames_a_set(client, demo):
    assert client.patch("/api/sets/demo", json={"name": "Renamed"}).status_code == 403     # changes need the header
    r = client.patch("/api/sets/demo", json={"name": "Renamed", "notes": "n"}, headers=H)
    assert r.status_code == 200 and (r.json()["name"], r.json()["notes"]) == ("Renamed", "n")
    assert client.patch("/api/sets/demo", json={"name": " "}, headers=H).status_code == 400
    assert client.patch("/api/sets/nope", json={"name": "x"}, headers=H).status_code == 404


def test_the_parts_list_names_parts_from_ldraw_when_it_is_there(client, tmp_path, demo):
    r = client.get("/api/sets/demo/parts").json()
    assert r["ldraw"] is False and r["parts"] == [{"id": "cube", "name": "", "color": "yellow", "qty": 3, "in_ldraw": None}]
    make_library(tmp_path / "ld")
    st = settings_mod.load()
    st.ldraw_dir = str(tmp_path / "ld")
    settings_mod.save(st)
    store.save(importers.from_text("Part,Color,Quantity\ncube,14,3\n3001,4,2\n", "demo", "Demo", "p.csv",
                                   importers.ImportReport()))
    r = client.get("/api/sets/demo/parts").json()
    assert r["ldraw"] is True
    assert {p["id"]: (p["name"], p["in_ldraw"]) for p in r["parts"]} == {"cube": ("Test Cube", True), "3001": ("", False)}
    assert client.get("/api/sets/nope/parts").status_code == 404


def run_cli(capsys, *argv) -> tuple[int, str]:
    with pytest.raises(SystemExit) as e:
        cli.main(list(argv))
    return e.value.code, capsys.readouterr().out


def test_cli_builds_and_rename(capsys, built):
    code, out = run_cli(capsys, "builds", "demo", "--at", "4")
    assert code == 0 and "2 builds" in out and "2x" in out and "3x" in out and "at 4x: about" in out
    data = json.loads(run_cli(capsys, "builds", "demo", "--at", "3", "--json")[1])
    assert data["estimate"]["exact"] and [b["folder"] for b in data["builds"]] == ["2x-normal", "3x-tight"]
    code, out = run_cli(capsys, "rename", "demo", "Shelf demo", "--notes", "blue shelf")
    assert code == 0 and "Shelf demo" in out and store.get("demo").notes == "blue shelf"
    assert run_cli(capsys, "builds", "nope")[0] == 2
    assert run_cli(capsys, "rename", "demo", " ")[0] == 2


def test_the_parts_lists_csv_imports_again_with_the_same_colours():
    from cxscale.sets import colors

    names = [c for c in colors.HEX if c != colors.UNKNOWN]
    text = "Part,Color,Quantity\n" + "".join(f"3001,{c},{i + 1}\n" for i, c in enumerate(names))  # as the window writes it
    report = importers.ImportReport()
    s = importers.from_text(text, "again", "Again", "again-parts.csv", report)
    assert [(p.color, p.qty) for p in s.parts] == [(c, i + 1) for i, c in enumerate(names)] and not report.lines()
