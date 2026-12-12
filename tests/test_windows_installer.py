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


def test_the_embedded_python_download_is_checked(build, tmp_path, monkeypatch):
    zipped = tmp_path / "python-3.13.9-embed-amd64.zip"
    zipped.write_bytes(b"first")
    monkeypatch.setattr(build, "PYTHON_SHA256", {})
    build.check_python(zipped, "3.13.9")                       # the first download: its checksum is kept
    kept = tmp_path / "python-3.13.9-embed-amd64.zip.sha256"
    assert kept.read_text().strip() == build.sha256(zipped)
    build.check_python(zipped, "3.13.9")                       # the same zip again: fine
    zipped.write_bytes(b"changed")
    with pytest.raises(SystemExit, match="isn't the one expected"):
        build.check_python(zipped, "3.13.9")
    assert not zipped.exists()                                 # deleted, so the next build downloads it afresh
    zipped.write_bytes(b"pinned")
    monkeypatch.setattr(build, "PYTHON_SHA256", {"3.13.9": "0" * 64})
    with pytest.raises(SystemExit, match="isn't the one expected"):
        build.check_python(zipped, "3.13.9")


def test_packages_cxscale_never_uses_are_left_out(build, tmp_path):
    for name in (*build.UNUSED, "pymupdf", "numpy"):
        (tmp_path / name).mkdir()
        (tmp_path / f"{name}-1.0.dist-info").mkdir()
    build.drop_unused(tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["numpy", "numpy-1.0.dist-info", "pymupdf",
                                                          "pymupdf-1.0.dist-info"]
    imports = re.compile(r"^\s*(?:import|from)\s+(" + "|".join(build.UNUSED) + r")\b", re.M)
    used = [str(p) for p in (REPO / "src").rglob("*.py") if imports.search(p.read_text(encoding="utf-8"))]
    assert not used, used


def test_an_open_cxscale_is_closed_before_its_files_are_replaced_or_removed():
    nsi = (HERE / "cxscale.nsi").read_text()
    stop = "ExecWait '\"$INSTDIR\\python\\pythonw.exe\" -m cxscale stop'"
    for section in ('Section "CXscale"', 'Section "Uninstall"'):
        body = nsi.split(section, 1)[1].split("SectionEnd", 1)[0]
        assert body.index(stop) < body.index('RMDir /r "$INSTDIR\\python"'), section
