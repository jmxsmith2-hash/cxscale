"""The command line with the inputs people get wrong: a set that's there already, a part not in the set, a count of
nothing, a bed that can't be, a backup that's broken. Each says what's wrong; none replaces or loses anything."""

import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from cxscale import cli
from cxscale.app.server import create_app
from cxscale.core import backup
from cxscale.core import settings as settings_mod
from cxscale.core.paths import home
from cxscale.core.tolerance import Tolerance
from cxscale.sets import importers, store
from cxscale.sets.run import build_set

from .helpers import make_library
from .test_plates import builder, small_set

H = {"X-CXscale": "1"}
LIST = "Part,Color,Quantity\n3001,4,2\n3003,1,4\n"


def run(capsys, *a):
    with pytest.raises(SystemExit) as e:
        cli.main(list(a))
    got = capsys.readouterr()
    return e.value.code, got.out, got.err


def test_import_takes_its_id_from_the_file_and_doesnt_replace_a_set_unasked(tmp_path, capsys):
    path = tmp_path / "My Castle (v2).csv"
    path.write_text(LIST, encoding="utf-8")
    code, out, _ = run(capsys, "import", str(path))
    assert code == 0 and "added My-Castle-v2: 2 parts, 6 pieces" in out
    store.recolor("My-Castle-v2", "red", "green")                   # a change of yours, not to be lost unasked
    code, _, err = run(capsys, "import", str(path))
    assert code == 2 and "give --replace" in err and store.get("My-Castle-v2").parts[0].color == "green"
    assert run(capsys, "import", str(path), "--replace")[0] == 0 and store.get("My-Castle-v2").parts[0].color == "red"


def test_combine_doesnt_replace_a_set_unasked(capsys):
    for i in ("a", "b", "c"):
        store.save(importers.from_text(LIST, i, i.upper(), "l.csv"))
    code, _, err = run(capsys, "combine", "c", "a", "b")
    assert code == 2 and "give --replace" in err and store.get("c").name == "C"
    assert run(capsys, "combine", "c", "a", "b", "--replace")[0] == 0 and store.get("c").name == "A + B"
    client = TestClient(create_app())
    r = client.post("/api/sets/combine", json={"id": "c", "sets": ["a", "b"]}, headers=H)
    assert r.status_code == 409 and "Replace it" in r.json()["detail"]
    assert client.post("/api/sets/combine", json={"id": "c", "sets": ["a", "b"], "replace": True}, headers=H).status_code == 200
    r = client.post("/api/sets/combine", json={"id": "a", "sets": ["a", "b"]}, headers=H)
    assert r.status_code == 400 and "one of the sets" in r.json()["detail"]


def test_a_failed_piece_finds_its_color_or_says_which_there_are(tmp_path, capsys):
    settings_mod.save(settings_mod.Settings(split_big=False))
    s = small_set()
    store.save(s)
    build_set(s, 1, Tolerance.NORMAL, builder=builder(tmp_path))
    plates = run(capsys, "progress", "demo", "--scale", "1")[1].count("] plate")
    assert plates >= 2
    run(capsys, "progress", "demo", "--scale", "1", "--done", f"1-{plates}")      # a run of plates
    assert run(capsys, "progress", "demo", "--scale", "1")[1].count("[x] plate") == plates
    run(capsys, "progress", "demo", "--scale", "1", "--undo", f"{plates}-2")
    assert run(capsys, "progress", "demo", "--scale", "1")[1].count("[x] plate") == 1
    code, _, err = run(capsys, "progress", "demo", "--scale", "1", "--done", "1-x")
    assert code == 2 and "isn't a plate's number or a run of them" in err
    run(capsys, "progress", "demo", "--scale", "1", "--done", "1", *map(str, range(2, plates + 1)))
    code, _, err = run(capsys, "progress", "demo", "--scale", "1", "--failed", "nosuch")
    assert code == 2 and "the set has no part nosuch" in err
    code, _, err = run(capsys, "progress", "demo", "--scale", "1", "--failed", "cube")
    assert code == 2 and "--color red or --color blue" in err
    code, out, _ = run(capsys, "progress", "demo", "--scale", "1", "--failed", "bar")      # only in blue
    assert code == 0 and "to reprint: 1 x bar" in out and "1 piece to reprint" in out
    code, _, err = run(capsys, "progress", "demo", "--scale", "1", "--failed", "bar", "--count", "0")
    assert code == 2 and "count at least one piece" in err
    code, _, err = run(capsys, "progress", "demo", "--scale", "1", "--failed", "bar", "--count", "9")
    assert code == 2 and "have been printed (checked off), so 9 can't have failed" in err
    code, out, _ = run(capsys, "share", "demo", "--scale", "1", "--count", "2")
    assert code == 0 and "nothing left to print" in out


def test_a_swap_to_a_part_ldraw_hasnt_is_refused(capsys):
    store.save(importers.from_text("Part,Color,Quantity\ncube,4,1\n", "sw", "Sw", "l.csv"))
    lib = make_library(home() / "ld")
    st = settings_mod.load()
    st.ldraw_dir = str(lib.root)
    settings_mod.save(st)
    code, _, err = run(capsys, "swap", "sw", "cube", "nosuchpart")
    assert code == 2 and "no part nosuchpart" in err
    code, _, err = run(capsys, "swap", "sw", "cube", "cube")
    assert code == 2 and "the same part" in err
    code, out, _ = run(capsys, "recolor", "sw", "red", "red")
    assert code == 0 and "nothing changed" in out


@pytest.mark.parametrize("bed", ["1e9x1x1", "10x256x256", "0x0x0"])
def test_a_bed_that_cant_be_is_refused(capsys, bed):
    code, _, err = run(capsys, "printer", "--bed", bed)
    assert code == 2 and ("20 to 2000 mm" in err or "width x depth" in err)
    r = TestClient(create_app()).put("/api/printer", json={"name": "", "bed_mm": [1e9, 1, 1]}, headers=H)
    assert r.status_code == 400 and "20 to 2000 mm" in r.json()["detail"]
    code, _, err = run(capsys, "printer", "--currency", "ABCDE")
    assert code == 2 and "at most 4 characters" in err


def test_settings_that_cant_be_read_back_arent_written():
    st = settings_mod.load()
    st.spool_price = 7
    settings_mod.save(st)
    bad = settings_mod.load()
    bad.ams_slots = 0                           # (set without checks, as code might)
    with pytest.raises(ValueError):
        settings_mod.save(bad)
    assert settings_mod.load().spool_price == 7 and settings_mod.load().ams_slots >= 1


def _backup(**files):
    src = zipfile.ZipFile(io.BytesIO(backup.make()))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr(backup.MANIFEST, src.read(backup.MANIFEST))
        for name, body in files.items():
            z.writestr(name, body)
    return out.getvalue()


def test_a_broken_backup_changes_nothing_and_a_damaged_set_doesnt_replace_yours():
    store.save(importers.from_text(LIST, "mine", "Mine", "l.csv"))
    good = store.get("mine").model_copy(update={"id": "other", "name": "Other"}).model_dump_json()
    with pytest.raises(backup.BackupError, match="nothing was put back"):
        backup.restore(_backup(**{"settings.json": "[1, 2]", "sets/other.json": good}))
    with pytest.raises(store.UnknownSet):
        store.get("other")                                  # not half put back
    done = backup.restore(_backup(**{"sets/mine.json": "{not json", "sets/other.json": good,
                                     "sets/wrong.json": good, "../../evil.txt": "x"}))
    assert done.sets == ["other"] and sorted(done.skipped) == ["sets/mine.json", "sets/wrong.json"]
    assert store.get("mine").name == "Mine" and store.get("other").name == "Other"
    assert json.loads(json.dumps(done.model_dump()))["skipped"]


def test_an_empty_emblem_says_it_has_no_shapes(tmp_path, capsys):
    svg = tmp_path / "e.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg"></svg>', encoding="utf-8")
    code, _, err = run(capsys, "emblem", "set", str(svg))
    assert code == 2 and "has no closed, filled shapes" in err


@pytest.mark.parametrize("body", ['<path d=""/>', '<g></g>', '<line x1="0" y1="0" x2="5" y2="5" stroke="black"/>'])
def test_an_emblem_with_nothing_to_fill_says_so_whatever_trimesh_raises(tmp_path, body):
    from cxscale.library.emblem import EmblemError, load_outline
    svg = tmp_path / "e.svg"
    svg.write_text(f'<svg xmlns="http://www.w3.org/2000/svg">{body}</svg>', encoding="utf-8")
    with pytest.raises(EmblemError, match="has no closed, filled shapes"):
        load_outline(svg)
