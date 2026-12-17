import pytest

from cxscale.core.tolerance import Tolerance
from cxscale.library import build
from cxscale.library.build import PartBuilder
from cxscale.library.ldraw import Library, hole_kind

from .helpers import PassThroughRemesher, make_library


def test_hole_primitives_are_recognised():
    assert hole_kind("peghole.dat") == "round"
    assert hole_kind("s\\axlehol8.dat") == "axle"
    assert hole_kind("beamhol2.dat") == "round"
    for reduced in ("axl2hole.dat", "s\\axl3hol8.dat", "axl3ho10.dat", "axl4hole.dat", "axl5hol8.dat", "axleho10.dat"):
        assert hole_kind(reduced) == "axle", reduced
    assert hole_kind("axl2end.dat") is None and hole_kind("axle.dat") is None       # an axle's end, an axle
    assert hole_kind("stud.dat") is None


def test_a_part_loads_with_its_name_triangles_and_holes(tmp_path):
    lib = make_library(tmp_path / "ld")
    tris, holes = lib.load_part("cube")
    assert tris.shape == (12, 3, 3)
    assert [k for k, _ in holes] == ["round", "stud"]
    assert lib.name("cube") == "Test Cube"
    assert lib.load_part("nope") is None and lib.name("nope") == "nope"


def test_library_finds_files_case_insensitively(tmp_path):
    lib = make_library(tmp_path / "ld")
    assert isinstance(lib, Library) and lib.resolve("PEGHOLE.DAT") is not None


@pytest.mark.parametrize("scale", [1.0, 2.5, 10.0])
def test_scale_sets_the_size(tmp_path, scale):
    b = PartBuilder(library=make_library(tmp_path / "ld"), remesher=PassThroughRemesher())
    r = b.build(["cube"], scale, Tolerance.NORMAL)[0]
    assert r.status == "ok" and r.watertight
    assert r.dims_mm == pytest.approx([20 * 0.4 * scale] * 3, abs=0.02)


def test_the_cache_is_reused_and_a_new_clearance_does_not_remesh_again(tmp_path):
    rem = PassThroughRemesher()
    b = PartBuilder(library=make_library(tmp_path / "ld"), remesher=rem, closed=False)   # the cube is closed
    first = b.build(["cube"], 2, Tolerance.NORMAL)[0]
    again = b.build(["cube"], 2, Tolerance.NORMAL)[0]
    other = b.build(["cube"], 2, Tolerance.LOOSE)[0]
    assert not first.cached and again.cached and not other.cached
    assert rem.calls == 1
    assert first.file != other.file
    bigger = b.build(["cube"], 3, Tolerance.NORMAL)[0]
    assert rem.calls == 1                  # one solid serves every scale: it is scaled, not remeshed
    assert bigger.dims_mm == pytest.approx([20 * 0.4 * 3] * 3, abs=0.02)
    assert b.solid_scale("cube") == 2


def test_the_remesh_voxel_grows_with_the_scale_but_stays_fine_in_mm(tmp_path, monkeypatch):
    voxels = []
    for scale in (2, 6, 10):
        monkeypatch.setenv("CXSCALE_HOME", str(tmp_path / f"home{scale}"))
        rem = PassThroughRemesher()
        PartBuilder(library=make_library(tmp_path / f"ld{scale}"), remesher=rem, closed=False).build(
            ["cube"], scale, Tolerance.NORMAL)
        voxels += rem.voxels
    # the same 0.15 LDU to 3x; then 0.18 mm to 6x, and half the old size past it (a printer sees mm, not LDU)
    assert voxels == pytest.approx([0.12, 0.18, 0.30])


def test_a_solid_from_the_old_per_scale_cache_is_adopted_without_blender(tmp_path):
    import shutil

    rem = PassThroughRemesher()
    b = PartBuilder(library=make_library(tmp_path / "ld"), remesher=rem, closed=False)
    b.build(["cube"], 4, Tolerance.NORMAL)
    old = b.watertight_dir().parent / "watertight" / build.label(4)    # where an earlier version kept 4x solids
    shutil.move(str(b.watertight_dir()), str(old))
    r = b.build(["cube"], 1.5, Tolerance.TIGHT)[0]
    assert rem.calls == 1 and r.status == "ok"
    assert r.dims_mm == pytest.approx([20 * 0.4 * 1.5] * 3, abs=0.02)
    assert b.solid_scale("cube") == 4 and (b.watertight_dir() / "cube.stl").is_file()


def test_missing_and_bad_ids_are_reported_not_raised(tmp_path):
    b = PartBuilder(library=make_library(tmp_path / "ld"), remesher=PassThroughRemesher())
    res = {r.pid: r for r in b.build(["cube", "ghost", "../evil"], 1, Tolerance.TIGHT)}
    assert res["cube"].status == "ok"
    assert res["ghost"].status == "missing"
    assert res["../evil"].status == "failed"
    assert not build.valid_pid("../evil") and build.valid_pid("32123a")


def test_without_ldraw_an_uncached_part_fails_cleanly():
    b = PartBuilder(remesher=PassThroughRemesher())
    b.library = None
    r = b.build(["cube"], 1, Tolerance.NORMAL)[0]
    assert r.status == "failed" and "LDraw" in (r.error or "")


def test_a_failing_remesh_marks_the_parts_failed(tmp_path):
    from cxscale.library.remesh import RemeshError

    def boom(*_a):
        raise RemeshError("no blender")

    b = PartBuilder(library=make_library(tmp_path / "ld"), remesher=boom, closed=False)
    r = b.build(["cube"], 1, Tolerance.NORMAL)[0]
    assert r.status == "failed" and "no blender" in r.error


def test_progress_reaches_the_total(tmp_path):
    seen = []
    b = PartBuilder(library=make_library(tmp_path / "ld"), remesher=PassThroughRemesher())
    b.build(["cube"], 1, Tolerance.NORMAL, progress=lambda d, t, m: seen.append((d, t)))
    assert seen[-1] == (1, 1)


def test_part_candidates_drop_pattern_and_version_suffixes():
    from cxscale.library.ldraw import part_candidates

    assert part_candidates("43722b") == ["43722b", "43722"]
    assert part_candidates("3626bpb0001") == ["3626bpb0001", "3626b", "3626"]
    assert part_candidates("3068bpr0123") == ["3068bpr0123", "3068b", "3068"]
    assert part_candidates("3001") == ["3001"]
    assert part_candidates("3023B") == ["3023b", "3023"]


def numbered_library(root):
    lib = make_library(root)
    (lib.root / "parts" / "7001.dat").write_text((lib.root / "parts" / "cube.dat").read_text(encoding="latin-1"),
                                                 encoding="latin-1")
    return lib


def test_a_part_numbered_differently_uses_the_nearest_ldraw_part_and_says_so(tmp_path):
    lib = numbered_library(tmp_path / "ld")
    assert lib.resolve_part("7001") == "7001" and lib.resolve_part("7001b") == "7001"
    assert lib.resolve_part("7002b") is None and lib.resolve_part("cubeb") is None
    b = PartBuilder(library=lib, remesher=PassThroughRemesher())
    first = b.build(["7001b"], 1, Tolerance.NORMAL)[0]
    again = b.build(["7001b"], 1, Tolerance.NORMAL)[0]
    assert first.status == "ok" and first.ldraw_id == "7001" and first.name == "Test Cube"
    assert again.cached and again.ldraw_id == "7001"
    assert b.build(["7001"], 1, Tolerance.NORMAL)[0].ldraw_id is None


def test_a_missing_part_says_what_was_tried(tmp_path):
    b = PartBuilder(library=make_library(tmp_path / "ld"), remesher=PassThroughRemesher())
    r = b.build(["43722b"], 1, Tolerance.NORMAL)[0]
    assert r.status == "missing" and "43722b, 43722" in r.error


def test_the_set_report_warns_when_a_part_was_substituted(tmp_path):
    from cxscale.sets.model import SetDef
    from cxscale.sets.run import build_set

    s = SetDef(id="sub", name="Sub", parts=[{"id": "7001b", "qty": 2, "color": "red"}])
    r = build_set(s, 1, builder=PartBuilder(library=numbered_library(tmp_path / "ld"), remesher=PassThroughRemesher()))
    assert r.parts[0].status == "ok" and r.parts[0].ldraw_id == "7001"
    assert any("LDraw 7001 was used" in w for w in r.warnings)


def test_big_parts_get_a_coarser_voxel_and_small_parts_the_usual_one():
    from cxscale.library.voxel import part_voxel

    assert part_voxel(40.0, 0.06, 700) == 0.06                       # a small part: the usual voxel
    assert part_voxel(106.0, 0.06, 700) == pytest.approx(106.0 / 700)   # a door: capped at 700 across
    assert part_voxel(256.0, 0.06, 700) == pytest.approx(256.0 / 700)   # a baseplate
    assert part_voxel(2560.0, 0.6, 700) == pytest.approx(2560.0 / 700)  # the same baseplate at 10x: same relative size


def test_a_big_part_is_remeshed_with_its_own_voxel(tmp_path):
    import json

    from cxscale.core.settings import Settings

    seen = {}

    def spy(src, dst, voxel_mm, max_tris):
        seen["table"] = json.loads((src / "voxels.json").read_text())
        seen["options"] = json.loads((src / "remesh.json").read_text())
        seen["base"] = voxel_mm
        PassThroughRemesher()(src, dst, voxel_mm, max_tris)

    b = PartBuilder(settings=Settings(max_voxels_across=100), library=make_library(tmp_path / "ld"), remesher=spy,
                    closed=False)
    b.build(["cube"], 10, Tolerance.NORMAL)          # 80 mm at 10x: 0.4 mm across 200 voxels beats the 0.3 mm base
    assert seen["base"] == pytest.approx(0.3) and seen["table"] == {"cube.stl": pytest.approx(0.4)}
    assert seen["options"] == {"adaptivity": Settings().remesh_adaptivity, "exact": [],   # Blender is told the adaptivity,
                               "snap": Settings().remesh_snap_voxels,                    # how far to snap
                               "refine": pytest.approx(Settings().remesh_refine_mm_per_scale * 10)}   # and refine, at 10x


def test_gears_racks_and_worms_are_remeshed_without_adaptivity(tmp_path):
    import numpy as np

    b = PartBuilder(library=make_library(tmp_path / "ld"), remesher=PassThroughRemesher(),
                    overrides={"gears": {"g1": {}}, "worms": {"w1": {}}})
    assert b._geared("a", [("tooth", np.eye(4))]) and b._geared("a", [("rack", np.eye(4))])
    assert b._geared("g1", []) and b._geared("w1", [])
    assert not b._geared("a", [("stud", np.eye(4)), ("round", np.eye(4))])


def test_a_studio_part_starting_with_a_file_line_gets_its_name_from_the_next_line(tmp_path):
    lib = make_library(tmp_path)
    (tmp_path / "parts" / "3626cps2.dat").write_text(
        "0 FILE 3626cps2.dat\n0 Minifigure, Head (Darth Vader)\n0 Name:  3626cps2.dat\n"
        "3 16 0 0 0 1 0 0 0 1 0\n", encoding="latin-1")
    assert lib.name("3626cps2") == "Minifigure, Head (Darth Vader)"
