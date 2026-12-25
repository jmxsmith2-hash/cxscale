"""Minifigures: photo prints, the body's placements, joint room, and painting a face from a photo."""

import numpy as np
import pytest
import trimesh
from PIL import Image, ImageDraw

from cxscale.library.ldraw import Library
from cxscale.minifigure import body, figure, photo

RED, BLACK, WHITE, YELLOW = "#C91A09", "#05131D", "#FFFFFF", "#F2CD37"


# -- photo ---------------------------------------------------------------------------------------------------------
def test_homography_takes_corners_to_corners():
    src = [(0, 0), (10, 0), (10, 5), (0, 5)]
    dst = [(100, 50), (300, 60), (320, 200), (90, 190)]
    h = photo.homography(src, dst)
    assert np.allclose(photo.apply(h, np.array(src, dtype=float)), dst, atol=1e-6)


def test_homography_refuses_three_in_a_line():
    with pytest.raises(ValueError):
        photo.homography([(0, 0), (1, 0), (2, 0), (0, 1)], [(0, 0), (1, 0), (2, 0), (0, 1)])


def test_snap_picks_the_filament_that_looks_closest():
    px = np.array([[[200, 30, 20], [20, 20, 30], [250, 250, 245], [240, 200, 60]]], dtype=np.uint8)
    assert photo.snap(px, [RED, BLACK, WHITE, YELLOW]).tolist() == [[0, 1, 2, 3]]


def test_majority_drops_a_line_thinner_than_the_square_and_keeps_a_wide_one():
    lab = np.zeros((40, 40), dtype=int)
    lab[:, 5] = 1              # one pixel wide
    lab[:, 20:30] = 1          # ten wide
    out = photo.majority(lab, 5)
    assert not out[:, 5].any()
    assert out[5:35, 22:28].all()


def _flat_photo(tmp_path):
    """A 'photo' of a 20 x 10 LDU face, 10 px per LDU, red with a black square in its left half."""
    im = Image.new("RGB", (240, 140), (128, 128, 128))
    d = ImageDraw.Draw(im)
    d.rectangle([20, 20, 219, 119], fill=(201, 26, 9))       # the face: 200 x 100 px from (20, 20)
    d.rectangle([50, 50, 89, 89], fill=(5, 19, 29))           # LDU x 3..7, y 3..7 of the face
    p = tmp_path / "face.png"
    im.save(p)
    return p, [(20, 20), (220, 20), (220, 120), (20, 120)]


def test_photo_print_reads_the_face_through_the_corners(tmp_path):
    p, corners = _flat_photo(tmp_path)
    quad = [(0, 0), (20, 0), (20, 10), (0, 10)]
    pp = photo.PhotoPrint(photo.load(p), corners, quad, [RED, BLACK])
    got = pp.at(np.array([[5, 5], [15, 5], [25, 5], [5, -1]], dtype=float))
    assert got.tolist() == [1, 0, photo.OUTSIDE, photo.OUTSIDE]
    assert pp.px_per_ldu == pytest.approx(10, rel=0.01)
    assert pp.used() == {0, 1}
    assert pp.flat(4).size == (80, 40)


def test_suggest_finds_the_two_colors(tmp_path):
    p, corners = _flat_photo(tmp_path)
    got = photo.suggest(photo.load(p), corners, k=2)
    assert len(got) == 2
    assert got[0][1] > got[1][1]                                # red covers most
    assert figure.nearest(got[0][0], [RED, BLACK]) == 0
    assert figure.nearest(got[1][0], [RED, BLACK]) == 1


# -- body ----------------------------------------------------------------------------------------------------------
def test_arms_start_on_the_shoulder_sockets_and_hands_sit_on_the_wrist_axis():
    place = body.placements()
    for side, sx in (("left", 1), ("right", -1)):
        arm = place[f"arm_{side}"]
        socket = body.SOCKET * [sx, 1, 1]
        axis = body.SOCKET_AXIS * [sx, 1, 1]
        assert np.allclose(arm[:3, 3], socket + 2 * axis, atol=1e-6)
        pin = arm[:3, :3] @ [1, 0, 0] * (1 if side == "right" else -1)    # 3819 is 3818 mirrored
        assert np.allclose(pin, -axis, atol=1e-6)                         # the pin points into the torso
        hand = place[f"hand_{side}"]
        post = [(hand @ [0, 0, z, 1])[:3] for z in (13, 0)]
        bore = [(arm @ [5 * sx, y, z, 1])[:3] for y, z in ((8.29, 0.71), (18.9, -9.9))]
        d = (bore[1] - bore[0]) / np.linalg.norm(bore[1] - bore[0])
        for q in post:
            assert np.linalg.norm(np.cross(q - bore[0], d)) < 0.01
        assert abs(np.linalg.det(hand[:3, :3]) - 1) < 1e-6


def test_a_molded_head_sits_on_its_own_neck_and_its_photo_box_is_its_own(tmp_path):
    root = tmp_path / "ld"
    (root / "parts").mkdir(parents=True)
    # a 'C-3PO' head drawn from its neck: x -13..13, y -31..0
    (root / "parts" / "30480.dat").write_text("0 X\n3 16 -13 -31 0 13 -31 0 13 0 0\n3 16 -13 0 -5 13 0 5 0 -31 0\n",
                                              encoding="latin-1")
    lib = Library(root)
    bottom, quad = figure.head_shape(lib, "30480")
    assert bottom == 0 and quad == ((-13, -31), (13, -31), (13, 0), (-13, 0))
    assert body.placements(bottom)["head"][1, 3] == 0                       # neck on the shoulders
    assert figure.head_shape(lib, "3626cp01") == (24.0, body.REGIONS["head_front"].quad)
    assert body.placements()["head"][1, 3] == -24


def test_every_joint_and_region_names_real_slots():
    for a, b in body.JOINTS:
        assert a in body.PARTS and b in body.PARTS
    for r in body.REGIONS.values():
        assert all(slot in body.PARTS for slot, _ in r.parts)
        assert len(r.quad) == 4


# -- joints --------------------------------------------------------------------------------------------------------
def test_make_room_leaves_a_gap_round_the_plug():
    socket = trimesh.boolean.difference([trimesh.creation.box(extents=[20, 20, 20]),
                                         trimesh.creation.cylinder(radius=3, height=12, sections=64)
                                         .apply_translation([0, 0, 5])], engine="manifold")
    plug = trimesh.creation.cylinder(radius=3, height=12, sections=64).apply_translation([0, 0, 5])
    cut, ok = figure.make_room(socket, plug, 0.2)
    assert ok and cut.is_watertight
    assert cut.volume < socket.volume
    # a point 0.15 mm outside the plug's side was solid and is now clear
    probe = np.array([[3.15, 0, 0]])
    assert socket.contains(probe)[0] and not cut.contains(probe)[0]
    # a point 0.5 mm out is still solid
    assert cut.contains(np.array([[3.5, 0, 0]]))[0]


def test_growing_the_plug_stays_small_and_within_the_clearance():
    """Grown along the 26 directions, a stepped peg stays a few hundred triangles; no point of it is past the distance
    from the peg, and 0.18 mm out from each face is in it. (What manifold3d 4 made of the moved copies' union, an
    arm's room for its hand at 9 GB, takes real parts: test_real's minifigure test.)"""
    import time

    from cxscale.library.geometry import manifold, mesh_of

    peg = trimesh.boolean.union([trimesh.creation.box((4, 4, 2)),
                                 trimesh.creation.box((2, 2, 4)).apply_translation((0, 0, 2))], engine="manifold")
    started = time.time()
    grown = figure._grown(manifold(peg), 0.2)
    assert grown.num_tri() < 2000 and time.time() - started < 5
    g = mesh_of(grown)
    _, far, _ = trimesh.proximity.closest_point(peg, g.vertices)
    assert far.max() <= 0.2 + 1e-6
    out = peg.triangles_center + peg.face_normals * 0.18
    assert g.contains(out).all()


def test_make_room_leaves_a_face_the_plug_only_lies_against_alone():
    """An arm on a torso: a flat plate lies on the box's side with a pin into its hole. The hole gets its room,
    mouth and all; the side the plate lies on is not carved with the plate's outline."""
    socket = trimesh.boolean.difference([trimesh.creation.box(extents=[20, 20, 20]),
                                         trimesh.creation.cylinder(radius=3, height=12, sections=64)
                                         .apply_translation([0, 0, 5])], engine="manifold")
    plate = trimesh.creation.box(extents=[16, 16, 2]).apply_translation([0, 0, 10.95])    # 0.05 mm into the top
    pin = trimesh.creation.cylinder(radius=3, height=8, sections=64).apply_translation([0, 0, 7])
    plug = trimesh.boolean.union([plate, pin], engine="manifold")
    cut, ok = figure.make_room(socket, plug, 0.2)
    assert ok and cut.is_watertight
    # the top face, away from the hole, is untouched
    assert cut.contains(np.array([[6.5, 6.5, 9.9], [-7, 0, 9.9]])).all()
    # the bore has its room deep down and at its mouth
    assert not cut.contains(np.array([[3.15, 0, 5.0], [3.15, 0, 9.9]])).any()


def test_make_room_does_nothing_for_a_far_plug():
    socket = trimesh.creation.box(extents=[10, 10, 10])
    plug = trimesh.creation.box(extents=[2, 2, 2]).apply_translation([50, 0, 0])
    cut, ok = figure.make_room(socket, plug, 0.2)
    assert not ok and cut is socket


# -- painting ------------------------------------------------------------------------------------------------------
def test_paint_region_paints_only_the_front_and_only_where_the_print_is(tmp_path):
    p, corners = _flat_photo(tmp_path)
    # a 20 x 10 x 4 LDU slab whose front is -z, at 1 mm per LDU for easy numbers
    slab = trimesh.creation.box(bounds=[[0, 0, 0], [20, 10, 4]])
    slab = slab.subdivide().subdivide().subdivide()
    region = body.Region("t", "test", (("x", (0, 0, 0)),), (0, 0, -1), False,
                         ((0, 0), (20, 0), (20, 10), (0, 10)), 0.5, "")
    pp = photo.PhotoPrint(photo.load(p), corners, region.quad, [RED, BLACK])
    got = figure.paint_region(slab, lambda pts: pts, region, pp, [1, 2], own_slot=1)
    assert got
    front = slab.face_normals[:, 2] < -0.5
    assert all(front[f] for f in got)                       # nothing painted off the front
    centers = slab.triangles_center
    black = [f for f, t in got.items() if t == 2 or (isinstance(t, list) and 2 in t)]
    tri = slab.triangles
    assert black and all((tri[f][:, :2].min(axis=0) < 7).all() and (tri[f][:, :2].max(axis=0) > 3).all()
                         for f in black)                    # every face with black in it overlaps the black square
    assert all(centers[f][0] < 10 for f in got)              # the right half of the photo is plain red


def test_visible_hides_a_face_behind_another():
    two = trimesh.util.concatenate([trimesh.creation.box(bounds=[[0, 0, 0], [5, 5, 1]]),
                                    trimesh.creation.box(bounds=[[0, 0, 3], [5, 5, 4]])])
    front = np.flatnonzero(two.face_normals[:, 2] < -0.5)
    seen = figure.visible(two, front, np.array([0.0, 0.0, -1.0]))
    z = two.triangles_center[front][:, 2]
    assert seen[z < 0.5].all() and not seen[z > 2].any()


def test_color_hex_reads_names_and_hex():
    assert figure.color_hex("red") == RED
    assert figure.color_hex("Light Gray") == "#9BA19D"
    assert figure.color_hex("#abcdef") == "#ABCDEF"
    with pytest.raises(ValueError):
        figure.color_hex("not-a-color")


def test_spec_refuses_unknown_regions_and_slots():
    with pytest.raises(ValueError):
        figure.MinifigureSpec(prints={"elbow": {"photo": "x.jpg", "corners": [(0, 0)] * 4}})
    with pytest.raises(ValueError):
        figure.MinifigureSpec(parts={"tail": "1234"})


# -- hires primitives ----------------------------------------------------------------------------------------------
def test_hires_library_takes_the_48_sided_primitive(tmp_path):
    root = tmp_path / "ld"
    (root / "parts").mkdir(parents=True)
    (root / "p" / "48").mkdir(parents=True)
    (root / "parts" / "x.dat").write_text("0 X\n1 16 0 0 0 1 0 0 0 1 0 0 0 1 ring.dat\n", encoding="latin-1")
    (root / "p" / "ring.dat").write_text("3 16 0 0 0 1 0 0 0 0 1\n", encoding="latin-1")
    (root / "p" / "48" / "ring.dat").write_text("3 16 0 0 0 1 0 0 0 0 1\n3 16 0 0 0 0 0 1 1 0 0\n",
                                                encoding="latin-1")
    assert len(Library(root).load_part("x")[0]) == 1
    assert len(Library(root, hires=True).load_part("x")[0]) == 2


# -- plates --------------------------------------------------------------------------------------------------------
def test_parts_of_one_color_share_plates():
    from cxscale.outputs.threemf import MeshBlock

    def mb(*painted):
        return MeshBlock("", (0, 0, 0), (1, 1, 1), frozenset(painted))
    blocks = [("head", 1, mb(3)), ("torso", 2, mb(1, 3, 4)), ("arm", 2, mb()), ("hand", 1, mb()), ("legs", 5, mb())]
    g = figure.plate_groups(blocks)
    assert g[0] == g[3] and g[1] == g[2] and len({g[0], g[1], g[4]}) == 3


def test_a_front_print_lays_the_part_on_its_back():
    slab = trimesh.creation.box(bounds=[[0, 0, 0], [20, 10, 4]])
    front = [int(i) for i in np.flatnonzero(slab.face_normals[:, 2] < -0.5)]
    side = [int(i) for i in np.flatnonzero(slab.face_normals[:, 0] > 0.5)]
    assert figure.printed_on_front(slab, {f: 2 for f in front})
    assert not figure.printed_on_front(slab, {f: 2 for f in front + side})
    assert not figure.printed_on_front(slab, {})


def test_plate_groups_start_new_plates_and_keep_the_gap(tmp_path):
    import json
    import zipfile

    from cxscale.outputs.threemf import Filament, Plate, mesh_block
    box = mesh_block(trimesh.creation.box(extents=[20, 20, 20]))
    fils = [Filament("red", "#C91A09"), Filament("blue", "#0055BF")]
    path = tmp_path / "g.3mf"
    with Plate(path, "t", fils, print_settings={"layer_height": "0.12"}, gap_mm=15) as plate:
        plate.add(box, "a", 1, group=0)
        plate.add(box, "b", 1, group=0)
        plate.add(box, "c", 2, group=1)
    with zipfile.ZipFile(path) as z:
        cfg = z.read("Metadata/model_settings.config").decode()
        settings = json.loads(z.read("Metadata/project_settings.config"))
        model = z.read("3D/3dmodel.model").decode()
    assert cfg.count("<plate>") == 2
    assert settings["layer_height"] == "0.12"
    xs = sorted(float(t.split()[9]) for t in __import__("re").findall(r'transform="([^"]+)"', model))[:2]
    assert xs[1] - xs[0] >= 20 + 15 - 1e-6


def _cut_inputs(tmp_path, names):
    from cxscale.library.build import PartResult

    results = {n: PartResult(pid=n, status="ok", tris=100) for n in names}
    cuts = {n: (tmp_path / f"{n}.stl", []) for n in names}
    return results, cuts


def test_a_socket_part_cut_before_is_kept_and_not_cut_again(tmp_path, monkeypatch):
    """A torso cut for its arms by an earlier build (its STL and the list of what it was cut for both there) is
    taken as it is: nothing is cut again, and the parts it was cut for come from its list."""
    import json

    from cxscale.sets import minifigures

    results, cuts = _cut_inputs(tmp_path, ["torso"])
    cuts["torso"][0].write_text("solid")
    cuts["torso"][0].with_suffix(".json").write_text(json.dumps(["arm1", "arm2"]))
    monkeypatch.setattr(minifigures, "_cut_one", lambda *a: pytest.fail("cut again"))
    assert minifigures._cut_all(cuts, results, builder=None, scale=2.0) == {"torso": ["arm1", "arm2"]}


def test_socket_parts_are_cut_here_when_no_worker_will_start(tmp_path, monkeypatch):
    """With more than one socket part to cut and no worker that will start, each is cut in this process instead."""
    from cxscale.library import cutpool
    from cxscale.sets import minifigures

    results, cuts = _cut_inputs(tmp_path, ["torso", "hips"])
    monkeypatch.setattr(cutpool, "workers", lambda n: 4)
    monkeypatch.setattr(cutpool, "pool", lambda builder, n: (_ for _ in ()).throw(OSError("no fork")))
    monkeypatch.setattr(cutpool, "close", lambda: None)
    cut = []
    monkeypatch.setattr(minifigures, "_cut_one", lambda sp, *a: (cut.append(sp), [f"{sp}-plug"])[1])
    assert minifigures._cut_all(cuts, results, builder=None, scale=2.0) == {"torso": ["torso-plug"], "hips": ["hips-plug"]}
    assert sorted(cut) == ["hips", "torso"]
