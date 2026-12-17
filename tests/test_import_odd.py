"""Parts lists and models as people's files really come: spreadsheets saved with semicolons, quantities that
aren't numbers, LEGO's own colour names, damaged Studio files. Each is read, or refused with a reason; none
crashes, and nothing saved is a set that can't be read back."""

import io
import zipfile

import pytest

from cxscale.sets import colors, importers, store
from cxscale.sets.model import MAX_QTY, SetDef, SetPart

CUBE = "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n"


@pytest.mark.parametrize("text", ["Part;Color;Quantity\n3001;4;2\n", "Part\tColor\tQuantity\n3001\t4\t2\n",
                                  "\n\nPart,Color,Quantity\n3001,4,2\n", "Part,Color,Quantity\n3001,4,2,extra,more\n",
                                  "Part,Color,Quantity\n3001,4,2.0\n3002,4\n"])
def test_spreadsheet_csvs_are_read(text):
    s = importers.from_text(text, "x", "", "a.csv")
    assert [(p.id, p.color, p.qty) for p in s.parts][0] == ("3001", "red", 2)


@pytest.mark.parametrize("qty, why", [("inf", "no usable quantity"), ("nan", "no usable quantity"),
                                      ("1e12", "more than 1,000,000 pieces"), ("0", "quantity under 1")])
def test_a_quantity_that_cant_be_used_is_refused_with_why(qty, why):
    with pytest.raises(importers.ImportError_, match=f"3001: {why}"):
        importers.from_text(f"Part,Color,Quantity\n3001,4,{qty}\n", "x", "", "a.csv")
    xml = f"<INVENTORY><ITEM><ITEMTYPE>P</ITEMTYPE><ITEMID>3001</ITEMID><MINQTY>{qty}</MINQTY></ITEM></INVENTORY>"
    with pytest.raises(importers.ImportError_, match=why):
        importers.from_text(xml, "x", "", "a.xml")


def test_a_wanted_list_with_a_namespace_is_read():
    xml = '<INVENTORY xmlns="http://x"><ITEM><ITEMID>3001</ITEMID><COLOR>5</COLOR><MINQTY>2</MINQTY></ITEM></INVENTORY>'
    assert [(p.id, p.color, p.qty) for p in importers.from_text(xml, "x", "", "a.xml").parts] == [("3001", "red", 2)]


def test_more_than_the_most_of_one_part_is_refused_not_saved_unreadable():
    half = MAX_QTY // 2 + 1
    with pytest.raises(ValueError, match="more than"):
        importers.from_text(f"Part,Color,Quantity\n3001,4,{half}\n3001,red,{half}\n", "big", "", "a.csv")
    s = SetDef(id="big", name="Big", parts=[SetPart(id="3001", qty=12000, color="red")])     # a big mosaic
    store.save(s)
    assert store.get("big").parts[0].qty == 12000
    with pytest.raises(ValueError):          # one made without checks (as an edit might) isn't written
        store.save(s.model_copy(update={"parts": [SetPart.model_construct(id="3001", qty=MAX_QTY + 1, color="red")]}))
    assert store.get("big").parts[0].qty == 12000                      # the old file left as it was


@pytest.mark.parametrize("name, want", [("Bright Red", "red"), ("Medium Stone Grey", "light-bluish-grey"),
                                        ("Dark Stone Gray", "dark-bluish-grey"), ("Transparent Red", "trans-red"),
                                        ("Tr. Blue", "trans-dark-blue"), ("Brick Yellow", "tan"), ("Red", "red"),
                                        ("Dark Green", "dark-green"), ("0x2FF0000", "red"), ("0x3FFFFFF", "trans-clear"),
                                        ("0x2ZZ0000", "unknown")])
def test_colour_names(name, want):
    assert colors.normalise(name) == want


def test_a_models_direct_colours_and_unreadable_lines_are_said():
    r = importers.ImportReport()
    s = importers.from_text("1 0x2FF0000 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n1 4 nan 0 0 1 0 0 0 1 0 0 0 1 3002.dat\n"
                            "1 4 a b c 1 0 0 0 1 0 0 0 1 3003.dat\n", "x", "", "a.ldr", r)
    assert [(p.id, p.color) for p in s.parts] == [("3001", "red")] and s.placed_own
    assert r.lines() == ["colour 0x2FF0000: no LDraw match, used red (1 piece)",
                         "left out: 3002.dat (1 piece): its line's numbers can't be read",
                         "left out: 3003.dat (1 piece): its line's numbers can't be read"]
    with pytest.raises(importers.ImportError_, match="no pieces with places"):
        importers.model_steps("a.ldr", "1 4 inf 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n")


def test_a_damaged_studio_file_is_said_to_be():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("model.ldr", CUBE * 200)
    d = bytearray(b.getvalue())
    at = d.find(b"model.ldr") + 9
    for k in range(at + 5, at + 25):
        d[k] ^= 0xFF
    with pytest.raises(importers.ImportError_, match="damaged"):
        importers.from_io(bytes(d), "x", "")
