"""Where CXscale keeps things: one folder, ``~/.cxscale`` (CXSCALE_HOME moves it).

    settings.json    LDraw and Blender locations, your printer's bed, estimate rates
    sets/            your sets, one JSON file each (a file here replaces a built-in set of the same id)
    cache/           parts already built, per scale and clearance
    builds/          what a build wrote: 3MF files, manifest.json
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
DATA = PACKAGE / "data"  # shipped with CXscale: built-in sets, fit overrides
BLENDER_SCRIPT = PACKAGE / "blender" / "bl_remesh.py"


class FolderBusy(RuntimeError):
    """An old build's file is open in another program, so the folder can't be cleared for the new one."""


def clear_folder(folder: Path) -> Path:
    """``folder``, emptied for a new build (and made). On Windows a folder that a program has open (an Explorer
    window, the folder Bambu Studio last opened a file from) can't be removed, only emptied: that is fine, the build
    goes on in it. A file a program holds open can't be deleted at all: that raises ``FolderBusy``, naming it."""
    stuck: list[str] = []
    if folder.exists():
        def note(*args: object) -> None:          # (function, path, error), as onexc and onerror both pass it
            stuck.append(str(args[1]))
        if sys.version_info >= (3, 12):
            shutil.rmtree(folder, onexc=note)
        else:
            shutil.rmtree(folder, onerror=note)
    files = sorted(p for p in stuck if Path(p).is_file())
    if files:
        names = ", ".join(Path(p).name for p in files[:3]) + (f" and {len(files) - 3} more" if len(files) > 3 else "")
        raise FolderBusy(f"couldn't clear the last build in {folder}: {names} is open in another program "
                         f"(Bambu Studio, a slicer or a viewer). Close it there and build again.")
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def home() -> Path:
    """CXscale's folder (made if needed). Read each time, so CXSCALE_HOME set later still counts."""
    path = Path(os.environ.get("CXSCALE_HOME") or Path.home() / ".cxscale")
    path.mkdir(parents=True, exist_ok=True)
    return path


def _sub(name: str) -> Path:
    path = home() / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def sets_dir() -> Path:
    return _sub("sets")


def cache_dir() -> Path:
    return _sub("cache")


def builds_dir() -> Path:
    return _sub("builds")
