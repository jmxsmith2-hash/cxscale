"""The window opens a build's plate files in Bambu Studio, and nothing else: the path is checked strictly."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cxscale.app import server
from cxscale.core import settings as settings_mod
from cxscale.core.tolerance import parse
from cxscale.sets import store
from cxscale.sets.buildinfo import out_folder
from cxscale.sets.model import SetDef

H = {"X-CXscale": "1"}


@pytest.fixture
def client(monkeypatch, tmp_path):
    launched: list[Path] = []
    monkeypatch.setattr(server, "launch_bambu", lambda path: launched.append(path) or True)
    monkeypatch.setattr(settings_mod, "bambu_studio", lambda settings=None: tmp_path / "bambu-studio.exe")
    store.save(SetDef(id="demo", name="Demo", parts=[{"id": "3001", "qty": 1, "color": "red"}]))
    plates = out_folder("demo", 2, parse("normal")) / "plates"
    plates.mkdir(parents=True)
    (plates / "red.3mf").write_bytes(b"PK")
    (plates.parent / "manifest.json").write_text("{}", encoding="utf-8")
    c = TestClient(server.create_app())
    c.launched = launched          # type: ignore[attr-defined]
    c.plates = plates              # type: ignore[attr-defined]
    return c


def body(file: str, **over) -> dict:
    return {"set": "demo", "scale": 2, "clearance": "normal", "file": file, **over}


def test_a_plate_file_of_the_build_opens_in_bambu_studio(client):
    r = client.post("/api/open-in-bambu", json=body("plates/red.3mf"), headers=H)
    assert r.status_code == 200, r.text
    assert client.launched == [(client.plates / "red.3mf").resolve()]


@pytest.mark.parametrize("file", [
    "plates/../manifest.json", "../plates/red.3mf", "plates/red.3mf/../../manifest.json", "plates\\red.3mf",
    "plates/RED.3mf", "plates/red.stl", "C:/Windows/notepad.exe", "/etc/passwd", "plates/sub/red.3mf",
    "red.3mf", "plates/.3mf", "plates/red.3mf ", "plates/red.3mf\x00.txt",
])
def test_anything_else_is_refused_and_nothing_starts(client, file):
    r = client.post("/api/open-in-bambu", json=body(file), headers=H)
    assert r.status_code == 400
    assert client.launched == []


def test_a_missing_file_set_or_bad_scale_is_refused(client):
    assert client.post("/api/open-in-bambu", json=body("plates/blue.3mf"), headers=H).status_code == 404
    assert client.post("/api/open-in-bambu", json=body("plates/red.3mf", set="nope"), headers=H).status_code == 404
    assert client.post("/api/open-in-bambu", json=body("plates/red.3mf", scale=0.5), headers=H).status_code == 400
    assert client.post("/api/open-in-bambu", json=body("plates/red.3mf", clearance="huge"), headers=H).status_code == 400
    assert client.post("/api/open-in-bambu", json=body("plates/red.3mf")).status_code == 403      # no header
    assert client.launched == []


def test_without_bambu_studio_it_says_where_to_set_it(client, monkeypatch):
    monkeypatch.setattr(settings_mod, "bambu_studio", lambda settings=None: None)
    r = client.post("/api/open-in-bambu", json=body("plates/red.3mf"), headers=H)
    assert r.status_code == 404 and "bambu_studio_path" in r.json()["detail"] and client.launched == []


def test_the_plates_folder_opens(client, monkeypatch):
    opened = []
    monkeypatch.setattr(server.window, "open_folder", lambda folder: opened.append(folder) or True)
    r = client.post("/api/open", json={"set": "demo", "scale": 2, "clearance": "normal", "plates": True}, headers=H)
    assert r.status_code == 200 and opened == [client.plates]


def test_bambu_studio_is_found_from_the_setting_first(tmp_path, monkeypatch):
    exe = tmp_path / "bs.exe"
    exe.write_bytes(b"")
    monkeypatch.delenv("BAMBU_STUDIO", raising=False)
    assert settings_mod.bambu_studio(settings_mod.Settings(bambu_studio_path=str(exe))) == exe
    monkeypatch.setattr(settings_mod, "BAMBU_GUESSES", [])
    assert settings_mod.bambu_studio(settings_mod.Settings()) is None


def test_the_extra_files_of_a_split_plate_file_can_be_opened_and_nothing_else():
    from cxscale.app.server import PLATE_FILE
    for ok in ("plates/all_colours_2.3mf", "plates/light_bluish_grey_3.3mf", "minifigures/minifigures_2.3mf",
               "reprint_2.3mf", "reprint.3mf"):
        assert PLATE_FILE.match(ok), ok
    for bad in ("minifigures/minifigures_x.3mf", "reprint_.3mf", "../reprint_2.3mf", "plates/../x.3mf"):
        assert not PLATE_FILE.match(bad), bad
