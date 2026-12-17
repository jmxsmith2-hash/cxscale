"""CXscale once spelled its names the British way (light-bluish-grey, any_colour, centre). What it saved then, and
what people write that way, is still read: as today's names."""

import numpy as np

from cxscale.core.settings import Settings
from cxscale.library import fits
from cxscale.outputs.fittest import FitPiece
from cxscale.sets import booklet, colors, importers
from cxscale.sets.buildinfo import PlateInfo, PlatePart
from cxscale.sets.model import SetDef
from cxscale.sets.progress import Tracked


def test_a_british_color_name_is_read_as_todays():
    assert colors.normalize("light-bluish-grey") == "light-bluish-gray"
    assert colors.normalize("Dark Bluish Grey") == "dark-bluish-gray"
    assert colors.normalize("grey") == "light-gray"
    assert colors.renamed("very-light-grey") == "very-light-gray"
    assert colors.renamed("red") == "red" and colors.renamed("greyish-nothing") == "greyish-nothing"


def test_a_set_saved_with_any_colour_and_grey_parts_loads():
    s = SetDef.model_validate({"id": "old", "name": "Old", "any_colour": True,
                               "parts": [{"id": "3001", "qty": 2, "color": "light-bluish-grey"}]})
    assert s.any_color is True and s.parts[0].color == "light-bluish-gray"
    assert "any_colour" not in s.model_dump_json()


def test_a_build_and_its_tracker_saved_with_grey_still_agree():
    plate = PlateInfo(number=1, color="dark-bluish-grey", file="plates/x.3mf", file_plate=1, pieces=1,
                      parts=[PlatePart(id="3001", name="Brick 2 x 4", copies=1, color="light-grey")],
                      colors=["dark-bluish-grey", "red"])
    assert plate.color == "dark-bluish-gray" and plate.colors == ["dark-bluish-gray", "red"]
    assert plate.parts[0].color == "light-gray"
    t = Tracked(printed={"3001|light-bluish-grey": 2, "3001|light-bluish-grey|piece 2 of 3": 1, "3002|red": 1},
                failed={"3003|dark-grey": 1})
    assert t.printed == {"3001|light-bluish-gray": 2, "3001|light-bluish-gray|piece 2 of 3": 1, "3002|red": 1}
    assert t.failed == {"3003|dark-gray": 1}


def test_filament_on_hand_saved_as_grey_counts_as_gray():
    st = Settings.model_validate({"filament_on_hand": {"light-bluish-grey": 800.0, "red": 200.0}})
    assert st.filament_on_hand == {"light-bluish-gray": 800.0, "red": 200.0}


def test_a_parts_list_or_step_list_with_a_colour_column_is_read():
    s = importers.from_csv("Part,Colour,Quantity\n3001,Light Bluish Grey,4\n", "c", "C")
    assert [(p.id, p.color, p.qty) for p in s.parts] == [("3001", "light-bluish-gray", 4)]
    steps = booklet.from_csv("step,part,colour,qty\n1,3001,dark-bluish-grey,2\n")
    assert [(p.id, p.color, p.qty) for p in steps[0].parts] == [("3001", "dark-bluish-gray", 2)]


def test_a_fit_test_saved_with_labelled_and_overrides_with_centre_are_read():
    assert FitPiece.model_validate({"joint": "stud", "labelled": True}).labeled is True
    assert FitPiece(joint="stud", labeled=True).labeled is True
    gear = {"axle": [0, 0, 1], "first": [1, 0, 0], "teeth": 8, "root": 10}
    old, new = fits._stated_gear(gear | {"centre": [5, 0, 0]}), fits._stated_gear(gear | {"center": [5, 0, 0]})
    assert len(old) == 8 and np.allclose(old, new) and np.allclose(old[0], [15, 0, 0])
