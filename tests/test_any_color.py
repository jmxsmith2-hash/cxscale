"""Plates in any color: every piece in one filament, packed by size alone (a build to use up old spools)."""

from pathlib import Path

import pytest

from cxscale.core import settings as settings_mod
from cxscale.sets import colors, store
from cxscale.sets.buildinfo import in_any_color
from cxscale.sets.model import SetDef
from cxscale.sets.run import build_set

from .test_by_step import stepped
from .test_plates import builder, counts, extruders, small_set


@pytest.fixture(autouse=True)
def whole():
    settings_mod.save(settings_mod.Settings(split_big=False))


def test_in_any_color_makes_every_piece_one_color_and_merges_a_part_in_several():
    s = in_any_color(stepped())
    assert [(p.id, p.color, p.qty) for p in s.parts] == [("cube", colors.ANY, 5), ("bar", colors.ANY, 1)]
    assert {c for step in s.step_pieces() for _, c in step} == {colors.ANY}
    assert sum(len(step) for step in s.step_pieces()) == sum(len(step) for step in stepped().step_pieces())


def test_an_any_color_build_packs_every_color_together_on_one_filament(tmp_path):
    own = build_set(small_set(), 2, builder=builder(tmp_path / "a"))
    r = build_set(small_set(), 2, builder=builder(tmp_path / "b"), any_color=True)
    out = Path(r.out_dir)
    assert {pl.color for pl in r.plates} == {colors.ANY}
    assert {(b.id, b.color): b.qty for b in r.parts} == {("cube", colors.ANY): 9, ("bar", colors.ANY): 3,
                                                         ("huge", colors.ANY): 2}
    assert r.accounting["on_plates"] == own.accounting["on_plates"] == 12
    assert len(r.plates) <= len(own.plates)
    # one plate file (no file of every color beside it), every object on the one filament slot
    assert sorted(p.name for p in (out / "plates").iterdir()) == ["any_color.3mf", "plates.txt"]
    _, model, per_plate = counts(out / "plates" / "any_color.3mf")
    assert set(extruders(model).values()) == {"1"}
    assert sum(len(p) for p in per_plate) == 12


def test_the_set_keeps_the_choice_and_a_build_says_why_it_was_built_again(tmp_path):
    b = builder(tmp_path)
    store.save(small_set())
    first = build_set(store.get("demo"), 2, builder=b)
    assert {pl.color for pl in first.plates} == {"red", "blue"}
    assert store.set_any_color("demo").any_color is True
    again = build_set(store.get("demo"), 2, builder=b)
    assert not again.unchanged and "plates in any color or the set's own" in again.built_again_for
    assert {pl.color for pl in again.plates} == {colors.ANY}
    store.set_any_color("demo", False)
    back = build_set(store.get("demo"), 2, builder=b)
    assert {pl.color for pl in back.plates} == {"red", "blue"}
    # a set saved before the choice existed reads as its own colors, and its last build still stands
    assert SetDef.model_validate({"id": "old", "name": "Old", "parts": []}).any_color is False
    assert build_set(store.get("demo"), 2, builder=b).unchanged


def test_plates_by_step_in_any_color_follow_the_steps_and_the_instructions_keep_the_sets_colors(tmp_path):
    r = build_set(stepped(), 2, builder=builder(tmp_path), by_step=True, any_color=True)
    assert {pl.color for pl in r.plates} == {colors.ANY}
    assert r.accounting["on_plates"] == 6
    page = (Path(r.out_dir) / "instructions" / "index.html").read_text(encoding="utf-8")
    assert "Step 3 of 3" in page and "own file only" not in page          # every piece has its plate
    assert "red" in page and "blue" in page and "any color" not in page    # the pictures' colors are the set's


def test_the_command_line_turns_it_on_and_off_and_knows_the_other_words(capsys):
    from .test_cli_odd import run

    store.save(small_set())
    code, out, _ = run(capsys, "any-color", "demo")
    assert code == 0 and store.get("demo").any_color is True and "printed in any color" in out
    code, out, _ = run(capsys, "any-color", "demo", "--off")
    assert code == 0 and store.get("demo").any_color is False and "own colors again" in out
    assert run(capsys, "any-color", "nosuch")[0] == 2
    code, _, err = run(capsys, "random-colors", "demo")
    assert code == 2 and "Did you mean cxscale any-color?" in err


def test_the_window_turns_it_on_and_off():
    from fastapi.testclient import TestClient

    from cxscale.app.server import create_app

    store.save(small_set())
    c = TestClient(create_app())
    h = {"X-CXscale": "1"}
    sid = small_set().id
    assert c.put(f"/api/sets/{sid}/any-color", json={"on": True}, headers=h).json()["any_color"] is True
    assert store.get(sid).any_color
    assert c.put(f"/api/sets/{sid}/any-color", json={"on": False}, headers=h).json()["any_color"] is False
    assert c.put("/api/sets/nope/any-color", json={"on": True}, headers=h).status_code == 404
