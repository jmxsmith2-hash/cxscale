"""Printed patterns: LDraw colours, stickers, painting a finished mesh, the part cache and the 3MF."""

from pathlib import Path

import numpy as np
import pytest
import trimesh

from cxscale.core.settings import Settings
from cxscale.core.tolerance import Tolerance
from cxscale.library import build, paint, prebuild
from cxscale.library.build import PartBuilder
from cxscale.library.ldraw import Library, part_candidates
from cxscale.outputs import bambu
from cxscale.outputs.threemf import Filament, mesh_block
from cxscale.sets import colors
from cxscale.sets.buildinfo import filament_slots, pattern_filament
from cxscale.sets.model import SetDef
from cxscale.sets.run import build_set

from .helpers import PassThroughRemesher, make_library
from .test_bambu_3mf import parts
from .test_outputs import NS

LDCONFIG = """0 LDraw.org Configuration File
0 !COLOUR Black CODE 0 VALUE #05131D EDGE #595959
0 !COLOUR Blue CODE 1 VALUE #0055BF EDGE #333333
0 !COLOUR Foo_Bar CODE 9999 VALUE #123456 EDGE #000000
0 !COLOUR Broken CODE x VALUE #123456 EDGE #000000
"""


def q(colour, *pts) -> str:
    return f"4 {colour} " + " ".join(str(c) for p in pts for c in p)


def printed_cube(left, right) -> str:
    """A 20 LDU cube cut in two halves at x = 10, so that its top face (z = 20) has a colour on each half."""
    lines = ["0 Printed Cube"]
    for a, b, top in ((0, 10, left), (10, 20, right)):
        lines += [q(16, (a, 0, 0), (b, 0, 0), (b, 0, 20), (a, 0, 20)),
                  q(16, (a, 20, 0), (b, 20, 0), (b, 20, 20), (a, 20, 20)),
                  q(16, (a, 0, 0), (b, 0, 0), (b, 20, 0), (a, 20, 0)),
                  q(top, (a, 0, 20), (b, 0, 20), (b, 20, 20), (a, 20, 20))]
    lines += [q(16, (0, 0, 0), (0, 20, 0), (0, 20, 20), (0, 0, 20)),
              q(16, (20, 0, 0), (20, 20, 0), (20, 20, 20), (20, 0, 20))]
    return "\n".join(lines) + "\n"


def plain_cube(header="0 Plain Cube", extra="") -> str:
    faces = [((0, 0, 0), (20, 0, 0), (20, 0, 20), (0, 0, 20)), ((0, 20, 0), (20, 20, 0), (20, 20, 20), (0, 20, 20)),
             ((0, 0, 0), (20, 0, 0), (20, 20, 0), (0, 20, 0)), ((0, 0, 20), (20, 0, 20), (20, 20, 20), (0, 20, 20)),
             ((0, 0, 0), (0, 20, 0), (0, 20, 20), (0, 0, 20)), ((20, 0, 0), (20, 20, 0), (20, 20, 20), (20, 0, 20))]
    return "\n".join([header, *(q(16, *f) for f in faces)]) + "\n" + extra


# a thin slab 10 x 10 LDU, 0.2 high, on the top of the cube; its top is red (4), the rest takes the part's colour
STICKER = ("0 Sticker Test\n"
           + "\n".join([q(16, (5, 5, 20), (15, 5, 20), (15, 5, 20.2), (5, 5, 20.2)),
                        q(16, (5, 15, 20), (15, 15, 20), (15, 15, 20.2), (5, 15, 20.2)),
                        q(16, (5, 5, 20), (5, 15, 20), (5, 15, 20.2), (5, 5, 20.2)),
                        q(16, (15, 5, 20), (15, 15, 20), (15, 15, 20.2), (15, 5, 20.2)),
                        q(16, (5, 5, 20), (15, 5, 20), (15, 15, 20), (5, 15, 20)),
                        q(4, (5, 5, 20.2), (15, 5, 20.2), (15, 15, 20.2), (5, 15, 20.2))]) + "\n")


def pattern_library(root: Path) -> Library:
    lib = make_library(root)
    (root / "LDConfig.ldr").write_text(LDCONFIG, encoding="latin-1")
    (root / "parts" / "s").mkdir()
    files = {
        "parts/printed.dat": printed_cube(4, 1),
        "parts/plain.dat": plain_cube(),
        "parts/stickered.dat": plain_cube("0 Cube with Sticker", "1 16 0 0 0 1 0 0 0 1 0 0 0 1 s\\sticker1.dat\n"),
        "parts/s/sticker1.dat": STICKER,
        # a sub-file given red: its main-colour quad becomes red, its own blue quad stays blue
        "p/topface.dat": q(16, (0, 0, 20), (10, 0, 20), (10, 20, 20), (0, 20, 20)) + "\n"
                         + q(1, (10, 0, 20), (20, 0, 20), (20, 20, 20), (10, 20, 20)) + "\n",
        "parts/subbed.dat": "0 Sub Test\n1 4 0 0 0 1 0 0 0 1 0 0 0 1 topface.dat\n"
                            + q(16, (0, 0, 0), (20, 0, 0), (20, 20, 0), (0, 20, 0)) + "\n",
        "parts/direct.dat": "0 Direct Colour\n" + q("0x2FF8000", (0, 0, 0), (20, 0, 0), (20, 20, 0), (0, 20, 0)) + "\n"
                            + "3 16 0 0 0 20 0 0 0 20 0\n",
    }
    for name, text in files.items():
        (root / name).write_text(text, encoding="latin-1")
    return lib


def builder(tmp_path) -> PartBuilder:
    return PartBuilder(library=pattern_library(tmp_path / "ld"), remesher=PassThroughRemesher())


# -- LDraw colours ----------------------------------------------------------------------------------------

def test_a_part_with_no_coloured_polygons_has_nothing_painted(tmp_path):
    lib = pattern_library(tmp_path / "ld")
    assert lib.load_painted("plain") is None and lib.load_painted("cube") is None and lib.load_painted("nope") is None


def test_the_polygons_with_a_colour_of_their_own_are_returned_with_their_codes(tmp_path):
    tris, codes = pattern_library(tmp_path / "ld").load_painted("printed")
    assert tris.shape == (4, 3, 3) and sorted(codes.tolist()) == [1, 1, 4, 4]       # a quad is two triangles, one code
    assert (tris[:, :, 2] == 20).all()                                               # only the top face
    assert set(codes[tris[:, :, 0].max(axis=1) <= 10].tolist()) == {4}


def test_a_sub_file_passes_its_colour_to_its_main_colour_polygons_only(tmp_path):
    tris, codes = pattern_library(tmp_path / "ld").load_painted("subbed")
    assert len(tris) == 4
    left = tris[:, :, 0].max(axis=1) <= 10
    assert set(codes[left].tolist()) == {4} and set(codes[~left].tolist()) == {1}


def test_a_direct_colour_is_the_integer_it_spells(tmp_path):
    tris, codes = pattern_library(tmp_path / "ld").load_painted("direct")
    assert len(tris) == 2 and codes.tolist() == [0x2FF8000] * 2                      # the quad; the triangle is plain


def test_colour_names_come_from_ldconfig(tmp_path):
    lib = pattern_library(tmp_path / "ld")
    assert lib.colour(0) == ("Black", "#05131D") and lib.colour(1) == ("Blue", "#0055BF")
    assert lib.colour(77777) is None and lib.colour(16) is None
    assert make_library(tmp_path / "bare").colour(0) is None                         # no LDConfig.ldr


def test_a_code_has_a_name_and_hex_from_the_table_or_the_colour_it_spells():
    assert colors.of_code(4) == ("red", colors.HEX["red"])
    assert colors.of_code(0x2FF8000) == ("rgb-ff8000", "#FF8000")
    assert colors.of_code(0x2000000) == ("rgb-000000", "#000000")
    assert colors.of_code(99999) is None and colors.of_code(0x3000000) is None


def test_the_pattern_filament_is_the_tables_then_the_librarys_then_unknown(tmp_path):
    lib = pattern_library(tmp_path / "ld")
    assert pattern_filament(4, lib) == Filament("red", colors.HEX["red"])
    assert pattern_filament(0x2FF8000, lib) == Filament("rgb-ff8000", "#FF8000")
    assert pattern_filament(9999, lib) == Filament("foo-bar", "#123456")             # only LDConfig knows it
    assert pattern_filament(9999) == Filament(colors.UNKNOWN, colors.hex_of(colors.UNKNOWN))


def test_the_print_colours_join_the_slots_after_the_parts_colours_by_name():
    s = SetDef(id="x", name="x", parts=[{"id": "a", "qty": 3, "color": "yellow"}, {"id": "b", "qty": 1, "color": "red"}])
    red, blue, black, yellow = (Filament(n, colors.hex_of(n)) for n in ("red", "blue", "black", "yellow"))
    names = [f.name for f in filament_slots(s, [red, blue, black, yellow, blue])]
    assert names == ["yellow", "red", "black", "blue"]                               # red and yellow were already there
    assert [f.name for f in filament_slots(s)] == ["yellow", "red"]


# -- stickers ---------------------------------------------------------------------------------------------

def test_a_stickered_part_is_the_base_part_with_the_stickers_print_on_it(tmp_path):
    lib = pattern_library(tmp_path / "ld")
    tris, _ = lib.load_part("stickered")
    assert tris.shape == (12, 3, 3) and tris[:, :, 2].max() == 20                  # the slab (up to 20.2) is not in it
    painted, codes = lib.load_painted("stickered")
    assert len(painted) == 2 and codes.tolist() == [4, 4] and painted[:, :, 2].min() == pytest.approx(20.2)


def test_a_part_number_with_a_sticker_suffix_falls_back_to_the_base_part():
    assert part_candidates("3069bd99") == ["3069bd99", "3069b", "3069"]
    assert part_candidates("3069bp01") == ["3069bp01", "3069b", "3069"]


# -- painting a mesh --------------------------------------------------------------------------------------

def top_pattern(x0, x1, colour):
    """Two pattern triangles on the plane z = 5 over x0..x1 (y runs -6..6), all one colour."""
    a, b, c, d = (x0, -6, 5), (x1, -6, 5), (x1, 6, 5), (x0, 6, 5)
    return np.array([[a, b, c], [a, c, d]], dtype=float), np.array([colour, colour])


def box_and_top():
    box = trimesh.creation.box(extents=[10, 10, 10])
    top = [i for i, f in enumerate(box.faces) if np.allclose(box.vertices[f][:, 2], 5)]
    assert len(top) == 2
    return box, top


def tree_colour(tree, corners, point) -> int:
    """The colour of ``point`` in a face with these corners, by going down the tree."""
    it = iter(tree)

    def read():
        t = next(it)
        return t if t != paint.SPLIT else [read(), read(), read(), read()]

    def inside(tri, p):
        e0, e1, w = tri[1] - tri[0], tri[2] - tri[0], p - tri[0]
        d00, d01, d11, d20, d21 = e0 @ e0, e0 @ e1, e1 @ e1, w @ e0, w @ e1
        den = d00 * d11 - d01 * d01
        v, u = (d11 * d20 - d01 * d21) / den, (d00 * d21 - d01 * d20) / den
        return v >= -1e-9 and u >= -1e-9 and u + v <= 1 + 1e-9

    def go(node, tri):
        if isinstance(node, int):
            return node
        v0, v1, v2 = tri
        m01, m12, m20 = (v0 + v1) / 2, (v1 + v2) / 2, (v2 + v0) / 2
        for child, piece in zip(node, [(v0, m01, m20), (m01, v1, m12), (m12, v2, m20), (m01, m12, m20)], strict=True):
            if inside(piece, point):
                return go(child, piece)
        raise AssertionError("the point is in none of the pieces")

    return go(read(), corners)


def sample(mesh, faces, result, expect, seed=1, n=300):
    """Check ``expect(point) -> colour or None`` (None: do not check) at random points of ``faces``."""
    rng = np.random.default_rng(seed)
    checked = 0
    for i in faces:
        corners = mesh.vertices[mesh.faces[i]]
        for w in rng.dirichlet([1, 1, 1], n):
            p = w @ corners
            want = expect(p)
            if want is None:
                continue
            got = result.get(i, 0)
            got = got if isinstance(got, int) else tree_colour(got, corners, p)
            assert got == want, (i, p, got, want)
            checked += 1
    assert checked > n


def test_a_pattern_over_a_whole_face_gives_the_colour_and_nothing_else_is_painted():
    box, top = box_and_top()
    result = paint.paint_faces(box.vertices, box.faces, *top_pattern(-6, 6, 3), tol_mm=0.3)
    assert result == {i: 3 for i in top}                  # the underside and the four walls are not in it


def test_a_seam_between_two_pattern_triangles_of_one_colour_leaves_no_gap():
    box, top = box_and_top()
    (a, ca), (b, cb) = top_pattern(-6, 0, 2), top_pattern(0, 6, 2)
    result = paint.paint_faces(box.vertices, box.faces, np.concatenate([a, b]), np.concatenate([ca, cb]), tol_mm=0.3)
    assert result == {i: 2 for i in top}                  # four equal pieces merge, so there is no tree


def test_a_face_across_the_edge_of_a_colour_is_a_tree_with_the_right_colour_on_each_side():
    box, top = box_and_top()
    pattern, colours = top_pattern(-6, 0, 1)
    result = paint.paint_faces(box.vertices, box.faces, pattern, colours, tol_mm=0.3)
    assert set(result) == set(top)
    assert all(isinstance(t, list) and t[0] == paint.SPLIT for t in result.values())
    assert paint.colours_used(result) == {1}
    sample(box, top, result, lambda p: 1 if p[0] < -0.6 else 0 if p[0] > 0.6 else None)


def test_two_colours_meeting_in_a_face_both_come_out():
    box, top = box_and_top()
    (a, ca), (b, cb) = top_pattern(-6, 0, 1), top_pattern(0, 6, 2)
    result = paint.paint_faces(box.vertices, box.faces, np.concatenate([a, b]), np.concatenate([ca, cb]), tol_mm=0.3)
    assert paint.colours_used(result) == {1, 2}
    sample(box, top, result, lambda p: 1 if p[0] < -0.6 else 2 if p[0] > 0.6 else None)


def test_a_curved_edge_is_followed_down_to_a_fifth_of_a_millimetre():
    box, top = box_and_top()
    c = np.array([0.0, 0.0, 5.0])
    ring = [c + [2.5 * np.cos(t), 2.5 * np.sin(t), 0] for t in np.linspace(0, 2 * np.pi, 91)]
    pattern = np.array([[c, ring[i], ring[i + 1]] for i in range(90)])             # a disc of radius 2.5
    result = paint.paint_faces(box.vertices, box.faces, pattern, np.ones(90, dtype=int), tol_mm=0.3)
    r = lambda p: float(np.hypot(p[0], p[1]))   # noqa: E731
    sample(box, top, result, lambda p: 1 if r(p) < 2.5 - 0.4 else 0 if r(p) > 2.5 + 0.4 else None, n=1500)
    assert len(result) == 2 and all(len(t) > 50 for t in result.values())          # many small pieces, not a few big ones


def test_a_pattern_further_than_the_tolerance_from_the_surface_paints_nothing():
    box, top = box_and_top()
    pattern, colours = top_pattern(-6, 6, 1)
    pattern[:, :, 2] += 1.0
    assert paint.paint_faces(box.vertices, box.faces, pattern, colours, tol_mm=0.3) == {}
    pattern[:, :, 2] -= 0.85                              # now 0.15 mm above the surface
    assert set(paint.paint_faces(box.vertices, box.faces, pattern, colours, tol_mm=0.3)) == set(top)


def test_a_pattern_only_colours_faces_that_face_the_same_way_as_it_does():
    box = trimesh.creation.box(extents=[10, 10, 10])
    a, b, c, d = (5, -6, -6), (5, 6, -6), (5, 6, 6), (5, -6, 6)                     # on the wall at x = 5
    result = paint.paint_faces(box.vertices, box.faces, np.array([[a, b, c], [a, c, d]], dtype=float),
                               np.array([2, 2]), tol_mm=0.3)
    walls = [i for i, f in enumerate(box.faces) if np.allclose(box.vertices[f][:, 0], 5)]
    assert len(walls) == 2 and result == {i: 2 for i in walls}                      # not the top, which shares an edge


def test_no_pattern_or_no_faces_paints_nothing():
    box = trimesh.creation.box()
    assert paint.paint_faces(box.vertices, box.faces, np.zeros((0, 3, 3)), np.zeros(0, dtype=int), 0.3) == {}
    assert paint.paint_faces(box.vertices, np.zeros((0, 3), dtype=int), *top_pattern(-6, 6, 1), tol_mm=0.3) == {}


def test_the_colours_a_paint_job_uses_leave_out_the_part_itself_and_the_splits():
    assert paint.colours_used({0: 3, 1: [-1, 0, 2, 0, 4], 2: 3}) == {2, 3, 4}
    assert paint.colours_used({}) == set()


# -- the paint code ---------------------------------------------------------------------------------------

def test_a_tree_is_the_code_of_its_four_pieces_followed_by_a_split_digit():
    assert bambu.paint_code([-1, 1, 0, 0, 2]) == "4008" + "3"
    nested = [-1, 0, -1, 1, 1, 0, 3, 0, 2]                # pieces: 0, a split of (1, 1, 0, 3), 0, 2
    assert bambu.paint_code(nested) == "0" + ("4" + "4" + "0" + "0C" + "3") + "0" + "8" + "3"
    assert bambu.paint_code([4]) == "1C" and bambu.paint_code([0]) == "0"


@pytest.mark.parametrize("tree", [[], [1, 2], [-1, 1, 2], [-1, 1, 2, 3, 4, 5], [-1, 0, -1, 1, 1, 0, 3]])
def test_a_malformed_tree_is_refused(tree):
    with pytest.raises(ValueError):
        bambu.paint_code(tree)


def test_a_mesh_takes_paint_as_a_mapping_of_slots_and_trees():
    box = trimesh.creation.box(extents=[10, 10, 10])
    block = mesh_block(box, {0: 2, 1: [-1, 0, 0, 0, 3], 2: 0})
    tris = block.xml.split("<triangle ")[1:]
    assert 'pid="1" p1="1" paint_color="8"' in tris[0]                               # a whole slot: material and paint
    assert 'paint_color="0000C3"' in tris[1] and "pid=" not in tris[1]               # a tree: the paint code alone
    assert "paint_color" not in tris[2] and "paint_color" not in tris[3]
    assert block.painted == {2, 3}
    with pytest.raises(ValueError):
        mesh_block(box, {0: -2})


# -- building a part --------------------------------------------------------------------------------------

def top_faces(mesh):
    z = mesh.vertices[:, 2].max()
    return [i for i, f in enumerate(mesh.faces) if np.allclose(mesh.vertices[f][:, 2], z)]


def test_a_printed_part_is_built_with_its_colours_stored_beside_it(tmp_path):
    r = builder(tmp_path).build(["printed"], 1, Tolerance.NORMAL)[0]
    assert r.status == "ok" and r.watertight and r.paint_colors == [1, 4]
    assert Path(r.file).with_suffix(".paint.json").is_file()
    codes, faces = build.part_paint(r)
    assert codes == [1, 4]
    mesh = trimesh.load(r.file)
    top = top_faces(mesh)
    assert sorted(faces) == sorted(top) and len(top) == 4                            # nothing but the printed face
    for i in top:                                                                    # red (4) is the 2nd code, on the left half
        assert faces[i] == (2 if mesh.vertices[mesh.faces[i]][:, 0].mean() < 4 else 1)


def test_a_plain_part_has_no_paint_and_no_paint_file(tmp_path):
    b = builder(tmp_path)
    for pid in ("plain", "cube"):
        r = b.build([pid], 1, Tolerance.NORMAL)[0]
        assert r.paint_colors == [] and build.part_paint(r) is None
        assert not Path(r.file).with_suffix(".paint.json").exists()


def test_the_paint_survives_the_cache_and_a_new_clearance_makes_its_own(tmp_path):
    b = PartBuilder(library=pattern_library(tmp_path / "ld"), remesher=PassThroughRemesher(), closed=False)
    first = b.build(["printed"], 1, Tolerance.NORMAL)[0]
    again = b.build(["printed"], 1, Tolerance.NORMAL)[0]
    other = b.build(["printed"], 1, Tolerance.LOOSE)[0]
    assert again.cached and again.paint_colors == [1, 4] and build.part_paint(again) == build.part_paint(first)
    assert other.paint_colors == [1, 4] and other.file != first.file and build.part_paint(other) is not None
    assert b.remesher.calls == 1                         # the solid is shared: only the cut and the paint are redone


def test_a_stickered_part_is_the_plain_part_with_the_stickers_print_painted_across_its_faces(tmp_path):
    r = builder(tmp_path).build(["stickered"], 1, Tolerance.NORMAL)[0]
    assert r.status == "ok" and r.watertight and r.tris == 12 and r.volume_mm3 == pytest.approx(512, rel=0.01)
    assert r.paint_colors == [4]
    _, faces = build.part_paint(r)
    mesh = trimesh.load(r.file)
    top = top_faces(mesh)
    assert sorted(faces) == sorted(top) and all(isinstance(t, list) for t in faces.values())      # the red patch crosses both
    inside = lambda p, m: 2 + m <= p[0] <= 6 - m and 2 + m <= p[1] <= 6 - m   # noqa: E731
    outside = lambda p, m: not (2 - m <= p[0] <= 6 + m and 2 - m <= p[1] <= 6 + m)   # noqa: E731
    sample(mesh, top, faces, lambda p: 1 if inside(p, 0.4) else 0 if outside(p, 0.4) else None, n=2000)


# -- the pre-build ----------------------------------------------------------------------------------------

def test_the_pre_build_takes_printed_parts_but_not_stickers_on_their_own(tmp_path):
    pattern_library(tmp_path / "ld")
    ids = prebuild.printable_ids(str(tmp_path / "ld"))
    assert {"printed", "stickered", "subbed", "direct"} <= set(ids)       # sticker1 is in parts/s, which is not listed


# -- a set ------------------------------------------------------------------------------------------------

def printed_set(colour="yellow", part="printed"):
    return SetDef(id="pr", name="Pr", parts=[{"id": part, "qty": 3, "color": colour}])


def read_part(out: Path, file_3mf: str):
    root, _, proj = parts(out / file_3mf)
    names = [b.get("name") for b in root.findall("c:resources/m:basematerials/m:base", NS)]
    painted = [(t.get("pid"), t.get("p1"), t.get("paint_color")) for t in root.findall(".//c:triangle", NS)
               if t.get("paint_color")]
    return names, proj, painted


def test_a_printed_part_in_a_set_has_its_print_on_the_slots_after_the_part_colours(tmp_path):
    r = build_set(printed_set(), 1, builder=builder(tmp_path))
    names, proj, painted = read_part(Path(r.out_dir), r.parts[0].file_3mf)
    assert names == ["yellow", "blue", "red"]                                         # blue (1) before red (4), by name
    assert proj["filament_colour"] == [colors.hex_of(n).upper() for n in names]
    assert sorted(painted) == sorted([("1", "1", "8")] * 2 + [("1", "2", "0C")] * 2)  # two triangles a half, red = slot 3
    assert not r.warnings
    plate, _, _ = parts(Path(r.out_dir) / "plates" / "yellow.3mf")
    assert len([t for t in plate.findall(".//c:triangle", NS) if t.get("paint_color")]) == 4


def test_a_print_in_the_parts_own_colour_is_left_unpainted_and_gets_no_slot(tmp_path):
    b = builder(tmp_path)
    r = build_set(printed_set("red"), 1, builder=b)
    names, proj, painted = read_part(Path(r.out_dir), r.parts[0].file_3mf)
    assert names == ["red", "blue"] and len(proj["filament_colour"]) == 2
    assert sorted(painted) == [("1", "1", "8")] * 2                                   # only the blue half
    r = build_set(printed_set("red", "stickered"), 1, builder=b)                      # a red sticker on a red part
    names, _, _ = read_part(Path(r.out_dir), r.parts[0].file_3mf)
    assert names == ["red"] and not r.warnings


def test_a_sticker_is_painted_as_trees_that_name_no_material(tmp_path):
    r = build_set(printed_set("yellow", "stickered"), 1, builder=builder(tmp_path))
    names, _, painted = read_part(Path(r.out_dir), r.parts[0].file_3mf)
    assert names == ["yellow", "red"] and len(painted) == 2
    assert all(pid is None and p1 is None and code.endswith("3") for pid, p1, code in painted)


def test_a_print_with_more_colours_than_the_ams_holds_is_merged_down_to_fit(tmp_path):
    b = builder(tmp_path)
    r = build_set(printed_set(), 1, builder=b, settings=Settings(ams_slots=2))
    assert any(w.startswith("printed Printed Cube: print reduced from 3 to 2 colours") for w in r.warnings)
    assert not any("its print needs" in w for w in r.warnings)
    assert not any("its print" in w or "print reduced" in w
                   for w in build_set(printed_set(), 1, builder=b, settings=Settings(ams_slots=3)).warnings)
    r = build_set(printed_set("red"), 1, builder=b, settings=Settings(ams_slots=2))
    assert not any("its print" in w for w in r.warnings)                               # red and blue are two


def test_with_the_merge_off_every_print_colour_stays_and_the_ams_warning_says_so(tmp_path):
    b = builder(tmp_path)
    for r in (build_set(printed_set(), 1, builder=b, settings=Settings(ams_slots=2, merge_prints=False)),
              build_set(printed_set(), 1, builder=b, settings=Settings(ams_slots=2), merge_prints=False)):
        assert not any("print reduced" in w for w in r.warnings)
        assert any("its print needs" in w for w in r.warnings)
    r = build_set(printed_set(), 1, builder=b, settings=Settings(ams_slots=2, merge_prints=False), merge_prints=True)
    assert any("print reduced" in w for w in r.warnings)                      # the build's own choice wins
