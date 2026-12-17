"""What makes a rebuild quick: nothing changed means nothing to do, how a part stands is kept, solids for every scale."""

import zipfile
from pathlib import Path

from cxscale.core.tolerance import Tolerance
from cxscale.library import cutpool, orient, prebuild
from cxscale.library.build import PartBuilder
from cxscale.sets.model import SetDef
from cxscale.sets.run import build_set

from .helpers import PassThroughRemesher, make_library
from .test_prebuild import builder_for, wait

SET = SetDef(id="quick", name="Quick", parts=[{"id": "cube", "qty": 3, "color": "red"},
                                              {"id": "cube", "qty": 1, "color": "blue"}])


def builder(tmp_path, rem=None):
    return PartBuilder(library=make_library(tmp_path / "ld"), remesher=rem or PassThroughRemesher(), closed=False)


def test_a_build_with_nothing_changed_keeps_its_files_and_says_so(tmp_path):
    b = builder(tmp_path)
    first = build_set(SET, 2, Tolerance.NORMAL, builder=b)
    assert not first.unchanged and first.fingerprint and "solids" in first.timings
    again = build_set(SET, 2, Tolerance.NORMAL, builder=b)
    assert again.unchanged and again.fingerprint == first.fingerprint and set(again.timings) == {"total"}
    assert again.parts == first.parts and again.plates == first.plates
    assert not build_set(SET, 2, Tolerance.NORMAL, builder=b, force=True).unchanged
    assert not build_set(SET, 2, Tolerance.NORMAL, builder=b, gap_mm=9).unchanged         # another gap
    assert not build_set(SET, 2, Tolerance.NORMAL, builder=b).unchanged                   # and back
    other = SET.model_copy(update={"parts": [*SET.parts, SET.parts[0].model_copy(update={"color": "green"})]})
    assert not build_set(other, 2, Tolerance.NORMAL, builder=b).unchanged                 # another part list


def test_a_build_whose_files_were_deleted_is_built_again(tmp_path):
    b = builder(tmp_path)
    first = build_set(SET, 2, Tolerance.NORMAL, builder=b)
    (Path(first.out_dir) / first.parts[0].file_3mf).unlink()
    again = build_set(SET, 2, Tolerance.NORMAL, builder=b)
    assert not again.unchanged and (Path(again.out_dir) / again.parts[0].file_3mf).is_file()


def test_how_a_part_stands_is_kept_beside_it(tmp_path, monkeypatch):
    b = builder(tmp_path)
    looked = []
    real = orient.choose
    monkeypatch.setattr(orient, "choose", lambda *a, **k: looked.append(1) or real(*a, **k))
    first = build_set(SET, 2, Tolerance.NORMAL, builder=b)
    assert len(looked) == 1                           # one part number, in two colours
    again = build_set(SET, 2, Tolerance.NORMAL, builder=b, force=True)
    assert len(looked) == 1 and again.parts[0].orientation == first.parts[0].orientation


def test_a_solids_only_prebuild_serves_every_scale_and_clearance(tmp_path):
    b = builder_for(tmp_path / "ld")
    rem = b.remesher
    assert prebuild.plan(b, 2.0, Tolerance.NORMAL, solids=True)["left"] == 9
    run = prebuild.Prebuild(make_builder=lambda: b, batch=4)
    run.start(2.0, Tolerance.NORMAL, solids=True)
    wait(run)
    v = run.view()
    assert v["state"] == "done" and v["solids"] and v["done"] == 9
    assert prebuild.plan(b, 2.0, Tolerance.NORMAL, solids=True)["left"] == 0
    assert not any(b.part_dir(2.0, Tolerance.NORMAL).glob("*.stl"))      # no parts cut: only the solids
    calls = rem.calls
    r = b.build(["3001"], 3.5, Tolerance.LOOSE)[0]
    assert r.status == "ok" and rem.calls == calls                      # no Blender for a new scale


def model_text(path) -> str:
    with zipfile.ZipFile(path) as z:
        return z.read("3D/3dmodel.model").decode()


def test_the_files_come_out_the_same_with_the_pool(tmp_path, monkeypatch):
    big = SetDef(id="pool", name="Pool", parts=[{"id": "cube", "qty": q, "color": c}
                                                for q, c in ((2, "red"), (1, "blue"), (3, "green"), (1, "white"))])
    alone = build_set(big, 2, Tolerance.NORMAL, builder=builder(tmp_path))
    texts = {p.file: model_text(f"{alone.out_dir}/{p.file}") for p in alone.plates}
    monkeypatch.setenv("CXSCALE_HOME", str(tmp_path / "home2"))
    monkeypatch.setenv("CXSCALE_WORKERS", "2")
    try:
        side = build_set(big, 2, Tolerance.NORMAL, builder=builder(tmp_path / "b"))
    finally:
        cutpool.close()
    assert {p.file: model_text(f"{side.out_dir}/{p.file}") for p in side.plates} == texts
    assert [p.orientation for p in side.parts] == [p.orientation for p in alone.parts]


def test_a_parts_copies_are_links_where_the_disk_allows(tmp_path, monkeypatch):
    import os

    from cxscale.sets import run

    b = builder(tmp_path)
    r = build_set(SET, 2, Tolerance.NORMAL, builder=b)
    own = Path(r.out_dir) / r.parts[0].file_3mf
    again = Path(r.out_dir) / "all_parts" / own.name
    assert again.is_file() and os.path.samefile(own, again)
    assert not (Path(r.out_dir) / run.WORK_FOLDER).exists()

    def no_links(*_a):
        raise OSError("links not allowed here")

    monkeypatch.setattr(os, "link", no_links)
    r = build_set(SET, 2, Tolerance.NORMAL, builder=b, force=True)
    own = Path(r.out_dir) / r.parts[0].file_3mf
    again = Path(r.out_dir) / "all_parts" / own.name
    assert not os.path.samefile(own, again) and again.read_bytes() == own.read_bytes()


def test_a_mesh_kept_in_a_file_and_a_plate_written_in_the_background_make_the_same_file(tmp_path):
    import trimesh

    from cxscale.outputs.threemf import Filament, Plate, mesh_block

    block = mesh_block(trimesh.creation.box((10, 20, 5)))
    kept = block.saved(tmp_path, "box")
    assert kept.xml == "" and Path(kept.xml_path).read_text() == block.xml
    slots = [Filament("red", "#C91A09")]

    def plate(name, b, background):
        with Plate(tmp_path / name, "t", slots, {}, background=background) as p:
            for _ in range(3):
                p.add(b, "box", 1, copies=2)
        return model_text(tmp_path / name)

    assert plate("a.3mf", block, False) == plate("b.3mf", kept, True)


def test_a_paused_build_keeps_what_it_finished_and_carries_on_from_there(tmp_path, monkeypatch):
    import pytest

    from cxscale.library import remesh
    from cxscale.library.build import BuildPaused

    monkeypatch.setattr(remesh, "workers_for", lambda n: 1)        # one Blender, one part at a time
    monkeypatch.setattr(remesh, "group_size", lambda left, blenders: 1)
    monkeypatch.setenv("CXSCALE_WORKERS", "2")                      # the stream, as on a computer with cores to spare

    lib = make_library(tmp_path / "ld")
    cube = (tmp_path / "ld" / "parts" / "cube.dat").read_text(encoding="latin-1")
    for k in range(2, 6):
        (tmp_path / "ld" / "parts" / f"cube{k}.dat").write_text(cube, encoding="latin-1")
    many = SetDef(id="many", name="Many", parts=[{"id": p, "qty": 1, "color": "red"}
                                                 for p in ["cube", "cube2", "cube3", "cube4", "cube5"]])
    asked = []

    class Pausing(PassThroughRemesher):     # the user presses Pause while the first Blender works
        def __call__(self, src, dst, voxel_mm, max_tris):
            asked.append(len(list(src.glob("*.stl"))))
            super().__call__(src, dst, voxel_mm, max_tris)

    rem = Pausing()
    b = PartBuilder(library=lib, remesher=rem, closed=False)
    cutpool.close()                         # a pool another test left open works in that test's folders
    try:
        with pytest.raises(BuildPaused):
            build_set(many, 2, Tolerance.NORMAL, builder=b, stop=lambda: bool(asked))
        assert asked == [1]                 # the part under way was finished; none started after the pause
        assert sum(b.has_solid(p.id) for p in many.parts) == 1     # and it was kept for the next build
        again = build_set(many, 2, Tolerance.NORMAL, builder=b)    # carry on: only the rest go to Blender
    finally:
        cutpool.close()
    assert sum(asked) == 5 and not again.unchanged
    assert all(p.status == "ok" for p in again.parts)


def _cubes(tmp_path, n):
    lib = make_library(tmp_path / "ld")
    cube = (tmp_path / "ld" / "parts" / "cube.dat").read_text(encoding="latin-1")
    for k in range(2, n + 1):
        (tmp_path / "ld" / "parts" / f"cube{k}.dat").write_text(cube, encoding="latin-1")
    return lib, ["cube"] + [f"cube{k}" for k in range(2, n + 1)]


def test_a_part_that_brings_its_blender_down_fails_alone(tmp_path, monkeypatch):
    import time

    from cxscale.library import remesh

    lib, parts = _cubes(tmp_path, 4)
    for p in ("cube", "cube2", "cube4"):          # bigger files, staged first: cube3 comes last, into a group
        f = tmp_path / "ld" / "parts" / f"{p}.dat"
        f.write_text(f.read_text(encoding="latin-1") + "0 // padding\n" * 50, encoding="latin-1")
    monkeypatch.setattr(remesh, "workers_for", lambda n: 1)
    monkeypatch.setattr(remesh, "group_size", lambda left, blenders: 4)
    monkeypatch.setenv("CXSCALE_WORKERS", "2")
    groups = []

    class Crashing(PassThroughRemesher):
        def __call__(self, src, dst, voxel_mm, max_tris):
            groups.append(sorted(f.stem for f in src.glob("*.stl")))
            if len(groups) == 1:
                time.sleep(2.0)                 # the first part's Blender: the rest are staged meanwhile (with time
                                                # to spare when the whole suite runs at once and staging is slow)
            if (src / "cube3.stl").is_file():
                raise remesh.RemeshError("Blender did not finish")
            super().__call__(src, dst, voxel_mm, max_tris)

    b = PartBuilder(library=lib, remesher=Crashing(), closed=False)
    cutpool.close()
    try:
        got = {r.pid: r.status for r in b.build(parts, 2, Tolerance.NORMAL)}
    finally:
        cutpool.close()
    assert got == {"cube": "ok", "cube2": "ok", "cube3": "failed", "cube4": "ok"}
    crashed = next(i for i, g in enumerate(groups) if "cube3" in g)
    assert len(groups[crashed]) > 1                                       # it brought a group down ...
    assert sorted(groups[crashed + 1:]) == [[p] for p in groups[crashed]]  # ... whose parts went again, alone


def test_no_more_blenders_start_than_the_free_memory_holds(tmp_path, monkeypatch):
    import threading
    import time

    from cxscale.core import memory
    from cxscale.library import remesh

    lib, parts = _cubes(tmp_path, 4)
    monkeypatch.setattr(remesh, "workers_for", lambda n: 3)
    monkeypatch.setattr(remesh, "group_size", lambda left, blenders: 1)
    monkeypatch.setenv("CXSCALE_WORKERS", "2")
    monkeypatch.setattr(remesh, "peak_gb", lambda area, voxel, exact: 2.0)       # each part's Blender: 2 GB
    lock, now, most = threading.Lock(), [0], [0]

    class Counting(PassThroughRemesher):
        def __call__(self, src, dst, voxel_mm, max_tris):
            with lock:
                now[0] += 1
                most[0] = max(most[0], now[0])
            time.sleep(0.3)
            super().__call__(src, dst, voxel_mm, max_tris)
            with lock:
                now[0] -= 1

    for free, allowed in ((4.5, 1), (None, 3)):       # 3.5 GB for Blenders: one at a time; not known: as many as asked
        monkeypatch.setattr(memory, "available_gb", lambda free=free: free)
        most[0] = 0
        home = tmp_path / f"home{free}"
        monkeypatch.setenv("CXSCALE_HOME", str(home))
        b = PartBuilder(library=lib, remesher=Counting(), closed=False)
        cutpool.close()
        try:
            assert all(r.status == "ok" for r in b.build(parts, 2, Tolerance.NORMAL))
        finally:
            cutpool.close()
        assert most[0] <= allowed
        if free is not None:
            assert most[0] == 1
