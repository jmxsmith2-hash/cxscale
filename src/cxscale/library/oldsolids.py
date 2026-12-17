"""Big parts' solids made before Blender's step was last improved (``PartBuilder.stale``): found, and made afresh,
each at the scale it was made at. ``cxscale solids`` uses ``remake``; the Parts library page's Older solids card
uses ``OldSolids``, which runs it in the background and gives way to builds as the pre-build does."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from cxscale.core.scale import label
from cxscale.library import remesh

if TYPE_CHECKING:
    from cxscale.library.build import PartBuilder
    from cxscale.library.prebuild import Turn

BATCH = 24                  # forgotten and made afresh at a time: stopped, only these few are made at their next build
SECONDS_PER_PART = 75.0     # a big part's solid in Blender, with its finer retry when it needs one (30 parts at 2x,
                            # 2026-12-06: 59 s each at 700 voxels across, and a retry for one in five)


def remake(builder: PartBuilder, old: list[tuple[str, float]], stop: threading.Event | None = None,
           said: Callable[[int, int, float, list[str]], None] | None = None,
           turn: Callable[[], Any] | None = None) -> tuple[list[str], list[str]]:
    """Make the solids of ``old`` (part, scale it was made at) afresh, ``BATCH`` at a time, each at its own scale:
    (made, failed). Between batches ``stop`` is looked at, and ``said(done, total, scale, failures)`` hears how far
    it got. ``turn`` gives each batch its turn (a context manager that yields False when it should stop instead)."""
    by_scale: dict[float, list[str]] = {}
    for pid, sc in old:
        by_scale.setdefault(sc, []).append(pid)
    made: list[str] = []
    failed: list[str] = []
    done = 0
    for sc, pids in sorted(by_scale.items()):
        for i in range(0, len(pids), BATCH):
            if stop is not None and stop.is_set():
                return made, failed
            batch = pids[i:i + BATCH]
            with turn() if turn is not None else _always() as go:
                if not go:
                    return made, failed
                for pid in batch:
                    builder.forget(pid)
                bad = []
                for r in builder.make_solids(batch, sc):
                    if r.status == "ok":
                        made.append(r.pid)
                    else:
                        failed.append(r.pid)
                        bad.append(f"{r.pid}: {r.error or r.status}")
            done += len(batch)
            if said is not None:
                said(done, len(old), sc, bad)
    return made, failed


class _always:
    def __enter__(self) -> bool:
        return True

    def __exit__(self, *_: object) -> None:
        return None


def seconds(n: int) -> int:
    """About how long ``n`` big parts take, with Blenders side by side."""
    return round(n * SECONDS_PER_PART / max(1, remesh.workers_for(min(n, BATCH))))


class OldSolids:
    """The window's job: look for the older solids (``check``), make them afresh (``start``), ``stop``.

    One thing at a time. The look reads each solid's note (the first time, an old note's solid too: a few minutes
    for a full library); what it found is kept until the next look, or a remake."""

    def __init__(self, turn: Turn, make_builder: Callable[[], PartBuilder],
                 on_end: Callable[[str, float, str], None] | None = None) -> None:
        self.turn = turn
        self.make_builder = make_builder
        self.on_end = on_end
        self.state = "idle"             # idle, checking, found, making, stopping, done, stopped, failed
        self.found: list[tuple[str, float]] | None = None
        self.read = self.notes = 0      # while checking: notes read, of how many
        self.done = self.total = 0      # while making
        self.scale = 0.0
        self.failures: list[str] = []
        self.made = 0
        self.error = ""
        self._began = 0.0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def check(self) -> None:
        self._go(self._check, "checking")

    def start(self) -> None:
        if not self.found:
            raise ValueError("there are no older solids to make again: look for them first")
        self._go(self._make, "making")

    def stop(self) -> None:
        if self.state == "making":
            self.state = "stopping"
        self._stop.set()

    def _go(self, work: Callable[[], None], state: str) -> None:
        with self._lock:
            if self._thread is not None and self.state not in ("checking", "making", "stopping"):
                self._thread.join(30)       # its work is over (the state says so); it is only saying so
            if self.running():
                raise RuntimeError("already " + self.state)
            self._stop.clear()
            self.state, self.error, self._began = state, "", time.time()
            self._thread = threading.Thread(target=work, daemon=True, name="old-solids")
            self._thread.start()

    def _check(self) -> None:
        try:
            def progress(read: int, of: int) -> None:
                self.read, self.notes = read, of
            self.found = self.make_builder().stale(progress)
            self.state = "found"
        except Exception as e:  # noqa: BLE001 - shown in the window
            self.state, self.error = "failed", f"{type(e).__name__}: {e}"

    def _make(self) -> None:
        old = list(self.found or [])
        self.done, self.total, self.made, self.failures = 0, len(old), 0, []

        def said(done: int, total: int, sc: float, bad: list[str]) -> None:
            self.done, self.scale = done, sc
            self.failures += bad

        try:
            builder = self.make_builder()
            made, failed = remake(builder, old, self._stop, said, lambda: self.turn.background(self._stop))
            self.made = len(made)
            gone = set(made) | set(failed)
            self.found = [x for x in old if x[0] not in gone]
            self.state = "stopped" if self._stop.is_set() and self.found else "done"
        except Exception as e:  # noqa: BLE001 - shown in the window
            self.state, self.error = "failed", f"{type(e).__name__}: {e}"
        if self.on_end is not None:
            self.on_end(self.state, time.time() - self._began, self.error)

    def view(self) -> dict[str, Any]:
        left = len(self.found) if self.found is not None else None
        per = (time.time() - self._began) / self.done if self.state in ("making", "stopping") and self.done else 0.0
        return {"state": self.state, "found": left, "read": self.read, "notes": self.notes,
                "done": self.done, "total": self.total, "scale_label": label(self.scale) if self.scale else "",
                "made": self.made, "failed": len(self.failures), "failures": self.failures[:10], "error": self.error,
                "seconds": seconds(left) if left else 0,
                "eta_seconds": round(per * (self.total - self.done)) if per else None}
