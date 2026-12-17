"""How long a set's build has left: said only once it can be trusted, and nothing before that.

A build's time is mostly not in how many parts it has, but in how big they are and in what each still needs. A part
whose solid is cached costs its clearance cut; a new one first goes through Blender, which takes from seconds to
minutes depending on the part and can't be told beforehand. So while any part is still waiting for Blender there is
no estimate. After that, what is left is work whose cost goes with the size of each part's solid (its STL, which is
about 50 bytes a triangle): cutting the parts not yet cut, getting each part's mesh ready for the files, and writing
the files and plates. Each of those goes at a rate in seconds per megabyte of solid, on this computer.

The rates are learned: each build keeps what it measured in ``build_rates.json`` in the cache, so the next build
knows them before it starts. A rate measured in this build, once enough of a stage is done, is used over the kept
one. On a computer that has never finished a build, the stages after the cut are worked out from the cut's own rate
measured in this build, by the ratios between the stages seen on a test machine (``RATIOS``).

When a stage runs past what was worked out for it by more than a quarter, the estimate is withdrawn again rather
than shown stuck at a few seconds.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from cxscale.core.paths import cache_dir

RATES_FILE = "build_rates.json"
STAGES = ("cut", "prepare", "write", "plates")
STEPPED = ("prepare", "write")   # the stages that say how far they are (``advance``); the plates are timed alone
# seconds per MB of solid, relative to the cut, when no build has finished on this computer yet: measured on the
# medium test set at 2x to 5x on 4 cores (preparing the parts about a fifth of the cut, the files and the plates
# each about an eighth)
RATIOS = {"cut": 1.0, "prepare": 0.2, "write": 0.13, "plates": 0.12}
MATURE = 0.2           # a stage's own rate is used once this share of its work is done ...
MATURE_S = 3.0         # ... and it has run this long
OVERRUN = 1.25         # a stage that has taken this much longer than worked out: no estimate


def _mb(path: str | Path | None) -> float:
    try:
        return Path(path).stat().st_size / 1e6 if path else 0.0
    except OSError:
        return 0.0


def load_rates() -> dict[str, float]:
    try:
        got = json.loads((cache_dir() / RATES_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: float(v) for k, v in got.items() if k in STAGES and isinstance(v, int | float) and v > 0}


def save_rates(rates: dict[str, float]) -> None:
    try:
        (cache_dir() / RATES_FILE).write_text(json.dumps({k: round(v, 5) for k, v in rates.items()}), encoding="utf-8")
    except OSError:
        pass


class BuildClock:
    """Follows a build and says how long it has left (``left()``, seconds, or None while it can't tell).

    The build tells it: the parts whose solids are cached (``solids``) and how many still need Blender
    (``waiting``); each solid made (``solid_made``) and each part cut (``cut``); then each stage after the cut as it
    starts (``stage``, with the megabytes of solid it covers) and its progress (``advance``). It is read from
    another thread (the window's), so each answer is worked out from a copy of the numbers under a lock."""

    def __init__(self, rates: dict[str, float] | None = None, now=time.monotonic) -> None:
        self._now = now
        self._lock = threading.Lock()
        self.started = now()
        self.rates = dict(load_rates() if rates is None else rates)
        self.blender = 0                    # parts still waiting for a solid (staged or in Blender)
        self.again = 0                      # of the parts first waiting, those made again finer for a bigger scale
        self.to_cut: dict[str, float] = {}  # part -> MB of its solid, known and not cut yet
        self.cut_mb: dict[str, float] = {}  # part -> MB of its solid, cut
        self.cut_from = None                # when cutting alone began (Blender done): the cut's own rate from then
        self.cut_since = 0.0                # MB cut since then
        self.first_at: float | None = None  # when the first of those was done, and the MB cut by then: the pace
        self.first_mb = 0.0                 # from there leaves out the wait for the first parts (several at once)
        self.later: dict[str, list[str]] = {k: [] for k in STAGES[1:]}  # the stages after the cut: their parts
        self.known = False                  # told what there is to cut (``solids``), or past the cut
        self.stage_name = "cut"
        self.stage_at = self.started
        self.stage_mb = 0.0                 # the current later stage's work, and how much of it is done
        self.stage_done = 0.0
        self.measured: dict[str, float] = {}

    # --- what the build says -------------------------------------------------------------------------------------

    def cached(self, pid: str, mb: float) -> None:
        """A part already cut at this scale and clearance: nothing to do for it until the files."""
        with self._lock:
            self.cut_mb[pid] = mb

    def solids(self, ready: dict[str, float], waiting: int, again: int = 0) -> None:
        """The parts whose solids are there to cut, and how many more must wait for one (``again`` of them have one
        made for a smaller scale, which a bigger scale makes again finer: ``build.PartBuilder.fine_enough``)."""
        with self._lock:
            self.to_cut.update(ready)
            self.known = True
            self.blender = waiting
            self.again = min(again, waiting)
            self.cut_from = None if waiting else self._now()
            self.cut_since, self.first_at, self.first_mb = 0.0, None, 0.0

    def solid_made(self, pid: str, mb: float) -> None:
        with self._lock:
            self.to_cut[pid] = mb
            self.blender = max(0, self.blender - 1)
            if not self.blender and self.cut_from is None:
                self.cut_from = self._now()

    def no_solid(self, pid: str) -> None:
        """A part that got no solid (missing, failed): one fewer to wait for, nothing to cut."""
        with self._lock:
            self.to_cut.pop(pid, None)
            if pid not in self.cut_mb:
                self.blender = max(0, self.blender - 1)
                if not self.blender and self.cut_from is None:
                    self.cut_from = self._now()

    def cut(self, pid: str) -> None:
        with self._lock:
            mb = self.to_cut.pop(pid, 0.0)
            self.cut_mb[pid] = mb
            if self.cut_from is not None:
                self.cut_since += mb
                if self.first_at is None:
                    self.first_at, self.first_mb = self._now(), self.cut_since

    def plan(self, prepare: list[str], write: list[str]) -> None:
        """The stages after the cut, by the part each piece of their work is of (a part twice: twice the work):
        ``prepare`` has a part once for each of its colours, ``write`` and the plates once for each line of the
        set."""
        with self._lock:
            self.later = {"prepare": list(prepare), "write": list(write), "plates": list(write)}

    def _later_mb(self, stage: str) -> float:
        return sum(self.cut_mb.get(p, self.to_cut.get(p, 0.0)) for p in self.later[stage])

    def stage(self, name: str) -> None:
        """A stage after the cut starts: the cut's measured rate is kept, and this stage is timed."""
        with self._lock:
            now = self._now()
            self._close_stage(now)
            self.stage_name, self.stage_at, self.known = name, now, True
            self.stage_mb, self.stage_done = self._later_mb(name) if name in self.later else 0.0, 0.0

    def advance(self, pid: str) -> None:
        """One piece of the current stage's work done: ``pid``'s."""
        with self._lock:
            self.stage_done += self.cut_mb.get(pid, self.to_cut.get(pid, 0.0))

    def finish(self) -> None:
        """The build is done: keep the rates it measured for the next one."""
        with self._lock:
            self._close_stage(self._now())
            learned = dict(self.rates)
            for k, v in self.measured.items():
                learned[k] = v if k not in learned else (learned[k] + v) / 2
        if learned != self.rates:
            save_rates(learned)

    def _close_stage(self, now: float) -> None:
        if self.stage_name == "cut":
            if self.cut_from is not None and self.cut_since > 0.5 and now - self.cut_from > MATURE_S:
                self.measured["cut"] = (now - self.cut_from) / self.cut_since
        elif self.stage_mb > 0.5 and now - self.stage_at > 0.5:
            self.measured[self.stage_name] = (now - self.stage_at) / self.stage_mb

    # --- what it says --------------------------------------------------------------------------------------------

    def elapsed(self) -> float:
        return self._now() - self.started

    def _rate(self, stage: str, cut_now: float | None = None) -> float | None:
        """``stage``'s seconds per MB: measured in this build, else kept from the last, else from the cut's
        (``cut_now``: its pace so far, while it runs) by ``RATIOS``."""
        if stage in self.measured:
            return self.measured[stage]
        if stage in self.rates:
            return self.rates[stage]
        cut = self.measured.get("cut", cut_now)
        if cut is not None:
            return cut * RATIOS[stage] / RATIOS["cut"]
        return None

    def left(self) -> float | None:
        """Seconds left, or None while that can't be told."""
        with self._lock:
            if self.blender or not self.known or self.stage_name not in STAGES:
                return None
            now = self._now()
            order = list(STAGES)
            at = order.index(self.stage_name)
            total = 0.0
            cut_now = None
            if self.stage_name == "cut":
                cut_left = sum(self.to_cut.values())
                rate = None
                if self.cut_from is not None and self.first_at is not None and self.cut_since > self.first_mb:
                    # measured from the first part done: the parts are cut several at once, so the time to the
                    # first is time spent on the next ones too, which are not counted yet
                    done_share = self.cut_since / (self.cut_since + cut_left) if cut_left + self.cut_since else 1
                    if done_share >= MATURE and now - self.cut_from >= MATURE_S:
                        rate = (now - self.first_at) / (self.cut_since - self.first_mb)
                cut_now = rate
                rate = rate or self.rates.get("cut")
                if rate is None:
                    return None
                total += cut_left * rate
            else:
                rate = self._rate(self.stage_name)
                if rate is None:
                    return None
                ran = now - self.stage_at
                share = self.stage_done / self.stage_mb if self.stage_mb else 0.0
                if share >= MATURE and ran >= MATURE_S and self.stage_done > 0:
                    rate = ran / self.stage_done      # this stage's own pace
                expected = self.stage_mb * rate
                if ran > expected * OVERRUN + 2:
                    return None
                floor = (self.stage_mb - self.stage_done) * rate * 0.5 if self.stage_name in STEPPED else 0.0
                total += max(expected - ran, floor)
            for later in order[at + 1:]:
                rate = self._rate(later, cut_now)
                if rate is None:
                    return None
                total += self._later_mb(later) * rate
            return max(1.0, total)


def solid_mb(path: str | Path | None) -> float:
    """A part's work, for the clock: the megabytes of its solid's STL."""
    return _mb(path)
