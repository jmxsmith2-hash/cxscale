"""Cutting parts side by side: the clearance cut of each part in a process of its own.

The cut (``PartBuilder._cut``) is pure Python and numpy, one part after another, so on its own it uses one core. A
pool of worker processes cuts several parts at once. Each worker makes its own ``PartBuilder`` once, from the
parent's settings, LDraw folder and overrides (nothing big is sent to it), then cuts the parts it is given: the
solid comes from the cache, and the finished part goes back into it, exactly as when it is cut in-process.

The pool is kept between builds (starting one costs a second or two a worker), and made again only when what its
workers were made from changes. ``CXSCALE_WORKERS`` sets how many workers there are; ``1`` cuts in-process.
"""

from __future__ import annotations

import atexit
import multiprocessing as mp
import os
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ProcessPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from cxscale.library.build import PartBuilder, PartResult

MAX_WORKERS = 8      # past this the cut is limited by the disk and memory, not the cores
MIN_PARTS = 3        # fewer parts than this are cut in-process: starting workers would cost more than it saves

IDLE_S = 300.0       # a pool with nothing to do for this long is stopped (its workers hold a few hundred MB)

_worker: PartBuilder | None = None
_pool: ProcessPoolExecutor | None = None
_pool_key: Any = None
_lock = threading.Lock()
_pending = 0                     # work sent and not yet done
_last_used = 0.0
_reaper: threading.Thread | None = None


def workers(n_parts: int, cpus: int | None = None) -> int:
    """How many parts to cut at once (1: in-process). Not fewer for fewer parts: the pool is kept between builds,
    and one of another size would be started again."""
    if n_parts < 2:
        return 1
    env = os.environ.get("CXSCALE_WORKERS", "").strip()
    if env:
        try:
            return max(1, int(env))
        except ValueError:
            pass
    if n_parts < MIN_PARTS:
        return 1
    cpus = cpus or os.cpu_count() or 1
    return max(1, min(MAX_WORKERS, cpus))


def _recipe(builder: PartBuilder) -> dict[str, Any]:
    """What a worker needs to make the same builder: small, and picklable."""
    lib = builder.library
    return {"settings": builder.settings.model_dump(mode="json"), "root": str(lib.root) if lib else None,
            "hires": builder.hires, "closed": builder.closed, "overrides": builder.overrides,
            "home": os.environ.get("CXSCALE_HOME")}


def _no_remesh(*_a: Any) -> None:
    raise RuntimeError("a cut worker does not remesh")


def one_thread() -> Any:
    """Keep numpy's maths library (OpenBLAS) to one thread in this process. Each worker already has a core of its
    own: left to itself, OpenBLAS starts a thread for every core in every worker, and they fight over the cores
    (preparing the parts took twice as long). The sums are the same, only not split up. ``None`` when
    threadpoolctl is not there."""
    try:
        import scipy.linalg  # noqa: F401  (its own copy of OpenBLAS, loaded now so that it is limited too)
        from threadpoolctl import threadpool_limits
    except ImportError:
        return None
    return threadpool_limits(limits=1, user_api="blas")


_limits: Any = None              # kept for the worker's life: dropped, the limit would be lifted


def _start(recipe: dict[str, Any]) -> None:
    """The pool's initializer: this worker's builder."""
    global _worker, _limits
    _limits = one_thread()
    from cxscale.core.settings import Settings
    from cxscale.library.build import PartBuilder
    from cxscale.library.ldraw import Library

    if recipe["home"] is not None:       # the cache this build uses (spawn copies the environment, forkserver not)
        os.environ["CXSCALE_HOME"] = recipe["home"]
    root = recipe["root"]
    _worker = PartBuilder(settings=Settings.model_validate(recipe["settings"]),
                          library=Library(root, hires=recipe["hires"]) if root else None, remesher=_no_remesh,
                          overrides=recipe["overrides"], hires=recipe["hires"], closed=recipe["closed"])
    if root is None:
        _worker.library = None


def _cut_one(pid: str, scale: float, tol: Any, joints: Any) -> PartResult:
    assert _worker is not None, "the pool's initializer did not run"
    return _worker._cut(pid, scale, tol, joints)


def _stage_one(pid: str, scale: float, raw: str) -> dict:
    assert _worker is not None, "the pool's initializer did not run"
    return _worker._stage(pid, scale, Path(raw))


def _finish_one(pid: str, out: str, voxel: float, scale: float, tol: Any, joints: Any,
                cut: bool) -> PartResult | None:
    """A part's solid finished from Blender's output, then (with ``cut``) the part cut from it."""
    assert _worker is not None, "the pool's initializer did not run"
    failed = _worker._finish(pid, Path(out), voxel, scale)
    if failed is not None or not cut:
        return failed
    return _worker._cut(pid, scale, tol, joints)


def _key(recipe: dict[str, Any], n: int) -> str:
    import json

    return json.dumps([recipe, n], sort_keys=True, default=str)


def pool(builder: PartBuilder, n: int) -> ProcessPoolExecutor:
    """A pool of ``n`` workers made for this builder: the one from the last build when nothing changed."""
    global _pool, _pool_key
    recipe = _recipe(builder)
    key = _key(recipe, n)
    with _lock:
        if _pool is not None and _pool_key == key and not getattr(_pool, "_broken", False):
            return _pool       # (a pool whose worker died is made again)
        if _pool is not None:
            _pool.shutdown(wait=False, cancel_futures=True)
        # spawn everywhere: what Windows does anyway, and safe from the window's server threads (fork is not)
        _pool = ProcessPoolExecutor(max_workers=n, mp_context=mp.get_context("spawn"), initializer=_start,
                                    initargs=(recipe,))
        _pool_key = key
        _start_reaper()
        return _pool


def _sent(fut: Future) -> Future:
    """Count work in and out, for ``_reap``."""
    global _pending, _last_used

    def finished(_f: Future) -> None:
        global _pending, _last_used
        with _lock:
            _pending -= 1
            _last_used = time.monotonic()

    with _lock:
        _pending += 1
        _last_used = time.monotonic()
    fut.add_done_callback(finished)
    return fut


@contextmanager
def held() -> Iterator[None]:
    """Keep the pool for as long as a build uses it, even while all its parts are in Blender for longer than
    ``IDLE_S`` (one slow group can take minutes: stopped then, the build would go on one part at a time)."""
    global _pending, _last_used
    with _lock:
        _pending += 1
        _last_used = time.monotonic()
    try:
        yield
    finally:
        with _lock:
            _pending -= 1
            _last_used = time.monotonic()


def _start_reaper() -> None:
    global _reaper
    if _reaper is None or not _reaper.is_alive():
        _reaper = threading.Thread(target=_reap, daemon=True, name="cutpool-reaper")
        _reaper.start()


def _reap() -> None:
    """Stop the pool once it has had nothing to do for ``IDLE_S``; the next build starts another."""
    while True:
        time.sleep(min(1.0, IDLE_S / 4))
        with _lock:
            if _pool is None:
                return
            idle = _pending <= 0 and time.monotonic() - _last_used > IDLE_S
        if idle:
            close()
            return


def submit(executor: ProcessPoolExecutor, pid: str, scale: float, tol: Any, joints: Any) -> Future:
    return _sent(executor.submit(_cut_one, pid, scale, tol, joints))


def stage(executor: ProcessPoolExecutor, pid: str, scale: float, raw: Path) -> Future:
    """``PartBuilder._stage`` in a worker."""
    return _sent(executor.submit(_stage_one, pid, scale, str(raw)))


def finish(executor: ProcessPoolExecutor, pid: str, out: Path, voxel: float, scale: float, tol: Any, joints: Any,
           cut: bool = True) -> Future:
    """``PartBuilder._finish`` in a worker, and the cut after it."""
    return _sent(executor.submit(_finish_one, pid, str(out), voxel, scale, tol, joints, cut))


def _with_library(fn: Callable[..., Any], *args: Any) -> Any:
    assert _worker is not None, "the pool's initializer did not run"
    return fn(*args, _worker.library)


def call(executor: ProcessPoolExecutor, fn: Callable[..., Any], *args: Any) -> Future:
    """``fn(*args, library)`` in a worker, with the worker's LDraw library last (``fn`` must be importable)."""
    return _sent(executor.submit(_with_library, fn, *args))


def _with_builder(fn: Callable[..., Any], *args: Any) -> Any:
    assert _worker is not None, "the pool's initializer did not run"
    return fn(*args, _worker)


def build_call(executor: ProcessPoolExecutor, fn: Callable[..., Any], *args: Any) -> Future:
    """``fn(*args, builder)`` in a worker, with the worker's ``PartBuilder`` last (``fn`` must be importable)."""
    return _sent(executor.submit(_with_builder, fn, *args))


def run(executor: ProcessPoolExecutor, fn: Callable[..., Any], *args: Any) -> Future:
    """``fn(*args)`` in a worker (``fn`` must be importable)."""
    return _sent(executor.submit(fn, *args))


def close() -> None:
    """Stop the workers (when the app quits, when they were idle a while, or a worker died and the pool broke)."""
    global _pool, _pool_key, _pending
    with _lock:
        if _pool is not None:
            procs = list((getattr(_pool, "_processes", None) or {}).values())
            _pool.shutdown(wait=False, cancel_futures=True)
            for proc in procs:         # a part half cut is not waited for: its file is written only when done
                if proc.is_alive():
                    proc.terminate()
        _pool, _pool_key = None, None
        _pending = 0


atexit.register(close)
