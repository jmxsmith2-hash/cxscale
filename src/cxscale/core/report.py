"""What CXscale found on this computer, for a problem report: ``cxscale doctor`` and the window's **Copy the
details** both give it.

The facts are the ones that help find a problem (CXscale's version, Python, the system, where LDraw and Blender are,
the printer's bed) and nothing personal: a path in the home folder is written with ``~`` instead of the home folder,
since it would show the account's name in a public report.
"""

from __future__ import annotations

import platform
from pathlib import Path
from typing import Any

from cxscale import __version__
from cxscale.core import settings as settings_mod
from cxscale.core.paths import home


def tidy(path: Path | str | None) -> str | None:
    """``path`` as text, with the home folder written ``~``; None stays None."""
    if path is None:
        return None
    text = str(path)
    mine = str(Path.home())
    if mine and mine not in ("/", "\\") and (text == mine or text.startswith(mine.rstrip("/\\") + ("\\" if "\\" in mine else "/"))):
        return "~" + text[len(mine.rstrip("/\\")):]
    return text


def facts(st: settings_mod.Settings | None = None) -> dict[str, Any]:
    """What ``cxscale doctor --json`` prints: ldraw and blender are None where they aren't found."""
    st = st or settings_mod.load()
    ld, bl = settings_mod.ldraw_dir(st), settings_mod.blender_path(st)
    return {"version": __version__, "python": platform.python_version(),
            "system": f"{platform.system()} {platform.release()} ({platform.machine()})",
            "home": tidy(home()), "ldraw": tidy(ld) if ld else None, "blender": tidy(bl) if bl else None,
            "bed_mm": list(st.bed_mm)}
