import json
import time

import pytest
from fastapi.testclient import TestClient

from cxscale import cli
from cxscale.app.server import create_app
from cxscale.library.build import PartBuilder

from .helpers import PassThroughRemesher, make_library

H = {"X-CXscale": "1"}


@pytest.fixture
def client():
    return TestClient(create_app())


def test_state_lists_scales_clearances_and_sets(client):
    s = client.get("/api/state").json()
    assert len(s["scales"]) == 20 and s["scales"][0]["label"] == "1x"
    assert [c["mm"] for c in s["clearances"]] == [-0.3, -0.2, -0.15, -0.1, -0.05, 0.0, 0.05, 0.1, 0.15, 0.2, 0.3]
    ex = next(x for x in s["sets"] if x["id"] == "42233-6")
    assert ex["grid"]["3.5x"] == "normal" and len(ex["grid"]) == 20


def test_the_page_loads_its_own_stylesheet_and_scripts_and_nothing_else(client):
    import re

    page = client.get("/").text
    files = re.findall(r'(?:href|src)="static/([^"]+)"', page)
    assert "app.css" in files and "js/base.js" in files and files[-1] == "js/main.js"
    for f in files:
        r = client.get("/static/" + f)
        assert r.status_code == 200 and r.headers["cache-control"] == "no-cache" and r.text.strip()
        # kept by the browser, and checked: unchanged, it isn't sent again
        again = client.get("/static/" + f, headers={"If-None-Match": r.headers["etag"]})
        assert again.status_code == 304 and not again.content
        assert client.get("/static/" + f, headers={"If-None-Match": '"old"'}).status_code == 200
    for f in ("index.html", "../server.py", "js/%2e%2e/app.css", "cxscale.ico", "js/base.py"):
        assert client.get("/static/" + f).status_code == 404


def test_changes_need_the_header_and_the_local_host(client):
    assert client.put("/api/sets/42233-6/clearance", json={"clearance": "loose"}).status_code == 403
    assert client.get("/api/state", headers={"host": "evil.example"}).status_code == 403
    assert client.get("/").status_code == 200


def test_clearance_is_set_per_scale_and_for_all(client):
    r = client.put("/api/sets/42233-6/clearance", json={"clearance": "loose", "scale": 3.5}, headers=H)
    assert r.json()["grid"]["3.5x"] == "loose" and r.json()["grid"]["4x"] == "normal"
    r = client.put("/api/sets/42233-6/clearance", json={"clearance": "tight"}, headers=H)
    assert r.json()["grid"]["4x"] == "tight" and r.json()["grid"]["3.5x"] == "loose"
    assert client.put("/api/sets/42233-6/clearance", json={"clearance": "sloppy"}, headers=H).status_code == 400
    assert client.put("/api/sets/42233-6/clearance", json={"clearance": "loose", "scale": 3.3}, headers=H).status_code == 400
    assert client.put("/api/sets/zzz/clearance", json={"clearance": "loose"}, headers=H).status_code == 404


def test_import_then_delete(client):
    body = {"filename": "p.csv", "text": "Part,Color,Quantity\n3749,14,3\n", "id": "mine", "name": "Mine"}
    assert client.post("/api/sets/import", json=body, headers=H).json()["pieces"] == 3
    assert any(s["id"] == "mine" for s in client.get("/api/state").json()["sets"])
    assert client.post("/api/sets/import", json=dict(body, filename="p.io"), headers=H).status_code == 400
    assert client.post("/api/sets/import", json=dict(body, id="../x"), headers=H).status_code == 400
    assert client.delete("/api/sets/mine", headers=H).json() == {"deleted": True}
    # and undone: it comes back as it was, once
    back = client.post("/api/sets/mine/undelete", headers=H)
    assert back.status_code == 200 and back.json()["name"] == "Mine"
    assert any(s["id"] == "mine" for s in client.get("/api/state").json()["sets"])
    assert client.post("/api/sets/mine/undelete", headers=H).status_code == 404


def test_a_build_runs_as_a_job(client, tmp_path, monkeypatch):
    import cxscale.sets.run as run

    monkeypatch.setattr(run, "PartBuilder", lambda settings=None: PartBuilder(
        settings, library=make_library(tmp_path / "ld"), remesher=PassThroughRemesher()))
    client.post("/api/sets/import", json={"filename": "p.csv", "text": "Part,Color,Quantity\ncube,14,3\n",
                                          "id": "demo", "name": "Demo"}, headers=H)
    job = client.post("/api/build", json={"set": "demo", "scale": 2}, headers=H).json()["job"]
    for _ in range(100):
        j = client.get(f"/api/jobs/{job}").json()
        if j["state"] != "running":
            break
        time.sleep(0.1)
    assert j["state"] == "done", j
    assert j["result"]["parts"][0]["status"] == "ok" and j["result"]["totals"]["pieces"] == 3
    assert client.post("/api/build", json={"set": "demo", "scale": 2.2}, headers=H).status_code == 400
    assert client.post("/api/build", json={"set": "nope", "scale": 2}, headers=H).status_code == 404
    assert client.get("/api/jobs/zzz").status_code == 404


def test_the_coupon_is_written(client):
    r = client.post("/api/coupon", json={"scale": 2, "clearance": "normal"}, headers=H)
    assert r.status_code == 200 and r.json()["file"].endswith("test-fit-2x-normal.3mf")


def run_cli(capsys, *argv) -> tuple[int, str]:
    with pytest.raises(SystemExit) as e:
        cli.main(list(argv))
    return e.value.code, capsys.readouterr().out


def test_cli_scales_sets_and_clearance(capsys):
    code, out = run_cli(capsys, "scales", "--json")
    assert code == 0 and json.loads(out)["scales"][-1] == "10x"
    code, out = run_cli(capsys, "clearance", "42233-6", "loose", "--scale", "7.5")
    assert code == 0 and "7.5x" in out
    code, out = run_cli(capsys, "sets", "--json")
    assert json.loads(out)[0]["clearance_by_scale"] == {"7.5x": "loose"}
    code, _ = run_cli(capsys, "clearance", "nope", "loose")
    assert code == 2


def test_cli_refuses_scales_off_the_half_steps():
    with pytest.raises(SystemExit) as e:
        cli.main(["build", "42233-6", "--scale", "2.25"])
    assert e.value.code == 2


def test_cli_import_and_coupon(capsys, tmp_path):
    f = tmp_path / "m.ldr"
    f.write_text("1 4 0 0 0 1 0 0 0 1 0 0 0 1 3749.dat\n")
    code, out = run_cli(capsys, "import", str(f), "--id", "m1")
    assert code == 0 and "1 part, 1 piece" in out
    code, out = run_cli(capsys, "coupon", "--scale", "1.5", "--clearance", "tight", "--json")
    assert code == 0 and json.loads(out)["file"].endswith("test-fit-1.5x-tight.3mf")


def test_open_folder_shows_a_builds_folder_and_nothing_else(client, monkeypatch, tmp_path):
    from cxscale.core.paths import builds_dir
    from cxscale.core.tolerance import Tolerance
    from cxscale.sets.buildinfo import out_folder

    opened = []
    monkeypatch.setattr("cxscale.app.window.open_folder", lambda p: opened.append(p) or True)
    assert client.post("/api/open", json={}).status_code == 403                          # needs the header
    r = client.post("/api/open", json={}, headers=H)
    assert r.status_code == 200 and opened[-1] == builds_dir()
    body = {"set": "42233-6", "scale": 2, "clearance": "normal"}
    assert client.post("/api/open", json=body, headers=H).status_code == 404            # not built yet
    out_folder("42233-6", 2, Tolerance.NORMAL).mkdir(parents=True)
    r = client.post("/api/open", json=body, headers=H)
    assert r.status_code == 200 and opened[-1] == out_folder("42233-6", 2, Tolerance.NORMAL)
    assert client.post("/api/open", json={"set": "../..", "scale": 2, "clearance": "normal"}, headers=H).status_code == 404
    assert client.post("/api/open", json={"set": "42233-6", "scale": 2.2, "clearance": "normal"}, headers=H).status_code == 400
    assert client.post("/api/open", json={"set": "42233-6", "scale": 2, "clearance": "sloppy"}, headers=H).status_code == 400


def test_open_instructions_opens_only_the_page_inside_the_build_folder(client, monkeypatch):
    from cxscale.core.tolerance import Tolerance
    from cxscale.sets.buildinfo import out_folder

    opened = []
    monkeypatch.setattr("cxscale.app.window.open_file", lambda p: opened.append(p) or True)
    body = {"set": "42233-6", "scale": 2, "clearance": "normal", "instructions": True}
    out_folder("42233-6", 2, Tolerance.NORMAL).mkdir(parents=True)
    assert client.post("/api/open", json=body, headers=H).status_code == 404        # no instructions made
    page = out_folder("42233-6", 2, Tolerance.NORMAL) / "instructions" / "index.html"
    page.parent.mkdir()
    page.write_text("<p>x</p>")
    r = client.post("/api/open", json=body, headers=H)
    assert r.status_code == 200 and opened == [page.resolve()]


def test_a_built_part_is_served_as_stl_for_the_3d_view_and_nothing_else_is(client):
    import trimesh

    from cxscale.core.tolerance import Tolerance
    from cxscale.outputs.threemf import write_3mf
    from cxscale.sets.buildinfo import out_folder

    out = out_folder("42233-6", 2, Tolerance.NORMAL)
    (out / "yellow").mkdir(parents=True, exist_ok=True)
    write_3mf(out / "yellow" / "3001_brick_yellow_x1.3mf", trimesh.creation.box((16, 32, 9.6)), "3001", "yellow", "#F2CD37")
    q = "/api/part-mesh?set=42233-6&scale=2&clearance=normal&file="
    r = client.get(q + "yellow/3001_brick_yellow_x1.3mf")
    assert r.status_code == 200 and r.headers["content-type"] == "model/stl"
    mesh = trimesh.load(trimesh.util.wrap_as_stream(r.content), file_type="stl")
    assert len(mesh.faces) == 12 and sorted(mesh.extents.round(3)) == [9.6, 16, 32]
    for bad in ("yellow/missing.3mf", "../x/settings.3mf", "yellow/../../a.3mf", "a/b/c.3mf", "yellow/x.stl"):
        assert client.get(q + bad).status_code in (400, 404), bad
    assert client.get("/api/part-mesh?set=nope&scale=2&clearance=normal&file=yellow/a.3mf").status_code == 404


def test_the_window_opens_as_soon_as_the_server_answers(monkeypatch):
    import argparse
    import socket
    import threading

    import uvicorn

    from cxscale.app import window

    opened: list[tuple[bool, float]] = []
    up: list[float] = []
    seen = threading.Event()

    def run(self):                            # a server that takes a moment to start, then waits for the window
        time.sleep(0.3)
        self.started = True
        up.append(time.monotonic())
        seen.wait(5)

    monkeypatch.setattr(uvicorn.Server, "run", run)
    monkeypatch.setattr(window, "open_window", lambda url, profile: (opened.append(("127.0.0.1" in url, time.monotonic())), seen.set()))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    assert cli.cmd_app(argparse.Namespace(port=port), open_it=True) == 0
    assert len(opened) == 1 and opened[0][0]
    assert 0 <= opened[0][1] - up[0] < 0.5          # once the server was up, and promptly (not after a fixed wait)
