"""The older solids: found, and made again in the background from the Parts library page (``library/oldsolids.py``,
``/api/solids/old``), each at the scale it was made at, a batch at a time, stopping between batches."""
import threading
import time

import pytest
from fastapi.testclient import TestClient

from cxscale.library import oldsolids
from cxscale.library.build import PartResult
from cxscale.library.prebuild import Turn

H = {"X-CXscale": "1"}


class Builder:
    """Stands in for PartBuilder: ``old`` stale solids; making one takes ``pause`` seconds; ``bad`` ones fail."""

    def __init__(self, old, bad=(), pause=0.0):
        self.old, self.bad, self.pause = list(old), set(bad), pause
        self.forgot, self.made = [], []

    def stale(self, progress=None):
        if progress:
            progress(len(self.old), len(self.old))
        return list(self.old)

    def forget(self, pid):
        self.forgot.append(pid)
        return 1

    def make_solids(self, pids, scale):
        time.sleep(self.pause)
        self.made.append((tuple(pids), scale))
        return [PartResult(pid=p, status="failed" if p in self.bad else "ok", error="Blender gave up")
                for p in pids]


def wait(job, *states):
    for _ in range(500):
        if job.state in states:
            return
        time.sleep(0.01)
    raise AssertionError(f"still {job.state}")


def test_remake_makes_each_at_its_own_scale_a_batch_at_a_time(monkeypatch):
    monkeypatch.setattr(oldsolids, "BATCH", 2)
    b = Builder([("a", 2.0), ("b", 6.0), ("c", 2.0), ("d", 2.0)], bad={"d"})
    heard = []
    made, failed = oldsolids.remake(b, b.old, said=lambda *a: heard.append(a))
    assert made == ["a", "c", "b"] and failed == ["d"] and sorted(b.forgot) == ["a", "b", "c", "d"]
    assert b.made == [(("a", "c"), 2.0), (("d",), 2.0), (("b",), 6.0)]
    assert [h[:3] for h in heard] == [(2, 4, 2.0), (3, 4, 2.0), (4, 4, 6.0)] and heard[1][3] == ["d: Blender gave up"]


def test_the_job_looks_then_makes_them_and_says_how_far_it_got():
    b = Builder([("a", 2.0), ("b", 2.0)])
    job = oldsolids.OldSolids(Turn(), lambda: b)
    assert job.view()["found"] is None
    with pytest.raises(ValueError):
        job.start()                     # nothing found yet
    job.check()
    wait(job, "found")
    assert job.view()["found"] == 2 and job.view()["seconds"] > 0
    ended = []
    job.on_end = lambda state, secs, err: ended.append(state)
    job.start()
    wait(job, "done")
    v = job.view()
    assert v["made"] == 2 and v["found"] == 0 and v["done"] == v["total"] == 2 and ended == ["done"]


def test_stopping_leaves_the_rest_for_later(monkeypatch):
    monkeypatch.setattr(oldsolids, "BATCH", 1)
    b = Builder([("a", 2.0), ("b", 2.0), ("c", 2.0)], pause=0.2)
    job = oldsolids.OldSolids(Turn(), lambda: b)
    job.check()
    wait(job, "found")
    job.start()
    time.sleep(0.05)
    job.stop()
    assert job.view()["state"] == "stopping"
    wait(job, "stopped")
    assert job.view()["made"] == 1 and job.view()["found"] == 2


def test_a_build_goes_first(monkeypatch):
    monkeypatch.setattr(oldsolids, "BATCH", 1)
    b = Builder([("a", 2.0), ("b", 2.0)])
    turn = Turn()
    job = oldsolids.OldSolids(turn, lambda: b)
    job.check()
    wait(job, "found")
    with turn:                          # a build is going: the job waits for it
        job.start()
        time.sleep(0.3)
        assert b.made == []
    wait(job, "done")
    assert len(b.made) == 2


def test_the_window_looks_makes_and_stops(monkeypatch):
    from cxscale.app import server

    b = Builder([("a", 2.0)])
    monkeypatch.setattr(server, "PartBuilder", lambda *a, **k: b)
    c = TestClient(server.create_app())
    assert c.get("/api/solids/old").json()["found"] is None
    assert c.post("/api/solids/old", json={"action": "make"}, headers=H).status_code == 409    # not looked yet
    assert c.post("/api/solids/old", json={"action": "check"}, headers=H).status_code == 200
    for _ in range(300):
        if c.get("/api/solids/old").json()["state"] == "found":
            break
        time.sleep(0.01)
    assert c.get("/api/solids/old").json()["found"] == 1
    assert c.post("/api/solids/old", json={"action": "make"}, headers=H).status_code == 200
    for _ in range(300):
        if c.get("/api/solids/old").json()["state"] == "done":
            break
        time.sleep(0.01)
    assert c.get("/api/solids/old").json()["made"] == 1
    assert c.post("/api/solids/old", json={"action": "stop"}, headers=H).status_code == 200
    assert c.post("/api/solids/old", json={"action": "nope"}, headers=H).status_code == 422


def test_one_thing_at_a_time():
    gate = threading.Event()

    class Slow(Builder):
        def stale(self, progress=None):
            gate.wait(2)
            return super().stale(progress)

    job = oldsolids.OldSolids(Turn(), lambda: Slow([("a", 2.0)]))
    job.check()
    with pytest.raises(RuntimeError):
        job.check()
    gate.set()
    wait(job, "found")


def test_making_them_right_as_the_look_ends_waits_for_it():
    # the look says "found" a moment before its thread ends: Make them again then must not be refused as busy
    b = Builder([("a", 2.0)])

    class Slow(oldsolids.OldSolids):
        def _check(self):
            super()._check()
            time.sleep(0.3)

    job = Slow(Turn(), lambda: b)
    job.check()
    wait(job, "found")
    job.start()
    wait(job, "done")
    assert job.view()["made"] == 1


def test_the_window_shows_older_solids_only_once_there_are_solids():
    from cxscale.app import server
    from cxscale.core.paths import cache_dir
    from cxscale.library.build import PIPELINE
    from cxscale.library.notes import META

    c = TestClient(server.create_app())
    assert c.get("/api/state").json()["setup"]["solids_kept"] is False      # someone new: nothing to look at
    wt = cache_dir() / f"v{PIPELINE}" / "solids"
    wt.mkdir(parents=True)
    (wt / f"3001{META}").write_text("{}", encoding="utf-8")
    assert c.get("/api/state").json()["setup"]["solids_kept"] is True
