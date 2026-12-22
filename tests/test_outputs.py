import json
import xml.etree.ElementTree as ET
import zipfile

import numpy as np
import pytest
import trimesh

from cxscale.core.settings import Settings
from cxscale.core.tolerance import Tolerance
from cxscale.library.build import PartBuilder
from cxscale.outputs import coupon, estimate
from cxscale.outputs.threemf import write_3mf
from cxscale.sets.buildinfo import mixed_clearances
from cxscale.sets.model import SetDef
from cxscale.sets.run import build_set

from .helpers import PassThroughRemesher, make_library

NS = {"c": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02",
      "m": "http://schemas.microsoft.com/3dmanufacturing/material/2015/02"}


def test_a_3mf_holds_one_colored_part_in_millimeters(tmp_path):
    path = tmp_path / "p.3mf"
    write_3mf(path, trimesh.creation.box(extents=[10, 20, 30]), "A <&> part", "yellow", "#F2CD37", {"Quantity": "7"})
    with zipfile.ZipFile(path) as z:
        assert set(z.namelist()) == {"[Content_Types].xml", "_rels/.rels", "3D/3dmodel.model",
                                     "Metadata/model_settings.config", "Metadata/project_settings.config"}
        root = ET.fromstring(z.read("3D/3dmodel.model"))
    assert root.get("unit") == "millimeter"
    assert root.find("c:resources/m:basematerials/m:base", NS).get("displaycolor") == "#F2CD37FF"
    assert len(root.findall(".//c:vertex", NS)) == 8 and len(root.findall(".//c:triangle", NS)) == 12
    meta = {m.get("name"): m.text for m in root.findall("c:metadata", NS)}
    assert meta["Quantity"] == "7" and meta["Title"] == "A <&> part"
    assert len(root.findall("c:build/c:item", NS)) == 1


def read_back(path):
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("3D/3dmodel.model"))
    v = np.array([[float(t.get(k)) for k in "xyz"] for t in root.findall(".//c:vertex", NS)])
    f = np.array([[int(t.get(k)) for k in ("v1", "v2", "v3")] for t in root.findall(".//c:triangle", NS)])
    return trimesh.Trimesh(v, f, process=False)


def test_a_triangle_soup_is_written_with_shared_corners_so_a_slicer_sees_no_open_edges(tmp_path):
    box = trimesh.creation.icosphere(subdivisions=2, radius=10)
    soup = trimesh.Trimesh(box.vertices[box.faces].reshape(-1, 3), np.arange(len(box.faces) * 3).reshape(-1, 3),
                           process=False)
    assert not soup.is_watertight                                   # every corner is its own vertex
    write_3mf(tmp_path / "s.3mf", soup, "ball", "red", "#FF0000")
    back = read_back(tmp_path / "s.3mf")
    assert back.is_watertight and back.is_winding_consistent and len(back.vertices) == len(box.vertices)


def test_an_inside_out_part_is_flipped_and_a_collapsed_triangle_dropped(tmp_path):
    box = trimesh.creation.box(extents=[10, 10, 10])
    bad = trimesh.Trimesh(box.vertices, np.vstack([box.faces[:, ::-1], [[0, 0, 1]]]), process=False)
    write_3mf(tmp_path / "b.3mf", bad, "box", "red", "#FF0000")
    back = read_back(tmp_path / "b.3mf")
    assert back.is_watertight and back.volume > 0 and len(back.faces) == 12


def test_two_triangles_folded_back_to_back_are_both_dropped(tmp_path):
    box = trimesh.creation.box(extents=[10, 10, 10])
    spare = len(box.vertices)                                   # a corner off the surface, for the flap to reach to
    flap = [[0, 1, spare], [1, 0, spare]]                       # the same three corners, facing both ways
    folded = trimesh.Trimesh(np.vstack([box.vertices, [[20.0, 20.0, 20.0]]]), np.vstack([box.faces, flap]), process=False)
    assert not folded.is_watertight
    write_3mf(tmp_path / "f.3mf", folded, "box", "red", "#FF0000")
    back = read_back(tmp_path / "f.3mf")
    assert back.is_watertight and len(back.faces) == 12 and len(back.vertices) == 8


def test_bed_check_ignores_orientation():
    bed = (256.0, 256.0, 256.0)
    assert estimate.fits_bed([300, 10, 10], bed) is False
    assert estimate.fits_bed([250, 250, 250], bed) is True
    assert estimate.fits_bed([200, 255, 10], (256.0, 210.0, 256.0)) is True    # rotates to fit
    assert estimate.fits_bed([220, 220, 220], (256.0, 210.0, 256.0)) is False


def test_estimates_scale_with_volume():
    s = Settings()
    assert estimate.filament_g(2000, s) == pytest.approx(2 * estimate.filament_g(1000, s))
    assert estimate.minutes(2000, s) == pytest.approx(2 * estimate.minutes(1000, s))


def test_the_coupon_has_every_fit_on_it():
    mesh = coupon.make(2, 0.2)
    assert len(mesh.split(only_watertight=False)) == 10
    assert mesh.bounds[0].tolist() == pytest.approx([0, 0, 0], abs=1e-6)
    tight, loose = coupon.make(2, 0.1), coupon.make(2, 0.3)
    assert loose.volume < tight.volume       # a looser fit cuts more out of the blocks


def test_the_pin_stays_nominal_while_the_hole_takes_the_clearance():
    mm = 0.8
    pin = [p for p in coupon.make(2, 0.3).split(only_watertight=False)
           if abs(p.bounds[1][2] - p.bounds[0][2] - coupon.SHAFT_LEN * mm) < 1e-3
           and p.bounds[1][0] - p.bounds[0][0] < 15 * mm][0]
    assert pin.bounds[1][0] - pin.bounds[0][0] == pytest.approx(2 * 6 * mm, abs=0.05)


def fake_builder(tmp_path) -> PartBuilder:
    return PartBuilder(library=make_library(tmp_path / "ld"), remesher=PassThroughRemesher())


def test_build_set_writes_one_named_3mf_per_part_and_a_manifest(tmp_path):
    s = SetDef(id="demo", name="Demo", parts=[{"id": "cube", "qty": 12, "color": "yellow"},
                                              {"id": "ghost", "qty": 1, "color": "red"}],
               missing=[{"id": "x1", "name": "New thing", "note": "2026"}], tolerance=Tolerance.LOOSE)
    r = build_set(s, 2, builder=fake_builder(tmp_path))
    assert r.clearance == "loose" and r.clearance_mm == 0.3 and r.scale_label == "2x"
    files = sorted(p.relative_to(r.out_dir).as_posix() for p in __import__("pathlib").Path(r.out_dir).glob("*/*.3mf"))
    assert files == ["all_parts/cube_test_cube_yellow_x12.3mf", "plates/all_colors.3mf",
                     "plates/yellow.3mf", "yellow/cube_test_cube_yellow_x12.3mf"]   # red is in the set too
    assert r.parts[0].file_3mf == "yellow/cube_test_cube_yellow_x12.3mf"
    manifest = json.loads(open(r.out_dir + "/manifest.json").read())
    assert manifest["totals"]["pieces"] == 12
    text = " ".join(r.warnings)
    assert "ghost: missing" in text and "x1 New thing: not in LDraw" in text


def test_a_part_that_came_out_open_is_said_to_have_no_clearance(tmp_path):
    from cxscale.sets.buildinfo import OPEN_PART

    b = fake_builder(tmp_path)
    real = b.build
    b.build = lambda *a, **k: [r.model_copy(update={"watertight": False}) for r in real(*a, **k)]
    r = build_set(SetDef(id="demo", name="Demo", parts=[{"id": "cube"}]), 2, builder=b)
    assert any(w.startswith("cube ") and w.endswith(OPEN_PART) for w in r.warnings)
    assert "no clearance" in OPEN_PART and r.parts[0].watertight is False


def test_the_set_chooses_its_clearance_per_scale(tmp_path):
    s = SetDef(id="demo", name="Demo", parts=[{"id": "cube"}], tolerance_by_scale={"3x": Tolerance.TIGHT})
    b = fake_builder(tmp_path)
    assert build_set(s, 3, builder=b).clearance == "tight"
    assert build_set(s, 4, builder=b).clearance == "normal"
    assert build_set(s, 4, Tolerance.LOOSE, builder=b).clearance == "loose"


def test_a_second_clearance_at_the_same_scale_says_what_mixing_the_two_builds_gives(tmp_path):
    def built(folder: str, name: str, mm: float):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "manifest.json").write_text(json.dumps({"clearance": name, "clearance_mm": mm}))
        return tmp_path / folder

    loose = built("2x-loose", "loose", 0.3)
    assert mixed_clearances(loose, 2, Tolerance.LOOSE) == []             # the only build at 2x
    built("2x-normal", "normal", 0.2)
    built("2x-firm", "firm", -0.1)
    built("3x-tight", "tight", 0.1)                                      # another scale: not a mix
    (tmp_path / "2x-snug").mkdir()                                       # never finished: no manifest
    assert mixed_clearances(loose, 2, Tolerance.LOOSE) == [
        "this set is also built at 2x with other clearances: a stud, tube or gear tooth from one of those builds "
        "meets one from this build (loose, 0.3 mm) with the average of the two (firm 0.1 mm, normal 0.25 mm)"]


def test_a_set_with_no_studs_or_teeth_is_not_warned_about_mixing(tmp_path):
    s = SetDef(id="mix", name="Mix", parts=[{"id": "cube"}])            # the test cube's stud is not really there
    b = fake_builder(tmp_path)
    build_set(s, 2, Tolerance.NORMAL, builder=b)
    assert not any("also built" in w for w in build_set(s, 2, Tolerance.LOOSE, builder=b).warnings)


def test_parts_too_big_for_the_bed_are_warned_about_not_dropped(tmp_path):
    s = SetDef(id="big", name="Big", parts=[{"id": "cube"}])
    r = build_set(s, 10, builder=fake_builder(tmp_path), settings=Settings(bed_mm=(50.0, 50.0, 50.0), split_big=False))
    assert r.parts[0].fits_bed is False and r.parts[0].file_3mf
    assert any("does not fit" in w for w in r.warnings)


def test_a_rebuild_leaves_no_stale_files(tmp_path):
    b = fake_builder(tmp_path)
    build_set(SetDef(id="d", name="d", parts=[{"id": "cube", "color": "red"}]), 1, builder=b)
    r = build_set(SetDef(id="d", name="d", parts=[{"id": "cube", "color": "blue"}]), 1, builder=b)
    found = [p.relative_to(r.out_dir).as_posix() for p in __import__("pathlib").Path(r.out_dir).glob("**/*.3mf")]
    assert sorted(found) == ["all_parts/cube_test_cube_blue_x1.3mf", "blue/cube_test_cube_blue_x1.3mf",
                             "plates/blue.3mf"]                                                   # no red left


def test_the_coupons_clip_and_socket_take_the_clearance_and_the_bar_and_ball_do_not():
    clip_t, bar_t = coupon._clip_and_bar(1.0, 0.1, 0.1)
    clip_l, bar_l = coupon._clip_and_bar(1.0, 0.3, 0.1)
    socket_t, ball_t = coupon._ball_and_socket(1.0, 0.1, 0.1)
    socket_l, ball_l = coupon._ball_and_socket(1.0, 0.3, 0.1)
    assert clip_l.volume < clip_t.volume and socket_l.volume < socket_t.volume
    assert bar_l.volume == pytest.approx(bar_t.volume) and ball_l.volume == pytest.approx(ball_t.volume)


@pytest.mark.parametrize("scale", [1, 3])
def test_the_ball_stands_on_its_stems_flat_end_and_not_on_a_speck_of_its_round_side(scale):
    from cxscale.core.scale import mm_per_ldu

    mm = mm_per_ldu(scale)
    ball = coupon._ball_and_socket(mm, 0.0, 0.06)[1]
    on_bed = (ball.triangles_center[:, 2] < 1e-3) & (ball.face_normals[:, 2] < -0.99)
    assert ball.bounds[0][2] == pytest.approx(0.0, abs=1e-9) and ball.is_watertight
    assert ball.area_faces[on_bed].sum() == pytest.approx(np.pi * (4 * mm) ** 2, rel=0.05)   # the stem's end, r 4 LDU


def test_rows_are_made_unique_and_sorted_as_numpy_does_it():
    from cxscale.outputs import threemf

    rng = np.random.default_rng(3)
    for rows in (rng.integers(0, 9, (500, 2)), rng.integers(0, 40, (800, 3)).astype(np.int32),
                 np.round(rng.normal(size=(600, 3)), 1), np.zeros((0, 3), np.int64),
                 rng.integers(0, 2 ** 40, (50, 2))):                      # too big to pack: sorted a column at a time
        want = np.unique(rows, axis=0, return_inverse=True, return_counts=True)
        got = threemf._unique_rows(rows)
        for w, g in zip(want, got, strict=True):
            assert np.array_equal(w.reshape(-1) if w.ndim == 1 else w, g)
        assert got[0].dtype == rows.dtype
        if rows.dtype.kind in "iu" and rows.shape[1] in (2, 3):
            assert np.array_equal(threemf._sorted_rows(rows), np.sort(rows, axis=1))


def test_rows_of_text_skip_the_special_ones():
    from cxscale.outputs import threemf

    rows = np.arange(12).reshape(4, 3)
    special = np.array([False, True, False, True])
    text = threemf._rows_text("<%d %d %d>", rows, special, lambda i: f"[{i}]")
    assert text == "<0 1 2>[1]<6 7 8>[3]"
    assert threemf._rows_text("<%d %d %d>", rows[:0], special[:0], str) == ""


def test_a_cut_part_keeps_where_its_studs_point_for_the_orientation(tmp_path):
    from pathlib import Path

    from cxscale.library import orient

    lib = make_library(tmp_path / "ld")
    b = PartBuilder(library=lib, remesher=PassThroughRemesher())
    r = b.build(["cube"], 1, Tolerance.NORMAL)[0]
    kept = np.asarray(json.loads(Path(r.file).with_suffix(".studs.json").read_text()), float).reshape(-1, 3)
    assert len(kept) and np.array_equal(kept, orient.stud_axes_of(lib, "cube"))
    fits = json.loads(Path(r.file).with_suffix(".fits.json").read_text())
    assert [(h["kind"], h["a"]) for h in fits] == [(h["kind"], h["a"].tolist()) for h in orient.fits_of(lib, "cube")]


def test_filament_counts_a_solid_shell_and_sparse_infill_inside():
    import trimesh

    s = Settings()
    plate = trimesh.creation.box(extents=(32.0, 16.0, 1.6))          # a 2x4 plate's top at 1x: thinner than its shell
    assert estimate.printed_mm3(plate.volume, s, plate.area) == pytest.approx(plate.volume)    # printed solid
    brick = trimesh.creation.box(extents=(32.0, 16.0, 9.6))
    small = estimate.printed_mm3(brick.volume, s, brick.area)
    big = brick.copy()
    big.apply_scale(10)
    printed = estimate.printed_mm3(big.volume, s, big.area)
    shell = big.area * s.shell_mm
    assert printed == pytest.approx(shell + (big.volume - shell) * s.sparse_infill)
    assert printed / small < 1000 * 0.5                                # far less than the cube of the scale
    assert estimate.printed_mm3(1000.0, s) == pytest.approx(1000.0 * s.infill_factor)   # no surface known: as before
    assert estimate.filament_g(big.volume, s, big.area) == pytest.approx(printed / 1000 * s.filament_density_g_cm3)


def test_time_adds_the_printed_height_and_each_plate_its_start():
    """Fitted to Bambu Studio's own estimate for 3001, 3020 and 3062b at 1x, 2.5x and 5x on a P2S (2026-11-28)."""
    s = Settings()
    assert (s.flow_mm3_per_s, s.minutes_per_mm, s.plate_start_minutes) == (9.0, 0.19, 7.5)
    flat = estimate.minutes(1000, s)
    assert estimate.minutes(1000, s, height_mm=20) == pytest.approx(flat + 20 * 0.19)
    assert estimate.minutes(1000, s, height_mm=-5) == pytest.approx(flat)                # no height is no time
    assert estimate.plate_minutes(100, 3, s) == pytest.approx(100 + 3 * 7.5)
    assert estimate.plate_minutes(100, 0, s) == 100


@pytest.mark.parametrize(("nozzle", "studio_min", "studio_g"), [(0.2, 256.7, 25.8), (0.4, 49.1, 27.6), (0.6, 46.7, 33.3),
                                                                (0.8, 53.6, 41.3)])
def test_the_estimate_follows_the_nozzle(nozzle, studio_min, studio_g):
    """A 2 x 4 brick at 2.5x, as Bambu Studio 02.09 sliced it on a P2S with each nozzle (2026-11-28)."""
    s = Settings(nozzle_mm=nozzle)
    volume, area, height = 39205.1, 22747.1, 28.0
    assert estimate.minutes(volume, s, area, height) == pytest.approx(studio_min, rel=0.15)
    assert estimate.filament_g(volume, s, area) == pytest.approx(studio_g, rel=0.15)
