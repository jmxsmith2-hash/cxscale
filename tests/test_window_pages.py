"""The window's pages in a real browser: tests/window/pages.js, with Playwright's Chromium, against a server with a
few sets and builds. Skipped where Node or its Playwright isn't installed (the CI job ``window`` installs them:
``npm install playwright axe-core`` and ``npx playwright install --with-deps chromium``). With axe-core there too,
every page is scanned for accessibility problems."""

import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

import pytest

from cxscale.core import settings as settings_mod
from cxscale.core.paths import builds_dir
from cxscale.core.tolerance import Tolerance
from cxscale.library.build import PartBuilder
from cxscale.sets import history, importers, store
from cxscale.sets.buildinfo import out_folder
from cxscale.sets.run import build_set

from .helpers import PassThroughRemesher, make_library

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = Path(__file__).parent / "window" / "pages.js"


def _playwright() -> str | None:
    node = shutil.which("node")
    if node is None:
        return None
    ok = subprocess.run([node, "-e", "require('playwright')"], cwd=ROOT, capture_output=True)
    return node if ok.returncode == 0 else None


@pytest.fixture
def seeded(tmp_path):
    lib = make_library(tmp_path / "ld")
    st = settings_mod.load()
    st.ldraw_dir = str(lib.root)
    settings_mod.save(st)
    demo = importers.from_text("Part,Color,Quantity\ncube,14,3\ncube,4,2\nnosuch99,1,2\n", "demo", "Demo crane", "d.csv")
    store.save(demo)
    store.save(importers.from_text("Part,Color,Quantity\ncube,1,5\n", "tower", "Tower", "t.csv"))
    builder = PartBuilder(library=lib, remesher=PassThroughRemesher())
    build_set(demo, 2, Tolerance.NORMAL, builder=builder)
    build_set(demo, 3, Tolerance.TIGHT, builder=builder)
    shutil.copytree(out_folder("demo", 2, Tolerance.NORMAL), builds_dir() / "demo" / "2x-normal-draft")
    shutil.copytree(out_folder("demo", 3, Tolerance.TIGHT), builds_dir() / "gone" / "3x-tight")     # a deleted set's


def test_the_windows_pages_work_in_a_browser(seeded, monkeypatch):
    node = _playwright()
    if node is None:
        pytest.skip("needs Node with Playwright (npm install playwright; npx playwright install chromium)")
    import uvicorn

    import cxscale.app.server as server

    def quick_build(s, scale, tol, progress=None, **kw):      # a build that takes a moment, so builds queue up
        for i in range(10):
            if progress:
                progress(i, 10, "cube")
            time.sleep(0.15)
        return history.past_build("demo", "2x-normal")

    monkeypatch.setattr(server, "build_set", quick_build)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    web = uvicorn.Server(uvicorn.Config(server.create_app(), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=web.run, daemon=True)
    thread.start()
    for _ in range(100):
        if web.started:
            break
        time.sleep(0.05)
    try:
        r = subprocess.run([node, str(SCRIPT), f"http://127.0.0.1:{port}"], cwd=ROOT, capture_output=True, text=True,
                           timeout=240)
    finally:
        web.should_exit = True
        thread.join(10)
    assert r.returncode == 0, r.stdout + r.stderr
