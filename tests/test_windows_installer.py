"""The Windows installer's build (packaging/windows): what can be checked off Windows and without the internet."""

import importlib.util
import re
import shutil
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
HERE = REPO / "packaging" / "windows"


@pytest.fixture(scope="module")
def build():
    spec = importlib.util.spec_from_file_location("build_installer", HERE / "build_installer.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["build_installer"] = mod
    spec.loader.exec_module(mod)
    return mod


SHIPPED_PTH = "python313.zip\r\n.\r\n\r\n# Uncomment to run site.main() automatically\r\n#import site\r\n"


def test_the_embedded_python_finds_the_packages_beside_it(build):
    pth = build.pth_with_site(SHIPPED_PTH)
    assert pth.splitlines() == ["python313.zip", ".", "Lib\\site-packages", "import site"]
    assert build.pth_with_site(pth) == pth                     # a second time changes nothing


def test_the_python_and_version_are_read_from_the_files(build, tmp_path):
    (tmp_path / "python313._pth").write_text(SHIPPED_PTH)
    assert build.python_tag(tmp_path) == "3.13"
    assert build.version() == re.search(r'^version = "(.+)"', (REPO / "pyproject.toml").read_text(), re.M).group(1)
    assert build.PYTHON_VERSION.startswith("3.13.")             # the Python the tests run on


def test_every_package_cxscale_needs_is_pinned_to_a_tested_version():
    deps = re.search(r"^dependencies = \[(.*?)^\]", (REPO / "pyproject.toml").read_text(), re.M | re.S).group(1)
    norm = lambda n: re.sub(r"[-_.]+", "-", n).lower()       # noqa: E731
    needed = {norm(m) for m in re.findall(r'^\s*"([A-Za-z0-9_.\-]+)', deps, re.M)}
    pinned = {}
    for line in (HERE / "constraints.txt").read_text().splitlines():
        if line and not line.startswith("#"):
            name, ver = line.split("==")
            pinned[norm(name)] = ver
    assert needed <= set(pinned), needed - set(pinned)
    assert all(re.fullmatch(r"[0-9][0-9A-Za-z.]*", v) for v in pinned.values())


def test_the_bat_runs_the_build_script():
    bat = (REPO / "build-installer.bat").read_text()
    assert "packaging\\windows\\build_installer.py" in bat and "%~dp0" in bat


@pytest.mark.skipif(shutil.which("makensis") is None, reason="needs NSIS's makensis")
def test_the_installer_compiles(build, tmp_path):
    stage = tmp_path / "CXscale"
    (stage / "python").mkdir(parents=True)
    (stage / "python" / "pythonw.exe").write_bytes(b"")
    build.stage_files(stage)
    out = build.compile_installer(stage, tmp_path / "CXscale-Setup-test.exe", "1.2.3", Path(shutil.which("makensis")))
    assert out.exists() and out.read_bytes()[:2] == b"MZ"          # a Windows program
