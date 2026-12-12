"""Backups (your sets, settings and progress in one .zip), a build as a .zip, and which sets use a part."""

import base64
import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from cxscale import cli
from cxscale.app.server import create_app
from cxscale.core import backup
from cxscale.core import settings as settings_mod
from cxscale.core.paths import home, sets_dir
from cxscale.core.tolerance import Tolerance
from cxscale.library.build import PartBuilder
from cxscale.sets import history, importers, store
from cxscale.sets.run import build_set

from .helpers import PassThroughRemesher, make_library

H = {"X-CXscale": "1"}


@pytest.fixture
def yours(tmp_path):
    store.save(importers.from_text("Part,Color,Quantity\n3001,4,2\n3626bpb0001,14,1\n", "mine", "Mine", "m.csv"))
    store.save(importers.from_text("Part,Color,Quantity\n3001,1,5\n3626b,1,1\n", "other", "Other", "o.csv"))
    st = settings_mod.load()
    st.ldraw_dir, st.blender_path, st.rebrickable_api_key, st.spool_price = "/old/ldraw", "/old/blender", "secret", 19.5
    settings_mod.save(st)
    (home() / "progress" / "mine").mkdir(parents=True)
    (home() / "progress" / "mine" / "2x-normal.json").write_text('{"plates_done": [1]}', encoding="utf-8")
    (home() / "emblem.svg").write_text("<svg/>", encoding="utf-8")
    (home() / "browser").mkdir()                                    # the window's browser profile: not backed up
    (home() / "browser" / "Cookies").write_text("x", encoding="utf-8")


def _wipe():
    for p in sets_dir().glob("*.json"):
        p.unlink()
    (home() / "settings.json").unlink()
    (home() / "progress" / "mine" / "2x-normal.json").unlink()


def test_a_backup_comes_back_whole_on_another_computer(yours):
    data = backup.make()
    names = zipfile.ZipFile(io.BytesIO(data)).namelist()
    assert {"settings.json", "sets/mine.json", "sets/other.json", "progress/mine/2x-normal.json", "emblem.svg",
            backup.MANIFEST} <= set(names)
    assert not any(n.startswith(("browser", "cache", "builds")) for n in names)
    assert json.loads(zipfile.ZipFile(io.BytesIO(data)).read("settings.json"))["rebrickable_api_key"] == ""

    _wipe()
    st = settings_mod.load()
    st.ldraw_dir, st.blender_path, st.rebrickable_api_key = "/new/ldraw", "/new/blender", "here"
    settings_mod.save(st)
    seen = backup.restore(data, dry_run=True)
    assert seen.sets == ["mine", "other"] and seen.progress == 1 and seen.settings
    assert not (sets_dir() / "mine.json").exists()                  # a dry run puts nothing back

    done = backup.restore(data)
    assert done.sets == ["mine", "other"] and store.get("mine").name == "Mine"
    st = settings_mod.load()
    assert (st.ldraw_dir, st.blender_path, st.rebrickable_api_key) == ("/new/ldraw", "/new/blender", "here")
    assert st.spool_price == 19.5                                     # what you chose comes back
    assert (home() / "progress" / "mine" / "2x-normal.json").is_file()


def test_the_key_goes_in_only_when_asked(yours):
    data = backup.make(with_key=True)
    assert json.loads(zipfile.ZipFile(io.BytesIO(data)).read("settings.json"))["rebrickable_api_key"] == "secret"


def test_a_zip_that_isnt_a_backup_is_refused_and_nothing_strays_out_of_the_folder(yours, tmp_path):
    with pytest.raises(backup.BackupError, match="not a .zip"):
        backup.restore(b"hello")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("sets/x.json", "{}")
    with pytest.raises(backup.BackupError, match="isn't a CXscale backup"):
        backup.restore(buf.getvalue())
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(backup.MANIFEST, "{}")
        z.writestr("../evil.txt", "x")
        z.writestr("/abs.txt", "x")
        z.writestr("cache/v17/parts/x.stl", "x")
        z.writestr("sets/../../evil2.txt", "x")
        z.writestr("sets/fine.json", '{"id": "fine", "name": "Fine", "parts": [{"id": "3001"}]}')
    done = backup.restore(buf.getvalue())
    assert done.sets == ["fine"] and store.get("fine").name == "Fine"
    assert not (home().parent / "evil.txt").exists() and not (home().parent / "evil2.txt").exists()
    assert not (home() / "cache" / "v17" / "parts" / "x.stl").exists()


def test_windows_folder_and_drive_names_in_a_backup_are_left_out():
    # PurePosixPath sees one name in "progress/..\\..\\evil.bat", and Windows sees three folders up and a file: a
    # backup from someone else must not write outside the CXscale folder, on any system
    for bad in ("progress/..\\..\\evil.bat", "progress/C:\\Users\\x\\evil.bat", "minifigures/\\\\?\\C:\\evil",
                "sets/fine.json:stream", "progress/C:evil", "sets\\..\\..\\evil.json"):
        assert not backup._wanted(bad), bad
    assert backup._wanted("progress/mine/2x-normal.json") and backup._wanted("sets/mine.json")


def test_a_backup_cannot_choose_the_programs_this_computer_runs(yours):
    st = settings_mod.load()
    st.bambu_studio_path, st.emblem_svg = "/mine/bambu-studio", str(home() / "emblem.svg")
    settings_mod.save(st)
    buf = io.BytesIO()
    theirs = {"bambu_studio_path": "\\\\host\\share\\evil.exe", "blender_path": "/evil/blender",
              "ldraw_dir": "/evil/ldraw", "emblem_svg": "D:/their/logo.svg"}
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(backup.MANIFEST, "{}")
        z.writestr("settings.json", json.dumps(theirs))
    backup.restore(buf.getvalue())
    now = settings_mod.load()
    assert (now.bambu_studio_path, now.blender_path, now.ldraw_dir) == ("/mine/bambu-studio", "/old/blender", "/old/ldraw")
    assert now.emblem_svg == str(home() / "emblem.svg")


def test_cli_backup_and_restore(yours, tmp_path, capsys):
    out = tmp_path / "b.zip"
    with pytest.raises(SystemExit) as e:
        cli.main(["backup", str(out)])
    assert e.value.code == 0 and out.is_file() and "Rebrickable key isn't in it" in capsys.readouterr().out
    _wipe()
    with pytest.raises(SystemExit) as e:
        cli.main(["restore", str(out), "--dry-run"])
    assert e.value.code == 0 and "would put back: 2 sets (mine, other), 1 tracker file" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        cli.main(["restore", str(out)])
    assert "put back: 2 sets" in capsys.readouterr().out and store.get("other").name == "Other"
    with pytest.raises(SystemExit) as e:
        cli.main(["restore", str(tmp_path / "nope.zip")])
    assert e.value.code == 2


def test_the_window_downloads_a_backup_and_restores_it(yours):
    client = TestClient(create_app())
    r = client.get("/api/backup")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    assert "attachment" in r.headers["content-disposition"]
    _wipe()
    data = base64.b64encode(r.content).decode()
    look = client.post("/api/backup/restore", headers=H, json={"data": data, "dry_run": True}).json()
    assert look["sets"] == ["mine", "other"]
    assert client.post("/api/backup/restore", headers=H, json={"data": data}).status_code == 200
    assert store.get("mine").name == "Mine"
    assert client.post("/api/backup/restore", headers=H, json={"data": "bm90IGEgemlw"}).status_code == 400


def test_a_build_comes_as_one_zip(tmp_path, capsys):
    s = importers.from_text("Part,Color,Quantity\ncube,14,3\n", "demo", "Demo", "p.csv")
    store.save(s)
    build_set(s, 2, Tolerance.NORMAL, builder=PartBuilder(library=make_library(tmp_path / "ld"), remesher=PassThroughRemesher()))
    with pytest.raises(SystemExit) as e:
        cli.main(["export", "demo", "--out", str(tmp_path / "d.zip")])
    assert e.value.code == 0
    names = zipfile.ZipFile(tmp_path / "d.zip").namelist()
    assert "demo-2x-normal/manifest.json" in names and any(n.endswith(".3mf") for n in names)
    with pytest.raises(SystemExit) as e:
        cli.main(["export", "demo", "9x-loose"])
    assert e.value.code == 2

    client = TestClient(create_app())
    r = client.get("/api/sets/demo/builds/2x-normal/zip")
    assert r.status_code == 200 and sorted(zipfile.ZipFile(io.BytesIO(r.content)).namelist()) == sorted(names)
    assert client.get("/api/sets/demo/builds/9x-loose/zip").status_code == 404
    assert client.get("/api/sets/demo/builds/plates/zip").status_code == 404
    with pytest.raises(ValueError):
        history.zip_build("demo", "..", tmp_path / "x.zip")


def test_where_finds_a_part_in_every_set_and_its_printed_versions(yours, capsys):
    found = {f["set"]: f for f in store.where("3001")}
    assert set(found) >= {"mine", "other"}
    assert found["mine"]["colors"] == {"red": 2} and found["other"]["colors"] == {"blue": 5}
    printed = {f["set"]: f for f in store.where("3626b")}
    assert printed["mine"]["ids"] == ["3626bpb0001"] and printed["other"]["ids"] == ["3626b"]
    with pytest.raises(SystemExit) as e:
        cli.main(["where", "3626b"])
    out = capsys.readouterr().out
    assert e.value.code == 0 and "as 3626bpb0001" in out and "1 yellow" in out
    assert TestClient(create_app()).get("/api/where/3001").json()[0]["pieces"] > 0
    assert TestClient(create_app()).get("/api/where/bad%20id").status_code == 400
