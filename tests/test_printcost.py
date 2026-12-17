"""What a printed pattern costs (filament changes, purge, time), worked out before slicing, and printing a part
plain."""
from collections import Counter

import numpy as np
import pytest
import trimesh

from cxscale import cli
from cxscale.outputs import bambu, printcost
from cxscale.sets import store
from cxscale.sets.model import SetDef
from cxscale.sets.run import build_set

from .test_patterns import builder, printed_set

LAYER = 0.2


def box(h=2.0):
    """A 10 x 10 box ``h`` tall standing on z = 0."""
    m = trimesh.creation.box((10, 10, h))
    m.apply_translation((0, 0, h / 2))
    return m


def faces_where(m, test):
    return [int(i) for i in np.flatnonzero(test(m.face_normals))]


def test_a_print_down_a_side_colours_every_layer_and_changes_once_a_layer():
    m = box(2.0)                                                     # 10 layers
    side = faces_where(m, lambda n: n[:, 0] > 0.9)
    layers = printcost.layer_colours(m, {f: 2 for f in side}, LAYER)
    assert len(layers) == 10 and all(lay == {0, 2} for lay in layers)
    pairs = printcost.changes(layers)
    assert sum(pairs.values()) == 10 and set(pairs) == {(0, 2), (2, 0)}      # each layer ends on what the next starts with


def test_a_print_on_top_colours_only_the_top_shell():
    m = box(4.0)                                                     # 20 layers; the top shell is 5 (1 mm)
    top = faces_where(m, lambda n: n[:, 2] > 0.9)
    layers = printcost.layer_colours(m, {f: 3 for f in top}, LAYER)
    assert [i for i, lay in enumerate(layers) if 3 in lay] == list(range(15, 20))
    under = faces_where(m, lambda n: n[:, 2] < -0.9)                 # a print underneath: the bottom shell
    layers = printcost.layer_colours(m, {f: 3 for f in under}, LAYER)
    assert [i for i, lay in enumerate(layers) if 3 in lay] == [0, 1, 2, 3]


def test_a_face_painted_in_pieces_counts_each_piece_where_it_is():
    m = trimesh.Trimesh([[0, 0, 0], [10, 0, 0], [0, 0, 4]], [[0, 1, 2]], process=False)
    # split once: the piece at the first corner (z 0 to 2) is slot 2, the rest the part's own colour
    layers = printcost.layer_colours(m, {0: [-1, 2, 0, 0, 0]}, LAYER)
    assert [i for i, lay in enumerate(layers) if 2 in lay] == list(range(0, 11))     # 0 to 2 mm, and the layer at 2
    assert printcost._pieces([-1, -1, 1, 0, 0, 0, 0, 0, 0], (0.0, 4.0, 8.0))[0] == (1, 0.0, 2.0)


def test_layers_with_three_colours_change_twice_and_the_cost_follows_the_flush_table():
    layers = [frozenset({0, 1, 2})] * 3
    pairs = printcost.changes(layers)
    assert sum(pairs.values()) == 6                                  # two a layer
    colours = {0: "#FFFFFF", 1: "#000000", 2: "#FF0000"}
    c = printcost.cost(pairs, colours, 110.0)
    grams = sum(k * bambu.flush_mm3(colours[a], colours[b], 110.0) for (a, b), k in pairs.items()) * printcost.PLA_G_PER_MM3
    assert c["changes"] == 6 and c["purge_g"] == pytest.approx(grams, abs=0.05)
    hours = (6 * printcost.SECONDS_PER_CHANGE + grams * printcost.SECONDS_PER_GRAM) / 3600
    assert c["hours"] == pytest.approx(hours, abs=0.01)
    assert printcost.cost(printcost.as_list(pairs), colours, 110.0) == c                  # as kept in JSON
    assert printcost.cost(Counter(), colours) == {"changes": 0, "purge_g": 0.0, "hours": 0.0}


def test_a_printed_part_in_a_build_says_what_its_print_costs(tmp_path):
    r = build_set(printed_set(), 1, builder=builder(tmp_path))
    p = r.parts[0]
    assert p.print_changes > 0 and p.print_purge_g > 0 and p.print_hours > 0 and not p.plain


def test_a_part_printed_plain_has_no_print_and_the_build_says_why_it_was_made_again(tmp_path):
    b = builder(tmp_path)
    first = build_set(printed_set(), 1, builder=b)
    s = printed_set().model_copy(update={"plain": ["printed"]})
    r = build_set(s, 1, builder=b)
    p = r.parts[0]
    assert p.plain and p.print_changes == 0 and not r.unchanged
    assert "the parts printed plain" in r.built_again_for
    from .test_patterns import read_part
    names, _, painted = read_part(__import__("pathlib").Path(r.out_dir), p.file_3mf)
    assert names == ["yellow"] and painted == []
    assert first.parts[0].print_changes > 0


def test_a_set_with_nothing_printed_plain_keeps_its_fingerprint():
    s = SetDef(id="a", name="A", parts=[{"id": "3001", "qty": 1, "color": "red"}])
    assert "plain" not in s.model_dump(mode="json", exclude={"plain"})


def test_plain_is_kept_on_the_set_and_said_by_the_command(capsys):
    store.save(printed_set())
    with pytest.raises(SystemExit) as e:
        cli.main(["plain", "pr", "printed"])
    assert e.value.code == 0 and "printed plain" in capsys.readouterr().out
    assert store.get("pr").plain == ["printed"]
    with pytest.raises(SystemExit) as e:
        cli.main(["plain", "pr", "printed", "--off"])
    assert e.value.code == 0 and store.get("pr").plain == []
    with pytest.raises(SystemExit) as e:
        cli.main(["plain", "pr", "nosuch"])
    assert e.value.code == 2 and "has no part nosuch" in capsys.readouterr().err
