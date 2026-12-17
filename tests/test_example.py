"""The example set CXscale ships (the Porsche), added with one press, ``cxscale example`` or the tour."""

import filecmp
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cxscale import cli
from cxscale.app.server import create_app
from cxscale.sets import example, store

H = {"X-CXscale": "1"}
ROOT = Path(__file__).resolve().parent.parent


def test_the_shipped_example_is_the_repositorys_example_file():
    assert filecmp.cmp(example.example_file(), ROOT / "examples" / "75895-1.mpd", shallow=False)


def test_adding_the_example_gives_the_porsche_with_its_steps():
    s, _report, added = example.add_example()
    assert added and s.id == "75895-1" and s.name == "1974 Porsche 911 Turbo"
    assert len(s.parts) == 68 and sum(p.qty for p in s.parts) == 168 and len(s.steps) == 70
    assert example.has_example()


def test_adding_it_again_keeps_your_changes_unless_replaced():
    example.add_example()
    store.rename("75895-1", "My Porsche", None)
    s, _r, added = example.add_example()
    assert not added and s.name == "My Porsche"
    s, _r, added = example.add_example(replace=True)
    assert added and s.name == "1974 Porsche 911 Turbo"


def test_the_window_adds_it_with_no_file_or_key():
    c = TestClient(create_app())
    r = c.post("/api/sets/example", headers=H)
    assert r.status_code == 200 and r.json()["added"] and r.json()["steps"] == 70
    again = c.post("/api/sets/example", headers=H, json={})
    assert again.status_code == 200 and not again.json()["added"]
    assert any(x["id"] == "75895-1" for x in c.get("/api/state").json()["sets"])


def _run(*argv: str) -> int:
    with pytest.raises(SystemExit) as e:
        cli.main(list(argv))
    return e.value.code


def test_cxscale_example(capsys):
    assert _run("example") == 0
    out = capsys.readouterr().out
    assert "added 75895-1: 1974 Porsche 911 Turbo, 68 parts, 168 pieces, 70 building steps" in out
    assert "cxscale build 75895-1" in out
    assert _run("example") == 0
    assert "already one of your sets" in capsys.readouterr().out
