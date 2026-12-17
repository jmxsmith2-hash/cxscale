"""``cxscale tour``: the terminal's walk through CXscale, a step at a time."""
import pytest

from cxscale import cli
from cxscale.commands import tour


@pytest.fixture
def home(monkeypatch, tmp_path):
    monkeypatch.setenv("CXSCALE_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("LDRAW_DIR", raising=False)
    monkeypatch.delenv("BLENDER", raising=False)
    return tmp_path / "home"


def test_without_a_terminal_every_step_is_printed(capsys, home):
    with pytest.raises(SystemExit) as e:
        cli.main(["tour"])
    out = capsys.readouterr().out
    assert e.value.code == 0
    assert all(f"{n} of {len(tour.STEPS)}. " in out for n in range(1, len(tour.STEPS) + 1))
    assert "cxscale build 75895-1 --scale 2" in out and "[Enter]" not in out


def test_at_a_terminal_it_waits_goes_back_and_says_where_to_pick_it_up(home):
    said, answers = [], iter(["", "b", "", "", "q"])
    stopped = tour.run(1, ask=lambda q: "n" if "example" in q else next(answers), say=said.append)
    heads = [s.split(". ")[0].strip() for s in said if s.startswith("\n") and " of 9" in s.split(". ")[0]]
    assert heads == ["1 of 9", "2 of 9", "1 of 9", "2 of 9", "3 of 9"] and stopped == 3
    assert said[-1].endswith("cxscale tour 3")


def test_it_offers_the_example_and_adds_it_on_yes(home):
    from cxscale.sets import store

    asked = []

    def ask(q):
        asked.append(q)
        return "y" if "example" in q else "q"

    tour.run(3, ask=ask, say=lambda _t: None)
    assert any("Add the example set now?" in q for q in asked)
    assert any(s.id == tour.EXAMPLE for s in store.list_sets())
    said = []
    tour.run(3, ask=lambda _q: "q", say=said.append)             # once it's there, it says so and doesn't ask
    assert "already one of your sets" in said[0]


def test_it_starts_where_asked_and_says_what_is_missing(home, monkeypatch):
    from cxscale.core import firstrun

    monkeypatch.setattr(firstrun, "portable_blender", lambda *a: ("u", "f", "s"))
    said = []
    tour.run(2, ask=None, say=said.append)
    assert said[0].startswith("\n2 of 9.") and "cxscale setup downloads it" in said[0]
    assert "cxscale setup --blender" in said[0] and len(said) == len(tour.STEPS) - 1
