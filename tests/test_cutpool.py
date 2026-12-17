"""Parts cut side by side in worker processes come out as they do cut one after another (library/cutpool.py)."""

import json
import threading
import time

import pytest

from cxscale.core.tolerance import Tolerance
from cxscale.library import cutpool
from cxscale.library.build import PartBuilder

from .helpers import PassThroughRemesher, make_library

IDS = ["cube", "c2", "c3", "c4"]


def library(root):
    lib = make_library(root)
    body = (lib.root / "parts" / "cube.dat").read_text(encoding="latin-1")
    for pid in IDS[1:]:
        (lib.root / "parts" / f"{pid}.dat").write_text(body, encoding="latin-1")
    return lib


def comparable(r) -> dict:
    d = json.loads(r.model_dump_json())
    d.pop("file")
    return d


@pytest.fixture
def no_pool_left():
    yield
    cutpool.close()


def test_how_many_workers(monkeypatch):
    monkeypatch.delenv("CXSCALE_WORKERS")
    assert cutpool.workers(2, cpus=16) == 1               # too few parts to be worth starting workers
    assert cutpool.workers(30, cpus=4) == 4
    assert cutpool.workers(5, cpus=16) == cutpool.MAX_WORKERS   # one size, kept for the next build
    assert cutpool.workers(300, cpus=64) == cutpool.MAX_WORKERS
    monkeypatch.setenv("CXSCALE_WORKERS", "1")
    assert cutpool.workers(300, cpus=64) == 1
    monkeypatch.setenv("CXSCALE_WORKERS", "3")
    assert cutpool.workers(2) == 3 and cutpool.workers(1) == 1


def test_the_pool_cuts_the_same_parts_as_one_after_another(tmp_path, monkeypatch, no_pool_left):
    lib = library(tmp_path / "ld")
    alone = PartBuilder(library=lib, remesher=PassThroughRemesher(), closed=False)
    one = {r.pid: comparable(r) for r in alone.build(IDS, 2, Tolerance.NORMAL)}

    monkeypatch.setenv("CXSCALE_HOME", str(tmp_path / "home2"))
    monkeypatch.setenv("CXSCALE_WORKERS", "2")
    rem = PassThroughRemesher()
    side = PartBuilder(library=lib, remesher=rem, closed=False)
    side.build(IDS[:2], 2, Tolerance.TIGHT)             # two solids made ahead
    before = rem.calls
    seen = []
    res = side.build(IDS, 2, Tolerance.NORMAL, progress=lambda d, t, m: seen.append((d, t)))
    assert rem.calls - before == 2       # only the other two go to Blender (one each: too few to group)
    assert [r.pid for r in res] == IDS and all(r.status == "ok" and not r.cached for r in res)
    assert {r.pid: comparable(r) for r in res} == one
    assert seen[-1] == (4, 4)
    assert all(r.cached for r in side.build(IDS, 2, Tolerance.NORMAL))


def test_a_pool_whose_worker_died_is_made_again(tmp_path, monkeypatch, no_pool_left):
    monkeypatch.setenv("CXSCALE_WORKERS", "2")
    b = PartBuilder(library=library(tmp_path / "ld"), remesher=PassThroughRemesher(), closed=False)
    pool = cutpool.pool(b, 2)
    pool.submit(_die).exception()                        # a crash (a worker killed) breaks the whole pool
    res = b.build(IDS, 1, Tolerance.NORMAL)
    assert all(r.status == "ok" for r in res)


def _die():
    import os

    os._exit(1)


def test_an_idle_pool_is_stopped(tmp_path, monkeypatch, no_pool_left):
    import time

    monkeypatch.setattr(cutpool, "IDLE_S", 0.4)
    b = PartBuilder(library=library(tmp_path / "ld"), remesher=PassThroughRemesher(), closed=False)
    executor = cutpool.pool(b, 2)
    assert cutpool.call(executor, _library_root).result(timeout=60) == str(b.library.root)
    end = time.time() + 10
    while cutpool._pool is not None and time.time() < end:
        time.sleep(0.05)
    assert cutpool._pool is None


class SlowRemesher(PassThroughRemesher):
    """Blender taking longer than the pool's idle time."""

    def __call__(self, *args, **kwargs):
        import time

        time.sleep(1.5)
        return super().__call__(*args, **kwargs)


def test_a_build_keeps_its_pool_while_its_parts_are_all_in_blender(tmp_path, monkeypatch, no_pool_left):
    monkeypatch.setenv("CXSCALE_WORKERS", "2")
    monkeypatch.setattr(cutpool, "IDLE_S", 0.4)
    stopped = []
    close = cutpool.close
    monkeypatch.setattr(cutpool, "close", lambda: (stopped.append(1), close()))
    b = PartBuilder(library=library(tmp_path / "ld"), remesher=SlowRemesher(), closed=False)
    res = b.build(IDS, 1, Tolerance.NORMAL)
    assert all(r.status == "ok" for r in res)
    assert not stopped                   # not stopped mid-build, which sends the rest to be done one at a time


def _library_root(library):
    return str(library.root)


def many(root, n):
    lib = make_library(root)
    body = (lib.root / "parts" / "cube.dat").read_text(encoding="latin-1")
    for i in range(n):
        (lib.root / "parts" / f"m{i}.dat").write_text(body, encoding="latin-1")
    return lib, [f"m{i}" for i in range(n)]


class Groups(PassThroughRemesher):
    """Remembers each Blender run's parts, and leaves ``skip`` out as Blender sometimes does."""

    def __init__(self, skip=()):
        super().__init__()
        self.groups: list[list[str]] = []
        self.skip = set(skip)
        self.running = self.most = 0
        self.lock = threading.Lock()

    def __call__(self, src, dst, voxel_mm, max_tris):
        names = sorted(f.stem for f in src.glob("*.stl"))
        with self.lock:
            self.groups.append(names)
            self.running += 1
            self.most = max(self.most, self.running)
        time.sleep(0.05)                # (a Blender takes a while: long enough for runs to overlap)
        super().__call__(src, dst, voxel_mm, max_tris)
        for name in self.skip & set(names):
            (dst / f"{name}.stl").unlink()
        with self.lock:
            self.running -= 1


def test_group_size():
    from cxscale.library import remesh

    assert remesh.group_size(1, 4) == 1 and remesh.group_size(0, 4) == 1
    assert remesh.group_size(12, 2) == 2
    assert remesh.group_size(400, 2) == remesh.GROUP_MOST


def test_the_stream_sends_small_groups_to_blender_and_matches_one_after_another(tmp_path, monkeypatch, no_pool_left):
    lib, ids = many(tmp_path / "ld", 12)
    ids = [*ids, "ghost"]
    one = Groups(skip={"m3"})
    alone = {r.pid: comparable(r) for r in PartBuilder(library=lib, remesher=one, closed=False).build(ids, 2, Tolerance.NORMAL)}
    assert one.calls == 1

    monkeypatch.setenv("CXSCALE_HOME", str(tmp_path / "home2"))
    monkeypatch.setenv("CXSCALE_WORKERS", "2")
    monkeypatch.setenv("CXSCALE_BLENDERS", "2")
    rem = Groups(skip={"m3"})
    res = PartBuilder(library=lib, remesher=rem, closed=False).build(ids, 2, Tolerance.NORMAL)
    from cxscale.library import remesh

    size = remesh.group_size(len(ids), 2)                           # 13 parts on 2 Blenders: at most 3 a group
    assert size == 3 and all(len(g) <= size for g in rem.groups)   # (fewer as they run out, and as each is free)
    assert rem.most <= 2                                            # never more Blenders at once than there are
    assert sorted(p for g in rem.groups for p in g) == sorted(ids[:-1])
    assert [r.pid for r in res] == ids
    assert {r.pid: comparable(r) for r in res} == alone
    by = {r.pid: r for r in res}
    assert by["m3"].status == "failed" and "no mesh" in by["m3"].error and by["ghost"].status == "missing"


def test_solids_only_on_the_stream(tmp_path, monkeypatch, no_pool_left):
    monkeypatch.setenv("CXSCALE_WORKERS", "2")
    lib, ids = many(tmp_path / "ld", 6)
    b = PartBuilder(library=lib, remesher=Groups(), closed=False)
    res = b.make_solids([*ids, "ghost"], 2)
    assert [r.status for r in res] == ["ok"] * 6 + ["missing"]
    assert all(b.has_solid(p) for p in ids) and not any(b.part_dir(2, Tolerance.NORMAL).glob("*.stl"))
