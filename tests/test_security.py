"""The window's defences: who it answers, what its pages may be framed in, and files made to hurt."""

from __future__ import annotations

import zipfile

import pytest
from fastapi.testclient import TestClient

from cxscale.app.server import create_app
from cxscale.minifigure import custom

OWN = {"X-CXscale": "1"}


@pytest.mark.parametrize("host", ["evil.example", "testserver.evil.example", "127.0.0.1.evil.example"])
def test_only_this_computers_names_are_answered(host):
    c = TestClient(create_app(), base_url=f"http://{host}")
    assert c.get("/api/state").status_code == 403
    assert c.post("/api/shutdown", headers=OWN).status_code == 403


def test_the_tests_own_name_is_not_one_the_app_ships_with():
    import importlib.util

    spec = importlib.util.find_spec("cxscale.app")
    fresh = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fresh)
    assert fresh.HOSTS == {"127.0.0.1", "localhost"}


def test_another_site_cannot_change_anything():
    c = TestClient(create_app(), base_url="http://127.0.0.1:8321")
    assert c.post("/api/shutdown", headers={"Origin": "https://evil.example"}).status_code == 403
    preflight = c.options("/api/shutdown", headers={"Origin": "https://evil.example",
                                                    "Access-Control-Request-Method": "POST",
                                                    "Access-Control-Request-Headers": "x-cxscale"})
    assert preflight.status_code == 403
    assert "access-control-allow-origin" not in preflight.headers


def test_no_page_may_be_framed():
    c = TestClient(create_app(), base_url="http://127.0.0.1:8321")
    for path in ("/", "/minifigure", "/api/state"):
        r = c.get(path)
        assert r.headers["x-frame-options"] == "DENY", path
        assert "frame-ancestors 'none'" in r.headers["content-security-policy"], path
        assert r.headers["x-content-type-options"] == "nosniff", path


def test_a_3mf_that_unpacks_to_too_much_is_not_opened(tmp_path, monkeypatch):
    monkeypatch.setattr(custom, "MAX_3MF_BYTES", 1024 * 1024)
    bomb = tmp_path / "hat.3mf"
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("3D/3dmodel.model", b" " * (8 * 1024 * 1024))
    assert bomb.stat().st_size < 100_000
    with pytest.raises(ValueError, match="unpacks to far more"):
        custom.load(bomb)
