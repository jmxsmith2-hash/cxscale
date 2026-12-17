"""Set ids are file and folder names too, so every system must keep them apart: not ``abc`` and ``ABC`` (one file
on Windows and macOS), not ``abc.`` (Windows drops the dot, so it shares abc's builds) and not a name Windows keeps
for a device (a ``nul`` folder can't hold a build)."""

import pytest
from fastapi.testclient import TestClient

from cxscale.app.server import create_app
from cxscale.commands import sets as set_commands
from cxscale.sets import importers, store
from cxscale.sets.model import SET_ID

H = {"X-CXscale": "1"}
CSV = "Part,Color,Quantity\n3001,4,1\n"


@pytest.mark.parametrize("sid", ["8017", "8017-1", "a.b", "console", "nullable", "com", "lpt10", "10019-1.5"])
def test_ordinary_ids_are_kept(sid):
    assert SET_ID.match(sid)


@pytest.mark.parametrize("sid", ["abc.", "con", "CON", "Nul", "aux", "prn", "com1", "lpt9", "con.x", "nul.json"])
def test_ids_windows_cant_keep_are_refused(sid):
    assert not SET_ID.match(sid)
    with pytest.raises(ValueError, match="not ending in '.'"):
        importers.from_text(CSV, sid, "x", "p.csv")


def test_an_id_from_a_file_name_is_always_one_cxscale_takes():
    for stem, want in [("nul", "nul-set"), ("con.x", "con.x-set"), ("My Castle (v2)", "My-Castle-v2"), ("...", "imported")]:
        assert set_commands._id_from(stem) == want
    long = set_commands._id_from("a" * 40 + ".b")                    # cut to 41: it mustn't end on the dot
    assert SET_ID.match(long) and not long.endswith(".")


def test_a_set_is_the_same_set_whatever_the_case_of_its_id():
    store.save(importers.from_text(CSV, "abc", "first", "p.csv"))
    assert store.get("ABC").id == "abc"
    c = TestClient(create_app())
    r = c.post("/api/sets/import", json={"id": "ABC", "name": "second", "filename": "p.csv", "text": CSV}, headers=H)
    assert r.status_code == 409 and "There is a set abc already (first" in r.json()["detail"]
    assert store.get("abc").name == "first"                 # not written over unasked
    with pytest.raises(ValueError, match="already"):
        store.copy_set("abc", "Abc")
    store.save(importers.from_text(CSV, "def", "other", "p.csv"))
    with pytest.raises(ValueError, match="one of the sets being combined"):
        store.combine("ABC", ["abc", "def"])
