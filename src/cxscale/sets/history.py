"""The builds a set already has: one line each from its folders' ``manifest.json``, and a rough estimate of what
a build at another scale would take, worked out from them.

A build's folder is ``builds/<set>/<scale>-<clearance>[-draft]`` (``buildinfo.out_folder``); its ``manifest.json`` is the
``SetBuild`` the build returned. Nothing here builds anything or changes a folder.
"""

from __future__ import annotations

import math
import os
import re
import sys
from pathlib import Path

from pydantic import BaseModel

from cxscale.core.paths import builds_dir
from cxscale.sets.buildinfo import SetBuild
from cxscale.sets.model import SET_ID

FOLDER = re.compile(r"^[0-9.]+x-[a-z]+(-draft)?$")      # "3x-normal", "3.24x-tight-draft"


class PastBuild(BaseModel):
    """One build of a set, as the list of its builds shows it."""
    folder: str                 # its folder's name under the set's builds folder
    scale: float
    scale_label: str
    clearance: str
    clearance_mm: float
    draft: bool = False
    built_at: float             # when it was last written (seconds since 1970, the manifest's time)
    parts: int                  # parts built
    parts_total: int            # parts in the build, built or not
    failed: int                 # parts that could not be built
    pieces: int
    filament_g: float
    hours: float
    plates: int


def _folder(set_id: str) -> Path | None:
    return builds_dir() / set_id if SET_ID.match(set_id) else None


def _read(manifest: Path) -> SetBuild | None:
    try:
        return SetBuild.model_validate_json(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def past_builds(set_id: str) -> list[PastBuild]:
    """Every build of the set that left a readable manifest, the newest first."""
    root = _folder(set_id)
    if root is None or not root.is_dir():
        return []
    found = []
    for manifest in root.glob("*/manifest.json"):
        if not FOLDER.match(manifest.parent.name):
            continue
        b = _read(manifest)
        if b is None:
            continue
        ok = [p for p in b.parts if p.status == "ok"]
        found.append(PastBuild(
            folder=manifest.parent.name, scale=b.scale, scale_label=b.scale_label, clearance=b.clearance,
            clearance_mm=b.clearance_mm, draft=b.draft, built_at=manifest.stat().st_mtime,
            parts=len(ok), parts_total=len(b.parts), failed=len(b.parts) - len(ok),
            pieces=int(b.totals.get("pieces", sum(p.qty for p in ok))),
            filament_g=float(b.totals.get("filament_g", 0.0)), hours=float(b.totals.get("hours", 0.0)),
            plates=len(b.plates)))
    return sorted(found, key=lambda p: (-p.built_at, p.folder))


def built_count(set_id: str) -> int:
    """How many builds the set has, without reading them (for the list of sets)."""
    root = _folder(set_id)
    if root is None or not root.is_dir():
        return 0
    return sum(1 for m in root.glob("*/manifest.json") if FOLDER.match(m.parent.name))


def past_build(set_id: str, folder: str) -> SetBuild | None:
    """The whole report of one of the set's builds, or None when there is no such build."""
    root = _folder(set_id)
    if root is None or not FOLDER.match(folder):
        return None
    return _read(root / folder / "manifest.json")


class Estimate(BaseModel):
    """What a build at ``scale`` would take, worked out from the builds the set already has: the nearest one
    (``from_folder``), and a second at another scale when there is one (``also_from``)."""
    scale: float
    filament_g: float
    hours: float
    from_folder: str
    from_scale_label: str
    exact: bool                 # a build at this very scale: its own numbers, not scaled
    also_from: str = ""         # the second build the growth with the scale was measured between ("": one build)
    power_g: float = 3.0        # filament grows as scale ** power_g ...
    power_h: float = 3.0        # ... and time as scale ** power_h


POWER = (1.5, 3.0)              # a measured growth is kept within these: walls grow as the square, infill as the cube


def _power(a: float, b: float, sa: float, sb: float) -> float:
    if a <= 0 or b <= 0 or sa == sb:
        return 3.0
    return min(max(math.log(b / a) / math.log(sb / sa), POWER[0]), POWER[1])


def estimate(set_id: str, scale: float, draft: bool | None = None) -> Estimate | None:
    """Grams and hours at ``scale``, from the set's builds. A build at that very scale gives its own numbers. Else,
    with builds at two other scales, how filament and time grow between them is measured (the two either side of
    ``scale``, or the two nearest), and the nearer one is scaled by that; with one scale only, by its cube. A
    build of the same quality (draft or not) is preferred at each scale, then the newest; the clearance changes
    the numbers by a hair. None when the set has no build with every part made."""
    builds = [b for b in past_builds(set_id) if b.failed == 0 and b.parts and b.filament_g > 0]
    if not builds:
        return None
    best: dict[float, PastBuild] = {}
    for b in sorted(builds, key=lambda b: (draft is not None and b.draft != draft, -b.built_at)):
        best.setdefault(b.scale, b)
    if scale in best:
        b = best[scale]
        return Estimate(scale=scale, filament_g=b.filament_g, hours=b.hours, from_folder=b.folder,
                        from_scale_label=b.scale_label, exact=True)
    near = sorted(best, key=lambda s: (abs(s - scale) / max(s, scale), s))
    below, above = [s for s in best if s < scale], [s for s in best if s > scale]
    pair = (max(below), min(above)) if below and above else tuple(near[:2]) if len(near) > 1 else None
    first = best[near[0]]
    if pair is None:
        pg = ph = 3.0
        second = ""
    else:
        lo, hi = best[pair[0]], best[pair[1]]
        pg, ph = _power(lo.filament_g, hi.filament_g, lo.scale, hi.scale), _power(lo.hours, hi.hours, lo.scale, hi.scale)
        first = min((lo, hi), key=lambda b: (abs(b.scale - scale) / max(b.scale, scale), b.scale))
        second = (hi if first is lo else lo).folder
    f = scale / first.scale
    return Estimate(scale=scale, filament_g=round(first.filament_g * f ** pg, 1), hours=round(first.hours * f ** ph, 1),
                    from_folder=first.folder, from_scale_label=first.scale_label, exact=False, also_from=second,
                    power_g=round(pg, 2), power_h=round(ph, 2))

def size_on_disk(path: Path | str) -> int:
    """Bytes in the files under ``path`` (0 when it isn't there); links are not followed or counted.

    From the folders' listings (``os.scandir``): on Windows a listing already holds each file's size, so a build of
    thousands of files is measured without asking the disk about each one (``rglob`` and ``stat`` did, three times
    a file), which made a set's list of builds and the storage page slow to open."""
    total = 0
    try:
        with os.scandir(path) as entries:
            for e in entries:
                try:
                    if e.is_symlink():
                        continue
                    if e.is_dir():
                        total += size_on_disk(e.path)
                    elif e.is_file():
                        total += e.stat().st_size
                except OSError:
                    continue
    except OSError:
        return 0
    return total


def build_folders(set_id: str) -> list[Path]:
    """The set's build folders, built or half built (any folder named like a build), sorted by name."""
    root = _folder(set_id)
    if root is None or not root.is_dir():
        return []
    return sorted(p for p in root.iterdir() if p.is_dir() and FOLDER.match(p.name))


def built_sets() -> list[str]:
    """Every set id with a folder of builds, whether the set is still there or not."""
    root = builds_dir()
    if not root.is_dir():
        return []
    return sorted(p.name for p in root.iterdir() if p.is_dir() and SET_ID.match(p.name))


def remove_build(set_id: str, folder: str) -> int:
    """Delete one of the set's build folders; the bytes it freed. What was checked on the progress tracker is kept
    elsewhere and comes back when the build is made again. Raises ``FolderBusy`` when a file in it is open."""
    import shutil

    from cxscale.core.paths import FolderBusy

    root = _folder(set_id)
    if root is None or not FOLDER.match(folder):
        raise ValueError(f"{folder!r} is not a build of {set_id!r}")
    path = root / folder
    if not path.is_dir():
        return 0
    size = size_on_disk(path)
    stuck: list[str] = []

    def note(*args: object) -> None:             # (function, path, error), as onexc and onerror both pass it
        stuck.append(str(args[1]))
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=note)
    else:
        shutil.rmtree(path, onerror=note)
    if stuck:
        raise FolderBusy(f"couldn't delete all of {path}: {Path(stuck[0]).name} is open in another program; "
                         "close it (Bambu Studio, an Explorer window) and try again")
    try:
        root.rmdir()                            # the set's folder, once its last build is gone
    except OSError:
        pass
    return size


class StoredBuild(BaseModel):
    """One build folder on disk, for freeing space."""
    set: str
    build: str
    bytes: int
    draft: bool
    set_deleted: bool           # the set itself is gone: its builds only take space


def stored_builds(known: set[str]) -> list[StoredBuild]:
    """Every build folder of every set (``known``: the ids of the sets there are), the biggest first."""
    rows = [StoredBuild(set=sid, build=p.name, bytes=size_on_disk(p), draft=p.name.endswith("-draft"),
                        set_deleted=sid not in known)
            for sid in built_sets() for p in build_folders(sid)]
    return sorted(rows, key=lambda r: (-r.bytes, r.set, r.build))


STORED = (".3mf", ".png", ".jpg", ".zip", ".npz")      # already compressed: stored in the .zip as they are


def zip_build(set_id: str, folder: str, dest: Path) -> Path:
    """One of the set's builds, its whole folder, as one .zip at ``dest`` (to move it to another computer, or
    send it to someone with a printer). Raises ``ValueError`` when there is no such build."""
    import zipfile

    root = _folder(set_id)
    if root is None or not FOLDER.match(folder) or not (root / folder).is_dir():
        raise ValueError(f"{set_id!r} has no build {folder!r}")
    base = root / folder
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted(base.rglob("*")):
            if path.is_file() and not path.is_symlink():
                kind = zipfile.ZIP_STORED if path.suffix.lower() in STORED else zipfile.ZIP_DEFLATED
                z.write(path, f"{set_id}-{folder}/{path.relative_to(base).as_posix()}", compress_type=kind)
    return dest
