"""A model's stickers printed on the parts they're stuck to (sets/stickers.py): found on the right piece, written as
a stickered part, built as the plain part with the sticker's print painted on, and drawn so in the 3D model."""

import re
import struct
import zipfile

import pytest

from cxscale.core import settings as settings_mod
from cxscale.core.tolerance import Tolerance
from cxscale.library.build import PartBuilder
from cxscale.library.ldraw import Library, stuck_dir
from cxscale.library.notes import SolidNote
from cxscale.sets import importers, model3d, stickers, store
from cxscale.sets.buildinfo import out_folder
from cxscale.sets.run import build_set

from .helpers import PassThroughRemesher, make_library

# a 16 x 16 sticker, a quarter of an LDU thick, its print (a black square) on its top (LDraw's -y)
STICKER = """0 Sticker 0.8 x 0.8 with Black Square
4 16 -8 0 -8 8 0 -8 8 0 8 -8 0 8
4 16 -8 -0.25 -8 -8 -0.25 8 8 -0.25 8 8 -0.25 -8
4 0 -4 -0.26 -4 -4 -0.26 4 4 -0.26 4 4 -0.26 -4
"""

# two cubes (0 to 20 each way), a sticker on the top of the first and on the side of the second, one on nothing
MODEL = """0 Stickers
1 4 0 0 0 1 0 0 0 1 0 0 0 1 cube.dat
1 15 10 0 10 1 0 0 0 1 0 0 0 1 sticker1.dat
0 STEP
1 1 40 0 0 1 0 0 0 1 0 0 0 1 cube.dat
1 16 60 10 10 0 1 0 -1 0 0 0 0 1 sticker1.dat
1 15 300 -200 0 1 0 0 0 1 0 0 0 1 sticker1.dat
0 STEP
"""


@pytest.fixture
def lib(tmp_path) -> Library:
    library = make_library(tmp_path / "ld")
    (library.root / "parts" / "sticker1.dat").write_text(STICKER, encoding="latin-1")
    st = settings_mod.load()
    st.ldraw_dir = str(library.root)
    settings_mod.save(st)
    return library


def test_each_sticker_goes_on_the_piece_its_stuck_to(lib):
    s = importers.from_ldr(MODEL, "stk", "")
    out, done = stickers.stick(s, lib)
    assert (done.parts, done.stickers, done.loose) == (2, 2, ["sticker1 Sticker 0.8 x 0.8 with Black Square"])
    ids = [[pc.id for pc in st.pieces] for st in out.steps]
    assert len(ids) == 2 and all(len(x) == 1 for x in ids)
    top, side = ids[0][0], ids[1][0]
    assert re.fullmatch(r"cube-st[0-9a-f]{8}", top) and re.fullmatch(r"cube-st[0-9a-f]{8}", side) and top != side
    assert sorted((p.id, p.color, p.qty) for p in out.parts) == sorted([(top, "red", 1), (side, "blue", 1)])
    text = (stuck_dir() / f"{top}.dat").read_text(encoding="latin-1")
    assert text.splitlines()[0] == "0 Test Cube with Sticker 0.8 x 0.8 with Black Square"
    assert "1 16 0 0 0 1 0 0 0 1 0 0 0 1 cube.dat" in text
    assert "1 15 10 0 10 1 0 0 0 1 0 0 0 1 sticker1.dat" in text       # where it is on the cube, in its colour
    side_text = (stuck_dir() / f"{side}.dat").read_text(encoding="latin-1")
    assert "1 16 20 10 10 0 1 0 -1 0 0 0 0 1 sticker1.dat" in side_text   # the model's colour 16: the cube's
    # the same again is the same part (and file); a model with no stickers is left alone
    assert stickers.stick(s, lib)[0].part_ids() == out.part_ids()
    plain = importers.from_ldr("1 4 0 0 0 1 0 0 0 1 0 0 0 1 cube.dat\n0 STEP\n1 4 0 -20 0 1 0 0 0 1 0 0 0 1 cube.dat\n", "p", "")
    assert stickers.stick(plain, lib)[0] is plain


def test_a_stickered_piece_has_the_plain_parts_shape_and_the_stickers_print(lib):
    out, _ = stickers.stick(importers.from_ldr(MODEL, "stk", ""), lib)
    top = out.steps[0].pieces[0].id
    fresh = Library(lib.root)               # another library (the instructions' own, say) finds the part too
    assert fresh.shape_of(top) == "cube" and fresh.shape_of("cube") == "cube"
    shape, plain = fresh.load_part(top)[0], fresh.load_part("cube")[0]
    assert sorted(map(tuple, shape.reshape(-1, 9).round(4))) == sorted(map(tuple, plain.reshape(-1, 9).round(4)))
    tris, codes = fresh.load_painted(top)
    assert set(codes.tolist()) == {0, 15}           # the black square on a white sticker
    assert tris[:, :, 1].max() <= 0 and tris[:, :, 1].min() >= -0.3      # on the cube's top


def test_a_build_prints_the_sticker_on_its_part(lib):
    s = importers.from_ldr(MODEL, "stk", "")
    store.save(s)
    builder = PartBuilder(library=lib, remesher=PassThroughRemesher())
    build_set(importers.from_ldr("1 4 0 0 0 1 0 0 0 1 0 0 0 1 cube.dat\n", "plain", ""), 2, Tolerance.NORMAL, builder=builder)
    b = build_set(s, 2, Tolerance.NORMAL, builder=builder)
    ids = {p.id for p in b.parts}
    assert len(ids) == 2 and all(i.startswith("cube-st") for i in ids)
    assert any("sticker1" in w and "left out" in w for w in b.warnings)
    wt = builder.watertight_dir()
    for pid in ids:                                 # the cube's solid, not remeshed again
        note = SolidNote.read(wt, pid)
        assert note.ldraw_id == pid and note.solid == SolidNote.read(wt, "cube").solid
    with zipfile.ZipFile(out_folder("stk", 2, Tolerance.NORMAL) / "plates" / "all_colours.3mf") as z:
        model = "".join(z.read(n).decode() for n in z.namelist() if n.endswith(".model"))
    assert "paint_color=" in model                  # the sticker's print, painted on


def test_the_3d_model_draws_the_sticker(lib):
    store.save(importers.from_ldr(MODEL, "stk", ""))
    sc = model3d.scene(store.get("stk"), 2)
    assert len(sc.pieces) == 2 and all(p.part.startswith("cube-st") for p in sc.pieces)
    data = model3d.geometry(sc.pieces[0].part, lib)
    nv, nt = struct.unpack("<II", data[4:12])
    at = 12 + nv * 12 + nt * 12
    assert data[at:at + 4] == model3d.PRINT
    n = struct.unpack("<I", data[at + 4:at + 8])[0]
    assert len(data) == at + 8 + n * 40
    cube = model3d.geometry("cube", lib)
    nv, nt = struct.unpack("<II", cube[4:12])
    assert len(cube) == 12 + nv * 12 + nt * 12          # a plain part has no print


@pytest.mark.real
@pytest.mark.smoke
def test_a_real_sticker_paints_as_ldraws_own_stickered_part():
    """With the real LDraw library: tile 3069b with sticker 821420a on it in a model paints just as LDraw's own
    3069bd01 (the same tile and sticker) does, turned with the tile wherever the model puts it."""
    root = settings_mod.ldraw_dir()
    if root is None:
        pytest.skip("LDraw not found")
    library = Library(root)
    model = ("1 4 10 -8 30 0 0 1 0 1 0 -1 0 0 3069b.dat\n1 16 10 -8 30 0 0 1 0 1 0 -1 0 0 821420a.dat\n0 STEP\n"
             "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 STEP\n")
    out, done = stickers.stick(importers.from_ldr(model, "real-stk", ""), library)
    assert (done.parts, done.stickers, done.loose) == (1, 1, [])
    tile = out.steps[0].pieces[0].id
    ours, theirs = library.load_painted(tile), library.load_painted("3069bd01")
    key = lambda t: sorted(map(tuple, t.reshape(-1, 9).round(3)))      # noqa: E731
    assert key(ours[0]) == key(theirs[0]) and sorted(ours[1].tolist()) == sorted(theirs[1].tolist())


def _painted(set_id: str) -> str:
    with zipfile.ZipFile(out_folder(set_id, 2, Tolerance.NORMAL) / "plates" / "all_colours.3mf") as z:
        return "".join(z.read(n).decode() for n in z.namelist() if n.endswith(".model"))


def test_a_model_with_no_step_lines_keeps_its_places_and_prints_its_stickers(lib):
    """A model file with no STEP lines (many MOCs) has no building steps, but each piece keeps its place: in the
    3D model as the set's own, and for its stickers, printed on their pieces as a model with steps has them."""
    s = importers.from_ldr(MODEL.replace("0 STEP\n", ""), "nostep", "")
    assert not s.steps and s.placed_own and len(s.placed) == 1 and len(s.placed[0].pieces) == 5
    store.save(s)
    sc = model3d.scene(store.get("nostep"), 2)
    assert sc.layout == "model" and len(sc.pieces) == 2 and all(p.part.startswith("cube-st") for p in sc.pieces)
    with pytest.raises(ValueError, match="its own model file"):
        store.unplace("nostep")
    with pytest.raises(ValueError, match="have places already"):
        store.place("nostep", importers.model_steps("m.ldr", MODEL))
    builder = PartBuilder(library=lib, remesher=PassThroughRemesher())
    b = build_set(store.get("nostep"), 2, Tolerance.NORMAL, builder=builder)
    assert {p.id[:7] for p in b.parts} == {"cube-st"} and "paint_color=" in _painted("nostep")


def test_a_model_put_with_a_parts_list_prints_its_stickers(lib):
    """A parts list (from Rebrickable, say) has the sticker sheet, not each sticker: the model put with it keeps its
    stickers anyway, and a build prints them on the pieces they're stuck to."""
    store.save(importers.from_text("Part,Color,Quantity\ncube,4,1\ncube,1,1\n", "plist", "List", "l.csv"))
    builder = PartBuilder(library=lib, remesher=PassThroughRemesher())
    plain = build_set(store.get("plist"), 2, Tolerance.NORMAL, builder=builder)
    assert {p.id for p in plain.parts} == {"cube"}
    s, done = store.place("plist", importers.model_steps("m.ldr", MODEL))
    assert (done.pieces, done.stickers, done.dropped, done.left) == (2, 3, 0, 0)
    assert sorted(p.id for p in s.parts) == ["cube", "cube"]              # the list itself as it was
    sc = model3d.scene(store.get("plist"), 2)
    assert sc.layout == "placed" and len(sc.pieces) == 2 and all(p.part.startswith("cube-st") for p in sc.pieces)
    b = build_set(store.get("plist"), 2, Tolerance.NORMAL, builder=builder)
    assert not b.unchanged and {p.id[:7] for p in b.parts} == {"cube-st"} and "paint_color=" in _painted("plist")
    assert any("sticker1" in w and "left out" in w for w in b.warnings)     # the one on nothing
    store.unplace("plist")                                                  # and back to plain without it
    assert {p.id for p in build_set(store.get("plist"), 2, Tolerance.NORMAL, builder=builder).parts} == {"cube"}


def test_parts_that_arent_stickers_and_arent_in_the_list_are_still_left_out(lib):
    store.save(importers.from_text("Part,Color,Quantity\ncube,4,1\n", "plist2", "List", "l.csv"))
    _, done = store.place("plist2", importers.model_steps("m.ldr", MODEL), is_sticker=lambda pid: False)
    assert (done.pieces, done.stickers, done.dropped) == (1, 0, 4)     # the blue cube, and the stickers taken as parts
    assert stickers.test(lib)("sticker1") and not stickers.test(lib)("cube")
