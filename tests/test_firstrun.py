"""First-time setup: the safe unzip, the LDraw download (never the real one), finding Blender, `cxscale setup`, the routes."""

import json
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cxscale import cli
from cxscale.app.server import create_app
from cxscale.core import firstrun, settings
from cxscale.core.paths import home

REAL_GUESSES = list(settings.LDRAW_GUESSES)       # (before this file's fixture empties them)

H = {"X-CXscale": "1"}


@pytest.fixture(autouse=True)
def nothing_found(monkeypatch):
    monkeypatch.setattr(settings, "LDRAW_GUESSES", [])
    monkeypatch.setattr(settings, "BLENDER_GUESSES", [])


def make_zip(path: Path, entries: dict[str, str] | None = None) -> Path:
    entries = entries or {"ldraw/parts/3001.dat": "0 Brick 2 x 4\n", "ldraw/p/stud.dat": "0 Stud\n", "ldraw/LDConfig.ldr": "0 config\n"}
    with zipfile.ZipFile(path, "w") as z:
        for name, text in entries.items():
            z.writestr(name, text)
    return path


def fake_fetch(zip_path: Path, chunks: int = 4):
    """Stands in for the download: copies a local zip across, reporting progress as the real one does."""
    calls: list[str] = []

    def fetch(url, dest, progress):
        calls.append(url)
        data = zip_path.read_bytes()
        step = max(len(data) // chunks, 1)
        with dest.open("wb") as out:
            for i in range(0, len(data), step):
                out.write(data[i:i + step])
                progress(min(i + step, len(data)), len(data))

    fetch.calls = calls   # type: ignore[attr-defined]
    return fetch


def exe(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("")
    return path


# -- safe unzip --------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", ["../evil.txt", "ldraw/../../evil.txt", "/etc/evil.txt", "\\evil.txt", "C:/evil.txt", "..\\evil.txt"])
def test_unzip_rejects_names_that_leave_the_folder(tmp_path, name):
    z = make_zip(tmp_path / "bad.zip", {"ldraw/parts/ok.dat": "x", name: "owned"})
    dest = tmp_path / "out"
    with pytest.raises(firstrun.UnsafeZip):
        firstrun.safe_extract(z, dest)
    assert not list(dest.rglob("*.dat")) and not (tmp_path / "evil.txt").exists()      # nothing at all was written


def test_unzip_rejects_a_link(tmp_path):
    z = tmp_path / "link.zip"
    with zipfile.ZipFile(z, "w") as zf:
        info = zipfile.ZipInfo("ldraw/parts/link.dat")
        info.external_attr = 0o120777 << 16
        zf.writestr(info, "/etc/passwd")
    with pytest.raises(firstrun.UnsafeZip):
        firstrun.safe_extract(z, tmp_path / "out")


def test_unzip_unpacks_a_good_zip_and_reports_progress(tmp_path):
    seen = []
    firstrun.safe_extract(make_zip(tmp_path / "ok.zip"), tmp_path / "out", lambda d, t: seen.append((d, t)))
    assert (tmp_path / "out" / "ldraw" / "parts" / "3001.dat").read_text() == "0 Brick 2 x 4\n"
    assert seen[-1] == (3, 3)


def test_unzip_says_when_it_is_not_a_zip(tmp_path):
    (tmp_path / "x.zip").write_text("not a zip")
    with pytest.raises(firstrun.SetupError, match="isn't a zip"):
        firstrun.safe_extract(tmp_path / "x.zip", tmp_path / "out")


# -- the download ------------------------------------------------------------------------------------
def test_install_ldraw_downloads_unpacks_and_saves_the_folder(tmp_path):
    fetch = fake_fetch(make_zip(tmp_path / "complete.zip"))
    seen = []
    target = firstrun.install_ldraw(progress=lambda d, t, m: seen.append((d, t, m)), fetch=fetch)
    assert target == home() / "ldraw" and (target / "parts" / "3001.dat").is_file()
    assert settings.load().ldraw_dir == str(target) and settings.ldraw_dir() == target
    assert fetch.calls == [firstrun.LDRAW_URL] and firstrun.LDRAW_URL.endswith("/complete.zip")
    down = [(d, t) for d, t, m in seen if m == "Downloading the LDraw library" and t]
    assert down and down[-1][0] == down[-1][1]                    # bytes done reaches the total
    assert any(m == "Unpacking" for _d, _t, m in seen)
    assert not (home() / "ldraw-download").exists()               # the zip and the scratch folder are gone


def test_install_ldraw_replaces_an_older_copy(tmp_path):
    (home() / "ldraw" / "parts").mkdir(parents=True)
    (home() / "ldraw" / "parts" / "old.dat").write_text("old")
    firstrun.install_ldraw(fetch=fake_fetch(make_zip(tmp_path / "c.zip")))
    assert not (home() / "ldraw" / "parts" / "old.dat").exists() and (home() / "ldraw" / "parts" / "3001.dat").is_file()


def test_install_ldraw_refuses_a_zip_that_is_not_the_library(tmp_path):
    z = make_zip(tmp_path / "c.zip", {"readme.txt": "hello"})
    with pytest.raises(firstrun.SetupError, match="doesn't look like"):
        firstrun.install_ldraw(fetch=fake_fetch(z))
    assert settings.load().ldraw_dir == "" and not (home() / "ldraw").exists()


def test_install_ldraw_refuses_a_slip_zip_and_saves_nothing(tmp_path):
    z = make_zip(tmp_path / "c.zip", {"ldraw/parts/a.dat": "x", "ldraw/p/b.dat": "x", "../../escape.txt": "x"})
    with pytest.raises(firstrun.UnsafeZip):
        firstrun.install_ldraw(fetch=fake_fetch(z))
    assert settings.load().ldraw_dir == "" and not (tmp_path / "escape.txt").exists()


def test_a_failed_download_leaves_nothing_behind():
    def fetch(url, dest, progress):
        raise firstrun.SetupError("couldn't download")
    with pytest.raises(firstrun.SetupError):
        firstrun.install_ldraw(fetch=fetch)
    assert not (home() / "ldraw-download").exists() and settings.load().ldraw_dir == ""


# -- Blender -----------------------------------------------------------------------------------------
def test_blender_is_found_in_the_usual_place_and_the_newest_wins(monkeypatch, tmp_path):
    for v in ("3.6", "4.2", "4.10"):
        exe(tmp_path / "Program Files" / "Blender Foundation" / f"Blender {v}" / "blender.exe")
    monkeypatch.setattr(settings, "BLENDER_GUESSES", [str(tmp_path / "Program Files" / "Blender Foundation" / "Blender *" / "blender.exe")])
    assert settings.blender_path().parent.name == "Blender 4.10"
    assert firstrun.find_blender().parent.name == "Blender 4.10"
    assert settings.load().blender_path == str(settings.blender_path())           # remembered


def test_blender_on_the_path_is_found(monkeypatch, tmp_path):
    guess = next(g for g in settings.blender_guesses() if g.startswith("PATH:"))   # blender.exe on Windows
    prog = exe(tmp_path / "bin" / guess[5:])
    prog.chmod(0o755)
    monkeypatch.setenv("PATH", str(prog.parent))
    monkeypatch.setattr(settings, "BLENDER_GUESSES", [guess])
    assert settings.blender_path() == prog


def test_no_blender_is_none_and_saves_nothing():
    assert firstrun.find_blender() is None and settings.load().blender_path == ""


def test_the_candidates_per_system():
    win = settings.blender_guesses("win32", {"ProgramFiles": r"D:\Apps", "LOCALAPPDATA": r"C:\Users\me\AppData\Local"})
    assert any(g.startswith(r"D:\Apps") and g.endswith(r"Blender *\blender.exe") for g in win)
    assert any("Programs" in g for g in win) and any("Program Files" in g for g in win)
    assert "/Applications/Blender.app/Contents/MacOS/Blender" in settings.blender_guesses("darwin", {})
    linux = settings.blender_guesses("linux", {})
    assert "PATH:blender" in linux and "/usr/bin/blender" in linux and "/snap/bin/blender" in linux
    assert any("flatpak" in g for g in linux)


# -- the command line --------------------------------------------------------------------------------
def run_cli(capsys, *argv):
    with pytest.raises(SystemExit) as e:
        cli.main(list(argv))
    return e.value.code, capsys.readouterr()


def test_setup_downloads_ldraw_and_finds_blender(capsys, monkeypatch, tmp_path):
    fetch = fake_fetch(make_zip(tmp_path / "c.zip"))
    monkeypatch.setattr(firstrun, "fetch_url", fetch)
    blender = exe(tmp_path / "Blender" / "blender")
    monkeypatch.setattr(settings, "BLENDER_GUESSES", [str(blender)])
    code, cap = run_cli(capsys, "setup")
    assert code == 0 and "(downloaded)" in cap.out and str(blender) in cap.out
    assert "cxscale setup --solids" in cap.out and fetch.calls
    assert settings.load().blender_path == str(blender) and settings.ldraw_dir() == home() / "ldraw"


def test_setup_does_not_download_when_ldraw_is_there(capsys, monkeypatch, tmp_path):
    (tmp_path / "lib" / "parts").mkdir(parents=True)
    monkeypatch.setenv("LDRAW_DIR", str(tmp_path / "lib"))

    def boom(*a):
        raise AssertionError("downloaded")
    monkeypatch.setattr(firstrun, "fetch_url", boom)
    code, cap = run_cli(capsys, "setup", "--json")
    data = json.loads(cap.out)
    assert code == 1 and data["ldraw"] == str(tmp_path / "lib") and data["ldraw_downloaded"] is False and data["blender"] is None


def test_setup_says_where_to_get_blender(capsys, monkeypatch, tmp_path):
    monkeypatch.setattr(firstrun, "fetch_url", fake_fetch(make_zip(tmp_path / "c.zip")))
    code, cap = run_cli(capsys, "setup")
    assert code == 1 and "NOT FOUND" in cap.out and "blender.org" in cap.out and "4.0" in cap.out


def test_setup_reports_a_failed_download(capsys, monkeypatch):
    def fetch(url, dest, progress):
        raise firstrun.SetupError("no network")
    monkeypatch.setattr(firstrun, "fetch_url", fetch)
    code, cap = run_cli(capsys, "setup")
    assert code == 1 and "no network" in cap.err and settings.load().ldraw_dir == ""


def test_setup_solids_starts_the_solids_prebuild(capsys, monkeypatch, tmp_path):
    monkeypatch.setattr(firstrun, "fetch_url", fake_fetch(make_zip(tmp_path / "c.zip")))
    monkeypatch.setattr(settings, "BLENDER_GUESSES", [str(exe(tmp_path / "b" / "blender"))])
    started = []
    monkeypatch.setattr(cli, "cmd_prebuild", lambda a: started.append(a) or 0)
    code, _cap = run_cli(capsys, "setup", "--solids")
    assert code == 0 and len(started) == 1 and started[0].solids is True and started[0].plan is False


def test_setup_solids_does_not_start_without_blender(capsys, monkeypatch, tmp_path):
    monkeypatch.setattr(firstrun, "fetch_url", fake_fetch(make_zip(tmp_path / "c.zip")))
    monkeypatch.setattr(cli, "cmd_prebuild", lambda a: pytest.fail("started without Blender"))
    code, _cap = run_cli(capsys, "setup", "--solids")
    assert code == 1


def test_doctor_points_to_setup_when_something_is_missing(capsys):
    code, cap = run_cli(capsys, "doctor")
    assert code == 1 and "cxscale setup" in cap.err


# -- the routes --------------------------------------------------------------------------------------
@pytest.fixture
def client():
    return TestClient(create_app())


def wait(client, job):
    for _ in range(200):
        j = client.get(f"/api/jobs/{job}").json()
        if j["state"] != "running":
            return j
        time.sleep(0.02)
    raise AssertionError("the job did not end")


def test_state_tells_the_window_where_things_go(client):
    s = client.get("/api/state").json()["setup"]
    assert s["ldraw"] is None and s["blender"] is None
    assert s["home"] == str(home()) and "blender.org" in s["blender_url"] and s["blender_min"] == "4.0"


def test_the_download_route_runs_a_job_and_saves_the_folder(client, monkeypatch, tmp_path):
    monkeypatch.setattr(firstrun, "fetch_url", fake_fetch(make_zip(tmp_path / "c.zip")))
    assert client.post("/api/setup/ldraw").status_code == 403           # the header is needed
    job = client.post("/api/setup/ldraw", headers=H).json()["job"]
    j = wait(client, job)
    assert j["state"] == "done" and j["result"] == {"ldraw": str(home() / "ldraw")}
    assert client.get("/api/state").json()["setup"]["ldraw"] == str(home() / "ldraw")


def test_the_download_job_reports_bytes(client, monkeypatch, tmp_path):
    z = make_zip(tmp_path / "c.zip")

    def fetch(url, dest, progress):
        dest.write_bytes(z.read_bytes())
        progress(300, 1000)
        progress(1000, 1000)
    monkeypatch.setattr(firstrun, "fetch_url", fetch)
    seen = []
    real = firstrun.install_ldraw

    def spy(progress=None, fetch=None):
        return real(progress=lambda d, t, m: (seen.append((d, t, m)), progress(d, t, m))[1], fetch=fetch)
    monkeypatch.setattr(firstrun, "install_ldraw", spy)
    wait(client, client.post("/api/setup/ldraw", headers=H).json()["job"])
    assert (300, 1000, "Downloading the LDraw library") in seen


def test_a_failed_download_job_says_why(client, monkeypatch):
    def fetch(url, dest, progress):
        raise firstrun.SetupError("couldn't download the LDraw library (no network)")
    monkeypatch.setattr(firstrun, "fetch_url", fetch)
    j = wait(client, client.post("/api/setup/ldraw", headers=H).json()["job"])
    assert j["state"] == "failed" and "no network" in j["error"]


def test_a_slip_zip_fails_the_job(client, monkeypatch, tmp_path):
    monkeypatch.setattr(firstrun, "fetch_url", fake_fetch(make_zip(tmp_path / "c.zip", {"../x.dat": "x"})))
    j = wait(client, client.post("/api/setup/ldraw", headers=H).json()["job"])
    assert j["state"] == "failed" and "outside" in j["error"]


def test_pressing_download_twice_gives_the_same_job(client, monkeypatch, tmp_path):
    import threading
    gate = threading.Event()
    inner = fake_fetch(make_zip(tmp_path / "c.zip"))

    def slow(url, dest, progress):
        gate.wait(5)
        inner(url, dest, progress)
    monkeypatch.setattr(firstrun, "fetch_url", slow)
    a = client.post("/api/setup/ldraw", headers=H).json()["job"]
    b = client.post("/api/setup/ldraw", headers=H).json()["job"]
    gate.set()
    assert a == b and wait(client, a)["state"] == "done"


def test_the_blender_route_looks_again_and_remembers(client, monkeypatch, tmp_path):
    r = client.post("/api/setup/blender", headers=H).json()
    assert r["blender"] is None and "blender.org" in r["url"] and r["min"] == "4.0"
    blender = exe(tmp_path / "Blender 4.2" / "blender.exe")
    monkeypatch.setattr(settings, "BLENDER_GUESSES", [str(tmp_path / "Blender *" / "blender.exe")])
    assert client.post("/api/setup/blender", headers=H).json()["blender"] == str(blender)
    assert settings.load().blender_path == str(blender)
    assert client.get("/api/state").json()["setup"]["blender"] == str(blender)


# -- a download cut off part way carries on; a finished one is used; a broken one is fetched afresh -----

class _Server:
    """A local web server for one file, that honours Range (or not), and can cut the connection part way."""

    def __init__(self, data: bytes, ranges: bool = True, cut_at: int | None = None):
        import http.server
        import threading

        outer = self
        self.data, self.ranges, self.cut_at, self.asked = data, ranges, cut_at, []

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                rng = self.headers.get("Range")
                outer.asked.append(rng)
                start = int(rng.split("=")[1].rstrip("-")) if rng and outer.ranges else 0
                if start >= len(outer.data) and rng:
                    self.send_response(416)
                    self.end_headers()
                    return
                body = outer.data[start:]
                self.send_response(206 if start else 200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if outer.cut_at is not None:
                    self.wfile.write(body[:outer.cut_at])
                    outer.cut_at = None            # cut once
                    self.wfile.flush()
                    self.connection.shutdown(2)
                    return
                self.wfile.write(body)

        self.httpd = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}/complete.zip"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()


def _big_zip(path: Path) -> Path:
    import random
    rnd = random.Random(3)
    entries = {"ldraw/parts/3001.dat": "0 Brick 2 x 4\n", "ldraw/p/stud.dat": "0 Stud\n"}
    entries.update({f"ldraw/parts/x{i}.dat": "".join(rnd.choice("0123456789 abc\n") for _ in range(3000)) for i in range(40)})
    return make_zip(path, entries)


def test_a_cut_off_download_carries_on_from_where_it_stopped(tmp_path):
    data = _big_zip(tmp_path / "c.zip").read_bytes()
    srv = _Server(data, cut_at=len(data) // 2)
    dest = tmp_path / "got.zip"
    try:
        with pytest.raises(firstrun.SetupError):
            firstrun.fetch_url(srv.url, dest, lambda d, t: None)
        assert 0 < dest.stat().st_size < len(data)
        seen = []
        firstrun.fetch_url(srv.url, dest, lambda d, t: seen.append((d, t)))
    finally:
        srv.close()
    assert dest.read_bytes() == data
    assert srv.asked[-1] == f"bytes={len(data) // 2}-" and seen[0] == (len(data) // 2, len(data))


def test_a_server_that_wont_resume_sends_it_all_again(tmp_path):
    data = _big_zip(tmp_path / "c.zip").read_bytes()
    srv = _Server(data, ranges=False)
    dest = tmp_path / "got.zip"
    dest.write_bytes(data[:100])
    try:
        firstrun.fetch_url(srv.url, dest, lambda d, t: None)
    finally:
        srv.close()
    assert dest.read_bytes() == data


def test_a_download_that_was_all_there_already_is_kept(tmp_path):
    data = _big_zip(tmp_path / "c.zip").read_bytes()
    srv = _Server(data)
    dest = tmp_path / "got.zip"
    dest.write_bytes(data)
    try:
        firstrun.fetch_url(srv.url, dest, lambda d, t: None)
    finally:
        srv.close()
    assert dest.read_bytes() == data and srv.asked == [f"bytes={len(data)}-"]


def test_install_ldraw_keeps_part_of_a_download_and_carries_on(tmp_path):
    data = _big_zip(tmp_path / "c.zip").read_bytes()

    def cut(url, dest, progress):
        dest.write_bytes(data[:len(data) // 3])
        raise firstrun.SetupError("cut off")
    with pytest.raises(firstrun.SetupError):
        firstrun.install_ldraw(fetch=cut)
    part = home() / "ldraw-download" / "complete.zip"
    assert part.stat().st_size == len(data) // 3

    def carry_on(url, dest, progress):
        assert dest.stat().st_size == len(data) // 3          # what was kept is handed over to carry on from
        with dest.open("ab") as out:
            out.write(data[len(data) // 3:])
    target = firstrun.install_ldraw(fetch=carry_on)
    assert (target / "parts" / "3001.dat").is_file() and not (home() / "ldraw-download").exists()


def test_install_ldraw_uses_a_finished_download_without_fetching(tmp_path):
    work = home() / "ldraw-download"
    work.mkdir(parents=True)
    _big_zip(work / "complete.zip")

    def boom(url, dest, progress):
        raise AssertionError("downloaded again")
    seen = []
    target = firstrun.install_ldraw(progress=lambda d, t, m: seen.append(m), fetch=boom)
    assert (target / "parts" / "x39.dat").is_file() and "Using the LDraw library already downloaded" in seen


def test_install_ldraw_throws_away_a_damaged_download(tmp_path):
    work = home() / "ldraw-download"
    work.mkdir(parents=True)
    z = _big_zip(work / "complete.zip")
    raw = bytearray(z.read_bytes())
    i = raw.find(b"x10.dat") + 60                      # inside a file's packed bytes, not the index at the end
    raw[i:i + 40] = b"\xff" * 40
    z.write_bytes(bytes(raw))
    with pytest.raises(firstrun.SetupError):
        firstrun.install_ldraw(fetch=lambda u, d, p: None)
    assert not z.exists()


def test_install_ldraw_fetches_afresh_over_an_old_tries_download(tmp_path):
    import os
    work = home() / "ldraw-download"
    work.mkdir(parents=True)
    old = make_zip(work / "complete.zip", {"ldraw/parts/old.dat": "0\n", "ldraw/p/s.dat": "0\n"})
    os.utime(old, (time.time() - 30 * 86400,) * 2)
    fetch = fake_fetch(make_zip(tmp_path / "new.zip"))
    target = firstrun.install_ldraw(fetch=fetch)
    assert fetch.calls and (target / "parts" / "3001.dat").is_file() and not (target / "parts" / "old.dat").exists()


def test_unzip_writes_every_file_whole_across_its_threads(tmp_path, monkeypatch):
    monkeypatch.setattr(firstrun, "UNPACK_THREADS", 4)
    entries = {f"ldraw/{'parts' if i % 2 else 'p'}/s{i // 100}/f{i}.dat": f"0 file {i}\n" * (i % 50 + 1) for i in range(2500)}
    seen = []
    firstrun.safe_extract(make_zip(tmp_path / "many.zip", entries), tmp_path / "out", lambda d, t: seen.append((d, t)))
    for name, text in entries.items():
        assert (tmp_path / "out" / name).read_text() == text
    assert seen[-1] == (len(entries) + 0, len(entries)) or seen[-1][0] == seen[-1][1]


def test_the_window_hears_of_a_download_kept_from_an_earlier_try(tmp_path):
    c = TestClient(create_app())
    assert c.get("/api/state").json()["setup"]["ldraw_kept"] == {"bytes": 0, "whole": False}
    work = home() / "ldraw-download"
    work.mkdir(parents=True)
    (work / "complete.zip").write_bytes(b"PK" + b"\0" * 5000)
    assert c.get("/api/state").json()["setup"]["ldraw_kept"] == {"bytes": 5002, "whole": False}
    _big_zip(work / "complete.zip")
    kept = c.get("/api/state").json()["setup"]["ldraw_kept"]
    assert kept["whole"] and kept["bytes"] > 5002


# -- scripts/fetch_ldraw.py: the setup scripts' download while the rest installs ---------------------

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "fetch_ldraw.py"


def _script():
    import importlib.util
    spec = importlib.util.spec_from_file_location("fetch_ldraw", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_setup_download_looks_where_cxscale_looks():
    assert _script().LDRAW_GUESSES == REAL_GUESSES


def test_the_setup_download_finds_a_saved_library(tmp_path, monkeypatch):
    mod = _script()
    monkeypatch.setattr(mod, "LDRAW_GUESSES", [])
    monkeypatch.delenv("LDRAW_DIR", raising=False)
    assert mod.found() is None
    lib = tmp_path / "lib"
    (lib / "parts").mkdir(parents=True)
    st = settings.load()
    st.ldraw_dir = str(lib)
    settings.save(st)
    assert mod.found() == lib


def test_the_setup_download_fetches_carries_on_and_install_ldraw_unpacks_it(tmp_path, monkeypatch):
    import subprocess
    import sys

    data = _big_zip(tmp_path / "c.zip").read_bytes()
    srv = _Server(data, cut_at=len(data) // 2)
    monkeypatch.setenv("CXSCALE_LDRAW_URL", srv.url)
    try:
        first = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True, timeout=60)
        said = (home() / "ldraw-download" / "progress.txt").read_text()
        assert first.returncode == 1 and said.startswith("failed")
        second = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True, timeout=60)
    finally:
        srv.close()
    assert second.returncode == 0 and (home() / "ldraw-download" / "progress.txt").read_text() == "done"
    assert srv.asked[-1] == f"bytes={len(data) // 2}-"
    assert (home() / "ldraw-download" / "complete.zip").read_bytes() == data

    def boom(url, dest, progress):
        raise AssertionError("downloaded again")
    target = firstrun.install_ldraw(fetch=boom)
    assert (target / "parts" / "3001.dat").is_file()
    check = subprocess.run([sys.executable, str(SCRIPT), "--check"], capture_output=True, text=True, timeout=60)
    assert check.returncode == 0 and check.stdout.strip() == str(target)


# -- Blender, downloaded into CXscale's folder ----------------------------------------------------------
def _blender_tar(path: Path, extra=None) -> tuple[str, str, str]:
    """A small .tar.xz shaped like blender.org's: one folder with the program, a library and a link to it."""
    import hashlib
    import io
    import tarfile

    with tarfile.open(path, "w:xz") as tf:
        def add(name, data=b"", **kw):
            info = tarfile.TarInfo(name)
            for k, v in kw.items():
                setattr(info, k, v)
            info.size = len(data) if info.type == tarfile.REGTYPE else 0
            tf.addfile(info, io.BytesIO(data) if info.size else None)
        add("blender-9.9-linux-x64", type=tarfile.DIRTYPE, mode=0o755)
        add("blender-9.9-linux-x64/blender", b"#!/bin/sh\necho Blender 9.9\n", mode=0o755)
        add("blender-9.9-linux-x64/lib", type=tarfile.DIRTYPE, mode=0o755)
        add("blender-9.9-linux-x64/lib/libx.so.1.2", b"lib", mode=0o644)
        add("blender-9.9-linux-x64/lib/libx.so", type=tarfile.SYMTYPE, linkname="libx.so.1.2")
        for name, kw in (extra or {}).items():
            add(name, **kw)
    return "https://example.invalid/" + path.name, path.name, hashlib.sha256(path.read_bytes()).hexdigest()


def _copy_fetch(src: Path):
    def fetch(url, dest, progress):
        dest.write_bytes(src.read_bytes())
        progress(dest.stat().st_size, dest.stat().st_size)
    return fetch


def test_cxscale_can_download_blender_on_windows_and_linux_but_not_a_mac():
    assert firstrun.portable_blender("linux", "x86_64")[1].endswith("linux-x64.tar.xz")
    assert firstrun.portable_blender("win32", "AMD64")[1].endswith("windows-x64.zip")
    assert firstrun.portable_blender("darwin", "arm64") is None and firstrun.portable_blender("linux", "aarch64") is None
    url, name, sha = firstrun.portable_blender("linux", "x86_64")
    assert url == firstrun.BLENDER_RELEASES + name and firstrun.BLENDER_PORTABLE in name and len(sha) == 64


def test_blender_is_downloaded_checked_unpacked_and_remembered(tmp_path):
    release = _blender_tar(tmp_path / "blender-9.9-linux-x64.tar.xz")
    said = []
    exe = firstrun.install_blender(progress=lambda d, t, m: said.append(m), fetch=_copy_fetch(tmp_path / release[1]),
                                   release=release)
    assert exe == home() / "blender" / "blender-9.9-linux-x64" / "blender" and exe.is_file()
    assert (exe.parent / "lib" / "libx.so").resolve() == (exe.parent / "lib" / "libx.so.1.2").resolve()
    assert settings.load().blender_path == str(exe) and settings.blender_path() == exe
    assert "Checking the download" in said and "Unpacking Blender" in said and said[-1] == "Done"
    assert not (home() / "blender-download").exists()


def test_a_blender_download_that_isnt_blender_orgs_is_refused_and_thrown_away(tmp_path):
    url, name, _ = _blender_tar(tmp_path / "b.tar.xz")
    with pytest.raises(firstrun.SetupError, match="checksum"):
        firstrun.install_blender(fetch=_copy_fetch(tmp_path / name), release=(url, name, "0" * 64))
    assert not (home() / "blender-download" / name).exists() and not (home() / "blender").exists()
    assert settings.load().blender_path == ""


@pytest.mark.parametrize("entry", [{"../evil": {"type": b"0"[0:1]}},
                                   {"blender-9.9-linux-x64/escape": {"type": b"2", "linkname": "../../outside"}},
                                   {"blender-9.9-linux-x64/abs": {"type": b"2", "linkname": "/etc/passwd"}},
                                   {"blender-9.9-linux-x64/dev": {"type": b"3"}}])
def test_a_blender_archive_reaching_outside_its_folder_is_not_unpacked(tmp_path, entry):
    release = _blender_tar(tmp_path / "b.tar.xz", extra=entry)
    with pytest.raises(firstrun.SetupError, match="wasn't unpacked"):
        firstrun.install_blender(fetch=_copy_fetch(tmp_path / release[1]), release=release)
    assert not (tmp_path / "evil").exists() and not (home() / "blender").exists()


def test_blender_from_a_zip_on_windows(tmp_path):
    import hashlib
    z = make_zip(tmp_path / "blender-9.9-windows-x64.zip", {"blender-9.9-windows-x64/blender.exe": "MZ",
                                                             "blender-9.9-windows-x64/9.9/x.py": ""})
    release = ("https://example.invalid/z.zip", z.name, hashlib.sha256(z.read_bytes()).hexdigest())
    exe = firstrun.install_blender(fetch=_copy_fetch(z), release=release)
    assert exe.name == "blender.exe" and exe.parent.name == "blender-9.9-windows-x64"


def test_the_window_offers_to_download_blender_where_it_can(monkeypatch, tmp_path):
    c = TestClient(create_app())
    monkeypatch.setattr(firstrun, "portable_blender", lambda *a: ("u", "blender-4.2.23-linux-x64.tar.xz", "s"))
    assert c.get("/api/state", headers=H).json()["setup"]["blender_download"] == {"version": firstrun.BLENDER_PORTABLE,
                                                                                   "mb": firstrun.BLENDER_MB["linux"]}
    monkeypatch.setattr(firstrun, "portable_blender", lambda *a: None)
    assert c.get("/api/state", headers=H).json()["setup"]["blender_download"] is None
    r = c.post("/api/setup/blender-download", headers=H)
    assert r.status_code == 400 and "blender.org" in r.json()["detail"]


def test_the_window_downloads_blender_as_a_job(monkeypatch, tmp_path):
    release = _blender_tar(tmp_path / "blender-9.9-linux-x64.tar.xz")
    monkeypatch.setattr(firstrun, "portable_blender", lambda *a: release)
    monkeypatch.setattr(firstrun, "fetch_url", lambda u, d, p, what="": _copy_fetch(tmp_path / release[1])(u, d, p))
    c = TestClient(create_app())
    job = c.post("/api/setup/blender-download", headers=H).json()["job"]
    for _ in range(100):
        j = c.get(f"/api/jobs/{job}", headers=H).json()
        if j["state"] != "running":
            break
        time.sleep(0.05)
    assert j["state"] == "done" and j["result"]["blender"].endswith("blender")
    assert c.get("/api/state", headers=H).json()["setup"]["blender"] == j["result"]["blender"]


def test_setup_blender_downloads_it(capsys, monkeypatch, tmp_path):
    (tmp_path / "lib" / "parts").mkdir(parents=True)
    monkeypatch.setenv("LDRAW_DIR", str(tmp_path / "lib"))
    release = _blender_tar(tmp_path / "blender-9.9-linux-x64.tar.xz")
    monkeypatch.setattr(firstrun, "portable_blender", lambda *a: release)
    monkeypatch.setattr(firstrun, "fetch_url", lambda u, d, p, what="": _copy_fetch(tmp_path / release[1])(u, d, p))
    code, cap = run_cli(capsys, "setup")
    assert code == 1 and "cxscale setup --blender" in cap.out
    code, cap = run_cli(capsys, "setup", "--blender")
    assert code == 0 and "(downloaded)" in cap.out and "Downloading Blender" in cap.err
    assert settings.load().blender_path.endswith("blender")


def test_setup_blender_downloads_both_side_by_side(capsys, monkeypatch, tmp_path):
    import threading
    release = _blender_tar(tmp_path / "blender-9.9-linux-x64.tar.xz")
    ldraw_zip = make_zip(tmp_path / "c.zip")
    monkeypatch.setattr(firstrun, "portable_blender", lambda *a: release)
    blender_started = threading.Event()

    def fetch(url, dest, progress, what=""):
        if url == firstrun.LDRAW_URL:              # LDraw waits for Blender's download to have begun: side by side
            assert blender_started.wait(10), "Blender's download didn't start while LDraw's was going"
            fake_fetch(ldraw_zip)(url, dest, progress)
        else:
            blender_started.set()
            _copy_fetch(tmp_path / release[1])(url, dest, progress)
    monkeypatch.setattr(firstrun, "fetch_url", fetch)
    code, cap = run_cli(capsys, "setup", "--blender")
    assert code == 0 and "side by side" in cap.err and "LDraw: " in cap.err and "Blender: " in cap.err
    st = settings.load()                       # both saved: neither download's save undid the other's
    assert st.ldraw_dir == str(home() / "ldraw") and st.blender_path.endswith("blender")


def test_setup_blender_carries_on_with_blender_when_ldraw_fails(capsys, monkeypatch, tmp_path):
    release = _blender_tar(tmp_path / "blender-9.9-linux-x64.tar.xz")
    monkeypatch.setattr(firstrun, "portable_blender", lambda *a: release)

    def fetch(url, dest, progress, what=""):
        if url == firstrun.LDRAW_URL:
            raise firstrun.SetupError("no network")
        _copy_fetch(tmp_path / release[1])(url, dest, progress)
    monkeypatch.setattr(firstrun, "fetch_url", fetch)
    code, cap = run_cli(capsys, "setup", "--blender", "--json")
    data = json.loads(cap.out)
    assert code == 1 and data["error"] == "no network" and data["blender"].endswith("blender")
    assert settings.load().blender_path == data["blender"] and settings.load().ldraw_dir == ""


def test_settings_changed_at_once_keep_both_changes():
    import threading

    def change(field, value):
        for _ in range(30):
            with settings.changing() as s:
                setattr(s, field, value)
    a = threading.Thread(target=change, args=("ldraw_dir", "/lib"))
    b = threading.Thread(target=change, args=("blender_path", "/bin/blender"))
    a.start(), b.start(), a.join(), b.join()
    st = settings.load()
    assert st.ldraw_dir == "/lib" and st.blender_path == "/bin/blender"
    assert not list(home().glob(".settings.json.*.tmp"))
