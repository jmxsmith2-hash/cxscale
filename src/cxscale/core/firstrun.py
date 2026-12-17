"""First-time setup: get the LDraw parts library, and find (or fetch) Blender.

CXscale downloads the official complete LDraw library into its own folder (``~/.cxscale/ldraw``) and
remembers it as ``ldraw_dir`` in settings.json. Blender is looked for in the usual places and, when found,
remembered as ``blender_path``. Asked to (a button, ``cxscale setup --blender``), CXscale downloads Blender's
long-term release as blender.org packs it to run from any folder, on Windows and Linux, into ``~/.cxscale/blender``:
nothing is installed on the system, and no administrator is needed.
"""

from __future__ import annotations

import hashlib
import lzma
import os
import platform as py_platform
import posixpath
import shutil
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
import zlib
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath, PureWindowsPath

from cxscale import __version__
from cxscale.core import settings as settings_mod
from cxscale.core.paths import home

LDRAW_URL = "https://library.ldraw.org/library/updates/complete.zip"     # the official complete library: one top-level ldraw/ folder
BLENDER_URL = "https://www.blender.org/download/"
BLENDER_MIN = "4.0"
MAX_UNPACKED = 4 * 1024 ** 3        # a zip that unpacks to more than this is not the LDraw library
CHUNK = 1 << 20
UNPACK_THREADS = min(8, os.cpu_count() or 1)
STALE_DOWNLOAD_S = 14 * 24 * 3600     # a download left from a try longer ago than this is fetched afresh

# Blender's long-term release, as blender.org packs it to unpack and run anywhere, with the SHA-256 it publishes
# (https://download.blender.org/release/Blender4.2/blender-4.2.23.sha256). The remesh script runs on 4.0 and 4.2+.
BLENDER_PORTABLE = "4.2.23"
BLENDER_RELEASES = "https://download.blender.org/release/Blender4.2/"
BLENDER_FILES = {      # (system, machine) -> (file, its sha256)
    ("linux", "x86_64"): ("blender-4.2.23-linux-x64.tar.xz",
                          "bea0eb3146be13eae6225409a117b215184f41b7f79e799f97cb3abb8f6dc404"),
    ("win32", "x86_64"): ("blender-4.2.23-windows-x64.zip",
                          "82e791475779a7342424a480bdde9a20b43710da9264c60346125aa16cd910cb"),
}
BLENDER_MB = {"linux": 351, "win32": 383}      # the download, for the button

Progress = Callable[[int, int, str], None]      # (done, total, what is happening now)
Fetch = Callable[[str, Path, Callable[[int, int], None]], None]


class SetupError(Exception):
    """Something the person can act on; the message says what."""


class UnsafeZip(SetupError):
    """A zip with an entry that would be written outside the folder it is unpacked into."""


def fetch_url(url: str, dest: Path, progress: Callable[[int, int], None], what: str = "the LDraw library") -> None:
    """Download ``url`` to the file ``dest``, calling ``progress(bytes so far, total bytes or 0)``.

    Part of ``dest`` there already (a download that was cut off) is carried on from where it stopped, where the
    server allows it (a Range request); a server that sends the whole file again starts it afresh."""
    have = dest.stat().st_size if dest.is_file() else 0
    headers = {"User-Agent": f"CXscale/{__version__}"}
    if have:
        headers["Range"] = f"bytes={have}-"
    req = urllib.request.Request(url, headers=headers)
    try:
        try:
            r = urllib.request.urlopen(req, timeout=30)
        except urllib.error.HTTPError as e:
            if e.code == 416 and have:          # nothing after what we have: it was all there
                progress(have, have)
                return
            raise
        with r:
            resumed = have and r.status == 206
            done = have if resumed else 0
            total = int(r.headers.get("Content-Length") or 0)
            total = total + done if total else 0
            with dest.open("ab" if resumed else "wb") as out:
                progress(done, total)
                while chunk := r.read(CHUNK):
                    out.write(chunk)
                    done += len(chunk)
                    progress(done, total)
            if total and done < total:          # the connection closed early (http.client doesn't always say)
                raise OSError(f"the connection closed after {done // (1024 * 1024)} of {total // (1024 * 1024)} MB")
    except (urllib.error.URLError, OSError, ValueError) as e:
        got = dest.stat().st_size if dest.is_file() else 0
        kept = f" The {got // (1024 * 1024)} MB already downloaded are kept: trying again carries on from there." if got >= CHUNK else ""
        raise SetupError(f"couldn't download {what} ({e}). Check your internet connection and try again.{kept}") from None


def download_kept() -> tuple[int, bool]:
    """What an earlier try left of the LDraw download: (bytes, whether it finished). (0, False) when there is none."""
    z = home() / "ldraw-download" / "complete.zip"
    try:
        size = z.stat().st_size
    except OSError:
        return 0, False
    return size, whole_zip(z)


def whole_zip(path: Path) -> bool:
    """A zip file that is all there (its index at the end is): a download that finished."""
    try:
        return path.is_file() and zipfile.is_zipfile(path)
    except OSError:
        return False


def _unsafe(name: str) -> bool:
    if not name or "\x00" in name:
        return True
    win, posix = PureWindowsPath(name), PurePosixPath(name)
    if win.is_absolute() or posix.is_absolute() or win.drive or name.startswith(("/", "\\")):
        return True
    return ".." in win.parts or ".." in posix.parts


def safe_extract(zip_path: Path, dest: Path, progress: Callable[[int, int], None] | None = None) -> None:
    """Unpack ``zip_path`` into ``dest``, refusing any entry outside it (absolute paths, ``..``, drive letters, links)."""
    dest.mkdir(parents=True, exist_ok=True)
    root = dest.resolve()
    try:
        zf = zipfile.ZipFile(zip_path)
    except (zipfile.BadZipFile, OSError) as e:
        raise SetupError(f"the download isn't a zip file ({e})") from None
    with zf:
        infos = zf.infolist()
        for info in infos:                 # check everything before writing anything
            if _unsafe(info.filename):
                raise UnsafeZip(f"the zip holds a file outside its folder ({info.filename!r}); nothing was unpacked")
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise UnsafeZip(f"the zip holds a link ({info.filename!r}); nothing was unpacked")
            if not (root / info.filename).resolve().is_relative_to(root):
                raise UnsafeZip(f"the zip holds a file outside its folder ({info.filename!r}); nothing was unpacked")
        if sum(i.file_size for i in infos) > MAX_UNPACKED:
            raise SetupError("the zip unpacks to far more than the LDraw library should: not unpacking it")
        # the folders first, once each; then the files, shared between threads that each read the zip with a
        # handle of their own (unzipping and writing let other threads run: the library's 20,000-odd small files
        # unpack several times quicker than one after another)
        for folder in sorted({(root / i.filename).parent for i in infos if not i.is_dir()} | {root / i.filename for i in infos if i.is_dir()}):
            folder.mkdir(parents=True, exist_ok=True)
        files = [i for i in infos if not i.is_dir()]
        done = len(infos) - len(files)
        lock = threading.Lock()

        def unpack(chunk: list[zipfile.ZipInfo]) -> None:
            nonlocal done
            with zipfile.ZipFile(zip_path) as own:
                for info in chunk:
                    with own.open(info) as src, (root / info.filename).open("wb") as out:
                        shutil.copyfileobj(src, out, CHUNK)
                    with lock:
                        done += 1
                        if progress and (done % 200 == 0 or done == len(infos)):
                            progress(done, len(infos))

        n = max(1, min(UNPACK_THREADS, len(files) // 500 or 1))
        chunks = [files[k::n] for k in range(n)]
        with ThreadPoolExecutor(n, thread_name_prefix="unzip") as pool:
            for f in [pool.submit(unpack, c) for c in chunks]:
                f.result()
        if progress and done < len(infos):
            progress(len(infos), len(infos))


def _library_root(folder: Path) -> Path | None:
    for cand in (folder / "ldraw", folder):
        if (cand / "parts").is_dir() and (cand / "p").is_dir():
            return cand
    return None


def install_ldraw(progress: Progress | None = None, fetch: Fetch | None = None) -> Path:
    """Download the complete LDraw library into ``<home>/ldraw`` and save it as ``ldraw_dir``. Returns the folder.

    ``progress(done, total, message)``: bytes while downloading, then files while unpacking. ``fetch`` replaces the
    download (tests use a local zip). A download cut off part way is kept, and the next try carries on from there;
    one that finished but wasn't unpacked (the setup script fetches it while the rest installs) is used as it is."""
    say = progress or (lambda _d, _t, _m: None)
    fetch = fetch or fetch_url
    work = home() / "ldraw-download"
    work.mkdir(parents=True, exist_ok=True)
    zip_path = work / "complete.zip"
    unpacked = work / "unpacked"
    shutil.rmtree(unpacked, ignore_errors=True)
    if zip_path.is_file() and time.time() - zip_path.stat().st_mtime > STALE_DOWNLOAD_S:
        zip_path.unlink()                      # an old try's: the library has moved on since
    finished = False
    try:
        if whole_zip(zip_path):
            say(1, 1, "Using the LDraw library already downloaded")
        else:
            say(0, 0, "Downloading the LDraw library")
            fetch(LDRAW_URL, zip_path, lambda d, t: say(d, t, "Downloading the LDraw library"))
        say(0, 0, "Unpacking")
        try:
            safe_extract(zip_path, unpacked, lambda d, t: say(d, t, "Unpacking"))
        except (SetupError, zipfile.BadZipFile, zlib.error, EOFError) as e:
            zip_path.unlink(missing_ok=True)   # broken: the next try downloads it afresh
            if isinstance(e, SetupError):
                raise
            raise SetupError(f"the download is damaged ({e}); try again to download it afresh") from None
        root = _library_root(unpacked)
        if root is None:
            zip_path.unlink(missing_ok=True)
            raise SetupError("the download doesn't look like the LDraw library (no parts folder in it)")
        target = home() / "ldraw"
        shutil.rmtree(target, ignore_errors=True)
        shutil.move(str(root), str(target))
        with settings_mod.changing() as st:
            st.ldraw_dir = str(target)
        finished = True
        say(1, 1, "Done")
        return target
    finally:
        shutil.rmtree(unpacked, ignore_errors=True)
        if finished or not zip_path.is_file() or zip_path.stat().st_size == 0:
            shutil.rmtree(work, ignore_errors=True)


def portable_blender(system: str | None = None, machine: str | None = None) -> tuple[str, str, str] | None:
    """The Blender CXscale can download for this computer: (url, file name, sha256), or None (a Mac, or not a
    64-bit Intel or AMD computer: there it is installed as usual)."""
    system = "win32" if (system or sys.platform).startswith("win") else (system or sys.platform)
    machine = (machine or py_platform.machine()).lower()
    machine = {"amd64": "x86_64", "x64": "x86_64"}.get(machine, machine)
    found = BLENDER_FILES.get((system, machine))
    return (BLENDER_RELEASES + found[0], found[0], found[1]) if found else None


def _sha256(path: Path, progress: Callable[[int, int], None]) -> str:
    h, done, total = hashlib.sha256(), 0, path.stat().st_size
    with open(path, "rb") as f:
        while chunk := f.read(CHUNK * 4):
            h.update(chunk)
            done += len(chunk)
            progress(done, total)
    return h.hexdigest()


def _untar(archive: Path, dest: Path, progress: Callable[[int, int], None]) -> None:
    """Unpack a .tar.xz into ``dest`` as it is read (nothing outside ``dest``, no devices; links only inside it).
    Progress is the archive's bytes read."""
    total = archive.stat().st_size
    dest.mkdir(parents=True, exist_ok=True)
    with open(archive, "rb") as raw, lzma.open(raw) as xz, tarfile.open(fileobj=xz, mode="r|") as tf:
        for m in tf:
            if _unsafe(m.name) or not (m.isfile() or m.isdir() or m.issym() or m.islnk()):
                raise SetupError(f"the Blender download has an odd entry in it ({m.name}); it wasn't unpacked")
            if m.issym() or m.islnk():
                to = posixpath.normpath(posixpath.join(posixpath.dirname(m.name), m.linkname)) if m.issym() else m.linkname
                if _unsafe(to) or to == "..":
                    raise SetupError(f"the Blender download links outside itself ({m.name}); it wasn't unpacked")
            if hasattr(tarfile, "data_filter"):
                tf.extract(m, dest, filter="data")
            else:                                  # (Python 3.11 before 3.11.4: the checks above stand in)
                tf.extract(m, dest)
            progress(raw.tell(), total)


def _blender_in(folder: Path) -> Path | None:
    for name in ("blender.exe", "blender"):
        for cand in (*folder.glob(f"*/{name}"), folder / name):
            if cand.is_file():
                return cand
    return None


def install_blender(progress: Progress | None = None, fetch: Fetch | None = None,
                    release: tuple[str, str, str] | None = None) -> Path:
    """Download Blender (``portable_blender``) into ``<home>/blender``, check it against the SHA-256 blender.org
    publishes, and save it as ``blender_path``. Returns the program. A cut-off download is carried on from, as the
    LDraw library's is. ``fetch`` and ``release`` replace the download (tests use a small archive)."""
    say = progress or (lambda _d, _t, _m: None)
    fetch = fetch or (lambda u, d, p: fetch_url(u, d, p, what="Blender"))
    release = release or portable_blender()
    if release is None:
        raise SetupError(f"CXscale can't download Blender for this computer: get Blender {BLENDER_MIN} or later "
                         f"from {BLENDER_URL}")
    url, name, sha = release
    work = home() / "blender-download"
    work.mkdir(parents=True, exist_ok=True)
    archive = work / name
    unpacked = work / "unpacked"
    shutil.rmtree(unpacked, ignore_errors=True)
    for old in work.iterdir():                 # another release's download
        if old.is_file() and old.name != name:
            old.unlink()
    finished = False
    try:
        say(0, 0, "Downloading Blender")
        fetch(url, archive, lambda d, t: say(d, t, "Downloading Blender"))
        if _sha256(archive, lambda d, t: say(d, t, "Checking the download")) != sha:
            archive.unlink(missing_ok=True)
            raise SetupError("the Blender download isn't the file blender.org published (its checksum differs); "
                             "try again to download it afresh")
        say(0, 0, "Unpacking Blender")
        try:
            if name.endswith(".zip"):
                safe_extract(archive, unpacked, lambda d, t: say(d, t, "Unpacking Blender"))
            else:
                _untar(archive, unpacked, lambda d, t: say(d, t, "Unpacking Blender"))
        except (zipfile.BadZipFile, zlib.error, lzma.LZMAError, tarfile.TarError, EOFError) as e:
            archive.unlink(missing_ok=True)
            raise SetupError(f"the Blender download is damaged ({e}); try again to download it afresh") from None
        exe = _blender_in(unpacked)
        if exe is None:
            raise SetupError("the Blender download has no blender program in it")
        top = exe.parent
        target = home() / "blender"
        shutil.rmtree(target, ignore_errors=True)
        target.mkdir(parents=True)
        shutil.move(str(top), str(target / top.name))
        exe = target / top.name / exe.name
        with settings_mod.changing() as st:
            st.blender_path = str(exe)
        finished = True
        say(1, 1, "Done")
        return exe
    finally:
        shutil.rmtree(unpacked, ignore_errors=True)
        if finished:
            shutil.rmtree(work, ignore_errors=True)


def find_blender() -> Path | None:
    """Look for Blender in the usual places and remember what is found as ``blender_path``."""
    with settings_mod.LOCK:
        st = settings_mod.load()
        found = settings_mod.blender_path(st)
        if found is not None and str(found) != st.blender_path:
            st.blender_path = str(found)
            settings_mod.save(st)
    return found
