import shutil
from collections import namedtuple

import pytest

from cxscale.app import HOSTS

HOSTS.add("testserver")          # FastAPI's TestClient calls the app by this name

_Usage = namedtuple("_Usage", "total used free")

SMOKE_SCALE = 4.0       # the scale a smoke case is built at, where the test has scales

# The test files that take longest, the longest first (the real ones for ``-m real``, where a set's minifigure
# takes minutes): they start first, so with ``-n auto`` the quick tests fill in around them and no worker is left
# with a slow one at the end (the whole run then takes about as long as the slowest file, not that plus everything
# queued behind it).
SLOW_FIRST = ("test_real", "test_real_fits", "test_window_pages", "test_split", "test_fit_test", "test_prebuild",
              "test_cutpool", "test_smooth", "test_pins", "test_winding", "test_fast_rebuild", "test_paint_speed",
              "test_outputs", "test_joints", "test_emblem", "test_knob", "test_fine_voxel", "test_press_fit")


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items):
    """A test marked ``smoke`` stays a smoke test in one case only: the first at ``SMOKE_SCALE`` (or simply the
    first, when it has no such scale), so ``pytest -m "real and smoke"`` builds each part once and is quick."""
    kept: dict[tuple, object] = {}
    marked = [i for i in items if any(m.name == "smoke" for m in i.iter_markers())]
    for item in marked:
        key = (item.path, getattr(item, "originalname", item.name))
        scale = getattr(item, "callspec", None) and item.callspec.params.get("scale")
        if key not in kept or (scale == SMOKE_SCALE and kept[key][1] != SMOKE_SCALE):
            kept[key] = (item, scale)
    chosen = {id(item) for item, _ in kept.values()}
    for item in marked:
        if id(item) not in chosen:
            item.own_markers = [m for m in item.own_markers if m.name != "smoke"]
    rank = {name: k for k, name in enumerate(SLOW_FIRST)}
    items.sort(key=lambda i: rank.get(i.path.stem, len(SLOW_FIRST)))     # (a stable sort: same order otherwise)


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch, request):
    """Every test gets an empty CXscale folder of its own, and never the real LDraw or Blender.

    A ``real`` test keeps ``LDRAW_DIR`` and ``BLENDER``: that is how CI (and you) point it at them.
    """
    monkeypatch.setenv("CXSCALE_HOME", str(tmp_path / "home"))
    # a built-in set to test with (CXscale ships none): a half-identified excavator, 42233-6
    from pathlib import Path

    from cxscale.sets import store
    monkeypatch.setattr(store, "BUILTIN", Path(__file__).parent / "data" / "sets")
    monkeypatch.delenv("REBRICKABLE_API_KEY", raising=False)
    if request.node.get_closest_marker("real") is None:
        monkeypatch.delenv("LDRAW_DIR", raising=False)
        monkeypatch.delenv("BLENDER", raising=False)
        monkeypatch.setenv("CXSCALE_WORKERS", "1")      # cut in-process: tests/test_cutpool.py tries the pool
        # nor an LDraw or Blender installed where CXscale looks by itself (/usr/share/ldraw, /usr/bin/blender ...)
        from cxscale.core import settings as settings_mod
        monkeypatch.setattr(settings_mod, "LDRAW_GUESSES", [])
        monkeypatch.setattr(settings_mod, "BLENDER_GUESSES", [])
    # the pre-build stops under 20 GB free; a CI runner's small disk mustn't decide a test (one test sets its own)
    monkeypatch.setattr(shutil, "disk_usage", lambda _p: _Usage(1e12, 0, 1e12))
