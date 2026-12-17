"""BrickLink wanted lists, a set's parts list on the command line, deleting and combining sets, and freeing the
space builds take."""

import json
import os
import shutil

import pytest
from fastapi.testclient import TestClient

from cxscale import cli
from cxscale.app.server import create_app
from cxscale.core import settings as settings_mod
from cxscale.core.paths import builds_dir, sets_dir
from cxscale.core.tolerance import Tolerance
from cxscale.library.build import PartBuilder
from cxscale.sets import colors, history, importers, store
from cxscale.sets.buildinfo import out_folder
from cxscale.sets.run import build_set

from .helpers import PassThroughRemesher, make_library

H = {"X-CXscale": "1"}

WANTED = """<?xml version="1.0" encoding="UTF-8"?>
<INVENTORY>
  <ITEM><ITEMTYPE>P</ITEMTYPE><ITEMID>3001</ITEMID><COLOR>11</COLOR><MINQTY>4</MINQTY></ITEM>
  <ITEM><ITEMTYPE>P</ITEMTYPE><ITEMID>3001</ITEMID><COLOR>11</COLOR><MINQTY>2</MINQTY></ITEM>
  <ITEM><ITEMTYPE>P</ITEMTYPE><ITEMID>3069B</ITEMID><COLOR>86</COLOR><MINQTY>3</MINQTY><CONDITION>N</CONDITION></ITEM>
  <ITEM><ITEMTYPE>P</ITEMTYPE><ITEMID>3020</ITEMID><COLOR>5</COLOR><QTY>1</QTY></ITEM>
  <ITEM><ITEMTYPE>P</ITEMTYPE><ITEMID>3022</ITEMID><COLOR>21</COLOR><MINQTY>2</MINQTY></ITEM>
  <ITEM><ITEMTYPE>M</ITEMTYPE><ITEMID>sw0001</ITEMID><MINQTY>1</MINQTY></ITEM>
  <ITEM><ITEMTYPE>P</ITEMTYPE><ITEMID>3023</ITEMID><COLOR>1</COLOR><MINQTY>0</MINQTY></ITEM>
</INVENTORY>
"""


@pytest.fixture
def demo(tmp_path):
    s = importers.from_text("Part,Color,Quantity\ncube,14,3\n", "demo", "Demo", "p.csv", importers.ImportReport())
    store.save(s)
    return s


@pytest.fixture
def built(tmp_path, demo):
    """The demo set built at 2x (normal) and 3x (tight), 2x the newest, and a draft folder beside them."""
    builder = PartBuilder(library=make_library(tmp_path / "ld"), remesher=PassThroughRemesher())
    build_set(demo, 2, Tolerance.NORMAL, builder=builder)
    build_set(demo, 3, Tolerance.TIGHT, builder=builder)
    later = os.stat(out_folder("demo", 3, Tolerance.TIGHT) / "manifest.json").st_mtime + 60
    os.utime(out_folder("demo", 2, Tolerance.NORMAL) / "manifest.json", (later, later))
    draft = builds_dir() / "demo" / "2x-normal-draft"
    shutil.copytree(out_folder("demo", 2, Tolerance.NORMAL), draft)
    os.utime(draft / "manifest.json", (later - 120, later - 120))         # the oldest
    return builder


# --- BrickLink wanted lists ---------------------------------------------------------------------------------

def test_a_bricklink_wanted_list_reads_bricklinks_own_color_numbers():
    report = importers.ImportReport()
    s = importers.from_text(WANTED, "wl", "", "My wanted list.xml", report)
    got = {(p.id, p.color): p.qty for p in s.parts}
    # BrickLink's 11 is black (LDraw's 11 is light turquoise), 86 light bluish gray, 5 red
    assert got == {("3001", "black"): 6, ("3069b", "light-bluish-gray"): 3, ("3020", "red"): 1,
                   ("3022", "unknown"): 2}
    assert s.name == "My wanted list"
    kinds = {(n.kind, n.what): n for n in report.notes}
    assert kinds[("dropped", "sw0001")].used == "a mini figure, not a part"
    assert kinds[("dropped", "3023")].used == "quantity under 1"
    assert kinds[("color_unknown", "BrickLink 21")].pieces == 2        # chrome gold: not in LDraw's table


def test_every_bricklink_color_is_one_of_ours():
    assert all(name in colors.HEX for name in colors.BY_BRICKLINK.values())
    assert colors.of_bricklink("11") == "black" and colors.of_bricklink("Dark Bluish Gray") == "dark-bluish-gray"
    assert colors.of_bricklink("") == colors.of_bricklink(None) == colors.of_bricklink("9999") == "unknown"


@pytest.mark.parametrize("text, why", [
    ("<INVENTORY><ITEM>", "can't be read"),
    ("<INVENTORY></INVENTORY>", "no <ITEM>s"),
    ("<INVENTORY><ITEM><ITEMTYPE>M</ITEMTYPE><ITEMID>x</ITEMID></ITEM></INVENTORY>", "no parts"),
    ('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><INVENTORY>&a;</INVENTORY>', "entities"),
])
def test_a_wanted_list_that_cant_be_used_says_why(text, why):
    with pytest.raises(importers.ImportError_, match=why):
        importers.from_text(text, "wl", "", "w.xml")


def test_the_window_and_the_command_import_a_wanted_list(tmp_path, capsys):
    client = TestClient(create_app())
    r = client.post("/api/sets/import", headers=H, json={"id": "wl", "name": "", "filename": "w.xml", "text": WANTED})
    assert r.status_code == 200, r.text
    assert store.get("wl").name == "w"
    path = tmp_path / "w.xml"
    path.write_text(WANTED, encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        cli.main(["import", str(path), "--id", "wl"])          # one is there: not replaced unasked
    assert e.value.code == 2 and "give --replace" in capsys.readouterr().err
    with pytest.raises(SystemExit) as e:
        cli.main(["import", str(path), "--id", "wl", "--replace"])
    assert e.value.code == 0
    out = capsys.readouterr().out
    assert "added wl: 4 parts, 12 pieces (in place of the set wl there was)" in out
    assert "color BrickLink 21: not known" in out


# --- the parts list ----------------------------------------------------------------------------------------

def test_cli_parts_lists_and_writes_the_csv_that_imports_again(tmp_path, capsys):
    s = importers.from_text(WANTED, "wl", "Wanted", "w.xml")
    store.save(s)
    with pytest.raises(SystemExit) as e:
        cli.main(["parts", "wl"])
    assert e.value.code == 0
    out = capsys.readouterr().out
    assert out.startswith("wl: 4 parts, 12 pieces (LDraw not found, so no names)")
    assert "6 x 3001" in out and "black" in out

    with pytest.raises(SystemExit):
        cli.main(["parts", "wl", "--color", "Black", "--json"])
    data = json.loads(capsys.readouterr().out)
    assert [(p["id"], p["qty"]) for p in data["parts"]] == [("3001", 6)] and data["ldraw"] is False

    csv_path = tmp_path / "wl.csv"
    with pytest.raises(SystemExit):
        cli.main(["parts", "wl", "--csv", str(csv_path)])
    text = csv_path.read_text(encoding="utf-8")
    assert text.splitlines()[0] == "Part,Color,Quantity"
    again = importers.from_text(text, "again", "", "wl.csv")
    assert {(p.id, p.color, p.qty) for p in again.parts} == {(p.id, p.color, p.qty) for p in s.parts}


def test_cli_parts_marks_what_ldraw_does_not_have(tmp_path, capsys, demo):
    lib = make_library(tmp_path / "ld")
    st = settings_mod.load()
    st.ldraw_dir = str(lib.root)
    settings_mod.save(st)
    store.save(demo.model_copy(update={"parts": [*demo.parts, *importers.from_text(
        "Part,Color,Quantity\nnosuch99,4,2\n", "x", "", "x.csv").parts]}))
    with pytest.raises(SystemExit) as e:
        cli.main(["parts", "demo", "--missing", "--json"])
    assert e.value.code == 0
    data = json.loads(capsys.readouterr().out)
    assert [p["id"] for p in data["parts"]] == ["nosuch99"] and data["parts"][0]["in_ldraw"] is False


def test_the_windows_parts_list_is_as_before(tmp_path, demo):
    client = TestClient(create_app())
    r = client.get("/api/sets/demo/parts", headers=H).json()
    assert r == {"ldraw": False, "parts": [{"id": "cube", "name": "", "color": "yellow", "qty": 3, "in_ldraw": None}]}


# --- deleting and combining --------------------------------------------------------------------------------

def test_cli_delete_removes_your_set_and_puts_a_built_in_one_back(capsys, demo):
    with pytest.raises(SystemExit) as e:
        cli.main(["delete", "demo"])
    assert e.value.code == 0 and "deleted demo" in capsys.readouterr().out
    with pytest.raises(store.UnknownSet):
        store.get("demo")

    builtin = store.list_sets()[0].id
    with pytest.raises(SystemExit) as e:
        cli.main(["delete", builtin])
    assert e.value.code == 2 and "nothing of yours" in capsys.readouterr().err
    store.rename(builtin, "Mine now")
    with pytest.raises(SystemExit) as e:
        cli.main(["delete", builtin])
    assert e.value.code == 0 and "put back as it shipped" in capsys.readouterr().out
    assert store.get(builtin).name != "Mine now"

    with pytest.raises(SystemExit) as e:
        cli.main(["delete", "nope"])
    assert e.value.code == 2


def test_a_deleted_set_comes_back_as_it_was(capsys, demo):
    store.rename("demo", "Demo", notes="the yellow one")
    with pytest.raises(SystemExit) as e:
        cli.main(["delete", "demo"])
    assert e.value.code == 0 and "cxscale undelete demo" in capsys.readouterr().out
    with pytest.raises(SystemExit) as e:
        cli.main(["undelete", "demo"])
    assert e.value.code == 0 and "demo is back" in capsys.readouterr().out
    s = store.get("demo")
    assert s.notes == "the yellow one" and sum(p.qty for p in s.parts) == 3
    with pytest.raises(SystemExit) as e:          # once: nothing is left aside now
        cli.main(["undelete", "demo"])
    assert e.value.code == 2 and "no deleted set" in capsys.readouterr().err


def test_undelete_does_not_go_over_a_set_with_the_number_again(demo):
    store.delete("demo")
    store.save(importers.from_text("Part,Color,Quantity\ncube,1,1\n", "demo", "New demo", "n.csv"))
    with pytest.raises(ValueError, match="there is a set demo again"):
        store.undelete("demo")
    assert store.get("demo").name == "New demo"
    store.delete("demo")                           # the newer one is now the one kept aside
    assert store.undelete("demo").name == "New demo"
    assert [s.id for s in store.list_sets()].count("demo") == 1


def test_combining_sets_counts_the_same_part_together(capsys):
    a = importers.from_text("Part,Color,Quantity\n3001,4,2\n3020,1,1\n", "a", "Alpha", "a.csv")
    b = importers.from_text("Part,Color,Quantity\n3001,4,3\n3001,1,1\n", "b", "Beta", "b.csv")
    a.tolerance_by_scale = {"3x": Tolerance.LOOSE, "4x": Tolerance.TIGHT}
    b.tolerance_by_scale = {"3x": Tolerance.LOOSE, "4x": Tolerance.EASY}
    a.tolerance = Tolerance.SNUG
    store.save(a)
    store.save(b)
    with pytest.raises(SystemExit) as e:
        cli.main(["combine", "ab", "a", "b"])
    assert e.value.code == 0
    assert "added ab Alpha + Beta: 3 parts, 7 pieces" in capsys.readouterr().out
    ab = store.get("ab")
    assert {(p.id, p.color): p.qty for p in ab.parts} == {("3001", "red"): 5, ("3020", "blue"): 1, ("3001", "blue"): 1}
    assert ab.tolerance == Tolerance.SNUG and ab.tolerance_by_scale == {"3x": Tolerance.LOOSE}
    assert ab.steps == [] and "a, b" in ab.notes
    assert store.get("a").parts == a.parts                  # the sets combined are as they were

    for argv, why in ((["combine", "x", "a"], "two or more"), (["combine", "a", "a", "b"], "another id"),
                      (["combine", "x", "a", "nope"], "no set 'nope'")):
        with pytest.raises(SystemExit) as e:
            cli.main(argv)
        assert e.value.code == 2 and why in capsys.readouterr().err, argv


# --- freeing the space builds take -------------------------------------------------------------------------

def test_cli_clean_lists_the_space_and_deletes_only_what_it_is_asked_to(capsys, built):
    with pytest.raises(SystemExit) as e:
        cli.main(["clean", "--json"])
    assert e.value.code == 0
    data = json.loads(capsys.readouterr().out)
    assert sorted(r["build"] for r in data["builds"]) == ["2x-normal", "2x-normal-draft", "3x-tight"]
    assert data["bytes"] == sum(r["bytes"] for r in data["builds"]) > 0
    assert not any(r["remove"] for r in data["builds"])

    with pytest.raises(SystemExit):
        cli.main(["clean", "demo", "--drafts", "--dry-run"])
    assert "would delete 1 build" in capsys.readouterr().out
    assert (builds_dir() / "demo" / "2x-normal-draft").is_dir()

    with pytest.raises(SystemExit) as e:
        cli.main(["clean", "demo", "--drafts"])
    assert e.value.code == 0 and "deleted 1 build" in capsys.readouterr().out
    assert [b.folder for b in history.past_builds("demo")] == ["2x-normal", "3x-tight"]

    with pytest.raises(SystemExit):
        cli.main(["clean", "demo", "--keep", "1"])          # the newest is 2x
    assert [b.folder for b in history.past_builds("demo")] == ["2x-normal"]

    with pytest.raises(SystemExit) as e:
        cli.main(["clean", "demo", "--build", "9x-loose"])
    assert e.value.code == 2 and "no build '9x-loose'" in capsys.readouterr().err


def test_cli_clean_orphans_takes_the_builds_of_deleted_sets(capsys, built):
    store.delete("demo")
    with pytest.raises(SystemExit):
        cli.main(["clean"])
    assert "(the set is deleted)" in capsys.readouterr().out
    with pytest.raises(SystemExit) as e:
        cli.main(["clean", "--orphans"])
    assert e.value.code == 0 and "deleted 3 builds" in capsys.readouterr().out
    assert not (builds_dir() / "demo").exists() and history.built_sets() == []


def test_progress_is_kept_when_a_build_is_cleaned_and_made_again(built):
    from cxscale.sets import progress

    progress.check_off("demo", 2, Tolerance.NORMAL, 1)
    history.remove_build("demo", "2x-normal")
    with pytest.raises(progress.NotBuilt):
        progress.view("demo", 2, Tolerance.NORMAL)
    build_set(store.get("demo"), 2, Tolerance.NORMAL, builder=built)
    assert progress.view("demo", 2, Tolerance.NORMAL).plates[0].done


def test_remove_build_takes_only_a_build_folder(built):
    for bad in ("..", "../demo", "plates", ""):
        with pytest.raises(ValueError):
            history.remove_build("demo", bad)
    assert history.remove_build("demo", "9x-loose") == 0
    assert sets_dir().is_dir() and (builds_dir() / "demo" / "3x-tight").is_dir()


def test_cli_builds_says_how_much_space_each_build_takes(capsys, built):
    with pytest.raises(SystemExit):
        cli.main(["builds", "demo", "--json"])
    data = json.loads(capsys.readouterr().out)
    assert all(b["bytes"] > 0 for b in data["builds"])


# --- the window ----------------------------------------------------------------------------------------------

def test_the_window_lists_each_builds_size_and_deletes_one(built):
    client = TestClient(create_app())
    builds = client.get("/api/sets/demo/builds", headers=H).json()
    assert [b["folder"] for b in builds] == ["2x-normal", "3x-tight", "2x-normal-draft"]
    assert all(b["bytes"] > 0 for b in builds)
    r = client.delete("/api/sets/demo/builds/3x-tight", headers=H)
    assert r.status_code == 200 and r.json()["bytes"] == builds[1]["bytes"]
    assert [b["folder"] for b in client.get("/api/sets/demo/builds", headers=H).json()] == ["2x-normal", "2x-normal-draft"]
    assert client.delete("/api/sets/demo/builds/2x-normal..", headers=H).status_code == 404
    assert client.delete("/api/sets/demo/builds/plates", headers=H).status_code == 404


def test_the_window_shows_the_space_builds_take_and_frees_it(built):
    client = TestClient(create_app())
    r = client.get("/api/storage", headers=H).json()
    assert r["bytes"] == sum(b["bytes"] for b in r["builds"]) > 0
    assert {(b["build"], b["draft"], b["set_deleted"]) for b in r["builds"]} == {
        ("2x-normal", False, False), ("3x-tight", False, False), ("2x-normal-draft", True, False)}
    done = client.post("/api/storage/clean", headers=H, json={"drafts": True}).json()
    assert done["removed"] == ["demo/2x-normal-draft"] and done["bytes"] > 0 and done["busy"] == []
    store.delete("demo")
    assert all(b["set_deleted"] for b in client.get("/api/storage", headers=H).json()["builds"])
    done = client.post("/api/storage/clean", headers=H, json={"orphans": True}).json()
    assert sorted(done["removed"]) == ["demo/2x-normal", "demo/3x-tight"]
    assert client.get("/api/storage", headers=H).json() == {"folder": str(builds_dir()), "bytes": 0, "builds": []}


def test_the_window_combines_sets(demo):
    client = TestClient(create_app())
    store.save(importers.from_text("Part,Color,Quantity\ncube,14,2\n3001,4,1\n", "b", "Bee", "b.csv"))
    r = client.post("/api/sets/combine", headers=H, json={"id": "both", "sets": ["demo", "b"], "name": ""})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Demo + Bee" and r.json()["pieces"] == 6
    assert any(s["id"] == "both" for s in client.get("/api/state", headers=H).json()["sets"])
    assert client.post("/api/sets/combine", headers=H, json={"id": "x", "sets": ["demo"]}).status_code == 400
    assert client.post("/api/sets/combine", headers=H, json={"id": "x", "sets": ["demo", "nope"]}).status_code == 404
    assert client.post("/api/sets/combine", headers=H, json={"id": "../x", "sets": ["demo", "b"]}).status_code == 400


def test_the_window_asks_before_a_new_set_takes_an_old_ones_place(demo):
    client = TestClient(create_app())
    body = {"filename": "p.csv", "text": "Part,Color,Quantity\ncube,4,1\n", "id": "demo", "name": "Other"}
    r = client.post("/api/sets/import", headers=H, json=body)
    assert r.status_code == 409 and "Demo" in r.json()["detail"]
    assert store.get("demo").name == "Demo"
    r = client.post("/api/sets/import", headers=H, json={**body, "replace": True})
    assert r.status_code == 200 and store.get("demo").name == "Other"
    builtin = store.list_sets()[0]
    r = client.post("/api/sets/import", headers=H, json={**body, "id": builtin.id})
    assert r.status_code == 409 and builtin.name in r.json()["detail"]


def test_combined_models_keep_their_steps_one_beside_the_other():
    one = importers.from_text("0 One\n0 STEP\n1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 STEP\n"
                              "1 4 40 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n", "one", "", "one.ldr")
    two = importers.from_text("0 Two\n1 1 -20 0 0 1 0 0 0 1 0 0 0 1 3020.dat\n0 STEP\n"
                              "1 1 0 0 0 1 0 0 0 1 0 0 0 1 3020.dat\n", "two", "", "two.ldr")
    plain = importers.from_text("Part,Color,Quantity\n3003,15,4\n", "plain", "", "p.csv")
    for s in (one, two, plain):
        store.save(s)
    assert len(one.steps) == 2 and len(two.steps) == 2
    both = store.combine("both", ["one", "plain", "two"])
    assert [[p.id for p in st.pieces] for st in both.steps] == [["3001"], ["3001"], ["3020"], ["3020"]]
    xs = [st.pieces[0].matrix[3] for st in both.steps]
    assert xs[:2] == [0, 40]                                  # the first model stays where it is
    assert xs[2:] == [40 + store.GAP_LDU, 60 + store.GAP_LDU]  # the next stands beside it, its own shape kept
    assert [p.matrix[7] for st in both.steps for p in st.pieces] == [0, 0, 0, 0]
    assert ("3003", "white") in {(p.id, p.color) for p in both.parts}       # its parts come after the last step


def test_builds_queue_up_and_run_in_the_order_asked(demo, monkeypatch):
    import threading
    import time

    import cxscale.app.server as server

    release, ran = threading.Event(), []

    class Done:
        def model_dump(self):
            return {"ok": True}

    def fake_build(s, scale, tol, **kw):
        ran.append(scale)
        if scale == 2:
            release.wait(10)                # the first build holds the queue until the test lets it go
        return Done()

    monkeypatch.setattr(server, "build_set", fake_build)
    client = TestClient(create_app())
    jobs = [client.post("/api/build", headers=H, json={"set": "demo", "scale": sc}).json()["job"] for sc in (2, 3, 4, 5)]
    for _ in range(100):
        if ran:
            break
        time.sleep(0.02)
    q = client.get("/api/queue", headers=H).json()
    assert [(e["job"], e["state"], e["scale_label"]) for e in q] == [
        (jobs[0], "building", "2x"), (jobs[1], "waiting", "3x"), (jobs[2], "waiting", "4x"), (jobs[3], "waiting", "5x")]
    assert q[2]["message"] == "Waiting for 2 builds before it" and q[1]["name"] == "Demo" and q[1]["clearance"] == "normal"
    assert client.get(f"/api/jobs/{jobs[1]}", headers=H).json()["waiting"] is True

    assert client.delete(f"/api/queue/{jobs[0]}", headers=H).status_code == 409     # started: runs to its end
    assert client.delete(f"/api/queue/{jobs[2]}", headers=H).status_code == 200
    assert client.get(f"/api/jobs/{jobs[2]}", headers=H).json()["error"] == "Taken off the queue."
    assert client.get("/api/queue", headers=H).json()[2]["message"] == "Waiting for 2 builds before it"
    assert client.delete("/api/sets/demo/builds/2x-normal", headers=H).status_code == 409   # being built

    release.set()
    for _ in range(200):
        if not client.get("/api/queue", headers=H).json():
            break
        time.sleep(0.02)
    assert ran == [2, 3, 5]
    assert [client.get(f"/api/jobs/{j}", headers=H).json()["state"] for j in jobs] == ["done", "done", "failed", "done"]


def test_a_build_pauses_carries_on_and_comes_back_after_a_restart(demo, monkeypatch):
    import threading
    import time

    import cxscale.app.server as server
    from cxscale.library.build import BuildPaused

    started, release, calls = threading.Event(), threading.Event(), []

    class Done:
        def model_dump(self):
            return {"ok": True}

    def fake_build(s, scale, tol, stop=None, **kw):
        calls.append(scale)
        if len(calls) == 1:                 # the first run waits to be paused, as a build stops between parts
            started.set()
            while not stop():
                time.sleep(0.01)
            raise BuildPaused("3 of 7 new parts done")
        release.wait(10)
        return Done()

    def wait(test):
        for _ in range(300):
            if test():
                return
            time.sleep(0.02)
        raise AssertionError("timed out")

    monkeypatch.setattr(server, "build_set", fake_build)
    client = TestClient(create_app())
    first = client.post("/api/build", headers=H, json={"set": "demo", "scale": 2}).json()["job"]
    second = client.post("/api/build", headers=H, json={"set": "demo", "scale": 3, "gap_mm": 4}).json()["job"]
    assert started.wait(5)
    assert client.post(f"/api/queue/{second}/pause", headers=H).json() == {"state": "paused"}   # held back
    assert client.post(f"/api/queue/{first}/pause", headers=H).json() == {"state": "pausing"}
    wait(lambda: client.get(f"/api/jobs/{first}", headers=H).json()["state"] == "paused")
    assert "3 of 7 new parts done" in client.get(f"/api/jobs/{first}", headers=H).json()["message"]
    q = client.get("/api/queue", headers=H).json()
    assert [(e["job"], e["state"]) for e in q] == [(second, "paused"), (first, "paused")]
    assert client.delete("/api/sets/demo/builds/2x-normal", headers=H).status_code != 409   # paused: not building

    # the window closes: both come back paused, with what they were asked to build
    restarted = TestClient(create_app())
    q = restarted.get("/api/queue", headers=H).json()
    assert [(e["job"], e["state"], e["scale_label"]) for e in q] == [(second, "paused", "3x"), (first, "paused", "2x")]
    assert restarted.get(f"/api/jobs/{first}", headers=H).json()["state"] == "paused"
    # and the window's state says so, for the Sets list and the sidebar
    held = restarted.get("/api/state", headers=H).json()["paused"]
    assert [(p["job"], p["set"], p["scale_label"]) for p in held] == [(second, "demo", "3x"), (first, "demo", "2x")]

    assert restarted.post(f"/api/queue/{first}/resume", headers=H).json() == {"state": "waiting"}
    wait(lambda: len(calls) == 2)
    assert calls == [2, 2]
    release.set()
    wait(lambda: restarted.get(f"/api/jobs/{first}", headers=H).json()["state"] == "done")
    assert restarted.delete(f"/api/queue/{second}", headers=H).status_code == 200
    assert restarted.get("/api/queue", headers=H).json() == []
    assert restarted.get("/api/state", headers=H).json()["paused"] == []
    assert TestClient(create_app()).get("/api/queue", headers=H).json() == []      # nothing left to bring back
