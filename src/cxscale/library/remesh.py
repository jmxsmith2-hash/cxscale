"""Repair: voxel-remesh a folder of STLs into watertight solids with Blender running headless.

Exact repair does not close LDraw parts (genuine tessellation T-junctions: dozens of boundary loops
survive both a hand-written T-junction split and ``fill_holes``), so each part is rebuilt as a voxel
solid. The voxel grows with the scale (``voxel_mm_per_scale`` x scale), so a wall keeps about the same
number of samples across it at every scale.
"""

from __future__ import annotations

import atexit
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from cxscale.core.paths import BLENDER_SCRIPT

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0


class RemeshError(RuntimeError):
    pass


_running: set[subprocess.Popen[str]] = set()     # the Blenders running now, so they can be ended if Python is
_lock = threading.Lock()


def stop_all(wait: float = 3.0) -> None:
    """End every Blender this process started: ask nicely, then kill whatever is still there."""
    with _lock:
        procs = list(_running)
    for p in procs:
        if p.poll() is None:
            p.terminate()
    for p in procs:
        try:
            p.wait(wait)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
        with _lock:
            _running.discard(p)


atexit.register(stop_all)


def _run(cmd: list[str], timeout: float) -> tuple[str, str]:
    """Run Blender, keeping its handle in ``_running`` while it lives. Returns its output and errors."""
    # Blender writes UTF-8: read so, not in Windows' own code page (a name in a path could otherwise stop the remesh)
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                          errors="replace", creationflags=NO_WINDOW) as proc:
        with _lock:
            _running.add(proc)
        try:
            return proc.communicate(timeout=timeout)
        except BaseException:           # a timeout or Ctrl+C: don't leave Blender behind
            proc.kill()
            raise
        finally:
            with _lock:
                _running.discard(proc)


MAX_WORKERS = 6        # Blenders at once: each takes up to a few GB for a big part
MIN_PER_WORKER = 2     # a Blender takes a couple of seconds to start, so fewer parts than this each isn't worth it
BLENDER_THREADS = 1    # each Blender on one thread: on several, the voxel remesh comes out a little different each time
CPUS_PER_WORKER = 1    # cores for each Blender: one, as it has one thread


def workers_for(n_files: int, cpus: int | None = None) -> int:
    """How many Blenders to run side by side for ``n_files`` parts on this computer (``CXSCALE_BLENDERS`` sets
    the most)."""
    cpus = cpus or os.cpu_count() or 1
    most = min(MAX_WORKERS, max(1, cpus // CPUS_PER_WORKER))
    env = os.environ.get("CXSCALE_BLENDERS", "").strip()
    if env.isdigit() and int(env) > 0:
        most = int(env)
    return max(1, min(most, n_files // MIN_PER_WORKER))


# A Blender's memory follows the voxels over the part's surface (area / voxel^2), measured at 6x: an adaptive remesh
# took about 0.3 GB a million (32526: 3.2 million, 0.9 GB), one without adaptivity (gears, racks, worms) about 1.5 GB a
# million (32269: 2.6 million, 4.1 GB). A build starts another Blender only while the parts' peaks fit in what was free.
GB_BASE = 0.3              # Blender itself, with a small part
GB_PER_MILLION = 0.3       # an adaptive remesh, a million voxels over the part's surface
GB_PER_MILLION_EXACT = 1.5  # one without adaptivity
RESERVE_GB = 1.0           # left free for the cut workers and the rest of the computer


def peak_gb(area_mm2: float, voxel_mm: float, exact: bool) -> float:
    """About the most memory Blender takes to remesh a part with this surface at this voxel."""
    million = max(area_mm2, 0.0) / max(voxel_mm, 1e-6) ** 2 / 1e6
    return GB_BASE + million * (GB_PER_MILLION_EXACT if exact else GB_PER_MILLION)


RETRY_ACROSS = 2.0     # a big part (coarser than the usual voxel: ``max_voxels_across``) that Blender left cracked, or
                       # could make only without the snap, is made again with this many times the voxels across, and
                       # the better of the two kept (``bl_remesh.py``, ``finer.json``). Measured on 30 random parts at
                       # 2x (2026-12-06): 1400 across for every big part took twice Blender's time and was closer to
                       # LDraw on 6 of 20 (208c01 and 30104 0.22 -> 0.02 mm p99, 65143c01 0.11 -> 0.01) but further
                       # on 4 (47855 0.016 -> 0.12, the snap dropped there instead). The 6 were the ones 700 left
                       # cracked or unsnapped, and 700 did better on every part it made closed and snapped.
RETRY_MOST_GB = 8.0    # ... when that would take no more memory than this, counted as a remesh without adaptivity
                       # (its fallbacks): 51560-f2 at 1400 across took 6.3 GB, 47855 5.1 GB (estimated 7.4 and 4.2)


def retry_voxel(voxel_mm: float, usual_mm: float, area_mm2: float) -> float | None:
    """The finer voxel a big part is made again at when Blender leaves it cracked or unsnapped at ``voxel_mm``
    (``RETRY_ACROSS``), never finer than ``usual_mm``; None for a part at the usual voxel, or one too big for it."""
    if voxel_mm <= usual_mm * 1.01:
        return None
    finer = max(usual_mm, voxel_mm / RETRY_ACROSS)
    return finer if peak_gb(area_mm2, finer, True) <= RETRY_MOST_GB else None


GROUP_MOST = 6        # parts in one Blender run of a stream: a Blender takes from half a second to 2 s to start ...
GROUPS_EACH = 3        # ... and each about this many groups of what is left, so a slow part holds up few


def group_size(n_parts: int, blenders: int) -> int:
    """How many parts go to the next free Blender when a build's parts are fed to Blenders as they are staged, with
    ``n_parts`` not yet sent: fewer as they run out, down to one."""
    if n_parts <= 0:
        return 1
    return max(1, min(GROUP_MOST, -(-n_parts // (max(1, blenders) * GROUPS_EACH))))


def remesh_folder(blender: Path, src: Path, dst: Path, voxel_mm: float, max_tris: int,
                  timeout: float = 3600, workers: int | None = None) -> list[str]:
    """Remesh every ``*.stl`` in ``src`` into ``dst``. Returns the file names that came out.

    The parts are shared between ``workers`` Blenders (by default ``workers_for``) running at once, biggest file
    first to the least loaded, so a set's parts take about a quarter of the time they took one after another."""
    files = sorted(src.glob("*.stl"), key=lambda p: p.stat().st_size, reverse=True)
    n = workers if workers is not None else workers_for(len(files))
    if n <= 1 or len(files) <= 1:
        return _remesh_one(blender, src, dst, voxel_mm, max_tris, timeout)
    groups: list[list[Path]] = [[] for _ in range(n)]
    load = [0] * n
    for f in files:
        i = load.index(min(load))
        groups[i].append(f)
        load[i] += f.stat().st_size
    options = sorted(src.glob("*.json"))      # voxels.json, remesh.json: every Blender reads them
    dirs = []
    for i, g in enumerate(g for g in groups if g):
        d = src / f"_group{i}"
        d.mkdir()
        for f in g:
            f.replace(d / f.name)
            for sub in ("flat", "exact"):      # its straight-sided curves, or its closed solid, if Blender needs them
                extra = src / sub / f.name
                if extra.is_file():
                    (d / sub).mkdir(exist_ok=True)
                    extra.replace(d / sub / f.name)
        for o in options:
            shutil.copyfile(o, d / o.name)
        dirs.append(d)
    made: list[str] = []
    errors: list[BaseException] = []

    def one(d: Path) -> None:
        try:
            made.extend(_remesh_one(blender, d, dst, voxel_mm, max_tris, timeout))
        except BaseException as e:  # noqa: BLE001 - handed to the caller once every Blender has finished
            errors.append(e)

    threads = [threading.Thread(target=one, args=(d,), daemon=True) for d in dirs]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if errors and not made:
        raise errors[0]
    return made          # a group whose Blender failed has no files in dst: those parts are reported as failed


def _remesh_one(blender: Path, src: Path, dst: Path, voxel_mm: float, max_tris: int, timeout: float) -> list[str]:
    # (Blender reads -t before it runs the script, wherever it stands)
    cmd = [str(blender), "-b", "-P", str(BLENDER_SCRIPT), "-t", str(BLENDER_THREADS), "--", str(src), str(dst),
           f"{voxel_mm:g}", str(max_tris)]
    try:
        out, err = _run(cmd, timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise RemeshError(f"could not run Blender: {e}") from e
    if "ALL DONE" not in out:
        raise RemeshError("Blender did not finish:\n" + (out[-1500:] + err[-1500:]).strip())
    return [line.split()[1] for line in out.splitlines() if line.startswith("REMESHED")]
