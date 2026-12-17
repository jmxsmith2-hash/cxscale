"""The pre-build's parts built in a process of their own, at a low priority, that can be cut off at any moment.

Built in the window's own process, a part's pure-Python steps held Python's one lock for as long as they took: the
window froze, and a set's build waited for the part to finish (minutes, for the biggest parts). Here the part is
built by a process that shares nothing with the window, and is ended (with its Blender) as soon as a build is asked
for; the part is built again afterwards. Solids are put in the cache whole (``build._whole``), so nothing is left
half done.
"""

from __future__ import annotations

import multiprocessing as mp
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable
from multiprocessing.connection import Connection
from typing import Any

from cxscale.core.tolerance import Tolerance
from cxscale.library.build import PartBuilder, PartResult
from cxscale.library.remesh import NO_WINDOW

PART_S = 1200.0        # a part that takes longer than this is given up: it is reported, like any that can't be built
POLL_S = 0.2           # how often it looks whether it has to give way
BELOW_NORMAL = 0x4000  # Windows' priority class (inherited by the Blender it starts)


class Cutoff(Exception):
    """The part was cut off, to be built again later."""


def _quietly() -> None:
    """This process at a low priority, in a group of its own (so ending it ends its Blender)."""
    try:
        if sys.platform == "win32":
            import ctypes

            k = ctypes.windll.kernel32
            k.GetCurrentProcess.restype = ctypes.c_void_p
            k.SetPriorityClass(ctypes.c_void_p(k.GetCurrentProcess()), BELOW_NORMAL)
        else:
            os.setsid()
            os.nice(10)
    except OSError:
        pass


def _start(serve: Callable[[Connection], None], conn: Connection, tmp: str) -> None:
    """The process: its temporary files in ``tmp``, which is deleted once it has been ended."""
    tempfile.tempdir = tmp
    _quietly()
    serve(conn)


def _serve(conn: Connection) -> None:
    """Builds what it is sent until it is ended or the window goes away."""
    os.environ["CXSCALE_WORKERS"] = "1"
    builder: PartBuilder | None = None
    while True:
        try:
            pids, scale, tol, solids, fine = conn.recv()
        except (EOFError, OSError):
            return
        try:
            # (here, not at the top: prebuild imports this module)
            from cxscale.library.prebuild import make

            builder = builder or PartBuilder()
            conn.send(("done", make(builder, pids, scale, tol, solids, fine, share=True)))
        except Exception as e:  # noqa: BLE001 - sent back: that part's trouble, reported in the window
            conn.send(("failed", f"{type(e).__name__}: {e}"))


class Apart:
    """Builds batches of parts in the other process. Call it from one thread; ``close`` from any."""

    def __init__(self, serve: Callable[[Connection], None] = _serve, part_s: float = PART_S):
        self._serve = serve
        self._part_s = part_s
        self._proc: Any = None
        self._conn: Any = None
        self._tmp = ""
        self._guard = threading.Lock()

    def __call__(self, pids: list[str], scale: float, tol: Tolerance, solids: bool,
                 give_way: Callable[[], bool], fine: bool = False) -> list[PartResult]:
        """The batch, built; ``Cutoff`` as soon as ``give_way`` says so."""
        conn = self._open()
        waited = 0.0
        try:
            conn.send((pids, scale, tol, solids, fine))
            while not conn.poll(POLL_S):
                waited += POLL_S
                if give_way():
                    self.close()
                    raise Cutoff
                if waited > self._part_s * len(pids):
                    self.close()
                    raise TimeoutError(f"it took over {self._part_s / 60:g} minutes")
            state, what = conn.recv()
        except (EOFError, OSError) as e:
            self.close()
            if isinstance(e, TimeoutError):
                raise
            if give_way():
                raise Cutoff from None
            raise RuntimeError("the process building it died") from None
        if state == "failed":
            raise RuntimeError(what)
        return list(what)

    def _open(self) -> Any:
        with self._guard:
            if self._conn is None or self._proc is None or not self._proc.is_alive():
                ctx = mp.get_context("spawn")
                self._conn, theirs = ctx.Pipe()
                if not self._tmp:
                    self._tmp = tempfile.mkdtemp(prefix="cxscale-prebuild-")
                self._proc = ctx.Process(target=_start, args=(self._serve, theirs, self._tmp), daemon=True,
                                         name="cxscale-prebuild")
                self._proc.start()
                theirs.close()
            return self._conn

    def close(self) -> None:
        """End the process and any Blender it started."""
        with self._guard:
            proc, conn, tmp = self._proc, self._conn, self._tmp
            self._proc, self._conn, self._tmp = None, None, ""
        if proc is not None and proc.is_alive():
            if sys.platform == "win32":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, check=False,
                               creationflags=NO_WINDOW)
            else:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except OSError:
                    proc.kill()
            proc.join(5)
        if conn is not None:
            conn.close()
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


GB_EACH = 2.0          # memory for each part built at once: a process of a few hundred MB and its Blender
GB_SPARE = 3.0         # with less than this free no further part is begun beside the others
GB_YOUNG = 1.0         # and this much more for each begun in the last YOUNG_S: its memory isn't taken yet
YOUNG_S = 10.0
MOST = 16
AWAY_S = 120.0         # no key pressed or mouse moved for this long: nobody is at the computer


def free_gb() -> float:
    """Memory not in use (a lot, where that can't be told)."""
    return _memory_gb()[1]


def total_gb() -> float:
    """The computer's memory (a lot, where that can't be told)."""
    return _memory_gb()[0]


def room_for_one_more(young: int, gb: float | None = None) -> bool:
    """Is there memory to begin a part beside the others, ``young`` of which were begun just now?"""
    return (free_gb() if gb is None else gb) >= GB_SPARE + GB_YOUNG * young


def _memory_gb() -> tuple[float, float]:
    """(all, not in use)."""
    try:
        if sys.platform == "win32":
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                    (n, ctypes.c_ulonglong) for n in ("total", "free", "page_total", "page_free", "virtual_total",
                                                      "virtual_free", "extended")]

            st = Status()
            st.length = ctypes.sizeof(Status)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
                return 1e3, 1e3
            return float(st.total) / 1e9, float(st.free) / 1e9
        page = os.sysconf("SC_PAGE_SIZE") / 1e9
        return os.sysconf("SC_PHYS_PAGES") * page, os.sysconf("SC_AVPHYS_PAGES") * page
    except (OSError, ValueError, AttributeError):
        return 1e3, 1e3


def somebody_here() -> bool:
    """Is somebody at the computer (a key or the mouse in the last ``AWAY_S``)? False where that can't be told."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        class Last(ctypes.Structure):
            _fields_ = [("size", ctypes.c_uint), ("tick", ctypes.c_uint)]

        last = Last(ctypes.sizeof(Last))
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(last)):
            return False
        return ((ctypes.windll.kernel32.GetTickCount() - last.tick) & 0xFFFFFFFF) / 1000 < AWAY_S
    except (OSError, AttributeError):
        return False


def most_now(workers: int, cpus: int | None = None) -> int:
    """How many of the ``workers`` may build just now: all of them, or a quarter of the computer's threads' worth while
    somebody is at it. Even at a low priority, 15 parts at once made folders and windows open 2 to 3 times slower."""
    if os.environ.get("CXSCALE_PREBUILD", "").strip().isdigit() or not somebody_here():
        return workers
    return max(1, min(workers, (cpus or os.cpu_count() or 1) // 4))


def at_once(cpus: int | None = None, gb: float | None = None) -> int:
    """How many parts to build side by side on this computer: three quarters of its threads, and no more than its memory is
    good for (``CXSCALE_PREBUILD`` sets it). How many run at any moment goes by the memory free then, too
    (``room_for_one_more``): counted once at the start, a computer busy just then kept to a few parts for hours."""
    # (on 22 threads, 208 parts from all over the library: 2.7 s a part with 11 at once, 2.3 with 16; one alone, 9.6)
    env = os.environ.get("CXSCALE_PREBUILD", "").strip()
    if env.isdigit() and int(env) > 0:
        return int(env)
    cpus = cpus or os.cpu_count() or 1
    gb = total_gb() if gb is None else gb
    return max(1, min(MOST, cpus * 3 // 4, int((gb - GB_SPARE) / GB_EACH)))
