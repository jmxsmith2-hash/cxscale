import json
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import numpy as np
import pytest
import trimesh

from cxscale.core.settings import Settings
from cxscale.outputs import bambu
from cxscale.outputs.threemf import GAP_MM, MARGIN_MM, Filament, Plate, layout, mesh_block, write_3mf
from cxscale.sets.buildinfo import filament_slots
from cxscale.sets.model import SetDef
from cxscale.sets.run import build_set

from .test_outputs import NS, fake_builder

BED = (256.0, 256.0)
FIVE = [Filament(n, h) for n, h in
        [("a", "#111111"), ("b", "#222222"), ("c", "#33aa33"), ("d", "#444444"), ("e", "#555555")]]


def parts(path):
    """The model xml root, the model settings xml root and the project settings dict of a 3MF."""
    with zipfile.ZipFile(path) as z:
        return (ET.fromstring(z.read("3D/3dmodel.model")), ET.fromstring(z.read("Metadata/model_settings.config")),
                json.loads(z.read("Metadata/project_settings.config")))


def meta_of(obj):
    return {m.get("key"): m.get("value") for m in obj.findall("metadata")}


def extruders(model):
    return {o.get("id"): meta_of(o)["extruder"] for o in model.findall("object")}


def item_shift(root):
    return [float(v) for v in root.find("c:build/c:item", NS).get("transform").split()[9:]]


def test_a_single_part_is_a_bambu_project_on_slot_one(tmp_path):
    write_3mf(tmp_path / "p.3mf", trimesh.creation.box(extents=[10, 20, 30]), "Box", "yellow", "#F2CD37")
    root, model, proj = parts(tmp_path / "p.3mf")
    meta = {m.get("name"): m.text for m in root.findall("c:metadata", NS)}
    assert meta["Application"].startswith("BambuStudio-")
    # LDraw's parts are CC BY 4.0: every file credits them
    assert meta["Designer"] == "CXscale" and "LDraw.org Parts Library" in meta["LicenseTerms"]
    assert "CC BY 4.0" in meta["LicenseTerms"]
    assert extruders(model) == {"2": "1"}
    assert proj["filament_colour"] == ["#F2CD37"]
    obj = root.find("c:resources/c:object", NS)
    assert obj.get("id") == "2" and obj.get("pid") == "1" and obj.get("pindex") == "0"


def test_a_single_part_is_centred_on_the_bed_with_its_lowest_point_at_zero(tmp_path):
    mesh = trimesh.creation.box(extents=[10, 20, 30])
    mesh.apply_translation([100, -50, 7])
    write_3mf(tmp_path / "p.3mf", mesh, "Box", "red", "#FF0000")
    root, _, _ = parts(tmp_path / "p.3mf")
    v = np.array([[float(t.get(k)) for k in "xyz"] for t in root.findall(".//c:vertex", NS)])
    shift = np.array(item_shift(root))
    lo, hi = v.min(axis=0) + shift, v.max(axis=0) + shift
    assert ((lo + hi) / 2)[:2] == pytest.approx([128, 128], abs=1e-4)
    assert lo[2] == pytest.approx(0, abs=1e-4)


def test_a_part_on_slot_three_of_five_filaments(tmp_path):
    write_3mf(tmp_path / "p.3mf", trimesh.creation.box(), "Box", "c", "#33aa33", filaments=FIVE)
    root, model, proj = parts(tmp_path / "p.3mf")
    assert root.find("c:resources/c:object", NS).get("pindex") == "2"
    assert extruders(model) == {"2": "3"}
    bases = root.findall("c:resources/m:basematerials/m:base", NS)
    assert [b.get("name") for b in bases] == list("abcde")
    assert proj["filament_colour"] == [f.hex.upper() for f in FIVE]


def test_painted_faces_carry_their_slot_and_paint_code(tmp_path):
    box = trimesh.creation.box(extents=[10, 10, 10])
    paint = np.where(box.face_normals[:, 2] > 0.5, 4, np.where(box.face_normals[:, 0] > 0.5, 2, 0))
    write_3mf(tmp_path / "p.3mf", box, "Box", "a", "#111111", filaments=FIVE, paint=paint)
    root, _, _ = parts(tmp_path / "p.3mf")
    verts = np.array([[float(t.get(k)) for k in "xyz"] for t in root.findall(".//c:vertex", NS)])
    seen = {"top": 0, "right": 0, "plain": 0}
    for t in root.findall(".//c:triangle", NS):
        c = verts[[int(t.get(k)) for k in ("v1", "v2", "v3")]]
        got = (t.get("pid"), t.get("p1"), t.get("paint_color"))
        if np.allclose(c[:, 2], 5):
            assert got == ("1", "3", bambu.paint_code(4))
            seen["top"] += 1
        elif np.allclose(c[:, 0], 5):
            assert got == ("1", "1", bambu.paint_code(2))
            seen["right"] += 1
        else:
            assert got == (None, None, None)
            seen["plain"] += 1
    assert seen == {"top": 2, "right": 2, "plain": 8}


def test_painting_needs_one_slot_per_face_and_a_slot_the_file_has(tmp_path):
    box = trimesh.creation.box()
    with pytest.raises(ValueError):
        mesh_block(box, [1, 2])
    with pytest.raises(ValueError):
        write_3mf(tmp_path / "p.3mf", box, "Box", "a", "#111111", filaments=FIVE[:2], paint=[3] * len(box.faces))
    assert not (tmp_path / "p.3mf").exists()


def test_paint_codes_for_the_first_five_slots():
    assert [bambu.paint_code(s) for s in (1, 2, 3, 4, 5)] == ["4", "8", "0C", "1C", "2C"]
    with pytest.raises(ValueError):
        bambu.paint_code(0)


REF_COLOURS = ["#000000", "#80FF00", "#FF0000", "#004000", "#808080", "#000000"]
REF_MATRIX = [0, 712, 518, 292, 455, 170, 227, 0, 359, 254, 273, 227, 200, 622, 0, 231, 468, 200,
              170, 614, 472, 0, 413, 170, 170, 487, 310, 185, 0, 170, 170, 712, 518, 292, 455, 0]


def test_the_flush_estimate_matches_the_table_bambu_studio_saved():
    n = len(REF_COLOURS)
    for a in range(n):
        for b in range(n):
            if a != b:
                assert bambu.flush_mm3(REF_COLOURS[a], REF_COLOURS[b], 110) == REF_MATRIX[a * n + b], (a, b)


def test_the_project_flush_matrix_compares_slots_not_colours():
    proj = json.loads(bambu.project_settings(REF_COLOURS))
    matrix = [int(x) for x in proj["flush_volumes_matrix"]]
    assert matrix == REF_MATRIX and matrix[5] == 170 and matrix[30] == 170      # same colour, other filament


@pytest.mark.parametrize("n", [1, 7])
def test_project_settings_lists_have_the_length_bambu_studio_expects(n):
    proj = json.loads(bambu.project_settings([f"#{i:02x}{i:02x}{i:02x}" for i in range(n)]))
    assert len(proj["filament_colour"]) == n
    assert all(c.startswith("#") and c == c.upper() for c in proj["filament_colour"])
    assert len(proj["filament_settings_id"]) == n and len(set(proj["filament_settings_id"])) == 1
    assert proj["filament_self_index"] == [str(i + 1) for i in range(n) for _ in range(3)]
    assert len(proj["nozzle_temperature"]) == 3 * n
    assert len(proj["flush_volumes_matrix"]) == n * n and len(proj["flush_volumes_vector"]) == 2 * n
    assert proj["printer_settings_id"] == bambu._template()["base"]["printer_settings_id"]
    assert len(proj["machine_max_speed_x"]) == 6


def test_the_prime_tower_is_set_for_every_plate():
    proj = json.loads(bambu.project_settings(["#000000", "#FFFFFF"], plates=3, tower=(190.5, 191)))
    assert proj["wipe_tower_x"] == ["190.5"] * 3 and proj["wipe_tower_y"] == ["191"] * 3


def test_a_row_of_parts_runs_along_x_then_y():
    spots = layout([(100, 50)] * 5, BED)
    assert spots[0] == (0, MARGIN_MM, MARGIN_MM)
    assert spots[1] == (0, MARGIN_MM + 100 + GAP_MM, MARGIN_MM)
    assert spots[2] == (0, MARGIN_MM, MARGIN_MM + 50 + GAP_MM)          # a third 100 wide does not fit the row
    assert {p for p, _, _ in spots} == {0}


def test_parts_that_do_not_fit_go_on_the_next_plate():
    spots = layout([(240, 100)] * 3, BED)
    assert [p for p, _, _ in spots] == [0, 0, 1]


def test_a_part_alone_on_its_plate_is_centred():
    assert layout([(100, 50)], BED) == [(0, 78.0, 103.0)]


def test_a_part_bigger_than_the_plate_gets_a_plate_to_itself():
    spots = layout([(20, 20), (300, 20), (20, 20)], BED)
    assert [p for p, _, _ in spots] == [0, 1, 2]


def test_the_cleared_corner_stays_empty():
    clear = (186.0, 186.0)
    sizes = [(60, 60)] * 12
    for (_, x, y), (w, d) in zip(layout(sizes, BED, clear), sizes, strict=True):
        assert not (x + w > clear[0] and y + d > clear[1])


def test_plates_sit_in_a_grid_of_square_columns_going_down():
    origin = [bambu.plate_origin(i, 5, BED) for i in range(5)]
    assert origin[0] == (0, 0)
    assert origin[2] == pytest.approx((614.4, 0)) and origin[3] == pytest.approx((0, -307.2))


def test_a_plate_groups_objects_by_slot_in_build_order(tmp_path):
    box = mesh_block(trimesh.creation.box(extents=[10, 10, 10]))
    with Plate(tmp_path / "p.3mf", "T", FIVE) as plate:
        for title, slot in [("one", 2), ("two", 1), ("three", 2), ("four", 1)]:
            plate.add(box, title, slot)
        assert plate.slots_used == {1, 2}
    root, model, _ = parts(tmp_path / "p.3mf")
    assert [i.get("objectid") for i in root.findall("c:build/c:item", NS)] == ["3", "5", "2", "4"]
    assert extruders(model) == {"2": "2", "3": "1", "4": "2", "5": "1"}
    plates = model.findall("plate")
    assert len(plates) == 1
    assert [m.get("value") for m in plates[0].iter("metadata") if m.get("key") == "object_id"] == ["3", "5", "2", "4"]


def test_parts_that_overflow_are_listed_on_a_plate_each(tmp_path):
    box = mesh_block(trimesh.creation.box(extents=[200, 200, 5]))
    with Plate(tmp_path / "p.3mf", "T", FIVE[:1]) as plate:
        for i in range(3):
            plate.add(box, f"b{i}", 1)
    _, model, _ = parts(tmp_path / "p.3mf")
    assert [[m.get("value") for m in p.iter("metadata") if m.get("key") == "object_id"]
            for p in model.findall("plate")] == [["2"], ["3"], ["4"]]


def test_a_slot_the_file_does_not_have_is_refused(tmp_path):
    box = mesh_block(trimesh.creation.box())
    with Plate(tmp_path / "p.3mf", "T", FIVE[:2]) as plate:
        for slot in (0, 3):
            with pytest.raises(ValueError):
                plate.add(box, "x", slot)


def test_a_failed_plate_leaves_no_file(tmp_path):
    with pytest.raises(RuntimeError), Plate(tmp_path / "p.3mf", "T", FIVE) as plate:
        plate.add(mesh_block(trimesh.creation.box()), "x", 1)
        raise RuntimeError("boom")
    assert not (tmp_path / "p.3mf").exists()


def test_the_prime_tower_moves_only_when_a_file_changes_filament(tmp_path):
    box = mesh_block(trimesh.creation.box(extents=[10, 10, 10]))
    template_x = bambu._template()["base"]["wipe_tower_x"]
    with Plate(tmp_path / "one.3mf", "T", FIVE) as plate:
        plate.add(box, "x", 1)
        plate.add(box, "y", 1)
    with Plate(tmp_path / "two.3mf", "T", FIVE) as plate:
        plate.add(box, "x", 1)
        plate.add(box, "y", 2)
    assert parts(tmp_path / "one.3mf")[2]["wipe_tower_x"] == template_x
    two = parts(tmp_path / "two.3mf")[2]
    assert two["wipe_tower_x"] != template_x and len(two["wipe_tower_x"]) == 1


def colour_set():
    return SetDef(id="demo", name="Demo", parts=[{"id": "cube", "qty": 2, "color": "red"},
                                                 {"id": "cube", "qty": 5, "color": "blue"},
                                                 {"id": "cube", "qty": 6, "color": "black"}])


def test_a_sets_slots_run_from_the_most_used_colour_with_ties_by_name():
    assert [f.name for f in filament_slots(colour_set())] == ["black", "blue", "red"]


def test_a_colour_has_the_same_slot_in_the_part_file_and_the_plates(tmp_path):
    out = Path(build_set(colour_set(), 2, builder=fake_builder(tmp_path)).out_dir)
    files = [out / "red" / "cube_test_cube_red_x2.3mf", out / "plates" / "red.3mf", out / "plates" / "all_colours.3mf"]
    for f in files:
        root, _, proj = parts(f)
        assert [b.get("name") for b in root.findall("c:resources/m:basematerials/m:base", NS)] == ["black", "blue", "red"]
        assert len(proj["filament_colour"]) == 3
    for f in files[:2]:
        assert set(extruders(parts(f)[1]).values()) == {"3"}
    root, model, _ = parts(files[2])
    slot_of_object = extruders(model)
    copies = {}
    for item in root.findall("c:build/c:item", NS):                     # one item for each copy on the plates
        slot = slot_of_object[item.get("objectid")]
        copies[slot] = copies.get(slot, 0) + 1
    assert copies == {"1": 6, "2": 5, "3": 2}                           # black, blue, red: every piece of the set


def test_a_plate_file_has_one_object_per_entry_and_an_instance_for_each_copy(tmp_path):
    out = Path(build_set(colour_set(), 2, builder=fake_builder(tmp_path)).out_dir)
    root, model, _ = parts(out / "plates" / "red.3mf")
    names = [meta_of(o)["name"] for o in model.findall("object")]
    assert names == ["cube Test Cube"]
    assert len(root.findall("c:build/c:item", NS)) == 2
    assert [m.get("value") for m in model.iter("metadata") if m.get("key") == "instance_id"] == ["0", "1"]


def test_a_build_without_plates_writes_no_plates_folder(tmp_path):
    out = Path(build_set(colour_set(), 2, builder=fake_builder(tmp_path), plates=False).out_dir)
    assert not (out / "plates").exists() and (out / "all_parts").is_dir()


def test_a_one_colour_set_has_no_all_colours_file(tmp_path):
    s = SetDef(id="demo", name="Demo", parts=[{"id": "cube", "qty": 3, "color": "red"}])
    out = Path(build_set(s, 2, builder=fake_builder(tmp_path)).out_dir)
    assert sorted(p.name for p in (out / "plates").iterdir()) == ["plates.txt", "red.3mf"]


def test_plates_of_one_colour_each_need_no_ams_warning_however_many_colours_the_set_has(tmp_path):
    b = fake_builder(tmp_path)
    r = build_set(colour_set(), 2, builder=b, settings=Settings(ams_slots=1))
    assert not any("AMS" in w for w in r.warnings)      # every plate prints one filament


def test_two_corners_closer_than_the_written_places_are_not_written_as_one(tmp_path):
    # two cubes edge to edge, 0.4 microns apart: at 6 places their corners on that edge would be written as one
    one = trimesh.creation.box(extents=[1, 1, 1])
    two = one.copy()
    two.apply_translation([1 + 4e-7, 1, 0])
    near = trimesh.Trimesh(np.vstack([one.vertices, two.vertices]), np.vstack([one.faces, two.faces + 8]),
                           process=False)
    block = mesh_block(near)
    assert block.xml.count("<vertex ") == 16
    assert '"-0.500000"' in block.xml                                       # the rest keep their 6 places
    write_3mf(tmp_path / "s.3mf", block, "near", "red", "#C91A09", {})
    back = trimesh.load(tmp_path / "s.3mf", force="mesh")
    assert len(back.vertices) == 16 and back.is_watertight


def test_two_pieces_touching_at_one_point_are_written_as_two_corners_a_reader_keeps_apart(tmp_path):
    # two cubes meeting edge to edge: closed, but through two corners on each spot of the shared edge
    one = trimesh.creation.box(extents=[1, 1, 1])
    two = one.copy()
    two.apply_translation([1, 1, 0])
    pinch = trimesh.Trimesh(np.vstack([one.vertices, two.vertices]), np.vstack([one.faces, two.faces + 8]),
                            process=False)
    block = mesh_block(pinch)
    write_3mf(tmp_path / "p.3mf", block, "pinch", "red", "#C91A09", {})
    back = trimesh.load(tmp_path / "p.3mf", force="mesh")
    assert len(back.vertices) == 16 and back.is_watertight
    assert back.volume == pytest.approx(2.0, abs=1e-3)                         # moved a tenth of a micron, no more


def test_an_edge_of_no_length_is_collapsed_and_its_flat_triangles_dropped(tmp_path):
    # a closed box with one edge split by a corner on top of one of its ends: two flat triangles on an edge of no length
    box = trimesh.creation.box(extents=[10, 10, 10])
    v, f = np.asarray(box.vertices), np.asarray(box.faces).tolist()
    a, b, c = f[0]
    other = next(i for i, t in enumerate(f[1:], 1) if a in t and b in t)
    d = next(x for x in f[other] if x not in (a, b))
    n = len(v)
    faces = [t for i, t in enumerate(f) if i not in (0, other)] + [[a, n, c], [n, b, c], [b, n, d], [n, a, d]]
    speck = trimesh.Trimesh(np.vstack([v, v[a]]), faces, process=False)
    assert len(speck.faces) == 14 and (speck.area_faces == 0).sum() == 2
    block = mesh_block(speck)
    write_3mf(tmp_path / "z.3mf", block, "speck", "red", "#C91A09", {})
    back = trimesh.load(tmp_path / "z.3mf", force="mesh", process=False)
    assert len(back.vertices) == 8 and len(back.faces) == 12 and back.is_watertight
    assert back.volume == pytest.approx(1000.0)


def test_only_the_parts_that_need_them_carry_their_own_support_and_brim_settings(tmp_path):
    box = mesh_block(trimesh.creation.box(extents=[20, 20, 10]))
    with Plate(tmp_path / "s.3mf", "S", [Filament("red", "#C91A09")]) as plate:
        plate.add(box, "plain", 1)
        plate.add(box, "held", 1, settings=bambu.support_settings())
        plate.add(box, "tall", 1, settings=bambu.brim_settings())
    _, model, _ = parts(tmp_path / "s.3mf")
    own = {meta_of(o)["name"]: {k: v for k, v in meta_of(o).items() if k not in ("name", "extruder")}
           for o in model.findall("object")}
    assert own["plain"] == {}
    assert own["held"] == {"enable_support": "1", "support_type": "normal(auto)", "bridge_no_support": "1"}
    assert own["tall"] == {"brim_type": "outer_only", "brim_width": "5"}


def test_a_part_with_a_brim_keeps_the_brims_width_more_room_round_it(tmp_path):
    box = mesh_block(trimesh.creation.box(extents=[20, 20, 10]))
    with Plate(tmp_path / "b.3mf", "B", [Filament("red", "#C91A09")]) as plate:
        plate.add(box, "plain", 1, copies=3)
        plate.add(box, "tall", 1, settings=bambu.brim_settings(5))
    xs = sorted(float(i.get("transform").split()[9]) for i in parts(tmp_path / "b.3mf")[0].find("c:build", NS))
    gaps = [b - a - 20 for a, b in zip(xs, xs[1:], strict=False)]
    assert min(xs) - 10 >= MARGIN_MM - 1e-6 and min(gaps) >= GAP_MM - 1e-6
    assert any(g >= GAP_MM + 5 - 1e-6 for g in gaps) or min(xs) - 10 >= MARGIN_MM + 5 - 1e-6


def test_more_plates_than_bambu_studio_opens_go_in_several_files(tmp_path, monkeypatch):
    """Bambu Studio crashes opening a project of more than 36 plates (37 crashed it): a file with more is
    written as several, each with only its own plates' objects, its copies numbered from instance 0."""
    from cxscale.outputs import threemf
    monkeypatch.setattr(threemf, "MAX_PLATES", 3)
    big = mesh_block(trimesh.creation.box(extents=[200, 200, 4]))           # one to a plate
    small = mesh_block(trimesh.creation.box(extents=[20, 20, 4]))
    fils = [Filament("black", "#05131D"), Filament("red", "#C91A09")]
    folder = tmp_path / "plates"
    folder.mkdir()
    path = folder / "all_colours.3mf"
    with Plate(path, "t", fils, bed_mm=(256, 256, 256)) as pl:
        pl.add(big, "big", 1, copies=7)
        pl.add(small, "small", 2, copies=2)
    assert len(pl.plates) == 8
    names = [(f.name, k) for f, k in pl.files]
    assert names[:4] == [("all_colours.3mf", 1), ("all_colours.3mf", 2), ("all_colours.3mf", 3), ("all_colours_2.3mf", 1)]
    assert names[-1] == ("all_colours_3.3mf", 2)
    assert sorted(f.name for f in folder.iterdir()) == ["all_colours.3mf", "all_colours_2.3mf", "all_colours_3.3mf"]
    seen = 0
    for name in ("all_colours.3mf", "all_colours_2.3mf", "all_colours_3.3mf"):
        root, model, proj = parts(folder / name)
        n = len(list(model.iter("plate")))
        assert n == (3 if name != "all_colours_3.3mf" else 2) and proj["filament_colour"] == ["#05131D", "#C91A09"]
        items = root.findall("c:build/c:item", NS)
        objects = {o.get("id") for o in root.findall("c:resources/c:object", NS)}
        assert {i.get("objectid") for i in items} == objects                      # only the objects it uses
        assert {o.get("id") for o in model.iter("object")} == objects
        for oid in objects:
            ids = [m.get("value") for p in model.iter("plate") for inst in p.iter("model_instance")
                   for m in inst.iter("metadata") if m.get("key") == "instance_id"
                   and any(x.get("key") == "object_id" and x.get("value") == oid for x in inst.iter("metadata"))]
            assert ids == [str(k) for k in range(len(ids))]
        seen += len(items)
    assert seen == 9

    with Plate(path, "t", fils, bed_mm=(256, 256, 256)) as pl:                 # fewer plates: the old parts go
        pl.add(small, "small", 2, copies=2)
    assert [f.name for f in folder.iterdir()] == ["all_colours.3mf"] and len(pl.files) == 1


def test_objects_are_read_back_whole_whatever_the_reads_size():
    import io

    from cxscale.outputs.threemf import _objects
    one = b'<object id="2" type="model"><mesh>' + b"v" * 50 + b"</mesh></object>"
    two = b'<object id="17"><mesh/></object>'
    xml = b"<model><resources>" + one + two + b"</resources><build></build></model>"
    for size in (1, 7, 64, 10_000):
        assert list(_objects(io.BytesIO(xml), size)) == [(2, one), (17, two)]


def test_a_set_of_more_plates_than_bambu_studio_opens_says_which_file_each_is_in(tmp_path, monkeypatch):
    from cxscale.outputs import threemf
    monkeypatch.setattr(threemf, "MAX_PLATES", 1)
    r = build_set(colour_set(), 2, builder=fake_builder(tmp_path))
    assert len(r.plates) == 3 and r.plate_files == ["plates/all_colours.3mf", "plates/all_colours_2.3mf",
                                                    "plates/all_colours_3.3mf"]
    assert [(p.file, p.file_plate) for p in r.plates] == [("plates/black.3mf", 1), ("plates/blue.3mf", 1),
                                                          ("plates/red.3mf", 1)]
    assert all((Path(r.out_dir) / f).is_file() for f in r.plate_files)
