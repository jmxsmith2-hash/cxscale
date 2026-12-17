"""The set as a 3D model (sets/model3d.py and the window's #model page): where each piece goes, in which colour,
whether it is printed yet, and each part's shape for the window to draw."""

import struct

import numpy as np
import pytest
from fastapi.testclient import TestClient

from cxscale.app.server import create_app
from cxscale.core import settings as settings_mod
from cxscale.core.paths import cache_dir
from cxscale.core.tolerance import Tolerance
from cxscale.library.build import PartBuilder
from cxscale.sets import colors, importers, model3d, progress, store
from cxscale.sets.buildinfo import out_folder
from cxscale.sets.run import build_set

from .helpers import PassThroughRemesher, make_library

H = {"X-CXscale": "1"}

# three cubes in two steps: two side by side, one on top (LDraw's y is down), the top one see-through
HOUSE = """0 Cubes
1 4 0 0 0 1 0 0 0 1 0 0 0 1 cube.dat
1 14 20 0 0 1 0 0 0 1 0 0 0 1 cube.dat
0 STEP
1 47 10 -20 0 1 0 0 0 1 0 0 0 1 cube.dat
0 STEP
"""


@pytest.fixture
def lib(tmp_path):
    library = make_library(tmp_path / "ld")
    st = settings_mod.load()
    st.ldraw_dir = str(library.root)
    settings_mod.save(st)
    return library


def _boxes(sc):
    """Each piece's box on the floor, in LDraw units: (low corner, high corner)."""
    out = []
    for p in sc.pieces:
        lo, hi = (np.array(c) for c in sc.parts[p.part])
        m = np.array(p.matrix).reshape(4, 4)
        corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
        placed = corners @ m[:3, :3].T + m[:3, 3]
        out.append((placed.min(axis=0), placed.max(axis=0)))
    return out


def test_a_model_puts_each_piece_where_its_file_does_in_its_colour(lib):
    s = importers.from_ldr(HOUSE, "cubes", "")
    store.save(s)
    sc = model3d.scene(s, 2)
    assert (sc.layout, sc.steps, sc.mm_per_ldu, sc.scale_label) == ("model", 2, 0.8, "2x")
    assert [(p.part, p.color, p.step, p.trans) for p in sc.pieces] == [
        ("cube", "red", 0, False), ("cube", "yellow", 0, False), ("cube", "trans-clear", 1, True)]
    assert [p.matrix[3] for p in sc.pieces] == [0, 20, 10]
    assert [p.matrix[7] for p in sc.pieces] == [0, 0, -20]
    assert all(p.hex == colors.hex_of(p.color) for p in sc.pieces)
    assert sc.parts == {"cube": [[0.0, 0.0, 0.0], [20.0, 20.0, 20.0]]}
    assert sc.names == {"cube": "Test Cube"}
    assert (sc.build, sc.printed, sc.tracked, sc.missing) == ("", 0, False, [])


def test_a_parts_list_is_laid_out_on_a_tray_with_nothing_overlapping(lib):
    s = importers.from_text("Part,Color,Quantity\ncube,4,30\ncube,1,7\nnosuch99,1,2\n", "tray", "Tray", "t.csv")
    store.save(s)
    sc = model3d.scene(s, 3, arrange="tray")
    assert (sc.layout, sc.steps, len(sc.pieces), sc.missing) == ("tray", 0, 37, ["nosuch99"])
    boxes = _boxes(sc)
    assert all(abs(hi[1]) < 1e-9 for _, hi in boxes)         # each stands on the floor (its bottom at y 0)
    for i, (a_lo, a_hi) in enumerate(boxes):
        for b_lo, b_hi in boxes[i + 1:]:
            apart = a_hi[0] <= b_lo[0] or b_hi[0] <= a_lo[0] or a_hi[2] <= b_lo[2] or b_hi[2] <= a_lo[2]
            assert apart
    lo = np.min([b[0] for b in boxes], axis=0)
    hi = np.max([b[1] for b in boxes], axis=0)
    width, depth = hi[0] - lo[0], hi[2] - lo[2]
    assert 0.5 < width / depth < 2.5                        # about square, not one long row


def test_pieces_the_model_file_leaves_out_go_beside_it(lib):
    s = importers.from_ldr(HOUSE, "cubes", "")
    s.parts[0].qty += 2                                     # two more red cubes than the model places
    store.save(s)
    sc = model3d.scene(s, 2)
    loose = [p for p in sc.pieces if p.step == sc.steps]
    assert [(p.part, p.color) for p in loose] == [("cube", "red"), ("cube", "red")]
    boxes = _boxes(sc)
    model_right = max(hi[0] for (lo, hi), p in zip(boxes, sc.pieces, strict=True) if p.step < sc.steps)
    assert all(lo[0] > model_right for (lo, hi), p in zip(boxes, sc.pieces, strict=True) if p.step == sc.steps)


def test_whats_printed_comes_from_the_tracker_and_survives_a_recolour(lib):
    s = importers.from_ldr(HOUSE, "cubes", "")
    store.save(s)
    build_set(s, 2, Tolerance.NORMAL, builder=PartBuilder(library=lib, remesher=PassThroughRemesher()))
    sc = model3d.scene(s, 2, Tolerance.NORMAL)
    assert (sc.build, sc.tracked, sc.printed) == ("2x-normal", False, 0)
    view = progress.view("cubes", 2, Tolerance.NORMAL)
    red = next(p.number for p in view.plates if p.color == "red")
    progress.tick("cubes", 2, Tolerance.NORMAL, red)
    sc = model3d.scene(s, 2, Tolerance.NORMAL)
    assert (sc.tracked, sc.printed) == (True, 1)
    assert [p.color for p in sc.pieces if p.printed] == ["red"]

    # printed red, then recoloured blue in the set: the model shows it blue, and still printed
    s2, n = store.recolor("cubes", "red", "blue")
    assert n == 1
    sc = model3d.scene(s2, 2, Tolerance.NORMAL)
    assert [(p.color, p.printed) for p in sc.pieces] == [("blue", True), ("yellow", False), ("trans-clear", False)]
    assert sc.pieces[0].hex == colors.hex_of("blue")


def test_a_parts_shape_is_kept_in_the_cache_as_a_small_binary(lib, monkeypatch):
    data = model3d.geometry("cube", lib)
    assert data[:4] == model3d.MAGIC
    nv, nt = struct.unpack("<II", data[4:12])
    assert len(data) == 12 + nv * 12 + nt * 12
    v = np.frombuffer(data, "<f4", nv * 3, 12).reshape(-1, 3)
    f = np.frombuffer(data, "<u4", nt * 3, 12 + nv * 12).reshape(-1, 3)
    assert v.min(axis=0).tolist() == [0, 0, 0] and v.max(axis=0).tolist() == [20, 20, 20]
    assert f.max() < nv and nt >= 12
    assert len(list((cache_dir() / "geometry").glob("cube.*.bin"))) == 1

    def boom(*a):
        raise AssertionError("read LDraw again")
    monkeypatch.setattr(type(lib), "load_part", boom)
    assert model3d.geometry("cube", lib) == data            # from the cache
    assert model3d.geometry("nosuch99", lib) is None


def test_the_window_gets_the_model_and_each_parts_shape(lib):
    store.save(importers.from_ldr(HOUSE, "cubes", ""))
    client = TestClient(create_app())
    r = client.get("/api/sets/cubes/model", params={"scale": 2}, headers=H)
    assert r.status_code == 200
    assert len(r.json()["pieces"]) == 3
    assert client.get("/api/sets/cubes/model", params={"scale": 2, "clearance": "tight"}, headers=H).status_code == 200
    assert client.get("/api/sets/nope/model", params={"scale": 2}, headers=H).status_code == 404
    assert client.get("/api/sets/cubes/model", params={"scale": 11}, headers=H).status_code == 400
    assert client.get("/api/sets/cubes/model", params={"scale": 2, "clearance": "wobbly"}, headers=H).status_code == 400
    g = client.get("/api/part-geometry/cube", headers=H)
    assert g.status_code == 200 and g.headers["content-type"] == "application/octet-stream"
    assert g.content[:4] == model3d.MAGIC
    assert client.get("/api/part-geometry/nosuch99", headers=H).status_code == 404
    assert client.get("/api/part-geometry/no%20such", headers=H).status_code == 400


def test_the_set_page_opens_the_model_page():
    from pathlib import Path

    static = Path(__file__).resolve().parent.parent / "src" / "cxscale" / "app" / "static"
    assert '<script src="static/js/model.js"></script>' in (static / "index.html").read_text(encoding="utf-8")
    assert 'href: "#model"' in (static / "js" / "set.js").read_text(encoding="utf-8")
    assert '"model"' in (static / "js" / "base.js").read_text(encoding="utf-8").split("const VIEWS")[1].split("\n")[0]


@pytest.mark.real
@pytest.mark.smoke
def test_a_real_bricks_shape_and_a_real_models_size():
    """With the real LDraw library: 3001's shape is the 2x4 brick (studs up, LDraw's y down), and a model of two
    bricks stacked is as big as two bricks at the scale."""
    if settings_mod.ldraw_dir() is None:
        pytest.skip("LDraw not found")
    data = model3d.geometry("3001")
    nv, _ = struct.unpack("<II", data[4:12])
    v = np.frombuffer(data, "<f4", nv * 3, 12).reshape(-1, 3)
    assert np.allclose(v.min(axis=0), [-40, -4, -20], atol=0.01) and np.allclose(v.max(axis=0), [40, 24, 20], atol=0.01)
    two = "0 Two\n1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 STEP\n1 1 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 STEP\n"
    sc = model3d.scene(importers.from_ldr(two, "two", ""), 2)
    boxes = _boxes(sc)
    lo, hi = np.min([b[0] for b in boxes], axis=0), np.max([b[1] for b in boxes], axis=0)
    assert np.allclose((hi - lo) * sc.mm_per_ldu, [64, 41.6, 32], atol=0.01)      # 2x: 64 x 32 mm, 2 x 19.2 + a stud


def _box_part(lib, name, w, h, d):
    """A box-shaped part of w x h x d LDU in the test library, standing on y 0 to h."""
    q = [((0, 0, 0), (w, 0, 0), (w, 0, d), (0, 0, d)), ((0, h, 0), (0, h, d), (w, h, d), (w, h, 0)),
         ((0, 0, 0), (0, h, 0), (w, h, 0), (w, 0, 0)), ((0, 0, d), (w, 0, d), (w, h, d), (0, h, d)),
         ((0, 0, 0), (0, 0, d), (0, h, d), (0, h, 0)), ((w, 0, 0), (w, h, 0), (w, h, d), (w, 0, d))]
    lines = [f"0 {name}"] + ["4 16 " + " ".join(f"{c}" for p in quad for c in p) for quad in q]
    (lib.root / "parts" / f"{name}.dat").write_text("\n".join(lines) + "\n", encoding="latin-1")


def test_a_parts_list_is_packed_into_one_block_by_default(lib):
    _box_part(lib, "slab", 80, 8, 40)
    _box_part(lib, "tall", 20, 72, 20)
    s = importers.from_text("Part,Color,Quantity\ncube,4,40\nslab,1,12\ntall,14,6\n", "heap", "Heap", "h.csv")
    store.save(s)
    sc = model3d.scene(s, 2)
    assert (sc.layout, len(sc.pieces)) == ("packed", 58)
    boxes = _boxes(sc)
    for i, (a_lo, a_hi) in enumerate(boxes):
        for b_lo, b_hi in boxes[i + 1:]:
            assert any(a_hi[k] <= b_lo[k] + 1e-6 or b_hi[k] <= a_lo[k] + 1e-6 for k in range(3))
    lo = np.min([b[0] for b in boxes], axis=0)
    hi = np.max([b[1] for b in boxes], axis=0)
    assert abs(hi[1]) < 1e-9                                # on the floor (LDraw's y down)
    width, height, depth = hi - lo
    assert 0.5 < width / depth < 2 and height < 1.3 * max(width, depth)
    used = sum(float(np.prod(np.array(b[1]) - np.array(b[0]))) for b in boxes)
    assert used / (width * height * depth) > 0.45           # a block, not pieces spread about
    with pytest.raises(ValueError):
        model3d.scene(s, 2, arrange="heap")


def test_a_model_file_puts_a_parts_lists_pieces_where_it_has_them(lib):
    s = importers.from_text("Part,Color,Quantity\ncube,4,1\ncube,25,1\ncube,47,1\ncube,1,2\n", "list", "List", "l.csv")
    store.save(s)
    model = HOUSE + "1 2 0 -40 0 1 0 0 0 1 0 0 0 1 nosuch99.dat\n0 STEP\n"
    s, done = store.place("list", importers.model_steps("house.ldr", model))
    # red and trans-clear as the model has them; its yellow is the set's orange (recoloured); two blue it doesn't
    # have; nosuch99 isn't in the set
    assert (done.pieces, done.recoloured, done.left, done.dropped) == (3, 1, 2, 1)
    sc = model3d.scene(s, 2)
    assert (sc.layout, sc.steps, sc.loose) == ("placed", 2, 2)
    assert [(p.color, p.step, p.matrix[3], p.matrix[7]) for p in sc.pieces[:3]] == [
        ("red", 0, 0, 0), ("orange", 0, 20, 0), ("trans-clear", 1, 10, -20)]
    assert [p.color for p in sc.pieces[3:]] == ["blue", "blue"]

    # a recolour and a swap change the places too; forgetting the file packs them again
    s, _ = store.recolor("list", "orange", "white")
    assert [pc.color for st in s.placed for pc in st.pieces] == ["red", "white", "trans-clear"]
    with pytest.raises(ValueError, match="no part 3001"):          # not in this LDraw library: refused
        store.swap_part("list", "cube", "3001")
    (lib.root / "parts" / "3001.dat").write_text("0 Brick 2 x 4\n", encoding="latin-1")
    s, _ = store.swap_part("list", "cube", "3001")
    assert {pc.id for st in s.placed for pc in st.pieces} == {"3001"}
    assert model3d.scene(store.unplace("list"), 2).layout == "packed"

    with pytest.raises(ValueError, match="none of that model's pieces"):
        store.place("list", importers.model_steps("x.ldr", "1 4 0 0 0 1 0 0 0 1 0 0 0 1 nosuch99.dat\n"))
    store.save(importers.from_ldr(HOUSE, "cubes", ""))
    with pytest.raises(ValueError, match="have places already"):
        store.place("cubes", importers.model_steps("house.ldr", HOUSE))
    with pytest.raises(importers.ImportError_):
        importers.model_steps("parts.csv", "Part,Color\n")


def test_a_model_file_put_with_a_set_doesnt_make_its_builds_out_of_date(lib):
    s = importers.from_text("Part,Color,Quantity\ncube,4,1\ncube,14,1\n", "list", "List", "l.csv")
    store.save(s)
    builder = PartBuilder(library=lib, remesher=PassThroughRemesher())
    build_set(s, 2, Tolerance.NORMAL, builder=builder)
    manifest = out_folder("list", 2, Tolerance.NORMAL) / "manifest.json"
    before = manifest.stat().st_mtime_ns
    s, _ = store.place("list", importers.model_steps("house.ldr", HOUSE))
    build_set(s, 2, Tolerance.NORMAL, builder=builder)
    assert manifest.stat().st_mtime_ns == before                # the same build: nothing to make again


def test_the_window_and_the_command_put_a_model_file_with_a_set(lib, tmp_path, capsys):
    import base64
    import io
    import zipfile

    from cxscale import cli

    store.save(importers.from_text("Part,Color,Quantity\ncube,4,1\ncube,14,1\n", "list", "List", "l.csv"))
    client = TestClient(create_app())
    r = client.post("/api/sets/list/placed", json={"filename": "house.ldr", "text": HOUSE}, headers=H)
    assert r.status_code == 200 and (r.json()["pieces"], r.json()["dropped"]) == (2, 1)
    assert client.get("/api/sets/list/model", params={"scale": 2}, headers=H).json()["layout"] == "placed"
    assert client.delete("/api/sets/list/placed", headers=H).status_code == 200
    got = client.get("/api/sets/list/model", params={"scale": 2, "arrange": "tray"}, headers=H).json()
    assert got["layout"] == "tray"
    assert client.get("/api/sets/list/model", params={"scale": 2, "arrange": "heap"}, headers=H).status_code == 400
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("model.ldr", HOUSE)
    data = base64.b64encode(buf.getvalue()).decode()
    assert client.post("/api/sets/list/placed", json={"filename": "house.io", "data": data}, headers=H).status_code == 200
    assert client.post("/api/sets/list/placed", json={"filename": "a.csv", "text": "x"}, headers=H).status_code == 400
    assert client.post("/api/sets/nope/placed", json={"filename": "house.ldr", "text": HOUSE}, headers=H).status_code == 404

    model = tmp_path / "house.ldr"
    model.write_text(HOUSE, encoding="utf-8")
    def run(*a):
        with pytest.raises(SystemExit) as e:
            cli.main(list(a))
        return e.value.code
    assert run("place", "list", str(model)) == 0
    assert "2 pieces put where the model has them" in capsys.readouterr().out
    assert run("place", "list", "--forget") == 0
    assert store.get("list").placed == []
    assert run("place", "list") == 2


def test_the_windows_shapes_share_one_library_for_a_while(lib, monkeypatch):
    """The window's requests for shapes read LDraw with one library, one at a time (a model asks for every part at
    once), and a library unused for a minute is made afresh, so a changed LDraw library is read again."""
    made = []
    real = model3d._library

    def counted():
        made.append(1)
        return real()
    monkeypatch.setattr(model3d, "_library", counted)
    monkeypatch.setattr(model3d, "_shared", [None, None, 0.0])
    clock = [1000.0]
    monkeypatch.setattr(model3d.time, "monotonic", lambda: clock[0])
    first = model3d.geometry("cube")
    assert first == model3d.geometry("cube", lib) and model3d.geometry("nosuch99") is None
    assert len(made) == 1
    clock[0] += model3d.SHARED_S + 1
    model3d.geometry("cube")
    assert len(made) == 2
