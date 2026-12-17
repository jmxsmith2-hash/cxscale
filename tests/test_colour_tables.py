"""The brick colour tables (sets/colors.py) hold together, and match LDraw's own colour file when the library is here."""

import re

import pytest

from cxscale.core import settings
from cxscale.sets import colors


def test_every_name_the_tables_give_has_a_colour():
    names = set(colors.HEX)
    for table in (colors.BY_CODE, colors.BY_BRICKLINK, colors.ALIASES):
        missing = {v for v in table.values() if v not in names}
        assert not missing, missing
    assert all(re.fullmatch(r"#[0-9A-F]{6}", h) for h in colors.HEX.values())


def test_names_from_each_standard_read_as_ours():
    assert colors.normalise("Light Bluish Gray") == "light-bluish-grey"          # BrickLink and Rebrickable
    assert colors.normalise("Medium_Stone_Grey") == "light-bluish-grey"          # LEGO
    assert colors.normalise("Light Brown") == "dark-flesh"                       # LDraw's newer name for 86
    assert colors.of_bricklink(56) == "light-pink"                               # BrickLink's Rose Pink
    assert colors.of_bricklink("Royal Blue") == "blue-violet"
    assert colors.normalise(71) == "light-bluish-grey"                           # an LDraw code


@pytest.mark.real
def test_every_code_is_ldraws_own():
    """Each LDraw code here is in LDraw's LDConfig.ldr, and LDraw's name for it reads as the same colour."""
    home = settings.ldraw_dir()
    cfg = home / "LDConfig.ldr" if home else None
    if not cfg or not cfg.is_file():
        pytest.skip("no LDraw library here")
    ldraw = {int(m[2]): m[1] for m in re.finditer(r"!COLOUR\s+(\S+)\s+CODE\s+(\d+)", cfg.read_text(errors="replace"))}
    for code, name in colors.BY_CODE.items():
        assert code in ldraw, f"LDraw has no colour {code} ({name})"
        assert colors.normalise(ldraw[code]) == name, f"LDraw's {code} is {ldraw[code]}, not {name}"
