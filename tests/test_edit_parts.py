"""Recolouring a set, swapping a part for another, and copying a set."""

import pytest
from fastapi.testclient import TestClient

from cxscale import cli
from cxscale.app.server import create_app
from cxscale.sets import importers, store

H = {"X-CXscale": "1"}
MODEL = ("0 Model\n1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n1 0 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 STEP\n"
         "1 4 40 0 0 1 0 0 0 1 0 0 0 1 9999x.dat\n1 4 0 -48 0 1 0 0 0 1 0 0 0 1 3003.dat\n0 STEP\n")


@pytest.fixture
def model():
    s = importers.from_text(MODEL, "m", "Model", "m.ldr")
    store.save(s)
    return s


def counts(s):
    return {(p.id, p.color): p.qty for p in s.parts}


def test_recolour_changes_the_parts_list_and_the_steps(model):
    s, n = store.recolor("m", "Red", "blue")
    assert n == 3 and counts(s) == {("3001", "blue"): 1, ("3001", "black"): 1, ("9999x", "blue"): 1, ("3003", "blue"): 1}
    assert {pc.color for st in s.steps for pc in st.pieces} == {"blue", "black"}
    s, n = store.recolor("m", "blue", "black", part="3001")             # one part: it joins its black copy
    assert n == 1 and counts(s)[("3001", "black")] == 2 and ("3001", "blue") not in counts(s)
    assert [pc.color for pc in s.steps[0].pieces] == ["black", "black"]
    for bad, why in ((("m", "green", "red"), "has no green"), (("m", "blue", "mauve"), "isn't a colour"),
                     (("m", "blue", "red", "3020"), "has no part 3020 in blue")):
        with pytest.raises(ValueError, match=why):
            store.recolor(*bad)


def test_swap_replaces_a_part_everywhere(model):
    s, n = store.swap_part("m", "9999X", "3002")
    assert n == 1 and ("3002", "red") in counts(s) and not any(p.id == "9999x" for p in s.parts)
    assert [pc.id for pc in s.steps[1].pieces] == ["3002", "3003"]
    s, _ = store.swap_part("m", "3002", "3001")                         # into a part it has: counted together
    assert counts(s)[("3001", "red")] == 2
    with pytest.raises(ValueError, match="no part"):
        store.swap_part("m", "nope", "3001")
    with pytest.raises(ValueError, match="not a part number"):
        store.swap_part("m", "3001", "bad id!")


def test_a_copy_is_its_own_set(model):
    c = store.copy_set("m", "m2")
    assert c.name == "Model (copy)" and counts(c) == counts(model) and len(c.steps) == 2
    store.recolor("m2", "red", "yellow")
    assert counts(store.get("m")) == counts(model)                     # the first is as it was
    for bad in ("m", "m2", "../x"):
        with pytest.raises(ValueError):
            store.copy_set("m", bad)


def test_a_built_in_set_gets_your_own_copy_when_recoloured():
    builtin = store.list_sets()[0]
    colour = builtin.parts[0].color
    store.recolor(builtin.id, colour, "light-bluish-grey")
    assert store.origin(builtin.id) == "changed"
    store.delete(builtin.id)
    assert store.get(builtin.id).parts[0].color == colour


def test_cli_recolor_swap_copy(model, capsys):
    def run(*argv):
        with pytest.raises(SystemExit) as e:
            cli.main(list(argv))
        out = capsys.readouterr()
        return e.value.code, out.out + out.err
    assert run("recolor", "m", "red", "light-bluish-grey") == (0, "m: 3 pieces of red now light bluish grey (cxscale undo m takes it back)\n")
    assert run("swap", "m", "9999x", "3002") == (0, "m: 1 piece of 9999x now 3002 (cxscale undo m takes it back)\n")
    assert run("undo", "m") == (0, "m: the last recolour or swap is taken back\n")
    assert {p.id for p in store.get("m").parts} >= {"9999x"}            # the swap is taken back, the recolour kept
    assert run("undo", "m")[0] == 2                                     # once only
    assert run("copy", "m", "m3", "--name", "Grey model")[1] == "added m3 Grey model: a copy of m\n"
    assert run("recolor", "m", "green", "red")[0] == 2
    assert run("recolor", "nope", "red", "blue")[0] == 2
    assert run("copy", "m", "m3")[0] == 2


def test_the_window_recolours_swaps_and_copies(model):
    c = TestClient(create_app())
    r = c.post("/api/sets/m/recolor", headers=H, json={"from_color": "red", "to_color": "tan"})
    assert r.status_code == 200 and r.json()["changed"] == 3
    r = c.post("/api/sets/m/swap", headers=H, json={"old": "9999x", "new": "3002"})
    assert r.status_code == 200 and r.json()["changed"] == 1
    r = c.post("/api/sets/m/copy", headers=H, json={"id": "m4", "name": ""})
    assert r.status_code == 200 and r.json()["id"] == "m4"
    assert c.post("/api/sets/m/copy", headers=H, json={"id": "m4"}).status_code == 400
    assert c.post("/api/sets/nope/swap", headers=H, json={"old": "a", "new": "b"}).status_code == 404
    assert c.post("/api/sets/m/recolor", headers=H, json={"from_color": "green", "to_color": "red"}).status_code == 400


def test_undo_takes_back_the_last_recolour_or_swap_once(model):
    before = store.get("m")
    store.recolor("m", "red", "blue")
    assert store.can_undo("m")
    assert store.undo_edit("m").model_dump() == before.model_dump()
    assert not store.can_undo("m")
    with pytest.raises(store.UnknownSet):
        store.undo_edit("m")
    store.swap_part("m", "9999x", "3002")
    store.delete("m")                       # deleting forgets it: an undo can't bring the set back
    assert not store.can_undo("m")


def test_undoing_a_built_in_sets_first_change_puts_it_back_as_shipped():
    builtin = store.list_sets()[0]
    store.recolor(builtin.id, builtin.parts[0].color, "light-bluish-grey")
    assert store.origin(builtin.id) == "changed"
    store.undo_edit(builtin.id)
    assert store.origin(builtin.id) == "builtin" and store.get(builtin.id).parts[0].color == builtin.parts[0].color


def test_the_window_takes_back_a_swap(model):
    c = TestClient(create_app())
    assert c.post("/api/sets/m/undo", headers=H).status_code == 404
    assert c.post("/api/sets/m/swap", headers=H, json={"old": "9999x", "new": "3002"}).status_code == 200
    r = c.post("/api/sets/m/undo", headers=H)
    assert r.status_code == 200 and "9999x" in {p.id for p in store.get("m").parts}
