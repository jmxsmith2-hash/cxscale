"""Plates by building step: the first steps' pieces on the first plates, a few colors shared by object."""

import zipfile
from pathlib import Path

import pytest

from cxscale.core import settings as settings_mod
from cxscale.core.tolerance import Tolerance
from cxscale.outputs import threemf
from cxscale.sets import progress, stepplates, store
from cxscale.sets.model import SetDef
from cxscale.sets.run import build_set

from .test_bambu_3mf import meta_of, parts
from .test_plates import builder

N = Tolerance.NORMAL
EYE = [1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0]


@pytest.fixture(autouse=True)
def plain():
    settings_mod.save(settings_mod.Settings(split_big=False))


def stepped() -> SetDef:
    """Three steps: red cubes, then a blue cube and a bar, then a red cube; one blue cube in no step at all. Six
    small pieces in two colors: one plate printed by object holds them all."""
    def step(*pieces):
        return {"pieces": [{"id": i, "color": c, "matrix": EYE} for i, c in pieces]}
    return SetDef(id="stepped", name="Stepped", parts=[
        {"id": "cube", "qty": 3, "color": "red"}, {"id": "cube", "qty": 2, "color": "blue"},
        {"id": "bar", "qty": 1, "color": "blue"}],
        steps=[step(("cube", "red"), ("cube", "red")), step(("cube", "blue"), ("bar", "blue")), step(("cube", "red"))])


def item(step, slot, size=10.0, height=10.0, copies=1):
    return stepplates.Item(key=(slot, 0), step=step, slot=slot, size=(size, size), height=height, copies=copies)


RULES = stepplates.Rules(radius_mm=72.0, rod_mm=32.5, lid_mm=141.5)
BED = (256.0, 256.0)


def test_light_colors_share_a_plate_printed_by_object_in_step_order():
    items = [item(0, 1), item(0, 2), item(1, 3), item(1, 1, size=60, copies=12)]
    groups = stepplates.plan(items, BED, 6.0, 4, RULES)
    assert [g.steps for g in groups][0] == [0, 1] and groups[0].by_object is False      # red: a plate of its own
    shared = [g for g in groups if g.by_object]
    assert len(shared) == 1 and {items[i].slot for i, _ in shared[0].items} == {2, 3}
    assert sorted(i for g in groups for i, _ in g.items) == [0, 1, 2, 3]               # each piece once
    assert stepplates.plan(items, BED, 6.0, 4, None) and not any(g.by_object for g in
                                                                 stepplates.plan(items, BED, 6.0, 4, None))


def test_a_shared_plate_keeps_to_the_ams_and_to_one_tall_piece():
    many = [item(0, s) for s in range(1, 7)]
    shared = [g for g in stepplates.plan(many, BED, 6.0, 4, RULES) if g.by_object]
    assert all(len({many[i].slot for i, _ in g.items}) <= 4 for g in shared) and shared
    tall = [item(0, 1, height=40), item(0, 2, height=40)]
    assert not any(g.by_object for g in stepplates.plan(tall, BED, 6.0, 4, RULES))     # two above the rod
    one = [item(0, 1, height=40), item(0, 2), item(0, 3)]
    g = next(g for g in stepplates.plan(one, BED, 6.0, 4, RULES) if g.by_object)
    order = stepplates.by_object_order(one, g, RULES)
    assert one[order[-1][0]].height == 40 and [one[i].slot for i, _ in order[:-1]] == [2, 3]


def test_mini_figure_parts_share_plates_with_nothing_else():
    items = [item(0, 1), item(0, 2)]
    figs = [item(0, 1), item(0, 2)]
    for it in figs:
        it.figure = True
    for rules in (None, stepplates.Rules()):
        groups = stepplates.plan([*items, *figs], (256, 256), 6, 4, rules)
        assert sum(len(g.items) for g in groups) == 4
        assert all(len({i >= 2 for i, _ in g.items}) == 1 for g in groups)


def test_a_printed_part_is_never_shared():
    items = [item(0, 1), item(0, 2)]
    items[1].painted = True
    assert not any(g.by_object for g in stepplates.plan(items, BED, 6.0, 4, RULES))


def test_steps_are_batched_in_order_and_a_late_step_never_comes_first():
    items = [item(s, 1 + s % 3, size=80, copies=3) for s in range(8)]
    groups = stepplates.plan(items, BED, 6.0, 4, RULES)
    firsts = [min(g.steps) for g in groups]
    assert firsts == sorted(firsts) and firsts[0] == 0


def test_a_by_object_plate_keeps_the_toolhead_clear_and_says_so_in_the_file(tmp_path):
    import trimesh

    block = threemf.mesh_block(trimesh.creation.box((10, 10, 10)))
    slots = [threemf.Filament("red", "#C91A09"), threemf.Filament("blue", "#0055BF")]
    with threemf.Plate(tmp_path / "p.3mf", "t", slots, bed_mm=(256, 256, 256)) as plate:
        plate.by_object.add(0)
        plate.group_gaps[0] = 72.0
        plate.add(block, "a", 1, 0, copies=3)
        plate.add(block, "b", 2, 0, copies=2)
        plate.add(block, "c", 1, 1, copies=2)             # a plate of its own, by layer
    assert plate.plate_groups == [0, 1]
    spots = [s for (i, _), s in plate.spots.items() if i < 2]
    for a in spots:
        for b in spots:
            if a is not b:
                gap = max(abs(a.x - b.x), abs(a.y - b.y)) - 10
                assert gap >= 72 - 1e-6
    _, model, settings = parts(tmp_path / "p.3mf")
    first, second = model.findall("plate")
    assert meta_of(first).get("print_sequence") == "by object" and "print_sequence" not in meta_of(second)


def test_each_copy_on_a_by_object_plate_is_an_object_of_its_own(tmp_path):
    """Bambu Studio's window orders only an object's first instance on a plate printed by object, and leaves the
    other copies unsliced: there every copy is its own object; elsewhere copies stay instances of one."""
    import re

    import trimesh

    block = threemf.mesh_block(trimesh.creation.box((10, 10, 10)))
    slots = [threemf.Filament("red", "#C91A09"), threemf.Filament("blue", "#0055BF")]
    with threemf.Plate(tmp_path / "p.3mf", "t", slots, bed_mm=(256, 256, 256)) as plate:
        plate.by_object.add(0)
        plate.group_gaps[0] = 20.0
        plate.add(block, "a", 1, 0, copies=2)
        plate.add(block, "b", 2, 0)
        plate.add(block, "c", 1, 1, copies=3)             # by layer: one object, three instances
    with zipfile.ZipFile(tmp_path / "p.3mf") as z:
        model = z.read("3D/3dmodel.model").decode()
        config = z.read("Metadata/model_settings.config").decode()
    items = re.findall(r'<item objectid="(\d+)"', model)
    assert len(items) == 6 and len(re.findall(r"<object id=", model)) == 4
    first, second = config.split("<plate>")[1:]

    def pairs(t):
        return re.findall(r'"object_id" value="(\d+)"/>\s*<metadata key="instance_id" value="(\d+)"', t)

    assert sorted(pairs(first)) == [("2", "0"), ("3", "0"), ("4", "0")]          # a, a again, b: each instance 0
    assert [i for _, i in pairs(second)] == ["0", "1", "2"] and len({o for o, _ in pairs(second)}) == 1


def test_a_build_by_step_puts_the_first_steps_on_the_first_plates(tmp_path):
    s = stepped()
    store.save(s)
    r = build_set(s, 1, N, builder=builder(tmp_path), by_step=True)
    files = sorted(p.name for p in (Path(r.out_dir) / "plates").iterdir())
    assert files == ["by_step.3mf", "plates.txt"]
    assert all(p.file == "plates/by_step.3mf" and p.file_plate == p.number for p in r.plates)
    assert sum(p.pieces for p in r.plates) == 6 == r.accounting["on_plates"]
    firsts = [p.steps[0] for p in r.plates]
    assert firsts == sorted(firsts) and firsts[0] == 1
    assert max(s for p in r.plates for s in p.steps) == 4            # the cube in no step: after the last
    mixed = [p for p in r.plates if p.colors]
    assert mixed and all(p.by_object and len(p.colors) > 1 for p in mixed)
    assert all(x.color in ("red", "blue") for p in mixed for x in p.parts)
    text = (Path(r.out_dir) / "plates" / "plates.txt").read_text()
    assert "printed by object" in text and "steps 1-4" in text
    with zipfile.ZipFile(Path(r.out_dir) / "plates" / "by_step.3mf") as z:
        assert z.read("Metadata/model_settings.config").decode().count('"by object"') == len(mixed)


def test_by_step_is_kept_apart_from_a_normal_build_and_off_without_steps(tmp_path):
    s = stepped()
    store.save(s)
    normal = build_set(s, 1, N, builder=builder(tmp_path / "a"))
    assert not any(p.steps for p in normal.plates) and normal.plates[0].file != "plates/by_step.3mf"
    stepped_build = build_set(s, 1, N, builder=builder(tmp_path / "b"), by_step=True)
    assert not stepped_build.unchanged and stepped_build.fingerprint != normal.fingerprint
    plain = s.model_copy(update={"steps": [], "id": "plain"})
    assert not any(p.steps for p in build_set(plain, 1, N, builder=builder(tmp_path / "c"), by_step=True).plates)


def test_the_tracker_counts_a_shared_plate_by_each_pieces_color(tmp_path):
    s = stepped()
    store.save(s)
    r = build_set(s, 1, N, builder=builder(tmp_path), by_step=True)
    mixed = next(p for p in r.plates if p.colors)
    v = progress.check_off("stepped", 1, N, mixed.number)
    assert v.pieces_printed == mixed.pieces
    state = next(p for p in v.plates if p.number == mixed.number)
    assert state.by_object and state.colors == mixed.colors and all(x["color"] for x in state.parts)
    blue = next(x for x in mixed.parts if x.color == "blue")
    v = progress.fail("stepped", 1, N, blue.id, "blue")
    assert v.failed[0]["color"] == "blue"
    assert [(c["color"], c["pieces"]) for c in v.colors_left] == [("blue", 1)]    # the failed one, to reprint


def test_the_window_and_command_line_turn_it_on(tmp_path, capsys):
    from fastapi.testclient import TestClient

    from cxscale import cli
    from cxscale.app.server import create_app

    store.save(stepped())
    c, h = TestClient(create_app()), {"X-CXscale": "1"}
    assert c.put("/api/settings/plates-by-step", json={"on": True}, headers=h).json() == {"plates_by_step": True}
    state = c.get("/api/state").json()
    assert state["setup"]["plates_by_step"] is True
    assert next(x for x in state["sets"] if x["id"] == "stepped")["steps"] == 3
    assert settings_mod.load().plates_by_step
    with pytest.raises(SystemExit):
        cli.main(["build", "stepped", "--by-step", "--help"])
    assert "--by-step" in capsys.readouterr().out

