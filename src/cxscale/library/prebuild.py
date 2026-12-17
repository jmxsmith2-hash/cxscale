"""Pre-building the library: every printable LDraw part, in order, at one scale and one clearance.

Parts are built in the background (in the window several at once, each in a process of its own: ``apart``)
and kept in the cache, so a set that uses them later builds in seconds. Anything already in the cache is
skipped, so stopping and starting again carries on where it left off. A set's build comes first: the
pre-build waits for it. Printed and stickered parts are built too, with their pattern (a printed part that
needs Blender takes its plain part's solid when they are the same shape: ``variants``). Only two kinds of
file are left out: an old number that just points at the part's new one, and a sticker on its own.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import Any

from cxscale.core import settings as settings_mod
from cxscale.core.paths import cache_dir, home
from cxscale.core.scale import check_scale, label
from cxscale.core.tolerance import Tolerance, parse
from cxscale.library import voxel as voxel_rules
from cxscale.library.apart import YOUNG_S, Apart, Cutoff, at_once, most_now, room_for_one_more
from cxscale.library.build import PartBuilder, PartResult, valid_pid
from cxscale.library.notes import META, SolidNote
from cxscale.library.variants import plain_id

SKIPPED_NAMES = ("~moved to", "sticker")   # an old number that only points at the new one; a sticker on its own
# what a part takes on disk, until the cache has enough of its own to go by (``_mean_mb``): a whole library's
# solids at 2x were 68 GB for 20,900 parts (2026-12-05), and a set's parts cut at 2x to 3.24x 2 to 3 MB each
MB_PER_SOLID = 3.3
MB_PER_CUT = 2.5
MEAN_FROM = 30                             # files in a folder before their own average size is used
SECONDS_PER_PART = 20.0                    # a rough average for a part's solid on one worker (half need Blender)
SECONDS_PER_CUT = 3.0
BROKEN_BATCHES = 5                         # batches failing in a row that stop the run: something is wrong with them all
BATCH = 1                                  # parts to a batch: one, so stopping is quick and a build waits for little
# "Fine solids, for every scale": each solid made at the detail this scale needs. From 6x the voxel grows with the
# scale again (``voxel.finer``), so a solid made for 6x is the one 7x to 10x would make, and below 6x it is finer
# than needed: it serves every scale and is never made again. It costs Blender's time: about three times as long a
# part (24 parts sampled: 325 s against 116 s at 2x), with files no bigger (that sample's solids 0.67 times the size).
FINE_SCALE = 6.0


@lru_cache(maxsize=4)
def printable_ids(root: str) -> tuple[str, ...]:
    """Every distinct part in the LDraw library, in part-number order.

    Working it out opens every one of the library's 12,000 files (about two minutes on Windows), so the answer is
    kept in the cache and only worked out again when the parts folder changes (a file added or removed)."""
    parts = Path(root) / "parts"
    try:
        st = parts.stat()
        key = [str(parts.resolve()), st.st_mtime_ns, sum(1 for _ in os.scandir(parts))]
    except OSError:
        return _scan_ids(root)
    kept = cache_dir() / "printable_ids.json"
    try:
        saved = json.loads(kept.read_text(encoding="utf-8"))
        if saved["key"] == key:
            return tuple(saved["ids"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    ids = _scan_ids(root)
    try:
        kept.write_text(json.dumps({"key": key, "ids": list(ids)}), encoding="utf-8")
    except OSError:
        pass
    return ids


def _scan_ids(root: str) -> tuple[str, ...]:
    ids: list[str] = []
    for p in (Path(root) / "parts").glob("*.dat"):
        if not valid_pid(p.stem):
            continue
        try:
            with open(p, encoding="latin-1") as f:
                first = f.readline().strip()
        except OSError:
            continue
        name = first[1:].strip() if first.startswith("0") else ""
        if name.lower().startswith(SKIPPED_NAMES):
            continue
        ids.append(p.stem)

    def order(stem: str) -> tuple[int, str]:
        m = re.match(r"\d+", stem)
        return (int(m.group()) if m else 10**9, stem)

    return tuple(sorted(ids, key=order))


def _stems_with(folder: Path, *suffixes: str) -> set[str]:
    """The part ids that have a file with every one of these suffixes in ``folder`` (none when it isn't there)."""
    found: dict[str, set[str]] = {}
    try:
        with os.scandir(folder) as it:
            for e in it:
                stem, dot, ext = e.name.rpartition(".")
                if dot and "." + ext in suffixes:
                    found.setdefault(stem, set()).add("." + ext)
    except OSError:
        return set()
    want = set(suffixes)
    return {stem for stem, have in found.items() if have >= want}


_MEANS: dict[str, tuple[int, float | None]] = {}


def _mean_mb(folder: Path, fallback: float) -> float:
    """The average size of the STLs in ``folder`` in MB, or ``fallback`` when it has fewer than ``MEAN_FROM``. The
    sizes come with the folder's listing (free on Windows), and are added up again only when the folder changes."""
    try:
        stamp = folder.stat().st_mtime_ns
    except OSError:
        return fallback
    kept = _MEANS.get(str(folder))
    if kept is None or kept[0] != stamp:
        n = total = 0
        try:
            with os.scandir(folder) as it:
                for e in it:
                    if e.name.endswith(".stl"):
                        n += 1
                        total += e.stat().st_size
        except OSError:
            return fallback
        kept = _MEANS[str(folder)] = (stamp, total / n / 1e6 if n >= MEAN_FROM else None)
    return kept[1] if kept[1] is not None else fallback


def _staged(builder: PartBuilder) -> set[str]:
    """The parts with a solid (one serves every scale), from the folder listings."""
    staged = _stems_with(builder.watertight_dir(), ".stl")
    for _, d in builder._old_solids():
        staged |= _stems_with(d, ".stl")
    return staged


def make(builder: PartBuilder, pids: list[str], scale: float, tol: Tolerance, solids: bool, fine: bool,
         share: bool = False) -> list[PartResult]:
    """One batch of the pre-build: the solids only, or the parts at ``scale`` and ``tol``. With ``fine`` the solids
    are made for every scale first (``FINE_SCALE``); a part whose fine solid fails is still built from one made for
    ``scale``, as it would have been."""
    shared: dict[str, Any] = {"share": True} if share else {}
    if solids:
        return builder.make_solids(pids, FINE_SCALE if fine else scale, **shared)
    if fine:
        builder.make_solids(pids, FINE_SCALE, **shared)
    return builder.build(pids, scale, tol)


# the solids' notes, kept while each is the same: the window asks for the plan every few seconds, and reading the
# notes of 10,000 parts takes about 8 s on Windows. The notes' times come with the folder's listing (free there), so
# after the first ask only a note that changed is read again, and another scale needs no reading at all.
_NOTES: dict[tuple[str, str], tuple[int, SolidNote]] = {}
_NOTES_LOCK = threading.Lock()          # one ask reads them; one asked meanwhile waits for it, not reading them too


def _remade(builder: PartBuilder, scale: float, parts: list[str]) -> set[str]:
    """Of ``parts`` (each with a solid), the ones whose solid was made for a smaller scale and is made again finer
    at ``scale`` (``PartBuilder.fine_enough``): above 3x only, where the voxel stops growing with the scale."""
    if scale <= voxel_rules.FINER_FROM or not parts:
        return set()
    wt = builder.watertight_dir()
    when: dict[str, int] = {}
    try:
        with os.scandir(wt) as it:
            for e in it:
                if e.name.endswith(META):
                    when[e.name[:-len(META)]] = e.stat().st_mtime_ns
    except OSError:
        return set()
    out: set[str] = set()
    with _NOTES_LOCK:
        for pid in parts:
            t = when.get(pid)
            if t is None:
                continue                    # no note: a solid from an older folder, used as it is
            key = (str(wt), pid)
            kept = _NOTES.get(key)
            if kept is None or kept[0] != t:
                kept = _NOTES[key] = (t, SolidNote.read(wt, pid))
            try:
                if not builder.fine_enough(pid, scale, kept[1]):
                    out.add(pid)
            except Exception:  # noqa: BLE001 - a note it can't weigh up: counted as serving, as the build would find out
                continue
    return out


def plan(builder: PartBuilder, scale: float, tol: Tolerance, solids: bool = False, side_by_side: int = 1,
         fine: bool = False) -> dict[str, Any]:
    """What is left to build for this scale and clearance (with ``solids``, only the solids, which serve every
    scale and clearance), and roughly what it costs with ``side_by_side`` parts built at once. With ``fine``
    the solids are made for every scale (``FINE_SCALE``): one made for less is made again, ``remade``."""
    assert builder.library is not None
    ids = printable_ids(str(builder.library.root))
    # one listing per folder, not a few file checks per part: the window asks for this every few seconds and the
    # library has over 10,000 parts (checking each one took about 35 s on Windows, and the asks piled up)
    staged = _staged(builder)
    coarse = _remade(builder, FINE_SCALE, [p for p in ids if p in staged]) if fine else set()
    per_solid = _mean_mb(builder.watertight_dir(), MB_PER_SOLID)
    new_solids = sum(1 for p in ids if p not in staged)     # a solid made again takes the old one's place on disk
    if solids:
        left = [p for p in ids if p not in staged or p in coarse]
        return {"parts": len(ids), "left": len(left), "remade": len(coarse),
                "gb": round(new_solids * per_solid / 1000, 3),
                "hours": round(len(left) * SECONDS_PER_PART / 3600 / side_by_side, 2)}
    done = _stems_with(builder.part_dir(scale, tol), ".json", ".stl")
    left = [p for p in ids if p not in done or p in coarse]
    # their solids made again, finer: for every scale, or (above 3x) for this one
    remade = coarse if fine else _remade(builder, scale, [p for p in left if p in staged])
    solids_left = sum(1 for p in left if p not in staged) + len(remade)
    return {"parts": len(ids), "left": len(left), "remade": len(remade),
            "gb": round((sum(1 for p in left if p not in staged) * per_solid
                         + len(left) * _mean_mb(builder.part_dir(scale, tol), MB_PER_CUT)) / 1000, 3),
            "hours": round((solids_left * SECONDS_PER_PART + (len(left) - solids_left) * SECONDS_PER_CUT) / 3600 / side_by_side, 2)}


# -- the choice survives a restart: switched on, it picks up again when the app starts ----------------
def _failed_file() -> Path:
    return cache_dir() / "prebuild_failed.json"


def load_failed() -> set[str]:
    """The parts the last runs could not build: they are tried last, not first again at every start."""
    try:
        return set(json.loads(_failed_file().read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return set()


def save_failed(ids: set[str]) -> None:
    try:
        _failed_file().write_text(json.dumps(sorted(ids)), encoding="utf-8")
    except OSError:
        pass


def _choice_file() -> Path:
    return home() / "prebuild.json"


def load_choice() -> dict[str, Any]:
    try:
        c = json.loads(_choice_file().read_text(encoding="utf-8"))
        return {"on": bool(c["on"]), "scale": check_scale(float(c["scale"])), "clearance": parse(c["clearance"]).value,
                "solids": bool(c.get("solids", False)), "fine": bool(c.get("fine", False))}
    except (OSError, ValueError, KeyError, TypeError):
        return {"on": False, "scale": 2.0, "clearance": "normal", "solids": False, "fine": False}


def save_choice(on: bool, scale: float, tol: Tolerance, solids: bool = False, fine: bool = False) -> None:
    _choice_file().write_text(json.dumps({"on": on, "scale": scale, "clearance": tol.value, "solids": solids,
                                          "fine": fine}), encoding="utf-8")


# -- `cxscale stop` reaches a pre-build running in another terminal through two small files ------------
def _flag_file() -> Path:
    return home() / "prebuild.stop"


def _marker_file() -> Path:
    return home() / "prebuild.running"


def request_stop() -> None:
    _flag_file().write_text("stop", encoding="utf-8")


def clear_stop() -> None:
    _flag_file().unlink(missing_ok=True)


def stop_requested() -> bool:
    """Whether a stop was asked for. The flag is used up when seen, so it never blocks the next run."""
    if not _flag_file().exists():
        return False
    clear_stop()
    return True


def pid_alive(pid: int) -> bool:
    if sys.platform == "win32":
        import ctypes

        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)       # query-only; os.kill(pid, 0) would send Ctrl+C here
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return bool(ok) and code.value == 259       # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def mark_running() -> None:
    _marker_file().write_text(str(os.getpid()), encoding="utf-8")


def unmark_running() -> None:
    _marker_file().unlink(missing_ok=True)


def cli_running() -> bool:
    """Whether a command-line pre-build is alive (a marker left by one that was killed doesn't count)."""
    try:
        return pid_alive(int(_marker_file().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return False


class Busy(Exception):
    pass


class Turn:
    """Whose turn it is to build: one build at a time, and the pre-build only when no build is going or waiting.

    A build takes it with ``with turn:``; each part of the pre-build with ``turn.background(stop)`` (several at once),
    which waits until no build wants it. (A plain lock is not enough: the pre-build, letting go of it after a part,
    took it again before the build that was waiting for it could.)"""

    def __init__(self) -> None:
        self._free = threading.Condition()
        self._wanted = 0             # builds going or waiting
        self._building = False
        self._parts = 0              # the pre-build's, being built now

    def wanted(self) -> bool:
        """Is a build going, or waiting to?"""
        return self._wanted > 0

    def __enter__(self) -> Turn:
        with self._free:
            self._wanted += 1
            try:
                self._free.wait_for(lambda: not self._building and not self._parts)
            except BaseException:
                self._wanted -= 1
                raise
            self._building = True
        return self

    def __exit__(self, *_: object) -> None:
        with self._free:
            self._building = False
            self._wanted -= 1
            self._free.notify_all()

    @contextmanager
    def background(self, stop: threading.Event) -> Iterator[bool]:
        """A turn beside the pre-build's others, once no build wants it; False (and no turn) when ``stop`` is set
        first."""
        with self._free:
            while self._wanted and not stop.is_set():
                self._free.wait(0.2)
            mine = not stop.is_set()
            self._parts += mine
        try:
            yield mine
        finally:
            with self._free:
                self._parts -= mine
                self._free.notify_all()


class _Todo:
    """The parts still to build, in order. A printed part waits for its plain part, whose solid it may take."""

    def __init__(self, ids: list[str], batch: int, variants_wait: bool):
        there = set(ids)
        self._batch = batch
        self._ready: deque[str] = deque()
        self._waiting: dict[str, list[str]] = {}
        for pid in ids:
            plain = plain_id(pid) if variants_wait else None
            if plain is not None and plain in there and plain != pid:
                self._waiting.setdefault(plain, []).append(pid)
            else:
                self._ready.append(pid)
        self._going = 0
        self._turn = threading.Condition()

    def next(self, stop: threading.Event) -> list[str]:
        """The next parts to build (none when there are no more, or ``stop`` is set)."""
        with self._turn:
            while not self._ready and self._going and not stop.is_set():
                self._turn.wait(0.2)         # the ones going may have printed parts waiting for them
            if stop.is_set() or not self._ready:
                return []
            self._going += 1
            return [self._ready.popleft() for _ in range(min(self._batch, len(self._ready)))]

    def done(self, pids: list[str]) -> None:
        with self._turn:
            self._going -= 1
            for pid in reversed(pids):
                self._ready.extendleft(reversed(self._waiting.pop(pid, [])))
            self._turn.notify_all()


class Prebuild:
    """One background run at a time. ``turn`` is shared with set builds, taken for one part at a time. With ``apart``
    (which makes an ``Apart``) parts are built in ``workers`` processes, cut off when a build or a stop is asked for;
    without, in this one, and the part is finished first."""

    def __init__(self, turn: Turn | None = None,
                 make_builder: Callable[[], PartBuilder] = PartBuilder, batch: int = BATCH,
                 on_end: Callable[[str], None] | None = None, apart: Callable[[], Apart] | None = None,
                 workers: Callable[[], int] = at_once):
        self.turn = turn or Turn()
        self.apart = apart
        self.workers = workers        # asked at each start
        self.make_builder = make_builder
        self.batch = batch
        self.on_end = on_end          # called with the final state when a run ends by itself, not when it is stopped
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._over = threading.Event()         # the run is to end: stopped, or something is wrong
        self._guard = threading.Lock()
        self._tally = threading.Lock()         # over the counts below, which each worker adds to
        self._aparts: list[Apart] = []
        self.state = "idle"       # idle | running | stopping | done | stopped | low_disk | failed
        self.scale = 2.0
        self.tol = Tolerance.NORMAL
        self.solids = False       # only the solids, which serve every scale and clearance
        self.fine = False         # the solids made for every scale (FINE_SCALE), not only this one
        self.done = self.total = 0
        self.error = ""
        self.failed: list[dict[str, str]] = []
        self.at_once = 1
        self._begun: list[float] = []      # when the latest parts were begun
        self._going = 0                    # workers with a part (or looking for one)
        self._now: list[str] = []              # the parts being built
        self._broken = 0                       # batches in a row that raised
        self._bad: set[str] = set()
        self._ended = ""
        self._began = 0.0
        self._built = 0

    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def began(self) -> float:
        """When the latest run started (``time.time``)."""
        return self._began

    def start(self, scale: float, tol: Tolerance, solids: bool = False, fine: bool = False) -> None:
        with self._guard:
            if self._thread is not None and self.state not in ("running", "stopping"):
                self._thread.join(30)       # the last run is over and is closing Blender and saying so: let it
            if self.running():
                raise Busy("a pre-build is already running")
            self._stop.clear()
            self._over.clear()
            self.scale, self.tol, self.solids, self.fine = check_scale(scale), tol, solids, fine
            self.state, self.done, self.total, self.error, self._ended = "running", 0, 0, "", ""
            self.failed, self._began, self._built, self._now, self._broken = [], time.time(), 0, [], 0
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._over.set()
        if self.running():
            self.state = "stopping"

    def close(self) -> None:
        """Stop now, leaving no process behind (the app is quitting)."""
        self._stop.set()
        self._over.set()
        for a in list(self._aparts):
            a.close()

    def _give_way(self) -> bool:
        return self._over.is_set() or self.turn.wanted()

    def view(self) -> dict[str, Any]:
        per_part = (time.time() - self._began) / self._built if self._built else 0.0
        left = max(self.total - self.done, 0)
        now = list(self._now)
        return {"state": self.state, "scale": self.scale, "scale_label": label(self.scale), "clearance": self.tol.value,
                "waiting": self.running() and self.turn.wanted(), "solids": self.solids, "fine": self.fine,
                "done": self.done,
                "total": self.total, "at_once": len(now) or self.at_once,
                "current": ", ".join(now[:3]) + (f" and {len(now) - 3} more" if len(now) > 3 else ""),
                "error": self.error, "failed": len(self.failed), "failures": self.failed[:20],
                "eta_hours": round(per_part * left / 3600, 1) if per_part else None,
                "free_gb": round(shutil.disk_usage(cache_dir()).free / 1e9, 1)}

    def _run(self) -> None:
        try:
            builder = self.make_builder()
            if builder.library is None:
                raise RuntimeError("the LDraw library wasn't found")
            ids = printable_ids(str(builder.library.root))
            done = _staged(builder) if self.solids else _stems_with(builder.part_dir(self.scale, self.tol), ".json",
                                                                     ".stl")
            if self.fine:               # a solid made for a smaller scale is made again, for every scale
                done -= _remade(builder, FINE_SCALE, [p for p in ids if p in done])
            self._bad = load_failed()
            todo = sorted((p for p in ids if p not in done), key=lambda p: p in self._bad)     # (the sort is stable)
            self.total, self.done = len(ids), len(ids) - len(todo)
            self._begun, self._going = [], 0
            self.at_once = max(1, self.workers()) if self.apart is not None else 1
            parts = _Todo(todo, self.batch if self.apart is None else 1, self.solids and self.apart is not None)
            if self.apart is None:
                self._work(builder, parts, None)
            else:
                self._aparts = [self.apart() for _ in range(self.at_once)]
                threads = [threading.Thread(target=self._work, args=(builder, parts, a), daemon=True)
                           for a in self._aparts]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join()
            self.state = self._ended or ("stopped" if self._stop.is_set() else "done")
        except Exception as e:  # noqa: BLE001 - shown in the window
            self.state, self.error = "failed", f"{type(e).__name__}: {e}"
        finally:
            for a in self._aparts:
                a.close()
            self._aparts = []
            if self.state != "stopped":
                self._now = []
                if self.on_end:
                    self.on_end(self.state)

    def _end(self, state: str, error: str) -> None:
        """End the run (the first reason is the one that counts)."""
        with self._tally:
            if not self._ended and not self._stop.is_set():
                self._ended, self.error = state, error
        self._over.set()

    def _work(self, builder: PartBuilder, parts: _Todo, apart: Apart | None) -> None:
        """One worker: the next part, until there are none."""
        try:
            min_free = settings_mod.load().prebuild_min_free_gb * 1e9
            while True:
                if apart is not None:
                    self._wait_for_room()
                chunk = parts.next(self._over)
                if not chunk:
                    with self._tally:
                        self._going -= 1            # (those still waiting for room find there is nothing left, too)
                    return
                if shutil.disk_usage(cache_dir()).free < min_free:
                    self._end("low_disk", f"stopped: less than {min_free / 1e9:g} GB of disk left")
                    return
                with self._tally:
                    self._now += chunk
                if not self._one(builder, chunk, apart):
                    return
                with self._tally:
                    self._now = [p for p in self._now if p not in chunk]
                    self._going -= 1
                parts.done(chunk)
        except Exception as e:  # noqa: BLE001 - shown in the window
            self._end("failed", f"{type(e).__name__}: {e}")

    def _wait_for_room(self) -> None:
        """Wait until there is room for a part beside those being built (one is always built): memory for it, and
        somebody at the computer keeps most of it for themselves."""
        while not self._over.is_set():
            with self._tally:
                now = time.monotonic()
                self._begun = [t for t in self._begun if now - t < YOUNG_S]
                if not self._going or (self._going < most_now(self.at_once) and room_for_one_more(len(self._begun))):
                    self._begun.append(now)
                    self._going += 1
                    return
            self._over.wait(1.0)

    def _one(self, builder: PartBuilder, chunk: list[str], apart: Apart | None) -> bool:
        """Build a batch and count it; False when the run is to end."""
        try:
            results = self._build(builder, chunk, apart)
            if results is None:                     # stopped: the part is left for the next run
                return False
            self._broken = 0
        except Exception as e:  # noqa: BLE001 - one batch's trouble is its parts' failure, not the run's
            why = f"{type(e).__name__}: {e}"
            with self._tally:
                self._broken += 1
                broken = self._broken
            if broken >= BROKEN_BATCHES * self.at_once:     # every batch failing: something is wrong with them all
                self._end("failed", why)
                return False
            results = [PartResult(pid=p, status="failed", error=why) for p in chunk]
        with self._tally:
            for r in results:
                if r.status == "ok":
                    self.done += 1
                    self._built += 1
                else:
                    self.failed.append({"part": r.pid, "why": r.error or r.status})
            now = (self._bad | {r.pid for r in results if r.status != "ok"}) - {r.pid for r in results if r.status == "ok"}
            if now != self._bad:
                self._bad = now
                save_failed(now)
        return True

    def _build(self, builder: PartBuilder, chunk: list[str], apart: Apart | None) -> list[PartResult] | None:
        """A batch, built when no set's build is going; None when the run is to end before it was."""
        while True:
            with self.turn.background(self._over) as mine:
                if not mine:
                    return None
                if apart is None:
                    return make(builder, chunk, self.scale, self.tol, self.solids, self.fine)
                try:
                    return apart(chunk, self.scale, self.tol, self.solids, self._give_way, self.fine)
                except Cutoff:
                    continue
