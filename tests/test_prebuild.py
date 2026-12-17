import os
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cxscale.app.server import create_app
from cxscale.core import paths
from cxscale.core.tolerance import Tolerance
from cxscale.library import apart, prebuild
from cxscale.library.build import PartBuilder, PartResult
from cxscale.library.notes import META, SolidNote

from .helpers import CUBE, PassThroughRemesher, make_library

H = {"X-CXscale": "1"}


def library_with_parts(root: Path):
    lib = make_library(root)
    for name, header in {
        "3001": "0 Brick  2 x  4", "3002": "0 Brick  2 x  3", "3003": "0 Brick  2 x  2",
        "3001p01": "0 Brick  2 x  4 with Pattern", "3005d01": "0 Brick  1 x  1 Decal",
        "3004": "0 ~Moved to 3005", "3006": "0 =Brick Alias", "3007": "0 Sticker Sheet for Set 1",
        "10": "0 Plate", "2": "0 Brick",
    }.items():
        (root / "parts" / f"{name}.dat").write_text(CUBE.replace("0 Test Cube", header), encoding="latin-1")
    return lib


def builder_for(root: Path) -> PartBuilder:
    # closed=False: the test cubes are closed, and would be made without the stand-in for Blender that is counted
    return PartBuilder(library=library_with_parts(root), remesher=PassThroughRemesher(), closed=False)


def wait(run: prebuild.Prebuild, seconds: float = 30) -> None:
    end = time.time() + seconds
    while run.running() and time.time() < end:
        time.sleep(0.05)
    assert not run.running()


def test_printed_stickered_and_alias_parts_are_listed_but_moved_numbers_and_stickers_are_not(tmp_path):
    library_with_parts(tmp_path / "ld")
    ids = prebuild.printable_ids(str(tmp_path / "ld"))
    assert ids == ("2", "10", "3001", "3001p01", "3002", "3003", "3005d01", "3006", "cube")   # not 3004 (moved) or 3007 (sticker)


def test_the_part_list_is_kept_between_starts_and_worked_out_again_when_a_part_is_added(tmp_path, monkeypatch):
    root = tmp_path / "ld"
    library_with_parts(root)
    first = prebuild.printable_ids(str(root))
    prebuild.printable_ids.cache_clear()                        # a new start of the app
    # (a context of its own: monkeypatch.undo() would also undo conftest's CXSCALE_HOME, and the rest of the test
    # would write into the real ~/.cxscale)
    with monkeypatch.context() as m:
        m.setattr(prebuild, "_scan_ids", lambda r: pytest.fail("the kept list should have been used"))
        assert prebuild.printable_ids(str(root)) == first
    prebuild.printable_ids.cache_clear()
    assert str(paths.home()) == str(tmp_path / "home")             # still the test's own folder
    (root / "parts" / "3010.dat").write_text(CUBE.replace("0 Test Cube", "0 Brick  1 x  4"), encoding="latin-1")
    assert "3010" in prebuild.printable_ids(str(root))


def test_the_plan_counts_what_is_left_and_shrinks_as_parts_are_built(tmp_path):
    b = builder_for(tmp_path / "ld")
    p = prebuild.plan(b, 2.0, Tolerance.NORMAL)
    assert p["parts"] == 9 and p["left"] == 9 and p["gb"] > 0 and p["hours"] > 0
    b.build(["3001", "3002"], 2.0, Tolerance.NORMAL)
    assert prebuild.plan(b, 2.0, Tolerance.NORMAL)["left"] == 7
    assert prebuild.plan(b, 2.0, Tolerance.LOOSE)["left"] == 9      # a clearance of its own
    other_scale = prebuild.plan(b, 3.0, Tolerance.LOOSE)
    assert other_scale["left"] == 9 and other_scale["gb"] < p["gb"]   # the solids serve every scale (to 3x: see below)


def test_the_plan_counts_the_solids_made_again_finer_above_3x(tmp_path, monkeypatch):
    b = builder_for(tmp_path / "ld")
    b.build(["3001", "3002"], 2.0, Tolerance.NORMAL)            # remeshed for 2x: stretched too coarse for 6x
    at3 = prebuild.plan(b, 3.0, Tolerance.NORMAL)
    assert at3["remade"] == 0                                  # up to 3x a solid serves as it is
    at6 = prebuild.plan(b, 6.0, Tolerance.NORMAL)
    assert at6["left"] == at3["left"] == 9 and at6["remade"] == 2
    assert at6["hours"] > at3["hours"]                                 # two more solids to make, in Blender
    assert at6["gb"] == at3["gb"]                                      # ... each in the old one's place on disk

    # asked again, the notes are not read again unless one changed
    seen = []
    real = SolidNote.read
    monkeypatch.setattr(SolidNote, "read", lambda wt, pid, *a: seen.append(pid) or real(wt, pid, *a))
    assert prebuild.plan(b, 6.0, Tolerance.NORMAL)["remade"] == 2 and seen == []
    assert prebuild.plan(b, 10.0, Tolerance.NORMAL)["remade"] == 2 and seen == []      # nor for another scale
    note = b.watertight_dir() / f"3001{META}"
    note.write_text(note.read_text(encoding="utf-8").replace('"solid": "voxel"', '"solid": "exact"'), encoding="utf-8")
    os.utime(note, ns=(note.stat().st_atime_ns, note.stat().st_mtime_ns + 10**9))
    assert prebuild.plan(b, 6.0, Tolerance.NORMAL)["remade"] == 1 and seen == ["3001"]


def test_the_disk_needed_goes_by_the_caches_own_sizes_once_it_has_enough(tmp_path):
    b = builder_for(tmp_path / "ld")
    p = prebuild.plan(b, 2.0, Tolerance.NORMAL, solids=True)
    assert p["gb"] == round(9 * prebuild.MB_PER_SOLID / 1000, 3)      # nothing built yet: the usual size
    wt = b.watertight_dir()
    wt.mkdir(parents=True, exist_ok=True)
    for i in range(prebuild.MEAN_FROM):                               # other parts' solids, 0.5 MB each
        (wt / f"other{i}.stl").write_bytes(b"x" * 500_000)
    assert prebuild.plan(b, 2.0, Tolerance.NORMAL, solids=True)["gb"] == round(9 * 0.5 / 1000, 3)
    full = prebuild.plan(b, 2.0, Tolerance.NORMAL)
    assert full["gb"] == round((9 * 0.5 + 9 * prebuild.MB_PER_CUT) / 1000, 3)


def test_fine_solids_count_the_ones_made_for_a_smaller_scale(tmp_path):
    b = builder_for(tmp_path / "ld")
    b.build(["3001", "3002"], 2.0, Tolerance.NORMAL)            # solids for 2x: too coarse for 6x and up
    assert prebuild.plan(b, 2.0, Tolerance.NORMAL, solids=True)["left"] == 7
    fine = prebuild.plan(b, 2.0, Tolerance.NORMAL, solids=True, fine=True)
    assert (fine["left"], fine["remade"]) == (9, 2)               # the two made again, for every scale
    p = prebuild.plan(b, 2.0, Tolerance.NORMAL, fine=True)
    assert (p["left"], p["remade"]) == (9, 2)                    # cut at 2x already, but their solids are coarse
    assert p["hours"] > prebuild.plan(b, 2.0, Tolerance.NORMAL)["hours"]


@pytest.mark.parametrize("solids", [True, False])
def test_fine_solids_serve_every_scale_so_a_big_build_makes_none_again(tmp_path, solids):
    b = builder_for(tmp_path / "ld")
    b.build(["3001"], 2.0, Tolerance.NORMAL)                    # one made for 2x before: made again
    run = prebuild.Prebuild(make_builder=lambda: b, batch=3)
    run.start(2.0, Tolerance.NORMAL, solids=solids, fine=True)
    wait(run)
    assert run.view()["state"] == "done" and run.view()["fine"] is True
    notes = {p: SolidNote.read(b.watertight_dir(), p) for p in ("3001", "3002", "cube")}
    assert {n.scale for n in notes.values()} == {prebuild.FINE_SCALE}
    assert prebuild.plan(b, 2.0, Tolerance.NORMAL, solids=True, fine=True)["left"] == 0
    if not solids:
        assert prebuild.plan(b, 2.0, Tolerance.NORMAL, fine=True)["left"] == 0     # cut at 2x too
    calls = b.remesher.calls
    for scale in (8.0, 10.0, 3.0):
        assert prebuild.plan(b, scale, Tolerance.NORMAL)["remade"] == 0
        assert all(r.status == "ok" for r in b.build(["3001", "3002", "cube"], scale, Tolerance.NORMAL))
    assert b.remesher.calls == calls                            # no part made again in Blender, at any scale


def test_a_run_builds_every_part_in_batches_and_skips_what_is_cached(tmp_path):
    b = builder_for(tmp_path / "ld")
    b.build(["3001"], 3.0, Tolerance.TIGHT)
    ended = []
    run = prebuild.Prebuild(make_builder=lambda: b, batch=2, on_end=ended.append)
    run.start(3.0, Tolerance.TIGHT)
    wait(run)
    v = run.view()
    assert v["state"] == "done" and v["done"] == v["total"] == 9 and v["failed"] == 0 and ended == ["done"]
    assert prebuild.plan(b, 3.0, Tolerance.TIGHT)["left"] == 0
    assert b.remesher.calls == 4 + 1            # one Blender run for each batch of two (8 left), and the first one above


def test_switching_it_on_as_a_run_ends_waits_for_that_run_to_close(tmp_path):
    # a run says "done", then closes Blender and sends its phone alert: switched on in between, it isn't busy
    b = builder_for(tmp_path / "ld")
    told = threading.Event()
    ended = []

    def slow_end(state):
        ended.append(state)
        told.set()
        time.sleep(0.3)

    run = prebuild.Prebuild(make_builder=lambda: b, batch=20, on_end=slow_end)
    run.start(2.0, Tolerance.NORMAL)
    assert told.wait(30) and run.view()["state"] == "done" and run.running()
    run.start(2.0, Tolerance.NORMAL)            # (nothing left to build: it ends at once)
    wait(run)
    assert ended == ["done", "done"]


def test_stopping_finishes_the_batch_and_a_new_run_carries_on(tmp_path):
    b = builder_for(tmp_path / "ld")
    gate = threading.Event()
    real = b.remesher

    def slow(*a):
        gate.wait(5)
        real(*a)

    b.remesher = slow
    run = prebuild.Prebuild(make_builder=lambda: b, batch=2)
    run.start(2.0, Tolerance.NORMAL)
    time.sleep(0.2)
    run.stop()
    assert run.view()["state"] == "stopping"
    gate.set()
    wait(run)
    assert run.view()["state"] == "stopped" and run.view()["done"] == 2
    b.remesher = real
    run.start(2.0, Tolerance.NORMAL)
    wait(run)
    assert run.view()["state"] == "done" and run.view()["done"] == 9


def test_it_stops_by_itself_when_the_disk_is_nearly_full(tmp_path, monkeypatch):
    b = builder_for(tmp_path / "ld")
    monkeypatch.setattr(prebuild.shutil, "disk_usage", lambda _p: type("U", (), {"free": 1e9})())
    ended = []
    run = prebuild.Prebuild(make_builder=lambda: b, on_end=ended.append)
    run.start(2.0, Tolerance.NORMAL)
    wait(run)
    v = run.view()
    assert v["state"] == "low_disk" and "GB" in v["error"] and v["done"] == 0 and ended == ["low_disk"]


def test_a_part_that_cannot_be_built_is_reported_and_the_rest_carry_on(tmp_path):
    b = builder_for(tmp_path / "ld")
    (tmp_path / "ld" / "parts" / "3002.dat").write_text("0 Brick  2 x  3\n", encoding="latin-1")      # no geometry
    run = prebuild.Prebuild(make_builder=lambda: b, batch=3)
    run.start(2.0, Tolerance.NORMAL)
    wait(run)
    v = run.view()
    assert v["state"] == "done" and v["done"] == 8 and v["failed"] == 1 and v["failures"][0]["part"] == "3002"


def test_the_choice_is_remembered(tmp_path):
    assert prebuild.load_choice() == {"on": False, "scale": 2.0, "clearance": "normal", "solids": False, "fine": False}
    prebuild.save_choice(True, 7.5, Tolerance.LOOSE)
    assert prebuild.load_choice() == {"on": True, "scale": 7.5, "clearance": "loose", "solids": False, "fine": False}
    prebuild.save_choice(True, 2, Tolerance.NORMAL, solids=True, fine=True)
    assert prebuild.load_choice()["solids"] is True and prebuild.load_choice()["fine"] is True
    (tmp_path / "home" / "prebuild.json").write_text('{"on": true, "scale": 3, "clearance": "normal"}')
    assert prebuild.load_choice()["fine"] is False                   # a choice kept before the switch: off


@pytest.fixture
def client(tmp_path, monkeypatch):
    b = builder_for(tmp_path / "ld")
    monkeypatch.setattr("cxscale.app.server.PartBuilder", lambda *a, **k: b)
    return TestClient(create_app())


def test_the_window_can_switch_it_on_and_off(client):
    v = client.get("/api/prebuild?scale=4&clearance=loose").json()
    assert v["on"] is False and v["plan"]["left"] == 9
    assert client.put("/api/prebuild", json={"on": True, "scale": 4, "clearance": "loose"}).status_code == 403   # header
    r = client.put("/api/prebuild", json={"on": True, "scale": 4, "clearance": "loose"}, headers=H).json()
    assert r["scale_label"] == "4x" and r["clearance"] == "loose"
    for _ in range(200):
        v = client.get("/api/prebuild").json()
        if not v["on"]:
            break
        time.sleep(0.05)
    assert v["state"] == "done" and v["done"] == 9
    assert prebuild.load_choice()["on"] is False                    # it switched itself off when finished
    assert client.put("/api/prebuild", json={"on": True, "scale": 4.2, "clearance": "loose"}, headers=H).status_code == 400
    assert client.put("/api/prebuild", json={"on": True, "scale": 4, "clearance": "sloppy"}, headers=H).status_code == 400
    assert client.put("/api/prebuild", json={"on": False, "scale": 4, "clearance": "loose"}, headers=H).status_code == 200


def test_the_window_switches_fine_solids_on_and_it_is_kept(client):
    off = client.put("/api/prebuild", json={"on": False, "scale": 2, "clearance": "normal", "solids": True, "fine": True},
                     headers=H).json()
    assert off["choice"]["fine"] is True and off["plan"]["left"] == 9 and off["plan"]["remade"] == 0
    assert client.get("/api/prebuild?scale=2&clearance=normal&solids=true&fine=false").json()["plan"]["left"] == 9
    r = client.put("/api/prebuild", json={"on": True, "scale": 2, "clearance": "normal", "solids": True, "fine": True},
                   headers=H).json()
    assert r["fine"] is True
    for _ in range(200):
        v = client.get("/api/prebuild").json()
        if not v["on"]:
            break
        time.sleep(0.05)
    assert v["state"] == "done" and v["choice"] == {"on": False, "scale": 2.0, "clearance": "normal", "solids": True,
                                                    "fine": True}       # switched off when done, still fine
    assert v["plan"]["left"] == 0


def test_it_builds_one_part_at_a_time_by_default(tmp_path):
    b = builder_for(tmp_path / "ld")
    run = prebuild.Prebuild(make_builder=lambda: b)
    seen = []
    real = b.build
    b.build = lambda chunk, *a, **k: (seen.append(list(chunk)), real(chunk, *a, **k))[1]
    run.start(2.0, Tolerance.NORMAL)
    wait(run)
    assert [len(c) for c in seen] == [1] * 9 and b.remesher.calls == 9


def test_a_batch_that_raises_fails_its_parts_and_the_run_carries_on(tmp_path, monkeypatch):
    """One part whose solid can't be read (an empty file from a Blender run that failed) used to stop the whole
    pre-build after an hour: now that part is reported, and only batch after batch failing stops it."""
    b = builder_for(tmp_path / "ld")
    real = b.make_solids

    def flaky(pids, scale=2.0):
        if "3002" in pids:
            raise AttributeError("'Scene' object has no attribute 'merge_vertices'")
        return real(pids, scale)

    monkeypatch.setattr(b, "make_solids", flaky)
    run = prebuild.Prebuild(make_builder=lambda: b)
    run.start(2.0, Tolerance.NORMAL, solids=True)
    wait(run)
    v = run.view()
    assert v["state"] == "done" and v["done"] == 8 and v["failures"] == [
        {"part": "3002", "why": "AttributeError: 'Scene' object has no attribute 'merge_vertices'"}]

    monkeypatch.setattr(b, "make_solids", lambda pids, scale=2.0: 1 / 0)       # every batch: give up
    for f in (tmp_path / "home").rglob("*.stl"):
        f.unlink()
    run = prebuild.Prebuild(make_builder=lambda: b)
    run.start(2.0, Tolerance.NORMAL, solids=True)
    wait(run)
    v = run.view()
    assert v["state"] == "failed" and "ZeroDivisionError" in v["error"] and v["failed"] == prebuild.BROKEN_BATCHES - 1


def test_an_empty_solid_file_is_an_error_not_a_scene(tmp_path):
    from cxscale.library.geometry import load_mesh
    (tmp_path / "empty.stl").write_bytes(b"\0" * 80 + b"\0\0\0\0")             # a binary STL of no triangles
    with pytest.raises(ValueError, match="no triangles"):
        load_mesh(tmp_path / "empty.stl")


def test_a_build_goes_before_the_next_part(tmp_path):
    """The pre-build let go of the lock after a part and took it again at once, ahead of a build waiting for it."""
    b = builder_for(tmp_path / "ld")
    turn = prebuild.Turn()
    order = []
    started, first = threading.Event(), threading.Event()
    real = b.make_solids

    def slow(pids, scale=2.0):
        order.append("part")
        started.set()
        first.wait(5)
        return real(pids, scale)

    b.make_solids = slow
    run = prebuild.Prebuild(turn=turn, make_builder=lambda: b)
    run.start(2.0, Tolerance.NORMAL, solids=True)
    assert started.wait(5)

    def build():
        with turn:
            order.append("build")
            time.sleep(0.3)
            order.append("built")

    t = threading.Thread(target=build)
    t.start()
    while not turn.wanted():
        time.sleep(0.01)
    assert run.view()["waiting"]
    first.set()
    t.join(5)
    wait(run)
    assert order[:4] == ["part", "build", "built", "part"] and not run.view()["waiting"]
    assert run.view()["state"] == "done" and run.view()["done"] == 9


def test_a_stop_is_heard_while_a_build_goes_on(tmp_path):
    turn = prebuild.Turn()
    run = prebuild.Prebuild(turn=turn, make_builder=lambda: builder_for(tmp_path / "ld"))
    with turn:
        run.start(2.0, Tolerance.NORMAL)
        time.sleep(0.3)
        run.stop()
        wait(run)
    assert run.view()["state"] == "stopped" and run.view()["done"] == 0


def slow_server(conn):
    """Stands in for the process that builds parts: a part "slow" never ends the first time (a file tells)."""
    while True:
        try:
            pids, scale, _tol, solids, _fine = conn.recv()
        except (EOFError, OSError):
            return
        if pids[0] == "dies":
            return
        flag = Path(pids[0])
        if flag.is_absolute() and not flag.exists():
            flag.write_text("tried")
            time.sleep(60)
        conn.send(("failed", "ValueError: bad") if pids[0] == "bad" else
                  ("done", [PartResult(pid=p, status="ok") for p in pids]))


def test_the_process_apart_is_cut_off_when_asked_and_used_again(tmp_path):
    work = apart.Apart(serve=slow_server)
    part = str(tmp_path / "part")
    began = time.time()
    with pytest.raises(apart.Cutoff):
        work([part], 2.0, Tolerance.NORMAL, True, lambda: Path(part).exists())
    assert time.time() - began < 30
    assert [r.pid for r in work([part], 2.0, Tolerance.NORMAL, True, lambda: False)] == [part]
    with pytest.raises(RuntimeError, match="bad"):
        work(["bad"], 2.0, Tolerance.NORMAL, True, lambda: False)
    with pytest.raises(RuntimeError, match="died"):
        work(["dies"], 2.0, Tolerance.NORMAL, True, lambda: False)
    proc = work._open() and work._proc
    work.close()
    assert not proc.is_alive()


def test_a_part_that_takes_too_long_is_given_up(tmp_path):
    work = apart.Apart(serve=slow_server, part_s=1.0)
    with pytest.raises(TimeoutError, match="minutes"):
        work([str(tmp_path / "part")], 2.0, Tolerance.NORMAL, True, lambda: False)
    work.close()


def test_a_part_cut_off_for_a_build_is_built_after_it(tmp_path):
    b = builder_for(tmp_path / "ld")
    turn = prebuild.Turn()
    asked = []

    class Cut:
        def __call__(self, pids, scale, tol, solids, give_way, fine=False):
            asked.append(pids[0])
            if len(asked) == 1:
                while not give_way():
                    time.sleep(0.01)
                raise apart.Cutoff
            return b.make_solids(pids, scale)

        def close(self):
            pass

    run = prebuild.Prebuild(turn=turn, make_builder=lambda: b, apart=Cut, workers=lambda: 1)
    run.start(2.0, Tolerance.NORMAL, solids=True)
    while not asked:
        time.sleep(0.01)
    with turn:                              # had it not given way, this would never be let in
        assert len(asked) == 1
    wait(run)
    assert asked[0] == asked[1] and len(asked) == 10 and run.view()["done"] == 9 and not run.view()["failures"]


def test_parts_that_failed_before_are_tried_last(tmp_path):
    b = builder_for(tmp_path / "ld")
    first = prebuild.printable_ids(str(b.library.root))[0]
    prebuild.save_failed({first})
    seen = []
    real = b.make_solids
    b.make_solids = lambda pids, scale=2.0: (seen.append(pids[0]), real(pids, scale))[1]
    run = prebuild.Prebuild(make_builder=lambda: b)
    run.start(2.0, Tolerance.NORMAL, solids=True)
    wait(run)
    assert seen[-1] == first and len(seen) == 9
    assert prebuild.load_failed() == set()                      # it worked this time


def test_several_parts_are_built_at_once_and_a_build_still_comes_first(tmp_path, monkeypatch):
    monkeypatch.setattr(prebuild, "room_for_one_more", lambda young: True)
    monkeypatch.setattr(prebuild, "most_now", lambda workers: workers)
    b = builder_for(tmp_path / "ld")
    turn = prebuild.Turn()
    lock, now, most, built = threading.Lock(), [0], [0], []

    class Slow:
        def __call__(self, pids, scale, tol, solids, give_way, fine=False):
            with lock:
                now[0] += 1
                most[0] = max(most[0], now[0])
            try:
                end = time.time() + 0.15
                while time.time() < end:
                    if give_way():
                        raise apart.Cutoff
                    time.sleep(0.01)
                built.extend(pids)
                return [PartResult(pid=p, status="ok") for p in pids]
            finally:
                with lock:
                    now[0] -= 1

        def close(self):
            pass

    run = prebuild.Prebuild(turn=turn, make_builder=lambda: b, apart=Slow, workers=lambda: 3)
    run.start(2.0, Tolerance.NORMAL, solids=True)
    time.sleep(0.2)
    with turn:
        assert now[0] == 0                      # all three gave way
        before = len(built)
        time.sleep(0.3)
        assert len(built) == before and now[0] == 0
    wait(run)
    v = run.view()
    assert v["state"] == "done" and v["done"] == 9 and v["at_once"] == 3 and most[0] == 3 and len(built) == 9


def test_a_stop_ends_every_worker(tmp_path):
    class Stuck:
        def __call__(self, pids, scale, tol, solids, give_way, fine=False):
            while not give_way():
                time.sleep(0.01)
            raise apart.Cutoff

        def close(self):
            pass

    run = prebuild.Prebuild(make_builder=lambda: builder_for(tmp_path / "ld"), apart=Stuck, workers=lambda: 4)
    run.start(2.0, Tolerance.NORMAL, solids=True)
    time.sleep(0.3)
    run.stop()
    wait(run)
    assert run.view()["state"] == "stopped" and run.view()["done"] == 0


def test_a_printed_part_waits_for_its_plain_part():
    stop = threading.Event()
    todo = prebuild._Todo(["3001", "3001p01", "3001p02", "3002", "9p01"], 1, True)
    assert todo.next(stop) == ["3001"] and todo.next(stop) == ["3002"] and todo.next(stop) == ["9p01"]
    threading.Timer(0.2, lambda: todo.done(["3001"])).start()
    assert todo.next(stop) == ["3001p01"] and todo.next(stop) == ["3001p02"]
    for done in (["3002"], ["9p01"], ["3001p01"], ["3001p02"]):
        todo.done(done)
    assert todo.next(stop) == []


def test_how_many_at_once_goes_by_the_computer(monkeypatch):
    monkeypatch.delenv("CXSCALE_PREBUILD", raising=False)
    assert apart.at_once(cpus=20, gb=100) == 15 and apart.at_once(cpus=64, gb=100) == apart.MOST
    assert apart.at_once(cpus=22, gb=9) == 3 and apart.at_once(cpus=1, gb=100) == apart.at_once(cpus=8, gb=1) == 1
    monkeypatch.setenv("CXSCALE_PREBUILD", "5")
    assert apart.at_once(cpus=22, gb=100) == 5 and 0 < apart.free_gb() <= apart.total_gb()


def test_how_many_at_once_goes_by_the_memory_free_then(tmp_path, monkeypatch):
    assert apart.room_for_one_more(0, 3) and not apart.room_for_one_more(0, 2.9)
    assert apart.room_for_one_more(4, 7) and not apart.room_for_one_more(4, 6)     # the four's is not taken yet
    free, lock, now, most = [False], threading.Lock(), [0], [0]
    monkeypatch.setattr(prebuild, "room_for_one_more", lambda young: free[0])

    class Slow:
        def __call__(self, pids, scale, tol, solids, give_way, fine=False):
            with lock:
                now[0] += 1
                most[0] = max(most[0], now[0])
            time.sleep(0.4)
            with lock:
                now[0] -= 1
            return [PartResult(pid=p, status="ok") for p in pids]

        def close(self):
            pass

    monkeypatch.setattr(prebuild, "most_now", lambda workers: workers)
    run = prebuild.Prebuild(make_builder=lambda: builder_for(tmp_path / "ld"), apart=Slow, workers=lambda: 3)
    run.start(2.0, Tolerance.NORMAL, solids=True)
    while not most[0] and run.running():
        time.sleep(0.01)
    time.sleep(0.2)
    few = most[0]
    free[0] = True                              # it was short of memory at the start only
    wait(run)
    assert few == 1 and most[0] == 3 and run.view()["done"] == 9


def test_somebody_at_the_computer_keeps_most_of_it(tmp_path, monkeypatch):
    monkeypatch.delenv("CXSCALE_PREBUILD", raising=False)
    monkeypatch.setattr(apart, "somebody_here", lambda: True)
    assert apart.most_now(15, cpus=22) == 5 and apart.most_now(2, cpus=22) == 2 and apart.most_now(15, cpus=2) == 1
    monkeypatch.setenv("CXSCALE_PREBUILD", "12")                # asked for: so many, whoever is there
    assert apart.most_now(12, cpus=22) == 12
    monkeypatch.delenv("CXSCALE_PREBUILD")
    monkeypatch.setattr(apart, "somebody_here", lambda: False)
    assert apart.most_now(15, cpus=22) == 15

    lock, now, most = threading.Lock(), [0], [0]
    monkeypatch.setattr(prebuild, "room_for_one_more", lambda young: True)
    monkeypatch.setattr(prebuild, "most_now", lambda workers: 1)

    class Quick:
        def __call__(self, pids, scale, tol, solids, give_way, fine=False):
            with lock:
                now[0] += 1
                most[0] = max(most[0], now[0])
            time.sleep(0.02)
            with lock:
                now[0] -= 1
            return [PartResult(pid=p, status="ok") for p in pids]

        def close(self):
            pass

    run = prebuild.Prebuild(make_builder=lambda: builder_for(tmp_path / "ld"), apart=Quick, workers=lambda: 4)
    run.start(2.0, Tolerance.NORMAL, solids=True)
    wait(run)                                   # and the workers that had no room end with the rest
    assert run.view()["state"] == "done" and run.view()["done"] == 9 and most[0] == 1


def open_cube(name: str, colour: int | None = None) -> str:
    """A cube LDraw leaves open (a side drawn short, so it needs Blender), a side of it in a colour."""
    lines = CUBE.replace("0 Test Cube", name).splitlines()
    if colour is not None:
        at = next(i for i, ln in enumerate(lines) if ln.startswith("4 16"))
        lines[at] = lines[at].replace("4 16", f"4 {colour}", 1)
    return "\n".join(lines) + "\n"


def test_a_printed_part_takes_its_plain_parts_solid(tmp_path):
    root = tmp_path / "ld"
    lib = make_library(root)
    (root / "parts" / "50.dat").write_text(open_cube("0 Brick"), encoding="latin-1")
    (root / "parts" / "50p01.dat").write_text(open_cube("0 Brick with Pattern", 4), encoding="latin-1")
    (root / "parts" / "50p02.dat").write_text(open_cube("0 Brick, Bigger").replace(" 10", " 11"), encoding="latin-1")
    b = PartBuilder(library=lib, remesher=PassThroughRemesher(), closed=False)      # (as if LDraw left them open)
    assert b.make_solids(["50"], share=True)[0].status == "ok" and b.remesher.calls == 1
    assert [r.status for r in b.make_solids(["50p01", "50p02"], share=True)] == ["ok", "ok"]
    assert b.remesher.calls == 2                               # only the one of another shape went to Blender
    wt = b.watertight_dir()
    assert SolidNote.read(wt, "50p01").plain == "50" and SolidNote.read(wt, "50p01").ldraw_id == "50p01"
    assert SolidNote.read(wt, "50p02").plain is None and not list(wt.glob("*.part"))
    r = b.build(["50p01"], 3.0, Tolerance.NORMAL)[0]
    assert r.status == "ok" and r.paint_colors == [4]
    plain = b.build(["50"], 3.0, Tolerance.NORMAL)[0]
    assert r.dims_mm == plain.dims_mm and plain.paint_colors == []
    # a closed part keeps its own solid, and outside the pre-build every part is made from its own file
    (wt / "50p01.stl").unlink()
    b.make_solids(["50p01"])
    assert b.remesher.calls == 3 and SolidNote.read(wt, "50p01").plain is None


@pytest.mark.parametrize("pid,plain", [("3001p01", "3001"), ("3626cps2", "3626c"), ("973psz", "973"), ("3001", None),
                                       ("3001d01", None), ("u9109p01c01", None), ("3626p", None)])
def test_the_plain_part_of_a_printed_one(pid, plain):
    from cxscale.library.variants import plain_id
    assert plain_id(pid) == plain


def test_a_solid_whose_meta_file_is_damaged_is_made_again(tmp_path):
    b = builder_for(tmp_path / "ld")
    b.make_solids(["3001"], 2.0)
    meta = b.watertight_dir() / "3001.meta.json"
    size = b.build(["3001"], 3.0, Tolerance.NORMAL)[0].dims_mm
    meta.write_bytes(bytes(56))                # the power went off: what Windows leaves of a file being written
    assert not b.has_solid("3001")
    assert b.make_solids(["3001"], 2.0)[0].status == "ok" and b.remesher.calls == 2 and SolidNote.read(meta.parent, "3001").scale == 2.0
    assert b.build(["3001"], 4.0, Tolerance.NORMAL)[0].dims_mm[0] == pytest.approx(size[0] * 4 / 3, rel=0.02)
