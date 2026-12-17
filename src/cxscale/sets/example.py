"""The example set: a 1974 Porsche 911 Turbo, built (LDraw's Official Model Repository, modelled by Magnus Forsberg,
CC BY 2.0). Shipped with CXscale so a first build, and the tour, need no API key and no file to find: 68 different
parts, 168 pieces and 70 building steps. The same file is ``examples/75895-1.mpd`` in the repository."""

from __future__ import annotations

from pathlib import Path

from cxscale.core.paths import DATA
from cxscale.sets import importers, store
from cxscale.sets.model import SetDef

EXAMPLE_ID = "75895-1"
EXAMPLE_NAME = "1974 Porsche 911 Turbo"
EXAMPLE_FILE = DATA / "examples" / f"{EXAMPLE_ID}.mpd"


def example_file() -> Path:
    """The example's model file (shipped with CXscale)."""
    if not EXAMPLE_FILE.is_file():
        raise FileNotFoundError(f"the example set's model is missing from this copy of CXscale: {EXAMPLE_FILE}")
    return EXAMPLE_FILE


def has_example() -> bool:
    return any(s.id == EXAMPLE_ID for s in store.list_sets())


def add_example(replace: bool = False) -> tuple[SetDef, importers.ImportReport, bool]:
    """Add the example set, unless it is there already (then it is left as it is, with whatever you changed in it,
    unless ``replace``). Returns the set, what the import noted, and whether it was added just now."""
    if not replace:
        for s in store.list_sets():
            if s.id == EXAMPLE_ID:
                return s, importers.ImportReport(), False
    report = importers.ImportReport()
    text = example_file().read_text(encoding="utf-8", errors="replace")
    s = importers.from_text(text, EXAMPLE_ID, EXAMPLE_NAME, EXAMPLE_FILE.name, report)
    store.save(s)
    return s, report, True
