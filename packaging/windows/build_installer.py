"""Build CXscale's Windows installer: CXscale-Setup-VERSION.exe, with its own Python, so nothing else is needed.

Double-click ``build-installer.bat`` (in the repository's top folder) on a Windows PC, or run

    python packaging/windows/build_installer.py

It works in ``build/windows``:

1. downloads Python's "embeddable package" for 64-bit Windows from python.org (kept in ``build/windows/cache``),
2. puts CXscale and the packages it needs beside it, at the versions in ``constraints.txt`` (the ones the tests
   passed with), as Windows wheels, whatever system the build runs on,
3. compiles ``cxscale.nsi`` with NSIS: ``makensis`` from the PATH, or else NSIS's own zip, downloaded once and
   checked against the checksum below (nothing is installed).

The installer installs for the one user, with no administrator rights, into ``%LOCALAPPDATA%\\Programs\\CXscale``,
adds CXscale to the Start menu and the desktop, and adds an uninstaller to Windows' list of apps. Your sets and
builds stay in ``%USERPROFILE%\\.cxscale`` as always, so a new version or an uninstall leaves them be. LDraw and
Blender aren't in it: CXscale's Get started page downloads them the first time it opens.

Python and the packages come from the internet at build time (python.org and PyPI): pip or uv must be on hand
(the repository's .venv has one, or uv on the PATH).
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
BUILD = REPO / "build" / "windows"

PYTHON_VERSION = "3.13.9"           # the Python the installer brings (3.13: the version the tests run on)
PYTHON_URL = "https://www.python.org/ftp/python/{v}/python-{v}-embed-amd64.zip"
# The embeddable zip's SHA-256 for each version, as python.org lists it on the release's page. With one here, a
# download that differs is refused. Without one, the first download's checksum is kept beside it in the cache and
# every later build checks the cached zip against it (and prints it, to copy here).
PYTHON_SHA256: dict[str, str] = {}

# Packages pymupdf 2.x asks for that CXscale never uses (its layout and LLM add-ons, with their ONNX runtime): left
# out of the installer, about 80 MB. pymupdf itself imports without them; tests/test_windows_installer.py checks
# that CXscale doesn't import them.
UNUSED = ("onnxruntime", "pymupdf4llm", "pymupdf_layout")

NSIS_URL = "https://downloads.sourceforge.net/project/nsis/NSIS%203/3.11/nsis-3.11.zip"
NSIS_SHA256 = "c7d27f780ddb6cffb4730138cd1591e841f4b7edb155856901cdf5f214394fa1"
NSIS_DIR = "nsis-3.11"


def say(text: str) -> None:
    print(text, flush=True)


def version() -> str:
    """CXscale's version, from pyproject.toml."""
    m = re.search(r'^version\s*=\s*"([^"]+)"', (REPO / "pyproject.toml").read_text(encoding="utf-8"), re.M)
    if not m:
        raise SystemExit("no version in pyproject.toml")
    return m.group(1)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def download(url: str, dest: Path) -> Path:
    """``url`` saved as ``dest`` (kept: a second build doesn't download it again)."""
    if dest.exists():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    say(f"downloading {url}")
    tmp = dest.with_suffix(dest.suffix + ".part")
    try:
        with urllib.request.urlopen(url, timeout=120) as r, tmp.open("wb") as f:
            shutil.copyfileobj(r, f)
    except OSError as e:
        tmp.unlink(missing_ok=True)
        raise SystemExit(f"couldn't download {url}: {e}") from None
    tmp.replace(dest)
    return dest


def check_python(zipped: Path, version_: str) -> None:
    """Stop unless the embeddable zip is the expected one: ``PYTHON_SHA256``'s, else the one first downloaded."""
    got = sha256(zipped)
    kept = zipped.with_name(zipped.name + ".sha256")
    want = PYTHON_SHA256.get(version_) or (kept.read_text(encoding="utf-8").strip() if kept.exists() else "")
    if want and got != want:
        zipped.unlink()
        raise SystemExit(f"{zipped.name} isn't the one expected (its SHA-256 is {got}, not {want}), so it was not "
                         "used and was deleted: run the build again to download it afresh")
    if not want:
        kept.write_text(got + "\n", encoding="utf-8")
    say(f"  {zipped.name} SHA-256 {got}" + ("" if PYTHON_SHA256.get(version_) else
        " (check it against python.org's release page, then add it to PYTHON_SHA256)"))


def pth_with_site(pth: str) -> str:
    """The embeddable Python's ``pythonXY._pth``, changed to find the packages beside it: ``Lib\\site-packages`` on
    its path and ``import site`` on (it is off as shipped). A ``._pth`` file is the whole path: PYTHONPATH and the
    user's own site-packages are left out, so an installed CXscale can't pick up another Python's packages."""
    lines = [ln.strip() for ln in pth.splitlines() if ln.strip() and not ln.strip().startswith("#")
             and ln.strip() != "import site"]
    if "Lib\\site-packages" not in lines:
        lines.append("Lib\\site-packages")
    lines.append("import site")
    return "\n".join(lines) + "\n"


def python_into(stage: Path, version_: str, python_dir: Path | None) -> Path:
    """The embeddable Python, unpacked into ``stage/python`` with its ``._pth`` set (from ``python_dir`` when given:
    an already unpacked one)."""
    target = stage / "python"
    if python_dir is not None:
        shutil.copytree(python_dir, target)
    else:
        zipped = download(PYTHON_URL.format(v=version_), BUILD / "cache" / f"python-{version_}-embed-amd64.zip")
        check_python(zipped, version_)
        with zipfile.ZipFile(zipped) as z:
            z.extractall(target)
    pths = sorted(target.glob("python3*._pth"))
    if not pths:
        raise SystemExit(f"no python3*._pth in {target}: is it the embeddable package?")
    pths[0].write_text(pth_with_site(pths[0].read_text(encoding="utf-8")), encoding="utf-8")
    if not (target / "pythonw.exe").exists():
        raise SystemExit(f"no pythonw.exe in {target}")
    return target


def python_tag(python: Path) -> str:
    """"3.13" from the embeddable Python's ``python313._pth``."""
    m = re.match(r"python3(\d+)\._pth$", next(python.glob("python3*._pth")).name)
    if not m:
        raise SystemExit("can't tell the Python version from its ._pth file")
    return f"3.{m.group(1)}"


def installer_tool() -> tuple[str, str]:
    """How to fetch packages: ("pip", this Python) or ("uv", uv's path)."""
    try:
        import pip  # noqa: F401
        return "pip", sys.executable
    except ImportError:
        uv = shutil.which("uv")
        if uv:
            return "uv", uv
    raise SystemExit("needs pip or uv to fetch CXscale's packages: run it with the repository's .venv Python, "
                     "or install uv (https://docs.astral.sh/uv/)")


def packages_into(python: Path, tool: tuple[str, str]) -> None:
    """CXscale (built from this repository) and the packages it needs, as 64-bit Windows wheels, into
    ``python/Lib/site-packages``."""
    site = python / "Lib" / "site-packages"
    site.mkdir(parents=True, exist_ok=True)
    pyver = python_tag(python)
    kind, exe = tool
    constraints = str(HERE / "constraints.txt")
    with tempfile.TemporaryDirectory() as tmp:
        say("building CXscale's wheel")
        if kind == "pip":
            subprocess.run([exe, "-m", "pip", "wheel", "--no-deps", "--disable-pip-version-check", "-w", tmp,
                            str(REPO)], check=True)
        else:
            subprocess.run([exe, "build", "--wheel", "-o", tmp, str(REPO)], check=True)
        wheel = str(next(Path(tmp).glob("cxscale-*.whl")))
        say(f"installing CXscale and its packages for Windows, Python {pyver}")
        if kind == "pip":
            cmd = [exe, "-m", "pip", "install", "--disable-pip-version-check", "--no-compile", "--target", str(site),
                   "--platform", "win_amd64", "--python-version", pyver, "--implementation", "cp",
                   "--only-binary", ":all:", "-c", constraints, wheel]
        else:
            cmd = [exe, "pip", "install", "--target", str(site), "--python-platform", "x86_64-pc-windows-msvc",
                   "--python-version", pyver, "--only-binary", ":all:", "-c", constraints, wheel]
        subprocess.run(cmd, check=True)
    # console-script stubs made for the build machine (and pip's own bin folder) are no use in the installer
    for leftover in ("bin", "Scripts"):
        shutil.rmtree(site / leftover, ignore_errors=True)
    drop_unused(site)
    if not (site / "cxscale" / "__main__.py").exists():
        raise SystemExit("CXscale didn't land in site-packages")


def drop_unused(site: Path) -> None:
    """Take ``UNUSED``'s packages (and their dist-info) out of ``site``."""
    for name in UNUSED:
        for path in [site / name, *site.glob(f"{name}-*.dist-info")]:
            if path.is_dir():
                shutil.rmtree(path)
                say(f"  left out {path.name} (CXscale doesn't use it)")


def makensis() -> Path:
    """NSIS's compiler: from the PATH, else from NSIS's own zip (downloaded once, checked, not installed)."""
    found = shutil.which("makensis")
    if found:
        return Path(found)
    if os.name != "nt":
        raise SystemExit("needs NSIS's makensis on the PATH (on Debian or Ubuntu: apt install nsis)")
    zipped = download(NSIS_URL, BUILD / "cache" / f"{NSIS_DIR}.zip")
    if sha256(zipped) != NSIS_SHA256:
        zipped.unlink()
        raise SystemExit("NSIS's download isn't the one expected (its checksum differs), so it was not used")
    unpacked = BUILD / "cache" / NSIS_DIR
    if not unpacked.exists():
        with zipfile.ZipFile(zipped) as z:
            z.extractall(BUILD / "cache")
    return unpacked / "makensis.exe"


def stage_files(stage: Path) -> None:
    """The icon and the license, beside the Python."""
    shutil.copy2(REPO / "src" / "cxscale" / "app" / "static" / "cxscale.ico", stage / "cxscale.ico")
    shutil.copy2(REPO / "LICENSE", stage / "LICENSE.txt")


def compile_installer(stage: Path, out: Path, version_: str, nsis: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    numeric = ".".join((re.findall(r"\d+", version_) + ["0", "0", "0", "0"])[:4])   # VIProductVersion wants a.b.c.d
    subprocess.run([str(nsis), "-V2", "-INPUTCHARSET", "UTF8", f"-DVERSION={version_}", f"-DVERSION4={numeric}",
                    f"-DSTAGE={stage}", f"-DOUTFILE={out}", str(HERE / "cxscale.nsi")], check=True)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build CXscale's Windows installer, with its own Python.")
    ap.add_argument("--python-version", default=PYTHON_VERSION, help=f"the Python it brings (default {PYTHON_VERSION})")
    ap.add_argument("--python-dir", type=Path, default=None,
                    help="an embeddable Python already unpacked, instead of downloading one")
    ap.add_argument("--stage-only", action="store_true", help="make the folder the installer is built from, and stop")
    ap.add_argument("--out", type=Path, default=None, help="where to write the installer")
    args = ap.parse_args(argv)

    version_ = version()
    stage = BUILD / "stage" / "CXscale"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    python = python_into(stage, args.python_version, args.python_dir)
    packages_into(python, installer_tool())
    stage_files(stage)
    if args.stage_only:
        say(f"staged in {stage}")
        return 0
    out = args.out or BUILD / f"CXscale-Setup-{version_}.exe"
    compile_installer(stage, out, version_, makensis())
    say(f"\nmade {out} ({out.stat().st_size / 1e6:.0f} MB)\n  SHA-256 {sha256(out)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
