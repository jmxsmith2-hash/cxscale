"""Plates hold every piece of a set in its real quantity, one colour to a plate, with the space between parts you chose."""

import itertools
import json
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

from cxscale.core.settings import Settings
from cxscale.library.build import PartBuilder
from cxscale.library.geometry import load_mesh
from cxscale.outputs import bambu, threemf
from cxscale.sets.model import SetDef
from cxscale.sets.run import build_set

from .helpers import CUBE, PassThroughRemesher, make_library
from .test_bambu_3mf import extruders, parts
from .test_outputs import NS
from .test_patterns import builder as pattern_builder

QUADS = [ln for ln in CUBE.splitlines() if ln.startswith("4 ")]

@pytest.fixture(autouse=True)
def parts_too_big_stay_whole():
    """These tests are about parts too big for the bed left whole (cutting them is tests/test_split.py)."""
    from cxscale.core import settings as settings_mod

    settings_mod.save(settings_mod.Settings(split_big=False))



def box_dat(w: float, h: float, d: float) -> str:
    """A w x h x d LDU box, as the test cube's own quads scaled."""
    out = ["0 Test Box"]
    for ln in QUADS:
        t = ln.split()
        xyz = [float(v) for v in t[2:14]]
        for i in range(0, 12, 3):
            xyz[i], xyz[i + 1], xyz[i + 2] = xyz[i] * w / 20, xyz[i + 1] * h / 20, xyz[i + 2] * d / 20
        out.append("4 16 " + " ".join(f"{v:g}" for v in xyz))
    return "\n".join(out) + "\n"


def library(tmp_path: Path):
    lib = make_library(tmp_path / "ld")
    for name, size in {"bar": (100, 20, 20), "huge": (400, 20, 400), "tall": (20, 120, 20),
                       "long": (324, 20, 65)}.items():
        (tmp_path / "ld" / "parts" / f"{name}.dat").write_text(box_dat(*size), encoding="latin-1")
    return lib


def builder(tmp_path: Path) -> PartBuilder:
    return PartBuilder(library=library(tmp_path), remesher=PassThroughRemesher())


def small_set() -> SetDef:
    return SetDef(id="demo", name="Demo", parts=[
        {"id": "cube", "qty": 5, "color": "red"}, {"id": "bar", "qty": 3, "color": "blue"},
        {"id": "huge", "qty": 2, "color": "red"}, {"id": "cube", "qty": 4, "color": "blue"}])


def meta(node, key):
    return next(m.get("value") for m in node.findall("metadata") if m.get("key") == key)


def counts(path: Path):
    """The model root, the settings root, and for each plate the object ids (one per copy, instance numbers beside)."""
    root, model, _ = parts(path)
    per_plate = [[(meta(i, "object_id"), meta(i, "instance_id")) for i in plate.findall("model_instance")]
                 for plate in model.findall("plate")]
    return root, model, per_plate


def test_every_piece_is_on_a_plate_in_its_real_quantity_one_colour_to_a_plate(tmp_path):
    r = build_set(small_set(), 2, builder=builder(tmp_path))
    out = Path(r.out_dir)
    want = {("cube", "red"): 5, ("bar", "blue"): 3, ("cube", "blue"): 4}          # the huge ones fit no plate
    got: dict[tuple[str, str], int] = {}
    for pl in r.plates:
        for p in pl.parts:
            got[(p.id, pl.color)] = got.get((p.id, pl.color), 0) + p.copies
    assert got == want
    assert r.accounting == {"pieces": 14, "on_plates": 12, "too_big": 2, "not_printable": 0, "plates": len(r.plates),
                            "missing_parts": 0, "cut_in_pieces": 0}
    assert r.plate_summary == f"12 of 14 pieces on {len(r.plates)} plates; 2 too big for the bed (own files)"
    by_id = {(b.id, b.color): b for b in r.parts}
    assert by_id[("huge", "red")].too_big == 2 and by_id[("huge", "red")].on_plates == 0
    # the files say the same: an instance for each copy, and no plate mixes colours
    root, model, per_plate = counts(out / "plates" / "all_colours.3mf")
    assert len(root.findall("c:build/c:item", NS)) == 12 and len(per_plate) == len(r.plates)
    slot = extruders(model)
    assert len(model.findall("object")) == 3                                 # written once each, not once per copy
    for plate in per_plate:
        assert len({slot[oid] for oid, _ in plate}) == 1
    assert sorted(p.name for p in (out / "plates").iterdir()) == ["all_colours.3mf", "blue.3mf", "plates.txt", "red.3mf"]
    text = (out / "plates" / "plates.txt").read_text(encoding="utf-8")
    assert text.splitlines()[-1] == r.plate_summary
    assert "Plate 1 (blue)" in text or "Plate 1 (red)" in text
    assert "5 x cube Test Cube" in text and "Too big for the bed" in text
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["plates"][0]["number"] == 1 and manifest["accounting"]["on_plates"] == 12
    assert sum(p["pieces"] for p in manifest["plates"]) == 12


def test_a_colours_own_file_holds_the_same_plates(tmp_path):
    r = build_set(small_set(), 2, builder=builder(tmp_path))
    out = Path(r.out_dir)
    for colour in ("red", "blue"):
        _, _, mine = counts(out / "plates" / f"{colour}.3mf")
        assert [len(p) for p in mine] == [pl.pieces for pl in r.plates if pl.color == colour]
        files = [pl.file_plate for pl in r.plates if pl.color == colour]
        assert files == list(range(1, len(files) + 1))


def test_instances_can_be_turned_off_for_an_object_per_copy(tmp_path, monkeypatch):
    monkeypatch.setattr(threemf, "INSTANCES", False)
    r = build_set(small_set(), 2, builder=builder(tmp_path))
    root, model, _ = counts(Path(r.out_dir) / "plates" / "red.3mf")
    assert len(model.findall("object")) == 5 and len(root.findall("c:build/c:item", NS)) == 5
    assert {m.get("value") for m in model.iter("metadata") if m.get("key") == "instance_id"} == {"0"}
    assert r.accounting["on_plates"] == 12


def positions(path: Path):
    """Each copy's low corner on its own plate, for each plate."""
    root, _, per_plate = counts(path)
    items = root.findall("c:build/c:item", NS)
    bed = bambu.bed_mm()
    out: list[list[tuple[float, float]]] = []
    at = 0
    for index, plate in enumerate(per_plate):
        ox, oy = bambu.plate_origin(index, len(per_plate), bed)
        spots = []
        for _ in plate:
            m = [float(v) for v in items[at].get("transform").split()]
            spots.append((m[9] - ox, m[10] - oy))
            at += 1
        out.append(spots)
    return out


@pytest.mark.parametrize("gap", [3.0, 12.0])
def test_the_chosen_space_holds_between_every_two_parts(tmp_path, gap):
    s = SetDef(id="many", name="Many", parts=[{"id": "cube", "qty": 120, "color": "red"}])
    r = build_set(s, 2, builder=builder(tmp_path), gap_mm=gap)
    assert r.plate_gap_mm == gap and r.accounting["on_plates"] == 120
    size = 16.0                                       # a 20 LDU cube at 2x
    for spots in positions(Path(r.out_dir) / "plates" / "red.3mf"):
        for x, y in spots:
            assert 6 - 1e-3 <= x and x + size <= 256 - 6 + 1e-3 and 6 - 1e-3 <= y and y + size <= 256 - 6 + 1e-3
        for (x1, y1), (x2, y2) in itertools.combinations(spots, 2):
            assert max(abs(x1 - x2), abs(y1 - y2)) >= size + gap - 1e-3


def test_the_gap_changes_the_plate_count_and_the_setting_is_used_when_no_gap_is_given(tmp_path):
    s = SetDef(id="many", name="Many", parts=[{"id": "cube", "qty": 150, "color": "red"}])
    b = builder(tmp_path)
    tight = build_set(s, 2, builder=b, gap_mm=3.0)
    roomy = build_set(s, 2, builder=b, gap_mm=12.0)
    assert len(tight.plates) == 1 and len(roomy.plates) == 2
    assert tight.accounting["on_plates"] == roomy.accounting["on_plates"] == 150
    default = build_set(s, 2, builder=b, settings=Settings(plate_gap_mm=12.0))
    assert default.plate_gap_mm == 12.0 and len(default.plates) == 2
    with pytest.raises(ValueError):
        build_set(s, 2, builder=b, gap_mm=1.0)
    with pytest.raises(ValueError):
        Settings(plate_gap_mm=31.0)


def test_a_part_that_failed_is_counted_as_not_printable_so_the_totals_still_add_up(tmp_path):
    s = SetDef(id="d", name="D", parts=[{"id": "cube", "qty": 4, "color": "red"}, {"id": "ghost", "qty": 3, "color": "blue"}])
    r = build_set(s, 2, builder=builder(tmp_path))
    assert r.accounting["pieces"] == 7 and r.accounting["on_plates"] == 4 and r.accounting["not_printable"] == 3
    assert r.plate_summary == "4 of 7 pieces on 1 plate; 3 not printable (see the warnings)"
    assert "Not printable: 3 x ghost" in (Path(r.out_dir) / "plates" / "plates.txt").read_text(encoding="utf-8")


def test_a_build_that_loses_a_piece_raises_instead_of_looking_complete(tmp_path, monkeypatch):
    real = threemf.Plate.close

    def drops_one(self):
        plates = real(self)
        for plate in plates:
            if plate:
                plate.pop()
                break
        return plates

    monkeypatch.setattr(threemf.Plate, "close", drops_one)
    with pytest.raises(RuntimeError):
        build_set(small_set(), 2, builder=builder(tmp_path))


def test_a_printed_part_keeps_its_paint_in_every_copy_and_gets_plates_of_its_own(tmp_path):
    s = SetDef(id="pr", name="Pr", parts=[{"id": "printed", "qty": 3, "color": "yellow"},
                                          {"id": "plain", "qty": 2, "color": "yellow"}])
    r = build_set(s, 1, builder=pattern_builder(tmp_path))
    assert [(pl.color, [p.id for p in pl.parts]) for pl in r.plates] == [("yellow", ["plain"]), ("yellow", ["printed"])]
    out = Path(r.out_dir)
    root, _, _ = counts(out / "plates" / "yellow.3mf")
    assert len([t for t in root.findall(".//c:triangle", NS) if t.get("paint_color")]) == 4      # written once
    assert len(root.findall("c:build/c:item", NS)) == 5


def test_a_plain_plate_uses_the_whole_bed_and_a_printed_plate_keeps_the_towers_corner(tmp_path):
    s = SetDef(id="pr", name="Pr", parts=[{"id": "printed", "qty": 200, "color": "yellow"},
                                          {"id": "plain", "qty": 280, "color": "yellow"}])
    r = build_set(s, 1, builder=pattern_builder(tmp_path))
    spots = positions(Path(r.out_dir) / "plates" / "yellow.3mf")
    plain = [p for p, pl in zip(spots, r.plates, strict=True) if pl.parts[0].id == "plain"]
    printed = [p for p, pl in zip(spots, r.plates, strict=True) if pl.parts[0].id == "printed"]
    corner = 256 - 6 - 70
    size = 8.0                                              # a 20 LDU cube at 1x
    assert any(x + size + 6 > corner and y + size + 6 > corner for plate in plain for x, y in plate)
    assert plain and printed
    assert not any(x + size + 6 > corner and y + size + 6 > corner for plate in printed for x, y in plate)
    assert "wipe_tower_x" in json.loads(zipfile.ZipFile(Path(r.out_dir) / "plates" / "yellow.3mf")
                                        .read("Metadata/project_settings.config"))


def test_a_part_is_written_standing_the_way_orient_chose_and_the_cache_is_left_alone(tmp_path):
    b = builder(tmp_path)
    s = SetDef(id="t", name="T", parts=[{"id": "tall", "qty": 1, "color": "red"}])
    r = build_set(s, 2, builder=b)
    part = r.parts[0]
    assert part.orientation                                  # a word for how it stands
    assert sorted(part.dims_mm) == pytest.approx([16.0, 16.0, 96.0], abs=1e-3)
    cached = b.build(["tall"], 2, s.tolerance_for(2))[0]
    mesh = load_mesh(cached.file)
    assert mesh.extents.tolist() == pytest.approx([16, 96, 16], abs=1e-3)               # still as LDraw draws it


def test_the_plate_files_list_every_instance_once(tmp_path):
    r = build_set(small_set(), 2, builder=builder(tmp_path))
    with zipfile.ZipFile(Path(r.out_dir) / "plates" / "all_colours.3mf") as z:
        ET.fromstring(z.read("3D/3dmodel.model"))
        cfg = ET.fromstring(z.read("Metadata/model_settings.config"))
    pairs = [(meta(i, "object_id"), meta(i, "instance_id")) for i in cfg.iter("model_instance")]
    assert len(pairs) == len(set(pairs)) == 12


def test_a_turned_copy_is_written_with_the_quarter_turn_and_lands_inside_its_spot(tmp_path):
    import numpy as np
    import trimesh

    from cxscale.outputs.threemf import Filament, Plate, mesh_block

    long_ = mesh_block(trimesh.creation.box(extents=[240, 100, 10]))
    tall = mesh_block(trimesh.creation.box(extents=[100, 240, 10]))
    with Plate(tmp_path / "t.3mf", "T", [Filament("red", "#C91A09")]) as plate:
        plate.add(long_, "long", 1)
        plate.add(tall, "tall", 1)
    scene = trimesh.load(tmp_path / "t.3mf")
    boxes = sorted((g.bounds for g in (scene.dump())), key=lambda b: float(b[0][1]))
    assert len(boxes) == 2
    lo = np.min([b[0] for b in boxes], axis=0)
    hi = np.max([b[1] for b in boxes], axis=0)
    assert lo.tolist() == pytest.approx([6, 6, 0], abs=1e-3) and hi[0] <= 250 + 1e-3 and hi[1] <= 250 + 1e-3
    assert all(float(b[1][0] - b[0][0]) == pytest.approx(240, abs=1e-3) for b in boxes)      # the tall one lies down
    assert boxes[1][0][1] - boxes[0][1][1] >= 6 - 1e-3                                       # the gap holds between them


def _fake_builds(monkeypatch, tmp_path):
    import cxscale.sets.run as run
    monkeypatch.setattr(run, "PartBuilder", lambda settings=None: PartBuilder(
        settings, library=library(tmp_path), remesher=PassThroughRemesher()))


def _import_demo(client, headers):
    client.post("/api/sets/import", json={"filename": "p.csv", "text": "Part,Color,Quantity\ncube,14,3\n",
                                          "id": "demo", "name": "Demo"}, headers=headers)


def test_the_window_saves_the_space_between_parts_and_sends_it_with_the_build(tmp_path, monkeypatch):
    import time

    from fastapi.testclient import TestClient

    from cxscale.app.server import create_app
    h = {"X-CXscale": "1"}
    client = TestClient(create_app())
    assert client.get("/api/state").json()["setup"]["plate_gap_mm"] == 6.0
    assert client.put("/api/settings/plate-gap", json={"gap_mm": 12}, headers=h).json() == {"plate_gap_mm": 12.0}
    assert client.get("/api/state").json()["setup"]["plate_gap_mm"] == 12.0
    assert client.put("/api/settings/plate-gap", json={"gap_mm": 31}, headers=h).status_code == 422
    assert client.put("/api/settings/plate-gap", json={"gap_mm": 12}).status_code == 403
    _fake_builds(monkeypatch, tmp_path)
    _import_demo(client, h)
    assert client.post("/api/build", json={"set": "demo", "scale": 2, "gap_mm": 1}, headers=h).status_code == 400
    job = client.post("/api/build", json={"set": "demo", "scale": 2, "gap_mm": 3}, headers=h).json()["job"]
    for _ in range(100):
        j = client.get(f"/api/jobs/{job}").json()
        if j["state"] != "running":
            break
        time.sleep(0.1)
    assert j["state"] == "done", j
    assert j["result"]["plate_gap_mm"] == 3 and j["result"]["plates"][0]["pieces"] == 3


def test_the_window_keeps_whether_prints_are_merged_to_fit_the_ams():
    from fastapi.testclient import TestClient

    from cxscale.app.server import create_app
    from cxscale.core import settings as settings_mod
    h = {"X-CXscale": "1"}
    client = TestClient(create_app())
    assert client.get("/api/state").json()["setup"]["merge_prints"] is True
    assert client.put("/api/settings/merge-prints", json={"on": False}, headers=h).json() == {"merge_prints": False}
    assert client.get("/api/state").json()["setup"]["merge_prints"] is False and not settings_mod.load().merge_prints
    assert client.put("/api/settings/merge-prints", json={"on": True}).status_code == 403


def test_a_sets_minifigure_parts_are_also_in_a_minifigures_folder_with_a_plate_file_of_their_own(tmp_path):
    """Hair and helmets count too ("Minifigure ..."); a brick does not. The minifigures plates are plates of the set:
    every piece is counted once."""
    b = builder(tmp_path)
    (tmp_path / "ld" / "parts" / "fighat.dat").write_text(box_dat(30, 20, 30).replace("0 Test Box", "0 Minifigure Helmet Test"),
                                                         encoding="latin-1")
    s = SetDef(id="figs", name="Figs", parts=[{"id": "fighat", "qty": 2, "color": "red"},
                                              {"id": "fighat", "qty": 1, "color": "blue"},
                                              {"id": "cube", "qty": 3, "color": "red"}])
    r = build_set(s, 2, builder=b)
    out = Path(r.out_dir)
    assert sorted(r.minifigure_files) == ["minifigures/fighat_minifigure_helmet_test_blue_x1.3mf",
                                       "minifigures/fighat_minifigure_helmet_test_red_x2.3mf", "minifigures/minifigures.3mf"]
    assert all((out / f).is_file() for f in r.minifigure_files)
    assert sorted(f.name for f in (out / "minifigures").iterdir()) == sorted(Path(f).name for f in r.minifigure_files)
    plates = counts(out / "minifigures" / "minifigures.3mf")[2]
    assert sum(len(pl) for pl in plates) == 3 and len(plates) == 2                    # one colour a plate
    # the set's own plates: mini figure parts on none of the others', after them, and in that file
    assert [(pl.color, pl.minifigure, pl.file, pl.file_plate, {x.id for x in pl.parts}) for pl in r.plates] == [
        ("red", False, "plates/red.3mf", 1, {"cube"}), ("red", True, "minifigures/minifigures.3mf", 1, {"fighat"}),
        ("blue", True, "minifigures/minifigures.3mf", 2, {"fighat"})]
    assert sorted(f.name for f in (out / "plates").iterdir()) == ["all_colours.3mf", "plates.txt", "red.3mf"]
    assert "Plate 2 (red, mini figures) [minifigures/minifigures.3mf plate 1]" in \
        (out / "plates" / "plates.txt").read_text(encoding="utf-8")
    assert r.accounting["on_plates"] == r.accounting["pieces"] == 6
    assert build_set(SetDef(id="none", name="None", parts=[{"id": "cube", "qty": 1, "color": "red"}]), 2,
                     builder=b).minifigure_files == []
    # one colour: two files all the same, so one with every plate too
    one = build_set(SetDef(id="one", name="One", parts=[{"id": "fighat", "qty": 1, "color": "red"},
                                                        {"id": "cube", "qty": 1, "color": "red"}]), 2, builder=b)
    assert [(pl.file, pl.pieces) for pl in one.plates] == [("plates/red.3mf", 1), ("minifigures/minifigures.3mf", 1)]
    assert one.plate_files == ["plates/all_colours.3mf"]
    figs = build_set(SetDef(id="only", name="Only", parts=[{"id": "fighat", "qty": 1, "color": "red"}]), 2, builder=b)
    assert [pl.file for pl in figs.plates] == figs.plate_files == ["minifigures/minifigures.3mf"]


def test_what_counts_as_a_minifigure_part():
    from cxscale.sets.minifigures import is_minifigure_part
    for name, pid in (("Minifigure Torso with SW Darth Vader Death Star Pattern", "973psz"), ("Minifigure Helmet Darth Vader", "30368"),
                      ("Minifigure, Head Male Scars Gray", "3626cps2"), ("Minifigure Cape Cloth", "522"),
                      ("Bar  4L (Lightsaber Blade / Wand)", "30374"), ("FILE 3626cps2.dat", "3626cps2")):
        assert is_minifigure_part(name, pid), name
    for name, pid in (("Brick  2 x  4", "3001"), ("Windscreen  3 x  6 x  1", "30366ps1"), ("Bar  4L", "30374x")):
        assert not is_minifigure_part(name, pid), name


def test_the_minifigures_folder_opens_from_the_window(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from cxscale.app import server
    from cxscale.app.server import create_app
    from cxscale.sets import store
    h = {"X-CXscale": "1"}
    opened = []
    monkeypatch.setattr(server.window, "open_folder", lambda f: opened.append(f) or True)
    store.save(SetDef(id="figs", name="Figs", parts=[{"id": "cube", "qty": 1, "color": "red"}]))
    folder = run_out_folder("figs") / "minifigures"
    folder.mkdir(parents=True)
    client = TestClient(create_app())
    got = client.post("/api/open", json={"set": "figs", "scale": 2, "clearance": "normal", "minifigures": True}, headers=h)
    assert got.status_code == 200 and opened == [folder]
    launched = []
    monkeypatch.setattr(server, "launch_bambu", lambda p: launched.append(p) or True)
    monkeypatch.setattr(server.settings_mod, "bambu_studio", lambda *_: Path("bambu.exe"))
    (folder / "minifigures.3mf").write_bytes(b"x")
    body = {"set": "figs", "scale": 2, "clearance": "normal"}
    assert client.post("/api/open-in-bambu", json={**body, "file": "minifigures/minifigures.3mf"}, headers=h).status_code == 200
    assert launched == [(folder / "minifigures.3mf").resolve()]
    assert client.post("/api/open-in-bambu", json={**body, "file": "minifigures/other.3mf"}, headers=h).status_code == 400


def run_out_folder(set_id):
    from cxscale.core.tolerance import Tolerance
    from cxscale.sets.buildinfo import out_folder
    return out_folder(set_id, 2, Tolerance.NORMAL)


def test_the_command_line_takes_merge_and_no_merge(tmp_path, monkeypatch):
    import pytest

    from cxscale import cli
    from cxscale.sets import run, store
    _fake_builds(monkeypatch, tmp_path)
    store.save(SetDef(id="demo", name="Demo", parts=[{"id": "cube", "qty": 1, "color": "red"}]))
    seen = []

    def fake(*_a, **k):
        seen.append(k["merge_prints"])
        raise SystemExit(0)
    monkeypatch.setattr(run, "build_set", fake)
    for args, want in ((["--no-merge"], False), (["--merge"], True), ([], None)):
        with pytest.raises(SystemExit):
            cli.main(["build", "demo", *args])
        assert seen[-1] is want


def test_the_command_line_takes_a_gap_and_prints_the_closing_line(tmp_path, monkeypatch, capsys):
    import pytest

    from cxscale import cli
    from cxscale.sets import store
    _fake_builds(monkeypatch, tmp_path)
    store.save(SetDef(id="demo", name="Demo", parts=[{"id": "cube", "qty": 3, "color": "red"}]))
    with pytest.raises(SystemExit) as e:
        cli.main(["build", "demo", "--scale", "2", "--gap", "12"])
    out = capsys.readouterr().out
    assert e.value.code == 0 and "3 of 3 pieces on 1 plate" in out
    with pytest.raises(SystemExit) as e:
        cli.main(["build", "demo", "--gap", "1"])
    assert e.value.code == 2


def test_a_minifigure_part_in_a_set_stands_the_way_the_minifigure_maker_stands_it():
    import numpy as np
    import trimesh

    from cxscale.library.build import PartResult
    from cxscale.minifigure.figure import FRONT_UP, UPRIGHT
    from cxscale.sets.pieces import _orientation

    slab = trimesh.creation.box(bounds=[[0, 0, 0], [20, 10, 4]])
    front = {int(i): 2 for i in np.flatnonzero(slab.face_normals[:, 2] < -0.5)}
    torso = PartResult(pid="973", name="Minifigure Torso")
    rot, how = _orientation(torso, slab, None, None)
    assert np.allclose(rot, UPRIGHT[:3, :3]) and how == "upright"
    rot, how = _orientation(torso, slab, front, None)                   # printed on the front: lies on its back
    assert np.allclose(rot, FRONT_UP[:3, :3]) and how.startswith("on its back")
    rot, _ = _orientation(PartResult(pid="3626", name="Minifigure Head"), slab, front, None)
    assert np.allclose(rot, UPRIGHT[:3, :3])                                 # a head never lies down


def test_a_figures_arm_stands_on_its_sleeve_and_a_hand_on_its_post():
    import numpy as np
    import trimesh

    from cxscale.library.build import PartResult
    from cxscale.minifigure.figure import UPRIGHT
    from cxscale.sets.pieces import _orientation

    sleeve = trimesh.creation.cylinder(radius=6.0, height=30.0)             # its flat end where LDraw's (0, 1, -1) goes
    sleeve.apply_transform(trimesh.geometry.align_vectors([0, 0, 1], np.array([0.0, 1.0, -1.0]) / np.sqrt(2)))
    rot, how = _orientation(PartResult(pid="3818", name="Minifigure Arm Right"), sleeve, None, None)
    assert how == "on the end of its sleeve" and np.allclose(rot @ (np.array([0.0, 1.0, -1.0]) / np.sqrt(2)), [0, 0, -1])
    post = trimesh.creation.cylinder(radius=3.0, height=30.0)               # the post's end looks to LDraw's +z
    rot, how = _orientation(PartResult(pid="3820", name="Minifigure Hand"), post, None, None)
    assert how == "on the end of its post" and np.allclose(rot @ [0.0, 0.0, 1.0], [0, 0, -1])
    ball = trimesh.creation.icosphere(radius=10.0)                          # no flat end: as it was
    rot, how = _orientation(PartResult(pid="3820", name="Minifigure Hand"), ball, None, None)
    assert how == "upright" and np.allclose(rot, UPRIGHT[:3, :3])


def _outlines_on_plates(path: Path):
    """Each build item's real outline (hull of its placed corners) by plate, and its turn about z (degrees)."""
    import numpy as np

    from cxscale.outputs import packing

    root, model, per_plate = counts(path)
    corners = {o.get("id"): np.array([[float(v.get(a)) for a in "xyz"] for v in o.iter(f"{{{NS['c']}}}vertex")])
               for o in root.iter(f"{{{NS['c']}}}object")}
    items = root.findall("c:build/c:item", NS)
    bed = bambu.bed_mm()
    out, k = [], 0
    for plate, copies in enumerate(per_plate):
        ox, oy = bambu.plate_origin(plate, len(per_plate), bed)
        for _ in copies:
            t = np.array(items[k].get("transform").split(), float).reshape(4, 3)
            placed = corners[items[k].get("objectid")] @ t[:3] + t[3]
            out.append((plate, packing.outline(placed[:, :2] - [ox, oy]), float(np.degrees(np.arctan2(t[0, 1], t[0, 0])))))
            k += 1
    return out


def test_a_part_too_long_to_lie_straight_goes_across_a_plate_inside_its_margins(tmp_path):
    from cxscale.outputs import packing

    s = SetDef(id="long", name="Long", parts=[{"id": "long", "qty": 3, "color": "red"},
                                              {"id": "cube", "qty": 6, "color": "red"},
                                              {"id": "huge", "qty": 1, "color": "red"}])
    r = build_set(s, 2, builder=builder(tmp_path))                    # long is 259.2 x 52 mm at 2x
    by_id = {b.id: b for b in r.parts}
    assert by_id["long"].on_plates == 3 and by_id["long"].too_big == 0 and by_id["long"].across_deg == 45
    assert by_id["long"].fits_bed and by_id["huge"].too_big == 1
    assert r.accounting["on_plates"] == 9 and r.accounting["too_big"] == 1
    assert not any(w.startswith("long ") for w in r.warnings)
    text = (Path(r.out_dir) / "plates" / "plates.txt").read_text(encoding="utf-8")
    assert "x long Test Box (across at 45°)" in text and "1 x huge" in text.split("Too big")[1]
    shapes = _outlines_on_plates(Path(r.out_dir) / "plates" / "red.3mf")
    assert sum(abs(a) % 90 > 1e-6 for _, _, a in shapes) == 3
    for _, poly, _ in shapes:
        if poly.max() < 300:                                        # (the huge one has a plate of its own)
            assert poly.min() >= 6 - 1e-4 and poly.max() <= 250 + 1e-4
    for (p1, a, _), (p2, b, _) in itertools.combinations(shapes, 2):
        if p1 == p2:
            assert packing.apart(a, b) >= 6 - 1e-4
    single = next((Path(r.out_dir) / "red").glob("long_*.3mf"))     # its own file is turned too, to fit the bed
    (_, poly, angle), = _outlines_on_plates(single)
    assert abs(angle) % 90 > 1e-6 and poly.min() >= 0 and poly.max() <= 256


def test_supports_and_brims_are_set_for_the_parts_that_need_them_and_shown(tmp_path, monkeypatch):
    from cxscale.library import orient

    monkeypatch.setattr(orient, "needs_support", lambda st, scale: 70 < max(st.size[:2]) < 90)   # the bar
    monkeypatch.setattr(orient, "needs_brim", lambda st: max(st.size[:2]) > 90)     # the tall one, lying down
    s = SetDef(id="sb", name="SB", parts=[{"id": "bar", "qty": 2, "color": "red"},
                                          {"id": "tall", "qty": 1, "color": "red"},
                                          {"id": "cube", "qty": 2, "color": "red"}])
    r = build_set(s, 2, builder=builder(tmp_path))
    by_id = {b.id: b for b in r.parts}
    assert (by_id["bar"].supports, by_id["bar"].brim) == (True, False)
    assert (by_id["tall"].supports, by_id["tall"].brim) == (False, True)
    assert not by_id["cube"].supports and not by_id["cube"].brim
    shown = {p.id: (p.supports, p.brim) for pl in r.plates for p in pl.parts}
    assert shown == {"bar": (True, False), "tall": (False, True), "cube": (False, False)}
    _, model, _ = parts(Path(r.out_dir) / "plates" / "red.3mf")
    keys = {meta(o, "name").split()[0]: {m.get("key") for m in o.findall("metadata")} - {"name", "extruder"}
            for o in model.findall("object")}
    assert keys == {"bar": {"enable_support", "support_type", "bridge_no_support"}, "tall": {"brim_type", "brim_width"},
                    "cube": set()}
    _, single, _ = parts(next((Path(r.out_dir) / "red").glob("bar_*.3mf")))
    assert meta(single.find("object"), "enable_support") == "1"
    assert "bar Test Box (supports)" in (Path(r.out_dir) / "plates" / "plates.txt").read_text(encoding="utf-8")


def test_a_folder_a_program_has_open_is_emptied_and_the_build_goes_on(tmp_path, monkeypatch):
    """Windows won't remove a folder an Explorer window or Bambu Studio has open (8017's all_parts, 2026-11-19),
    and that stopped the whole build. Now it is only emptied; a file held open says which and what to do."""
    import os

    import pytest

    from cxscale.core.paths import FolderBusy, clear_folder
    out = tmp_path / "build"
    (out / "all_parts").mkdir(parents=True)
    (out / "all_parts" / "a.3mf").write_bytes(b"x")
    (out / "black").mkdir()
    (out / "black" / "b.3mf").write_bytes(b"x")
    rmdir = os.rmdir

    def busy_dir(path, *a, **k):
        if Path(path).name == "all_parts":
            raise PermissionError(32, "in use")
        return rmdir(path, *a, **k)
    monkeypatch.setattr(os, "rmdir", busy_dir)
    assert clear_folder(out) == out
    assert out.is_dir() and [p.name for p in out.rglob("*")] == ["all_parts"]        # only the busy folder, empty
    (out / "black").mkdir()
    (out / "black" / "b.3mf").write_bytes(b"x")
    unlink = os.unlink

    def busy_file(path, *a, **k):
        if Path(path).name == "b.3mf":
            raise PermissionError(32, "in use")
        return unlink(path, *a, **k)
    monkeypatch.setattr(os, "unlink", busy_file)
    with pytest.raises(FolderBusy, match=r"b\.3mf is open in another program"):
        clear_folder(out)
