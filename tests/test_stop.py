import json
import sys
import threading
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from cxscale import cli
from cxscale.app.server import create_app
from cxscale.core.paths import home
from cxscale.library import prebuild, remesh

from .test_prebuild import builder_for

H = {"X-CXscale": "1"}


def run_cli(capsys, *argv) -> tuple[int, str]:
    with pytest.raises(SystemExit) as e:
        cli.main(list(argv))
    return e.value.code, capsys.readouterr().out


def test_the_shutdown_route_needs_the_header_and_ends_the_server_loop():
    app = create_app()
    app.state.server = SimpleNamespace(should_exit=False)
    client = TestClient(app)
    assert client.post("/api/shutdown").status_code == 403 and app.state.server.should_exit is False
    assert client.post("/api/shutdown", headers=H).json() == {"stopping": True}
    assert app.state.server.should_exit is True


def test_stop_with_nothing_running_says_so_and_exits_0(capsys):
    code, out = run_cli(capsys, "--port", "1", "stop")
    assert code == 0 and out.strip() == "nothing running"
    code, out = run_cli(capsys, "--port", "1", "stop", "--json")
    assert code == 0 and json.loads(out) == {"stopped": []}


def test_a_stale_state_file_is_cleaned_up_and_nothing_is_killed(capsys, monkeypatch):
    (home() / "server.json").write_text(json.dumps({"pid": 999999999, "port": 1}), encoding="utf-8")
    (home() / "prebuild.running").write_text("999999999", encoding="utf-8")
    (home() / "prebuild.stop").write_text("stop", encoding="utf-8")
    def kill(pid, sig):
        if sig:
            pytest.fail("killed something")
        raise ProcessLookupError       # signal 0 only asks whether it is alive (how Linux checks): it isn't

    monkeypatch.setattr(cli.os, "kill", kill)
    code, out = run_cli(capsys, "--port", "1", "stop")      # never the usual port: a real app may be running there
    assert code == 0 and out.strip() == "nothing running"
    assert not list(home().glob("server.json")) and not list(home().glob("prebuild.*"))


def test_a_stale_state_file_does_not_hide_the_app_on_the_usual_port(capsys, monkeypatch):
    """The file names a port nothing answers on (its app was killed): the app on the usual port is still stopped."""
    (home() / "server.json").write_text(json.dumps({"pid": 999999999, "port": 4321}), encoding="utf-8")
    calls, up = [], [True]

    def fake(port, method, path, body=None):
        calls.append((port, path))
        if port != 5555:
            return None
        if path == "/api/shutdown":
            up[0] = False
            return {"stopping": True}
        if path == "/api/prebuild":
            return {"on": False}
        return {"cxscale": "x"} if up[0] else None

    monkeypatch.setattr(cli, "_http", fake)
    monkeypatch.setattr(cli.os, "kill", lambda *a: pytest.fail("killed something"))
    code, out = run_cli(capsys, "--port", "5555", "stop")
    assert code == 0 and "the app (port 5555)" in out and (5555, "/api/shutdown") in calls


def test_stop_switches_the_window_prebuild_off_then_shuts_the_server_down(capsys, monkeypatch):
    (home() / "server.json").write_text(json.dumps({"pid": 999999999, "port": 4321}), encoding="utf-8")
    calls = []
    up = [True]

    def fake(port, method, path, body=None):
        calls.append((port, method, path, body))
        if path == "/api/shutdown":
            up[0] = False
        if path == "/cxscale/ping":
            return {"cxscale": "x"} if up[0] else None
        if path == "/api/prebuild" and method == "GET":
            return {"on": True, "choice": {"on": True, "scale": 3.5, "clearance": "loose"}}
        return {}

    monkeypatch.setattr(cli, "_http", fake)
    code, out = run_cli(capsys, "stop")
    assert code == 0 and "the window's pre-build" in out and "the app (port 4321)" in out
    put = next(c for c in calls if c[1] == "PUT")
    assert put[3] == {"on": False, "scale": 3.5, "clearance": "loose", "solids": False, "fine": False}
    assert [c[2] for c in calls].index("/api/shutdown") > calls.index(put)       # switched off before shutting down
    assert not (home() / "server.json").exists()


def test_stop_ends_a_server_that_has_no_shutdown_route_by_its_pid(capsys, monkeypatch):
    (home() / "server.json").write_text(json.dumps({"pid": 4242, "port": 4321}), encoding="utf-8")
    killed = []
    up = [True]

    def fake(port, method, path, body=None):
        if path == "/cxscale/ping":
            return {"cxscale": "x"} if up[0] else None
        return None

    monkeypatch.setattr(cli, "_http", fake)
    monkeypatch.setattr(prebuild, "pid_alive", lambda pid: True)
    monkeypatch.setattr(cli.os, "kill", lambda pid, sig: (killed.append(pid), up.__setitem__(0, False)))
    code, out = run_cli(capsys, "stop")
    assert code == 0 and killed == [4242] and "the app" in out


def slow_prebuild(tmp_path, monkeypatch):
    """A pre-build whose first part waits on a gate, so there is time to stop it."""
    b = builder_for(tmp_path / "ld")
    gate = threading.Event()
    real = b.remesher
    b.remesher = lambda *a: (gate.wait(10), real(*a))[1]
    monkeypatch.setattr("cxscale.library.build.PartBuilder", lambda *a, **k: b)
    monkeypatch.setattr(cli, "POLL", 0.05)
    return gate


def test_the_stop_flag_ends_a_cli_prebuild_after_the_current_part(capsys, tmp_path, monkeypatch):
    gate = slow_prebuild(tmp_path, monkeypatch)
    seen = {}

    def stopper():
        time.sleep(0.4)
        seen["choice"] = prebuild.load_choice()
        seen["marker"] = prebuild.cli_running()
        prebuild.request_stop()
        for _ in range(200):                    # the run uses the flag up, then the part may finish
            if not (home() / "prebuild.stop").exists():
                break
            time.sleep(0.05)
        gate.set()

    t = threading.Thread(target=stopper)
    t.start()
    code, out = run_cli(capsys, "prebuild", "--scale", "4", "--clearance", "loose", "--json")
    t.join()
    assert code == 0 and json.loads(out)["state"] == "stopped" and json.loads(out)["done"] == 1
    assert seen["choice"] == {"on": True, "scale": 4.0, "clearance": "loose", "solids": False, "fine": False} and seen["marker"]
    assert prebuild.load_choice()["on"] is False                  # ended, so it is off, like switching it off in the window
    assert not (home() / "prebuild.stop").exists() and not (home() / "prebuild.running").exists()


def test_a_leftover_stop_flag_does_not_block_the_next_prebuild(capsys, tmp_path, monkeypatch):
    b = builder_for(tmp_path / "ld")
    monkeypatch.setattr("cxscale.library.build.PartBuilder", lambda *a, **k: b)
    monkeypatch.setattr(cli, "POLL", 0.05)
    prebuild.request_stop()
    code, out = run_cli(capsys, "prebuild", "--json")
    assert code == 0 and json.loads(out)["state"] == "done" and json.loads(out)["done"] == 9


def test_ctrl_c_stops_a_cli_prebuild_and_leaves_the_choice_off(capsys, tmp_path, monkeypatch):
    gate = slow_prebuild(tmp_path, monkeypatch)
    stopped = []
    monkeypatch.setattr(remesh, "stop_all", lambda *a: (stopped.append(1), gate.set()))
    real_sleep = time.sleep
    n = [0]

    def sleep(s):
        n[0] += 1
        if n[0] == 3:
            raise KeyboardInterrupt
        real_sleep(s)

    monkeypatch.setattr(cli.time, "sleep", sleep)
    code, out = run_cli(capsys, "prebuild", "--json")
    assert code == 0 and json.loads(out)["state"] == "stopped" and stopped == [1]
    assert prebuild.load_choice()["on"] is False


def fake_blender(tmp_path, monkeypatch, body: str) -> str:
    """A stand-in Blender: Python running ``body`` (it is called as: exe -b -P script -t 1 -- ...)."""
    script = tmp_path / "fake_blender.py"
    script.write_text(body, encoding="utf-8")
    monkeypatch.setattr(remesh, "BLENDER_SCRIPT", script)
    return sys.executable


def test_remesh_still_reads_the_output_and_raises_the_same_errors(tmp_path, monkeypatch):
    exe = fake_blender(tmp_path, monkeypatch, "print('REMESHED a.stl')\nprint('REMESHED b.stl')\nprint('ALL DONE')\n")
    assert remesh.remesh_folder(exe, tmp_path, tmp_path, 0.5, 100) == ["a.stl", "b.stl"]
    exe = fake_blender(tmp_path, monkeypatch, "import sys\nprint('oops', file=sys.stderr)\nsys.exit(3)\n")
    with pytest.raises(remesh.RemeshError, match="Blender did not finish:\noops"):
        remesh.remesh_folder(exe, tmp_path, tmp_path, 0.5, 100)
    with pytest.raises(remesh.RemeshError, match="could not run Blender"):
        remesh.remesh_folder(tmp_path / "nope.exe", tmp_path, tmp_path, 0.5, 100)
    exe = fake_blender(tmp_path, monkeypatch, "import time\ntime.sleep(60)\n")
    with pytest.raises(remesh.RemeshError, match="could not run Blender"):
        remesh.remesh_folder(exe, tmp_path, tmp_path, 0.5, 100, timeout=0.5)
    assert not remesh._running                           # a finished or timed-out Blender is not kept


def test_stop_all_ends_a_running_blender_and_empties_the_registry(tmp_path, monkeypatch):
    exe = fake_blender(tmp_path, monkeypatch, "import time\ntime.sleep(60)\n")
    errors = []

    def work():
        try:
            remesh.remesh_folder(exe, tmp_path, tmp_path, 0.5, 100)
        except remesh.RemeshError as e:
            errors.append(str(e))

    t = threading.Thread(target=work)
    t.start()
    for _ in range(100):
        if remesh._running:
            break
        time.sleep(0.05)
    assert len(remesh._running) == 1
    start = time.time()
    remesh.stop_all()
    t.join(10)
    assert not t.is_alive() and time.time() - start < 10
    assert errors and "did not finish" in errors[0] and not remesh._running


COPY_BLENDER = """import json, os, shutil, sys
src, dst = sys.argv[sys.argv.index('--') + 1:][:2]
os.makedirs(dst, exist_ok=True)
if os.path.basename(src) == FAIL:
    sys.exit(3)
seen = os.path.join(src, 'voxels.json')
for name in sorted(os.listdir(src)):
    if name.endswith('.stl'):
        shutil.copyfile(os.path.join(src, name), os.path.join(dst, name))
        print('REMESHED ' + name + (' voxels' if os.path.isfile(seen) else ''))
print('ALL DONE')
"""


def test_the_parts_are_shared_between_blenders_and_all_come_out(tmp_path, monkeypatch):
    exe = fake_blender(tmp_path, monkeypatch, "FAIL = ''\n" + COPY_BLENDER)
    src, dst = tmp_path / "raw", tmp_path / "out"
    src.mkdir()
    for i in range(9):
        (src / f"p{i}.stl").write_bytes(b"x" * (100 * (i + 1)))
    (src / "voxels.json").write_text("{}", encoding="utf-8")
    made = remesh.remesh_folder(exe, src, dst, 0.5, 100, workers=3)
    assert sorted(made) == [f"p{i}.stl" for i in range(9)]
    assert sorted(p.name for p in dst.iterdir()) == sorted(made)
    assert sorted(d.name for d in src.iterdir() if d.is_dir()) == ["_group0", "_group1", "_group2"]
    assert all((d / "voxels.json").is_file() for d in src.iterdir() if d.is_dir())     # each Blender gets the big parts' voxels


def test_a_blender_that_fails_loses_only_its_own_parts(tmp_path, monkeypatch):
    exe = fake_blender(tmp_path, monkeypatch, "FAIL = '_group1'\n" + COPY_BLENDER)
    src = tmp_path / "raw"
    src.mkdir()
    for i in range(4):
        (src / f"p{i}.stl").write_bytes(b"x" * 10)
    made = remesh.remesh_folder(exe, src, tmp_path / "out", 0.5, 100, workers=2)
    assert len(made) == 2
    exe = fake_blender(tmp_path, monkeypatch, "import sys\nsys.exit(3)\n")
    again = tmp_path / "raw2"
    again.mkdir()
    for i in range(4):
        (again / f"q{i}.stl").write_bytes(b"x")
    with pytest.raises(remesh.RemeshError):                 # every Blender failed: the error is raised as before
        remesh.remesh_folder(exe, again, tmp_path / "out2", 0.5, 100, workers=2)


def test_how_many_blenders_run_at_once(monkeypatch):
    assert remesh.workers_for(1, cpus=22) == 1           # a pre-build part, or one new part in a set
    assert remesh.workers_for(5, cpus=22) == 2
    assert remesh.workers_for(40, cpus=22) == remesh.MAX_WORKERS
    assert remesh.workers_for(40, cpus=4) == 4           # one core each: a Blender runs on one thread
    assert remesh.workers_for(40, cpus=2) == 2
    monkeypatch.setenv("CXSCALE_BLENDERS", "3")
    assert remesh.workers_for(40, cpus=22) == 3 and remesh.workers_for(4, cpus=22) == 2
