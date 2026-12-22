import pytest
from pydantic import ValidationError

from cxscale.core.tolerance import Tolerance
from cxscale.sets import colors, importers, store
from cxscale.sets.model import SetDef, SetPart


def make(**kw) -> SetDef:
    base = {"id": "t-1", "name": "Test", "parts": [{"id": "3749", "qty": 2, "color": "yellow"}]}
    return SetDef(**{**base, **kw})


def test_the_excavator_ships_with_the_app():
    s = store.get("42233-6")
    assert len(s.parts) == 20 and s.missing and s.tolerance is Tolerance.NORMAL
    assert [m.id for m in s.missing] == ["yellow-frame", "yellow-wedge", "yellow-lever"]      # the bucket halves are not wanted


def test_the_same_part_and_color_is_merged():
    s = make(parts=[{"id": "3749", "qty": 2, "color": "red"}, {"id": "3749", "qty": 3, "color": "red"},
                    {"id": "3749", "qty": 1, "color": "blue"}])
    assert {(p.color, p.qty) for p in s.parts} == {("red", 5), ("blue", 1)}


@pytest.mark.parametrize("bad", ["../x", "a b", "", "x" * 40])
def test_bad_part_ids_are_refused(bad):
    with pytest.raises(ValidationError):
        SetPart(id=bad)


def test_bad_set_ids_and_scales_are_refused():
    with pytest.raises(ValidationError):
        make(id="../../etc")
    with pytest.raises(ValidationError):
        make(tolerance_by_scale={"1.25x": "loose"})


def test_clearance_per_set_and_scale():
    store.save(make())
    store.set_tolerance("t-1", Tolerance.LOOSE, 3.5)
    store.set_tolerance("t-1", Tolerance.TIGHT)
    s = store.get("t-1")
    assert s.tolerance_for(3.5) is Tolerance.LOOSE
    assert s.tolerance_for(4) is Tolerance.TIGHT


def test_clearance_saved_for_3_24x_loads_back():
    store.save(make())
    store.set_tolerance("t-1", Tolerance.EASY, 3.24)
    s = store.get("t-1")
    assert s.tolerance_by_scale == {"3.24x": Tolerance.EASY}
    assert s.tolerance_for(3.24) is Tolerance.EASY
    assert s.tolerance_for(3.5) is s.tolerance


def test_changing_a_builtin_sets_clearance_keeps_a_copy_of_your_own():
    store.set_tolerance("42233-6", Tolerance.LOOSE, 10)
    assert store.get("42233-6").tolerance_for(10) is Tolerance.LOOSE
    assert store.delete("42233-6")
    assert store.get("42233-6").tolerance_for(10) is Tolerance.NORMAL   # as it shipped


def test_unknown_and_unsafe_set_ids():
    for bad in ("nope", "../x"):
        with pytest.raises(store.UnknownSet):
            store.get(bad)
    assert store.delete("../x") is False


def test_colors():
    assert colors.normalize("Yellow") == "yellow"
    assert colors.normalize("14") == "yellow" and colors.normalize(71) == "light-bluish-gray"
    assert colors.normalize("Dark Bluish Gray") == "dark-bluish-gray"
    assert colors.normalize("chartreuse") == colors.UNKNOWN and colors.normalize(None) == colors.UNKNOWN
    assert colors.hex_of("yellow").startswith("#")
    assert colors.normalize(40) == "trans-black" and colors.normalize("Pearl Light Gray") == "pearl-light-gray"
    assert all(n in colors.HEX for n in colors.BY_CODE.values())


def test_csv_import():
    text = "Part,Color,Quantity,Is Spare\n3749,14,4,False\n32316,Black,2,False\n3705,0,9,True\nbad id,1,1,False\n"
    s = importers.from_csv(text, "csv-1", "From CSV")
    assert {(p.id, p.qty, p.color) for p in s.parts} == {("3749", 4, "yellow"), ("32316", 2, "black")}
    assert "bad id" in s.notes


def test_csv_needs_the_right_columns():
    with pytest.raises(importers.ImportError_):
        importers.from_csv("A,B\n1,2\n", "x", "x")


MPD = """0 FILE main.ldr
1 4 0 0 0 1 0 0 0 1 0 0 0 1 sub.ldr
1 4 0 0 0 1 0 0 0 1 0 0 0 1 sub.ldr
1 14 0 0 0 1 0 0 0 1 0 0 0 1 3749.dat
0 FILE sub.ldr
1 16 0 0 0 1 0 0 0 1 0 0 0 1 32316.dat
1 16 0 0 0 1 0 0 0 1 0 0 0 1 s\\3001s01.dat
"""


def test_ldr_counts_submodels_and_inherits_color():
    s = importers.from_ldr(MPD, "m-1", "Model")
    got = {(p.id, p.color): p.qty for p in s.parts}
    assert got == {("3749", "yellow"): 1, ("32316", "red"): 2, ("3001s01", "red"): 2}


def test_a_model_that_calls_itself_is_refused():
    loop = "0 FILE a.ldr\n1 4 0 0 0 1 0 0 0 1 0 0 0 1 a.ldr\n"
    with pytest.raises(importers.ImportError_):
        importers.from_ldr(loop, "x", "x")


def test_studio_io_files_get_a_helpful_error():
    with pytest.raises(importers.ImportError_, match="Studio"):
        importers.from_text("", "x", "x", "model.io")


def shortcut_library(root):
    from .helpers import CUBE, make_library

    lib = make_library(root)
    parts = root / "parts"
    for pid, name in {"hips": "Minifigure Hips", "legl": "Minifigure Leg Left", "legr": "Minifigure Leg Right",
                      "link": "Chain Link"}.items():
        (parts / f"{pid}.dat").write_text(CUBE.replace("0 Test Cube", f"0 {name}"), encoding="latin-1")
    (parts / "sticker1.dat").write_text("0 Sticker  1 x  2\n", encoding="latin-1")
    (parts / "hipslegs.dat").write_text(
        "0 Minifigure Hips and Legs\n0 Name: hipslegs.dat\n0 !LDRAW_ORG Shortcut UPDATE 2023-03\n"
        "1 16 0 0 0 1 0 0 0 1 0 0 0 1 hips.dat\n1 16 0 12 0 1 0 0 0 1 0 0 0 1 legr.dat\n"
        "1 4 0 12 0 1 0 0 0 1 0 0 0 1 legl.dat\n", encoding="latin-1")      # a red left leg
    (parts / "oldhips.dat").write_text("0 ~Moved to hipslegs\n0 !LDRAW_ORG Part UPDATE 2010-02\n"
                                       "1 16 0 0 0 1 0 0 0 1 0 0 0 1 hipslegs.dat\n", encoding="latin-1")
    (parts / "oldcube.dat").write_text("0 ~Moved to cube\n0 !LDRAW_ORG Part UPDATE 2010-02\n"
                                       "1 16 0 0 0 1 0 0 0 1 0 0 0 1 cube.dat\n", encoding="latin-1")
    (parts / "stickered.dat").write_text("0 Brick with Sticker\n0 !LDRAW_ORG Shortcut\n"
                                         "1 16 0 0 0 1 0 0 0 1 0 0 0 1 cube.dat\n1 16 0 0 0 1 0 0 0 1 0 0 0 1 sticker1.dat\n",
                                         encoding="latin-1")
    (parts / "chain.dat").write_text("0 Chain 10L (Complete)\n0 !LDRAW_ORG Shortcut\n"
                                     + "1 16 0 0 0 1 0 0 0 1 0 0 0 1 link.dat\n" * 10, encoding="latin-1")
    return lib


def test_an_old_number_has_the_name_of_the_part_it_moved_to(tmp_path):
    lib = shortcut_library(tmp_path / "ld")
    parts = tmp_path / "ld" / "parts"
    (parts / "older.dat").write_text("0 ~Moved to oldcube\n", encoding="latin-1")          # moved twice
    (parts / "gone.dat").write_text("0 ~Moved to nowhere\n", encoding="latin-1")          # to a part not there
    (parts / "loop.dat").write_text("0 ~Moved to loop\n", encoding="latin-1")
    assert lib.name("oldcube") == lib.name("cube") == "Test Cube"
    assert lib.name("older") == "Test Cube" and lib.name("oldhips") == "Minifigure Hips and Legs"
    assert lib.name("gone") == "Moved to nowhere" and lib.name("loop") == "Moved to loop"   # as it was


def test_a_shortcut_is_split_into_its_parts_and_others_stay_whole(tmp_path):
    lib = shortcut_library(tmp_path / "ld")
    assert lib.pieces("hipslegs") == [("hips", 16), ("legr", 16), ("legl", 4)]
    assert lib.pieces("oldhips") == [("hips", 16), ("legr", 16), ("legl", 4)]      # an old number is followed
    assert lib.pieces("cube") is None and lib.pieces("oldcube") is None             # one piece
    assert lib.pieces("stickered") is None                                          # the sticker stays on its part
    assert lib.pieces("chain") is None                                              # segments of one thing


def test_a_set_builds_minifigure_legs_as_separate_parts_in_the_sets_color(tmp_path):
    from cxscale.sets.buildinfo import split_shortcuts
    from cxscale.sets.model import SetDef, SetPart

    lib = shortcut_library(tmp_path / "ld")
    s = SetDef(id="t", name="t", parts=[SetPart(id="hipslegs", qty=2, color="black"),
                                         SetPart(id="hips", qty=1, color="black"), SetPart(id="cube", qty=3)])
    out = split_shortcuts(s, lib)
    assert [(p.id, p.qty, p.color) for p in out.parts] == [
        ("hips", 3, "black"), ("legr", 2, "black"), ("legl", 2, "red"), ("cube", 3, s.parts[2].color)]
    assert split_shortcuts(s, None) is s


def test_minifigure_parts_are_known_by_name_or_number():
    from cxscale.sets.minifigures import slots_of

    assert slots_of("Minifigure Torso with SW Darth Vader Pattern", "973psz") == ("torso",)
    assert slots_of("Minifigure Hips", "3815b") == ("hips",)
    assert slots_of("Minifigure Leg Left", "3817c") == ("leg_left",) and slots_of("Minifigure Leg Right", "3816c") == ("leg_right",)
    assert slots_of("Minifigure Hand", "3820") == ("hand_left", "hand_right")
    assert slots_of("FILE 3626cps2.dat", "3626cps2") == ("head",)          # a name line that is no help
    assert slots_of("Minifigure, Head Male Scars Gray (Darth Vader) - Hollow Stud", "3626cps2") == ("head",)
    assert slots_of("Minifigure Hips and Legs (Standing)", "73200b-f1") == ()   # left whole: nothing to place
    assert slots_of("Brick  2 x  2", "3003") == () and slots_of("FILE 97301.dat", "97301") == ()
    # LDraw's own names use a shorter word, sometimes with a comma after it: both are read the same
    assert slots_of("Minifig Torso with SW Darth Vader Pattern", "973psz") == ("torso",)
    assert slots_of("Minifig, Head Male Scars Gray", "3626cps2") == ("head",)


def test_mini_figure_extras_are_known_by_ldraw_short_name():
    from cxscale.sets.minifigures import is_minifigure_part

    assert is_minifigure_part("Minifig Cape Cloth", "522") and is_minifigure_part("Minifigure Helmet", "30380")
    assert not is_minifigure_part("Brick  2 x  2", "3003")


def test_a_color_named_after_a_toy_theme_is_read_by_its_new_name():
    assert colors.normalize("Fabuland Brown") == "clay-brown" and colors.normalize(450) == "clay-brown"


def test_joints_get_at_least_normal_clearance_whatever_the_set_uses():
    from cxscale.sets import minifigures

    assert minifigures.joint_mm(Tolerance.ZERO) == minifigures.joint_mm(Tolerance.PRESS) == Tolerance.NORMAL.mm
    assert minifigures.joint_mm(Tolerance.LOOSE) == Tolerance.LOOSE.mm
    assert minifigures.joint_note(Tolerance.ZERO) and minifigures.joint_note(Tolerance.NORMAL) is None


def test_a_set_with_a_choice_that_cant_be_used_keeps_its_parts_and_steps_and_says_so(capsys):
    """A part's number typed in out of range costs that choice, not the set: it used to vanish from the list."""
    import json

    from cxscale.core.paths import sets_dir

    store.save(make(id="mine-1", name="Mine"))
    path = sets_dir() / "mine-1.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    text = json.dumps({**data, "fits": {"studs": 0.9}, "fits_by_scale": {"2x": {"tubes": 0.1}}})
    path.write_text(text, encoding="utf-8")
    s = store.get("mine-1")
    assert s.name == "Mine" and len(s.parts) == len(data["parts"]) and s.fits == {} and s.fits_by_scale == {"2x": {"tubes": 0.1}}
    err = capsys.readouterr().err
    assert "left out what CXscale can't use: fits" in err and "mine-1.json.bad" in err
    assert (sets_dir() / "mine-1.json.bad").read_text(encoding="utf-8") == text
    assert [x.id for x in store.list_sets()].count("mine-1") == 1 and capsys.readouterr().err == ""   # (told once)


def test_a_set_with_its_parts_wrong_is_left_out_and_said_so(capsys):
    import json

    from cxscale.core.paths import sets_dir

    store.save(make(id="mine-2", name="Mine"))
    path = sets_dir() / "mine-2.json"
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "parts": "lots"}), encoding="utf-8")
    assert "mine-2" not in [x.id for x in store.list_sets()]
    assert "it can't be read (parts), so it is left out" in capsys.readouterr().err
