"""Adding a set from a Studio .io, or by its number from Rebrickable."""

import base64
import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cxscale import cli
from cxscale.app.server import create_app
from cxscale.core import settings as st
from cxscale.sets import importers, store

DATA = Path(__file__).parent / "data"
H = {"X-CXscale": "1"}


def _counts(s):
    return {(p.id, p.color): p.qty for p in s.parts}


# -- Studio .io ---------------------------------------------------------------------------------------------

def test_a_studio_file_locked_with_studios_password_is_read():
    s = importers.from_io((DATA / "studio_locked.io").read_bytes(), "little", "Little")
    assert _counts(s) == {("3001", "red"): 2, ("3020", "blue"): 1}


def test_a_studio_file_without_a_password_is_read():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("model2.ldr", "1 14 0 0 0 1 0 0 0 1 0 0 0 1 3003.dat\n")
        z.writestr("thumbnail.png", b"")
    assert _counts(importers.from_io(buf.getvalue(), "x", "x")) == {("3003", "yellow"): 1}


def test_a_studio_file_it_cannot_open_says_to_export_ldr():
    for data in ((DATA / "studio_other_password.io").read_bytes(), b"not a zip"):
        with pytest.raises(importers.ImportError_, match="as .ldr"):
            importers.from_io(data, "x", "x")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("readme.txt", "no model")
    with pytest.raises(importers.ImportError_, match="no LDraw model"):
        importers.from_io(buf.getvalue(), "x", "x")


def test_the_window_and_the_command_line_import_an_io(capsys):
    c = TestClient(create_app())
    data = base64.b64encode((DATA / "studio_locked.io").read_bytes()).decode()
    r = c.post("/api/sets/import", json={"filename": "Little.io", "data": data, "id": "little", "name": "Little"},
               headers=H)
    assert r.status_code == 200 and r.json()["pieces"] == 3
    with pytest.raises(SystemExit) as e:
        cli.main(["import", str(DATA / "studio_locked.io"), "--id", "little2"])
    assert e.value.code == 0 and "3 pieces" in capsys.readouterr().out


# -- a set's name ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, title", [
    ("0 Wheel Loader\n0 Name: loader.ldr\n1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n", "Wheel Loader"),
    ("0 FILE main.ldr\n0 Tow  truck\n0 Name: main.ldr\n1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n", "Tow truck"),
    ("0 FILE UntitledModel\n0 Untitled Model\n0 Name: UntitledModel\n", ""),
    ("0 Name: x.ldr\n0 Author: me\n", ""),
    ("0 FILE 75895 - main.ldr\n0 main\n0 Name: 75895 - main.ldr\n", ""),        # LDraw's official models: no title
    ("0 FILE main.ldr\n0 Main Street\n", "Main Street"),
    ("1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n", ""),
    ("", ""),
])
def test_a_models_title_is_its_first_line(text, title):
    assert importers.model_title(text) == title


def test_a_set_from_a_file_is_named_by_its_title_then_its_file_then_its_id():
    piece = "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
    assert importers.from_text("0 Crane\n" + piece, "c1", "", "crane.ldr").name == "Crane"
    assert importers.from_text("0 Crane\n" + piece, "c1", "Mine", "crane.ldr").name == "Mine"
    assert importers.from_text("0 Untitled Model\n" + piece, "c1", "", "my crane.ldr").name == "my crane"
    assert importers.from_ldr(piece, "c1", "").name == "c1"
    assert importers.from_text("Part,Color,Quantity\n3001,Red,2\n", "c2", "", "bits.csv").name == "bits"
    c = TestClient(create_app())
    data = base64.b64encode((DATA / "studio_locked.io").read_bytes()).decode()
    r = c.post("/api/sets/import", json={"filename": "Little.io", "data": data, "id": "little", "name": ""}, headers=H)
    assert r.status_code == 200 and r.json()["name"] == "Little model"     # the title inside the .io


# -- Rebrickable ---------------------------------------------------------------------------------------------

def _part(num, ldraw, color_name, ldraw_colour, qty, spare=False):
    return {"part": {"part_num": num, "external_ids": {"LDraw": [ldraw]} if ldraw else {}},
            "color": {"name": color_name, "external_ids": {"LDraw": {"ext_ids": [ldraw_colour]}}},
            "quantity": qty, "is_spare": spare}


PAGES = {
    "/sets/42115-1/": {"set_num": "42115-1", "name": "Lamborghini", "year": 2020},
    "/sets/42115-1/parts/": {"next": "https://rebrickable.com/api/v3/lego/sets/42115-1/parts/?page=2",
                             "results": [_part("3001", None, "Red", 4, 3), _part("3001", None, "Red", 4, 1, True)]},
    "/sets/42115-1/parts/?page=2": {"next": None, "results": [_part("32316", "32316", "Yellow", 14, 2),
                                                               _part("4592c01", "4592c01", "Black", 0, 1)]},
    "/sets/42115-1/minifigures/": {"results": [{"set_num": "fig-000001", "quantity": 2}]},
    "/minifigures/fig-000001/parts/": {"results": [_part("3626c", "3626c", "Yellow", 14, 1)]},
}


@pytest.fixture
def rebrickable(monkeypatch):
    asked = []

    def fake(url, key):
        asked.append((url, key))
        path = url.removeprefix(importers.REBRICKABLE)
        path = path.replace("?page_size=1000&inc_part_details=1", "").replace("?page_size=1000", "")
        if path not in PAGES:
            raise importers.ImportError_("Rebrickable has no set of that number")
        return PAGES[path]

    monkeypatch.setattr(importers, "_get", fake)
    return asked


def test_a_set_comes_from_rebrickable_with_its_minifigures_and_without_spares(rebrickable):
    s = importers.from_rebrickable("42115", "k")
    assert s.id == "42115-1" and s.name == "Lamborghini"
    assert _counts(s) == {("3001", "red"): 3, ("32316", "yellow"): 2, ("4592c01", "black"): 1,
                          ("3626c", "yellow"): 2}
    assert all(key == "k" for _, key in rebrickable)


def test_a_set_comes_from_rebrickable_by_a_pasted_link(rebrickable):
    for link in ("https://rebrickable.com/sets/42115-1/lamborghini-sian-fkp-37/",
                 "https://www.lego.com/en-us/product/lamborghini-sian-fkp-37-42115"):
        assert importers.from_rebrickable(link, "k").id == "42115-1"


def test_an_unknown_set_says_so(rebrickable):
    with pytest.raises(importers.ImportError_, match="no set"):
        importers.from_rebrickable("99999-1", "k")


def test_a_link_off_rebrickable_is_refused(monkeypatch):
    monkeypatch.setattr(importers, "_get", lambda url, key: {"next": "https://elsewhere.example/x", "results": []})
    with pytest.raises(importers.ImportError_, match="unexpected"):
        importers._pages(importers.REBRICKABLE + "/sets/1-1/parts/", "k")


def test_the_window_needs_a_key_then_keeps_it(rebrickable):
    c = TestClient(create_app())
    assert c.get("/api/state").json()["setup"]["rebrickable_key"] is False
    assert c.post("/api/sets/fetch", json={"number": "42115-1"}, headers=H).status_code == 400
    r = c.post("/api/sets/fetch", json={"number": "42115-1", "key": "secret"}, headers=H)
    assert r.status_code == 200 and r.json()["id"] == "42115-1"
    assert st.load().rebrickable_api_key == "secret" and store.get("42115-1").name == "Lamborghini"
    assert c.get("/api/state").json()["setup"]["rebrickable_key"] is True
    assert "secret" not in json.dumps(c.get("/api/state").json())


def test_keeping_the_key_keeps_what_changed_while_the_set_came(rebrickable, monkeypatch):
    real = importers.from_rebrickable

    def slow(*a, **k):                     # while the set downloads, the space between parts is changed elsewhere
        with st.changing() as now:
            now.plate_gap_mm = 9.0
        return real(*a, **k)
    monkeypatch.setattr(importers, "from_rebrickable", slow)
    c = TestClient(create_app())
    assert c.post("/api/sets/fetch", json={"number": "42115-1", "key": "secret"}, headers=H).status_code == 200
    kept = st.load()
    assert kept.rebrickable_api_key == "secret" and kept.plate_gap_mm == 9.0


def test_the_command_line_fetches_a_set(rebrickable, capsys, monkeypatch):
    monkeypatch.setenv("REBRICKABLE_API_KEY", "from-env")
    with pytest.raises(SystemExit) as e:
        cli.main(["fetch", "42115", "--id", "lambo"])
    assert e.value.code == 0 and "added lambo Lamborghini" in capsys.readouterr().out
    assert rebrickable[0][1] == "from-env"


# -- what could not be matched ---------------------------------------------------------------------------------

@pytest.fixture
def library(tmp_path, monkeypatch):
    """An LDraw library with 3001 and 32316 in it, and nothing else."""
    (tmp_path / "parts").mkdir()
    for pid in ("3001", "32316"):
        (tmp_path / "parts" / f"{pid}.dat").write_text("0 x\n")
    monkeypatch.setattr(importers, "_ldraw_root", lambda: tmp_path)
    return tmp_path


def test_rebrickable_says_what_it_guessed_or_dropped(rebrickable, library):
    extra = [_part("9999", None, "Weird", 9999, 2),         # a colour code and name that aren't in the table
             _part("x-y", "x y", "Red", 4, 1),              # a part id that can't be looked up
             _part("87654", None, "Red", 4, 5)]             # no LDraw number, and not in the library
    PAGES["/sets/42115-1/parts/?page=2"]["results"] += extra
    try:
        report = importers.ImportReport()
        s = importers.from_rebrickable("42115", "k", report=report)
    finally:
        del PAGES["/sets/42115-1/parts/?page=2"]["results"][-3:]
    kinds = {(n.kind, n.what): n for n in report.notes}
    assert kinds[("part_id", "87654")].used == "87654" and kinds[("part_id", "87654")].pieces == 5
    assert ("part_id", "3001") not in kinds                 # Rebrickable's number is LDraw's: it is in the library
    assert ("part_id", "32316") not in kinds                # it has an LDraw number
    assert kinds[("colour_unknown", "Weird")].pieces == 2
    assert kinds[("dropped", "x y")].pieces == 1
    assert ("x y", "red") not in _counts(s)
    assert any("not in your LDraw library" in line for line in report.lines())


def test_without_a_library_rebrickables_own_numbers_are_taken_quietly(rebrickable, monkeypatch):
    monkeypatch.setattr(importers, "_ldraw_root", lambda: None)
    report = importers.ImportReport()
    importers.from_rebrickable("42115", "k", report=report)
    assert not [n for n in report.notes if n.kind == "part_id"]


def test_a_colour_without_an_ldraw_match_is_named_by_its_name(monkeypatch):
    pages = {"/sets/42115-1/": PAGES["/sets/42115-1/"],
             "/sets/42115-1/parts/": {"results": [_part("3001", None, "Dark Bluish Gray", 9999, 2)]},
             "/sets/42115-1/minifigures/": {"results": []}}
    monkeypatch.setattr(importers, "_get", lambda url, key: pages[
        url.removeprefix(importers.REBRICKABLE).replace("?page_size=1000&inc_part_details=1", "")
        .replace("?page_size=1000", "")])
    report = importers.ImportReport()
    s = importers.from_rebrickable("42115", "k", report=report)
    assert _counts(s) == {("3001", "dark-bluish-grey"): 2}
    guess = next(n for n in report.notes if n.kind == "colour_guess")
    assert (guess.what, guess.used, guess.pieces) == ("Dark Bluish Gray", "dark-bluish-grey", 2)


def test_an_ldr_reports_unknown_colours_and_parts_it_leaves_out():
    text = ("1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
            "1 9999 0 0 0 1 0 0 0 1 0 0 0 1 3002.dat\n"
            "1 4 0 0 0 1 0 0 0 1 0 0 0 1 mycustom!.dat\n")
    report = importers.ImportReport()
    s = importers.from_ldr(text, "x", "x", report)
    assert _counts(s) == {("3001", "red"): 1, ("3002", "unknown"): 1}
    kinds = {n.kind: n for n in report.notes}
    assert kinds["colour_unknown"].what == "code 9999" and kinds["dropped"].what == "mycustom!.dat"


def test_a_csv_reports_the_rows_it_skipped():
    report = importers.ImportReport()
    s = importers.from_csv("Part,Color,Quantity\n3001,Red,2\nbad part!,Red,1\n3002,Mauve,3\n3003,Red,x\n",
                           "x", "x", report)
    assert _counts(s) == {("3001", "red"): 2, ("3002", "unknown"): 3}
    assert {(n.kind, n.what) for n in report.notes} == {("dropped", "bad part!"), ("colour_unknown", "Mauve"),
                                                          ("dropped", "3003")}


def test_the_window_and_the_command_line_show_the_report(rebrickable, capsys, monkeypatch, tmp_path):
    (tmp_path / "parts").mkdir()                            # a library without 3001
    monkeypatch.setattr(importers, "_ldraw_root", lambda: tmp_path)
    c = TestClient(create_app())
    r = c.post("/api/sets/import", json={"filename": "a.ldr", "id": "rep", "name": "Rep",
                                         "text": "1 9999 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n"}, headers=H)
    assert r.status_code == 200 and r.json()["report"][0]["kind"] == "colour_unknown"
    assert "not known" in r.json()["report"][0]["line"]
    r = c.post("/api/sets/fetch", json={"number": "42115-1", "key": "k"}, headers=H)
    assert any(n["kind"] == "part_id" for n in r.json()["report"])
    monkeypatch.setenv("REBRICKABLE_API_KEY", "k")
    with pytest.raises(SystemExit):
        cli.main(["fetch", "42115", "--id", "lambo2"])
    assert "kept as 3001" in capsys.readouterr().out
