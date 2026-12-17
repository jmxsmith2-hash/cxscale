"""Minifigures: photo prints on the torso's sides and the arms, and your own 3D model on the head or in a hand."""

import base64

import numpy as np
import pytest
import trimesh
from PIL import Image

from cxscale.core.settings import Settings
from cxscale.library.build import PartResult
from cxscale.minifigure import body, custom, figure, photo

RED, BLACK = "#C91A09", "#05131D"
SIDES = ("torso_left", "torso_right", "arm_left", "arm_right")


# -- photo prints on the sides ---------------------------------------------------------------------------------------
def test_there_are_areas_for_the_torso_sides_and_both_arms_and_each_says_how_to_click():
    for key in SIDES:
        r = body.REGIONS[key]
        assert r.how and r.title and len(r.quad) == 4 and r.across == 2
        assert abs(r.facing[0]) == 1 and r.facing[1] == r.facing[2] == 0
    assert body.REGIONS["torso_left"].facing == (1, 0, 0) and body.REGIONS["torso_right"].facing == (-1, 0, 0)
    assert dict(body.REGIONS["arm_left"].parts) == {"arm_left": (0, 0, 0)}
    assert dict(body.REGIONS["arm_right"].parts) == {"arm_right": (0, 0, 0)}
    assert "left" in body.REGIONS["torso_left"].how and "right" in body.REGIONS["torso_right"].how
    figure.MinifigureSpec(prints={k: {"photo": "x.jpg", "corners": [(0, 0)] * 4} for k in SIDES})


def _two_tone_photo(tmp_path, quad):
    """A photo of the quad at 10 px per LDU: its left half black, its right half red."""
    x0, y0 = quad[0]
    w, h = int((quad[1][0] - x0) * 10), int((quad[2][1] - y0) * 10)
    im = Image.new("RGB", (w + 20, h + 20), (200, 200, 200))
    im.paste((5, 19, 29), (10, 10, 10 + w // 2, 10 + h))
    im.paste((201, 26, 9), (10 + w // 2, 10, 10 + w, 10 + h))
    p = tmp_path / "side.png"
    im.save(p)
    return p, [(10, 10), (10 + w, 10), (10 + w, 10 + h), (10, 10 + h)]


@pytest.mark.parametrize("key", SIDES)
def test_a_side_print_is_painted_on_that_side_only_and_the_right_way_round(tmp_path, key):
    r = body.REGIONS[key]
    p, corners = _two_tone_photo(tmp_path, r.quad)
    pp = photo.PhotoPrint(photo.load(p), corners, r.quad, [RED, BLACK])
    vx = [q[0] for q in r.quad]
    zs = sorted(-v if r.mirror else v for v in (min(vx), max(vx)))        # the slab's depth, across the photo
    y0, y1 = r.quad[0][1], r.quad[2][1]
    sx = r.facing[0]
    slab = trimesh.creation.box(bounds=[[min(0, 6 * sx), y0, zs[0]], [max(0, 6 * sx), y1, zs[1]]])
    slab = slab.subdivide().subdivide().subdivide()
    got = figure.paint_region(slab, lambda pts: pts, r, pp, [1, 2], own_slot=1)
    assert got
    normals, centers = slab.face_normals, slab.triangles_center
    assert all(normals[f][0] * sx > 0.5 for f in got)                 # nothing off that side: not the ends, front or back
    black = [f for f, t in got.items() if t == 2 or (isinstance(t, list) and 2 in t)]
    assert black
    across = centers[black][:, 2] * (-1 if r.mirror else 1)            # where the photo says: its left half
    mid = (min(vx) + max(vx)) / 2
    assert (across < mid + 1.0).all()
    plain = [f for f in np.flatnonzero(normals[:, 0] * sx > 0.5) if f not in got]
    assert plain and (centers[plain][:, 2] * (-1 if r.mirror else 1) > mid - 1.0).all()    # the red half stays the part's own


def test_the_left_and_right_sides_show_the_front_on_opposite_hands():
    # the figure's front is -z: seen from its left (+x) it is on your left, seen from its right on your right
    front = np.array([[0.0, 5.0, -8.0]])
    for key, side in (("torso_left", -1), ("torso_right", 1)):
        r = body.REGIONS[key]
        across = front[:, r.across]
        assert (-across if r.mirror else across)[0] * side > 0


# -- your own model --------------------------------------------------------------------------------------------------
def _box(path, size=(10.0, 10.0, 10.0), at=(0.0, 0.0, 0.0)):
    m = trimesh.creation.box(extents=size)
    m.apply_translation(at)
    m.export(path)
    return path


def test_a_model_is_millimeters_at_1x_or_ldraw_units(tmp_path):
    p = _box(tmp_path / "hat.stl", (20, 20, 10))
    assert custom.load(p).extents.tolist() == pytest.approx([20, 20, 10])
    assert custom.load(p, ldu=True).extents.tolist() == pytest.approx([8, 8, 4])      # 1 LDU is 0.4 mm


def test_a_model_that_cannot_be_used_says_why_in_plain_english(tmp_path):
    with pytest.raises(ValueError, match="too big"):
        custom.load(_box(tmp_path / "huge.stl", (250, 20, 20)))
    with pytest.raises(ValueError, match="LDraw units"):
        custom.load(_box(tmp_path / "huge2.stl", (250, 20, 20)))
    with pytest.raises(ValueError, match="too small"):
        custom.load(_box(tmp_path / "tiny.stl", (0.002, 0.002, 0.002)))
    junk = tmp_path / "junk.stl"
    junk.write_text("this is not a model")
    with pytest.raises(ValueError, match="junk.stl"):
        custom.load(junk)
    with pytest.raises(ValueError, match="STL, 3MF and OBJ"):
        custom.load(tmp_path / "x.step")
    with pytest.raises(ValueError, match="isn't there"):
        custom.load(tmp_path / "gone.stl")
    sheet = trimesh.creation.box(extents=(10, 10, 10))
    sheet.update_faces(np.arange(len(sheet.faces)) < 2)           # two triangles of the cube: open, not a solid
    sheet.export(tmp_path / "open.stl")
    with pytest.raises(ValueError, match="holes"):
        custom.load(tmp_path / "open.stl")


def test_a_small_hole_in_a_model_is_closed_and_3mf_and_obj_load(tmp_path):
    m = trimesh.creation.icosphere(subdivisions=2, radius=6)
    m.update_faces(np.arange(len(m.faces)) != 3)                  # one triangle missing
    assert not m.is_watertight
    m.export(tmp_path / "ball.stl")
    got = custom.load(tmp_path / "ball.stl")
    assert got.is_watertight and got.volume > 0
    for ext in ("3mf", "obj"):
        _box(tmp_path / f"b.{ext}")
        assert custom.load(tmp_path / f"b.{ext}").extents.tolist() == pytest.approx([10, 10, 10], abs=1e-3)


def test_a_model_is_stood_the_way_a_figure_stands_and_grown_with_the_scale():
    mesh = trimesh.creation.box(bounds=[[-1, -2, 0], [1, 2, 6]])         # z up, front -y
    ld = custom.in_ldraw(mesh, 3.0)
    assert ld.bounds[0].tolist() == pytest.approx([-3, -18, -6])         # up is LDraw's -y, front its -z
    assert ld.bounds[1].tolist() == pytest.approx([3, 0, 6])
    assert ld.volume == pytest.approx(mesh.volume * 27)                  # turned, not mirrored


def test_a_model_takes_the_placement_of_the_head_or_the_hand():
    place = body.placements()
    mm = 0.4 * 2
    head = custom.to_figure("head", place, mm)
    assert head[:3, 3] == pytest.approx(place["head"][:3, 3] * mm)
    assert head[:3, :3] == pytest.approx(np.eye(3))
    for side in ("left", "right"):
        hand = custom.to_figure(f"hand_{side}", place, mm)
        grip = place[f"hand_{side}"] @ np.append(custom.GRIP_IN_HAND, 1)
        assert hand[:3, 3] == pytest.approx(grip[:3] * mm)
        assert hand[:3, :3] == pytest.approx(place[f"hand_{side}"][:3, :3])
    with pytest.raises(ValueError):
        custom.to_figure("torso", place, mm)
    with pytest.raises(ValueError):
        figure.ModelSpec(file="x.stl", on="torso")


# -- a build with your own model --------------------------------------------------------------------------------------
class StubBuilder:
    """Stands in for the part builder: every slot is a box of 12 LDU around its origin (the head is its real size)."""

    library = None

    def __init__(self, folder):
        self.folder = folder

    def build(self, pids, scale, tol):
        mm = 0.4 * scale
        out = []
        for pid in pids:
            lo, hi = ((-13, -4, -13), (13, 24, 13)) if pid.startswith("3626") else ((-12, -12, -12), (12, 12, 12))
            box = trimesh.creation.box(bounds=[np.array(lo) * mm, np.array(hi) * mm])
            box.apply_translation(-box.bounds[0])
            f = self.folder / f"{pid}.stl"
            box.export(f)
            out.append(PartResult(pid=pid, name=pid, file=str(f), corner_mm=(np.array(lo) * mm).tolist()))
        return out


def _spec(tmp_path, *models):
    return figure.MinifigureSpec(name="t", scale=2.0, joints=False, models=[
        figure.ModelSpec(file=str(m[0]), **m[1]) for m in models])


def test_a_build_prints_your_model_on_the_plates_with_the_figure(tmp_path):
    hat = _box(tmp_path / "hat.stl", (20, 20, 12), (0, 0, 5))
    sword = _box(tmp_path / "sword.stl", (4, 4, 30))
    spec = _spec(tmp_path, (hat, {"name": "wizard hat", "color": "blue", "on": "head"}),
                 (sword, {"color": "light-bluish-gray", "on": "hand_right", "ldu": False}))
    r = figure.build_minifigure(spec, builder=StubBuilder(tmp_path), settings=Settings(), out=tmp_path / "out")
    mine = [p for p in r.parts if p.slot == "model"]
    assert [p.pid for p in mine] == ["wizard hat", "sword"]
    assert mine[0].color == "blue" and mine[0].grams > 0
    assert max(mine[0].dims_mm) == pytest.approx(40.0, abs=0.01)        # 20 mm at 1x, at 2x
    assert not [w for w in r.warnings if "nowhere near" in w]        # both sit where they should
    assert r.file_3mf and (tmp_path / "out" / r.file_3mf).is_file()
    assert "blue" in r.filaments


def test_the_hat_grows_with_the_figure(tmp_path):
    hat = _box(tmp_path / "hat.stl", (20, 10, 10), (0, 0, 5))
    sizes = {}
    for scale in (1.0, 3.0):
        spec = figure.MinifigureSpec(name="t", scale=scale, joints=False, models=[figure.ModelSpec(file=str(hat))])
        r = figure.build_minifigure(spec, builder=StubBuilder(tmp_path), settings=Settings(), out=tmp_path / f"o{scale}")
        sizes[scale] = max(p.dims_mm for p in r.parts if p.slot == "model")
    assert sizes[3.0] == pytest.approx([3 * v for v in sizes[1.0]], abs=0.02)


def test_a_model_far_from_where_it_belongs_is_flagged(tmp_path):
    far = _box(tmp_path / "far.stl", (10, 10, 10), (0, 0, 150))
    r = figure.build_minifigure(_spec(tmp_path, (far, {"on": "head"})), builder=StubBuilder(tmp_path),
                             settings=Settings(), out=tmp_path / "out")
    assert any("nowhere near the head" in w for w in r.warnings)


def test_a_build_refuses_a_model_that_cannot_be_used_before_the_slow_part(tmp_path):
    huge = _box(tmp_path / "huge.stl", (300, 10, 10))
    with pytest.raises(ValueError, match="too big"):
        figure.build_minifigure(_spec(tmp_path, (huge, {})), builder=StubBuilder(tmp_path), settings=Settings(),
                             out=tmp_path / "out")


def test_the_window_keeps_a_model_and_checks_it_again_in_ldraw_units(tmp_path):
    from fastapi.testclient import TestClient

    from cxscale.app.server import create_app

    c = TestClient(create_app(), headers={"X-CXscale": "1"})
    p = _box(tmp_path / "hat.stl", (150, 150, 90))
    data = base64.b64encode(p.read_bytes()).decode()
    ok = c.post("/api/minifigure/model", json={"filename": "hat.stl", "data": data, "ldu": True})
    assert ok.status_code == 200
    got = ok.json()
    assert got["size_mm"] == pytest.approx([60, 60, 36]) and got["faces"] > 0
    again = c.get(f"/api/minifigure/model/{got['id']}", params={"ldu": False, "filename": "hat.stl"})
    assert again.status_code == 200 and again.json()["size_mm"] == pytest.approx([150, 150, 90])
    big = _box(tmp_path / "big.stl", (300, 300, 90))
    bad = c.post("/api/minifigure/model", json={"filename": "big.stl", "data": base64.b64encode(big.read_bytes()).decode()})
    assert bad.status_code == 400 and "big.stl" in bad.json()["detail"] and "too big" in bad.json()["detail"]
    assert c.post("/api/minifigure/model", json={"filename": "x.exe", "data": data}).status_code == 400
    assert c.get("/api/minifigure/model/..%2F..%2Fx.stl").status_code in (400, 404)
    info = c.get("/api/minifigure/info").json()
    assert {r["key"] for r in info["regions"]} >= set(SIDES)


# -- on the real parts (LDraw, no Blender) ---------------------------------------------------------------------------
@pytest.mark.real
@pytest.mark.parametrize("key", SIDES)
def test_a_side_print_lands_on_the_real_torso_side_and_arm_outer_side(tmp_path, key):
    from cxscale.core import settings
    from cxscale.library.ldraw import Library

    root = settings.ldraw_dir()
    if root is None:
        pytest.skip("LDraw not found")
    lib = Library(root)
    r = body.REGIONS[key]
    tris = np.asarray(lib.load_part(lib.resolve_part(body.PARTS[r.parts[0][0]]))[0]).reshape(-1, 3)
    mesh = trimesh.Trimesh(tris, np.arange(len(tris)).reshape(-1, 3), process=True)
    trimesh.repair.fix_normals(mesh)
    if mesh.volume < 0:
        mesh.invert()
    p, corners = _two_tone_photo(tmp_path, r.quad)
    pp = photo.PhotoPrint(photo.load(p), corners, r.quad, [RED, BLACK])
    got = figure.paint_region(mesh, lambda pts: pts, r, pp, [1, 2], own_slot=1)
    assert len(got) > 5
    centers = mesh.triangles_center[sorted(got)]
    # on the outer half (an arm's round shoulder, finely rounded, has a facet turned 57 degrees out near its middle,
    # which the region's min_facing takes)
    assert (centers[:, 0] * r.facing[0] > 0).all()
    lo, hi = centers.min(axis=0), centers.max(axis=0)
    vx = [q[0] for q in r.quad]
    assert lo[1] >= r.quad[0][1] - 2 and hi[1] <= r.quad[2][1] + 2         # a face on the edge counts
    assert lo[2] >= (-max(vx) if r.mirror else min(vx)) - 2 and hi[2] <= (-min(vx) if r.mirror else max(vx)) + 2


def test_the_command_line_finds_a_model_named_in_the_json_next_to_it(tmp_path, monkeypatch, capsys):
    import json

    import pytest

    from cxscale import cli
    from cxscale.minifigure import figure

    folder = tmp_path / "fig"
    folder.mkdir()
    _box(folder / "hat.stl")
    (folder / "fig.json").write_text(json.dumps({"name": "Hat", "models": [{"file": "hat.stl"}]}))
    seen = []

    def stop(spec, progress=None):
        seen.append(spec.models[0].file)
        raise ValueError("stopped here")

    monkeypatch.setattr(figure, "build_minifigure", stop)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit):
        cli.main(["minifigure", str(folder / "fig.json")])
    assert seen == [str((folder / "hat.stl").resolve())]
