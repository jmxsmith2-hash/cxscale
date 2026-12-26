"""A set by its number with no key: Rebrickable's published CSV files (catalog), and the window's one box."""

import csv
import gzip
import io
import urllib.error

import pytest
from fastapi.testclient import TestClient

from cxscale.app.server import create_app
from cxscale.cli import main
from cxscale.core import settings as settings_mod
from cxscale.sets import catalog, importers, omr, store

H = {"X-CXscale": "1"}

TABLES = {
    "sets": [("set_num", "name", "year", "theme_id", "num_parts", "img_url"),
             ("100-1", "Little House", "2020", "1", "9", ""), ("200-1", "Two Pack", "2021", "1", "18", "")],
    "inventories": [("id", "version", "set_num"), ("7", "2", "100-1"), ("5", "1", "100-1"), ("8", "1", "200-1"),
                    ("9", "1", "fig-000001")],
    "inventory_parts": [("inventory_id", "part_num", "color_id", "quantity", "is_spare", "img_url"),
                        ("5", "3001", "4", "4", "False", ""), ("5", "3001", "4", "1", "True", ""),
                        ("5", "973pr0001", "15", "1", "False", ""), ("5", "rb99", "9999", "2", "f", ""),
                        ("7", "3005", "4", "50", "False", ""), ("55", "3005", "4", "50", "False", ""),
                        ("9", "3626c", "14", "1", "False", "")],
    "inventory_minifigs": [("inventory_id", "fig_num", "quantity"), ("5", "fig-000001", "2")],
    "inventory_sets": [("inventory_id", "set_num", "quantity"), ("8", "100-1", "2")],
    "colors": [("id", "name", "rgb", "is_trans"), ("4", "Red", "C91A09", "f"), ("15", "White", "FFFFFF", "f"),
               ("14", "Yellow", "F2CD37", "f"), ("9999", "[No Color/Any Color]", "05131D", "f")],
    "color_mappings": [("id", "ext_system", "ext_id", "ext_descr", "is_export_id", "is_import_id"),
                       ("4", "LD", "4", "Red", "True", "True"), ("15", "BL", "1", "White", "True", "True")],
    "part_mappings": [("part_num", "ext_system", "ext_id", "is_export_id", "is_import_id"),
                      ("rb99", "BL", "nope", "True", "True"), ("rb99", "LD", "3002", "True", "True")],
    "part_relationships": [("rel_type", "child_part_num", "parent_part_num"), ("P", "973pr0001", "973")],
}


def gz(rows) -> bytes:
    text = io.StringIO()
    csv.writer(text).writerows(rows)
    return gzip.compress(text.getvalue().encode())


class Reply(io.BytesIO):
    def __init__(self, url: str, data: bytes) -> None:
        super().__init__(data)
        self.url, self.headers = url, {"Content-Length": str(len(data))}

    def geturl(self) -> str:
        return self.url


@pytest.fixture
def site(monkeypatch):
    """Rebrickable's download folder: what each name gives, and what was asked for."""
    files = {name: gz(rows) for name, rows in TABLES.items()}
    asked: list[str] = []

    def fake(url: str):
        name = url.removeprefix(catalog.BASE + "/").removesuffix(".csv.gz")
        asked.append(name)
        if name not in files:
            raise urllib.error.URLError("not there")
        return Reply(url, files[name])

    def no_model(number):
        raise LookupError("no model")

    monkeypatch.setattr(catalog, "_open", fake)
    monkeypatch.setattr(omr, "fetch", no_model)
    return files, asked


def pieces(s) -> dict:
    return {(p.id, p.color): p.qty for p in s.parts}


def test_a_set_comes_by_its_number_with_its_minifigures_and_without_spares(site):
    report = importers.ImportReport()
    s = catalog.lookup("100", report=report)
    assert (s.id, s.name) == ("100-1", "Little House")
    assert pieces(s) == {("3001", "red"): 4, ("973pr0001", "white"): 1, ("3002", "unknown"): 2, ("3626c", "yellow"): 2}
    assert "From Rebrickable (100-1, 2020)." == s.notes
    assert sorted(site[1]) == sorted(catalog.FILES)


def test_a_set_packed_inside_a_set_counts_as_often_as_it_is_there(site):
    assert pieces(catalog.lookup("200-1"))[("3001", "red")] == 8


def test_the_lists_are_downloaded_once(site):
    catalog.lookup("100-1")
    catalog.lookup("https://rebrickable.com/sets/200-1/two-pack/")
    assert len(site[1]) == len(catalog.FILES)
    with pytest.raises(catalog.NotListed, match="no set 999-1"):
        catalog.lookup("999")                        # not there, and the copy is new: not asked again
    assert len(site[1]) == len(catalog.FILES)


def test_a_number_not_in_a_day_old_copy_downloads_it_again(site):
    import time

    files, asked = site
    catalog.lookup("100-1")
    files["sets"] = gz([*TABLES["sets"], ("300-1", "New One", "2026", "1", "4", "")])
    files["inventories"] = gz([*TABLES["inventories"], ("11", "1", "300-1")])
    files["inventory_parts"] = gz([*TABLES["inventory_parts"], ("11", "3005", "4", "4", "False", "")])
    later = time.time() + catalog.DAY + 60
    assert pieces(catalog.lookup("300-1", now=lambda: later)) == {("3005", "red"): 4}
    assert len(asked) == 2 * len(catalog.FILES)


def test_an_old_copy_still_serves_when_rebrickable_is_out_of_reach(site):
    import time

    files, _ = site
    catalog.lookup("100-1")
    files.clear()
    assert catalog.lookup("100-1", now=lambda: time.time() + catalog.STALE + 60).name == "Little House"


def test_a_cut_download_is_not_taken_and_the_rest_is_not_asked_for_twice(site):
    files, asked = site
    whole = files["part_relationships"]
    files["part_relationships"] = whole[:-6]
    with pytest.raises(catalog.CatalogError, match="didn't download whole"):
        catalog.lookup("100-1")
    assert catalog.fetched_at() is None and catalog.progress() == {}
    files["part_relationships"] = whole
    assert catalog.lookup("100-1").name == "Little House"
    assert asked.count("sets") == 1 and asked.count("part_relationships") == 2


def test_files_laid_out_another_way_are_refused(site):
    site[0]["sets"] = gz([("number", "title"), ("100-1", "x")])
    with pytest.raises(catalog.CatalogError, match="isn't laid out"):
        catalog.lookup("100-1")


def test_a_download_sent_somewhere_else_is_refused(monkeypatch):
    monkeypatch.setattr(catalog, "_open", lambda url: Reply("https://example.com/sets.csv.gz", gz(TABLES["sets"])))
    with pytest.raises(catalog.CatalogError, match="somewhere else"):
        catalog.lookup("100-1")


def test_a_part_ldraw_does_not_have_takes_the_same_brick_or_its_plain_one(site, tmp_path):
    root = tmp_path / "ld"
    (root / "parts").mkdir(parents=True)
    for pid in ("3001", "973", "3002", "3626c"):
        (root / "parts" / f"{pid}.dat").write_text("0 part\n")
    (root / "p").mkdir()
    st = settings_mod.load()
    st.ldraw_dir = str(root)
    settings_mod.save(st)
    report = importers.ImportReport()
    s = catalog.lookup("100-1", report=report)
    assert pieces(s)[("973", "white")] == 1
    assert any("973pr0001" in line and "973 is built plain" in line for line in report.lines())


def test_the_one_box_adds_a_new_set_and_finds_one_that_is_there(site):
    c = TestClient(create_app())
    r = c.post("/api/sets/number", json={"number": "100"}, headers=H).json()
    assert (r["id"], r["added"], r["name"]) == ("100-1", True, "Little House")
    assert store.get("100-1").name == "Little House"
    again = c.post("/api/sets/number", json={"number": "100-1"}, headers=H).json()
    assert again["added"] is False and len(site[1]) == len(catalog.FILES)
    assert c.post("/api/sets/number", json={"number": "999"}, headers=H).status_code == 404
    assert c.post("/api/sets/number", json={"number": "../x"}, headers=H).status_code == 400
    assert c.get("/api/catalog").json() == {}


def test_with_the_lists_out_of_reach_the_ldraw_model_is_used(monkeypatch, site):
    site[0].clear()
    model = "0 House\n1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
    monkeypatch.setattr(omr, "fetch", lambda n: (omr.Found(number=n, name="House", page="x"), "100-1.mpd", model))
    assert pieces(catalog.find("100-1")) == {("3001", "red"): 1}


def test_a_kept_key_asks_the_api_and_a_refused_one_falls_back_to_the_lists(monkeypatch, site):
    st = settings_mod.load()
    st.rebrickable_api_key = "old"
    settings_mod.save(st)

    def refused(*args, **kwargs):
        raise importers.ImportError_("Rebrickable refused the API key")

    monkeypatch.setattr(importers, "from_rebrickable", refused)
    assert catalog.find("100").name == "Little House"


def test_cxscale_fetch_needs_no_key(site, capsys):
    def run(number: str) -> int:
        with pytest.raises(SystemExit) as done:
            main(["fetch", number])
        return done.value.code

    assert run("100") == 0
    assert "Little House" in capsys.readouterr().out
    assert run("999") == 2
    assert "no set 999-1" in capsys.readouterr().err
