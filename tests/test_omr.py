"""The LDraw library's official models (sets/omr.py): a set found by its number in the repository's list, its model
downloaded, put with a parts list (3D model) or added as a set (steps and all). The site is stood in for: these
pages are shaped as library.ldraw.org's are."""

import pytest
from fastapi.testclient import TestClient

from cxscale import cli
from cxscale.app.server import create_app
from cxscale.core import settings as settings_mod
from cxscale.sets import importers, omr, store

from .helpers import make_library

H = {"X-CXscale": "1"}
# 120 sets of 3 to 6 digits, in number order as the site lists them (106, 9396, 10133, 75895): as text, 9396 > 75895
NUMBERS = [f"{100 + 13 * i * i}-1" for i in range(120)]
MODEL = "0 FILE main.ldr\n0 Two cubes\n1 4 0 0 0 1 0 0 0 1 0 0 0 1 cube.dat\n0 STEP\n1 1 0 -20 0 1 0 0 0 1 0 0 0 1 cube.dat\n0 STEP\n"


def _row(sid: int, number: str) -> str:
    return (f'<td wire:key="x.table.record.{sid}.column.number" class="fi-ta-cell"><a href="{omr.BASE}/omr/sets/{sid}">'
            f'<div class="fi-ta-text fi-ta-text-item fi-size-sm">{number}</div></a></td>'
            f'<td wire:key="x.table.record.{sid}.column.name" class="fi-ta-cell"><a href="#">'
            f'<div class="fi-ta-text fi-ta-text-item fi-size-sm">Set &amp; {number}</div></a></td>')


@pytest.fixture
def site(monkeypatch):
    """library.ldraw.org, stood in for: the list (25 sets a page), each set's page, and its model file."""
    asked: list[str] = []

    def get(url, limit=0):
        asked.append(url)
        if "/omr/sets?page=" in url:
            n = int(url.rsplit("=", 1)[1])
            rows = NUMBERS[(n - 1) * omr.PER_PAGE:n * omr.PER_PAGE]
            body = "".join(_row(500 + NUMBERS.index(x), x) for x in rows)
            return f"<p>Showing 1 to 25 of {len(NUMBERS)} results</p><table>{body}</table>".encode()
        if "/omr/sets/" in url:
            number = NUMBERS[int(url.rsplit("/", 1)[1]) - 500]
            return (f'<a href="{omr.BASE}/media/omr_models/9/{number}%20-%20alt.mpd?v=1">alt</a>'
                    f'<a href="{omr.BASE}/media/omr_models/9/{number}.mpd?v=1">main</a>').encode()
        if "/media/omr_models/" in url:
            return MODEL.encode()
        raise AssertionError(url)

    monkeypatch.setattr(omr, "_get", get)
    return asked


@pytest.fixture
def lib(tmp_path):
    library = make_library(tmp_path / "ld")
    st = settings_mod.load()
    st.ldraw_dir = str(library.root)
    settings_mod.save(st)
    return library


def test_a_set_is_found_by_a_short_search_of_the_list_and_remembered(site):
    want = NUMBERS[77]
    found = omr.find(want.removesuffix("-1"))           # 1777 is 1777-1
    assert found is not None and (found.number, found.name) == (want, f"Set & {want}")
    assert found.page == f"{omr.BASE}/omr/sets/{500 + 77}"
    pages = [u for u in site if "page=" in u]
    assert len(pages) <= 4                              # five pages of sets: a binary search, not all of them
    site.clear()
    assert omr.find(want) == found and site == []       # the second time from the cache
    assert omr.find("99999") is None                    # not in the library
    with pytest.raises(ValueError):
        omr.normalise("not a number")


def test_every_set_in_the_list_is_found_though_it_is_in_number_order_not_text_order(site, tmp_path):
    missed = [n for n in NUMBERS if (omr.cache_dir() / omr.INDEX_FILE).unlink(missing_ok=True) or omr.find(n) is None]
    assert missed == []


@pytest.mark.parametrize("ext", ["mpd", "ldr"])
def test_a_page_that_shows_only_the_models_pictures_still_gives_the_file_beside_them(monkeypatch, ext):
    # library.ldraw.org since 2026: the set page has each model's picture and a Download button, no file link
    media = f"{omr.BASE}/media/omr_models"
    page = (f'<img src="{media}/1700/75895-1%20-%20alt.png?v=1"><img src="{media}/1604/75895-1.png?v=17">'
            f'<img src="{media}/1604/75895-1.png?v=17">')

    def get(url, limit=0):
        if url.endswith("/omr/sets/1118"):
            return page.encode()
        if url == f"{media}/1604/75895-1.{ext}":
            return MODEL.encode()
        raise omr.OmrError("404")

    monkeypatch.setattr(omr, "_get", get)
    found = omr.Found(number="75895-1", page=f"{omr.BASE}/omr/sets/1118")
    assert omr.download(found) == (f"75895-1.{ext}", MODEL)


def test_the_main_model_is_downloaded(site):
    found, name, text = omr.fetch(NUMBERS[3])
    assert name == f"{NUMBERS[3]}.mpd" and text == MODEL           # the one named after the set, not the alt
    with pytest.raises(LookupError, match="no model of 99999-1"):
        omr.fetch("99999")


def test_the_set_number_is_read_from_a_sets_id_or_name():
    assert omr.guess("ex30434", "") == "30434-1"
    assert omr.guess("my-moc", "King's Castle 6080-2") == "6080-2"
    assert omr.guess("tower", "Tower") == ""


def test_the_window_finds_a_parts_lists_model_and_adds_a_set_from_one(site, lib):
    number = NUMBERS[10]
    store.save(importers.from_text("Part,Color,Quantity\ncube,4,1\ncube,1,1\n", f"list-{number}", "List", "l.csv"))
    client = TestClient(create_app())
    r = client.post(f"/api/sets/list-{number}/placed/find", json={}, headers=H)     # the number from its id
    assert r.status_code == 200, r.text
    assert (r.json()["pieces"], r.json()["found"]["number"]) == (2, number)
    assert client.get(f"/api/sets/list-{number}/model", params={"scale": 2}, headers=H).json()["layout"] == "placed"
    miss = client.post(f"/api/sets/list-{number}/placed/find", json={"number": "99999"}, headers=H)
    assert miss.status_code == 404 and "no model of 99999-1" in miss.json()["detail"]
    assert client.post("/api/sets/tower/placed/find", json={}, headers=H).status_code == 404

    r = client.post("/api/sets/official", json={"number": NUMBERS[11]}, headers=H)
    assert r.status_code == 200, r.text
    s = store.get(NUMBERS[11])
    assert (s.name, len(s.steps), sum(p.qty for p in s.parts)) == (f"Set & {NUMBERS[11]}", 2, 2)
    assert client.post("/api/sets/official", json={"number": NUMBERS[11]}, headers=H).status_code == 409


def test_the_command_finds_a_model_and_adds_a_set_from_one(site, lib, capsys):
    def run(*a):
        with pytest.raises(SystemExit) as e:
            cli.main(list(a))
        return e.value.code

    number = NUMBERS[20]
    store.save(importers.from_text("Part,Color,Quantity\ncube,4,2\n", "list", f"List {number}", "l.csv"))
    assert run("place", "list", "--find") == 0                  # the number from its name
    assert "2 pieces put where the model has them" in capsys.readouterr().out
    assert run("official", NUMBERS[21], "--id", "copy") == 0
    assert store.get("copy").steps
    assert run("official", "99999") == 2
    assert "no model of 99999-1" in capsys.readouterr().err


def test_a_model_on_this_computer_is_found_first(site, lib, monkeypatch):
    """The set's model in an LDraw folder here (as BrickLink Studio's has some): used, the site not asked."""
    folder = lib.root / "models" / "Star Wars"
    folder.mkdir(parents=True)
    (folder / "8017-1 - Darth Vader's TIE Fighter.mpd").write_text(MODEL, encoding="utf-8", newline="")   # as is: Windows would add CRs
    (folder / "80170.mpd").write_text("0 not this one\n", encoding="utf-8")
    (lib.root / "parts" / "8017.dat").write_text("0 a part, not a model\n", encoding="utf-8")
    found, name, text = omr.fetch("8017")
    assert (found.where, found.number, name, text) == ("computer", "8017-1", "8017-1 - Darth Vader's TIE Fighter.mpd", MODEL)
    assert found.name == "Two cubes" and site == []
    store.save(importers.from_text("Part,Color,Quantity\ncube,4,2\n", "8017-1", "TIE", "t.csv"))
    r = TestClient(create_app()).post("/api/sets/8017-1/placed/find", json={}, headers=H)
    assert r.status_code == 200 and r.json()["found"]["where"] == "computer" and r.json()["pieces"] == 2


def test_a_studio_io_on_this_computer_is_found_too(site, lib):
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("model.ldr", MODEL)
    (lib.root / "8017.io").write_bytes(buf.getvalue())
    found, name, text = omr.fetch("8017-1")
    assert (found.where, name, text) == ("computer", "8017.mpd", MODEL)


@pytest.mark.parametrize("stem, yes", [("8017-1", True), ("8017", True), ("8017-1 - Darth Vader's TIE Fighter", True),
                                       ("8017 Darth Vader", True), ("8017_tie", True), ("80170", False),
                                       ("8017-2", False), ("8017-10", False), ("18017", False)])
def test_which_file_names_are_the_sets(stem, yes):
    assert omr._named(stem, "8017-1") is yes


@pytest.mark.parametrize("typed, number", [
    ("10019-1", "10019-1"),
    ("30434", "30434-1"),
    ("https://rebrickable.com/sets/42115-1/lamborghini-sian-fkp-37/", "42115-1"),
    ("https://www.bricklink.com/v2/catalog/catalogitem.page?S=10019-1#T=I", "10019-1"),
    ("https://www.lego.com/en-us/product/lamborghini-sian-fkp-37-42115", "42115-1"),
    ("https://www.lego.com/en-gb/product/millennium-falcon-75192/?icmp=x", "75192-1"),
])
def test_a_set_number_can_be_pasted_as_a_link(typed, number):
    assert omr.normalise(typed) == number


def test_a_link_with_no_set_number_in_it_is_not_one():
    with pytest.raises(ValueError):
        omr.normalise("https://rebrickable.com/sets/")
