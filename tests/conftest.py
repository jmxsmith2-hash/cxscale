import shutil
from collections import namedtuple

import pytest

_Usage = namedtuple("_Usage", "total used free")

SMOKE_SCALE = 4.0       # the scale a smoke case is built at, where the test has scales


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
