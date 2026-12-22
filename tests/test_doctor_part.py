import json
from pathlib import Path

import pytest

from cxscale import __version__, cli
from cxscale.core import settings
from cxscale.library.build import PartBuilder

from .helpers import PassThroughRemesher, make_library


def run_cli(capsys, *argv) -> tuple[int, str]:
    with pytest.raises(SystemExit) as e:
        cli.main(list(argv))
    return e.value.code, capsys.readouterr().out


@pytest.fixture
def nothing_found(monkeypatch):
    """No guesses, so only what a test sets up can be found (the real machine may have both)."""
    monkeypatch.setattr(settings, "LDRAW_GUESSES", [])
    monkeypatch.setattr(settings, "BLENDER_GUESSES", [])


@pytest.fixture
def ldraw(tmp_path):
    (tmp_path / "ld" / "parts").mkdir(parents=True)
    return tmp_path / "ld"


@pytest.fixture
def blender(tmp_path):
    exe = tmp_path / "bl" / "blender.exe"
    exe.parent.mkdir()
    exe.write_text("")
    return exe


@pytest.fixture
def remeshed(monkeypatch, tmp_path):
    """The part command with the tiny library and a stand-in for Blender; the stand-in is returned."""
    remesher = PassThroughRemesher()
    real, library = PartBuilder, make_library(tmp_path / "ldraw")
    monkeypatch.setattr("cxscale.library.build.PartBuilder", lambda settings=None: real(
        settings, library=library, remesher=remesher, closed=False))      # the closed cube goes to the stand-in too
    return remesher


# -- doctor ----------------------------------------------------------------------------------------------------

def test_doctor_is_happy_when_ldraw_and_blender_are_found(capsys, monkeypatch, nothing_found, ldraw, blender):
    monkeypatch.setenv("LDRAW_DIR", str(ldraw))
    monkeypatch.setenv("BLENDER", str(blender))
    code, out = run_cli(capsys, "doctor")
    assert code == 0
    assert f"CXscale {__version__}" in out and f"LDraw:   {ldraw}" in out and f"Blender: {blender}" in out
    assert "NOT FOUND" not in out and "Bed:     256 x 256 x 256 mm" in out


def test_doctor_says_what_to_set_when_ldraw_is_missing(capsys, monkeypatch, nothing_found, blender):
    monkeypatch.setenv("BLENDER", str(blender))
    code, out = run_cli(capsys, "doctor")
    assert code == 1
    assert "LDraw:   NOT FOUND (set LDRAW_DIR, or ldraw_dir in settings.json)" in out and "NOT FOUND (set BLENDER" not in out


def test_doctor_says_what_to_set_when_blender_is_missing(capsys, monkeypatch, nothing_found, ldraw):
    monkeypatch.setenv("LDRAW_DIR", str(ldraw))
    code, out = run_cli(capsys, "doctor")
    assert code == 1
    assert "Blender: NOT FOUND (set BLENDER, or blender_path in settings.json)" in out and "LDraw:   NOT FOUND" not in out


def test_doctor_fails_with_both_missing(capsys, nothing_found):
    code, out = run_cli(capsys, "doctor")
    assert code == 1 and out.count("NOT FOUND") == 2


def test_doctor_does_not_take_a_folder_without_parts(capsys, monkeypatch, nothing_found, tmp_path, blender):
    (tmp_path / "empty").mkdir()
    monkeypatch.setenv("LDRAW_DIR", str(tmp_path / "empty"))
    monkeypatch.setenv("BLENDER", str(blender))
    code, out = run_cli(capsys, "doctor")
    assert code == 1 and "LDraw:   NOT FOUND" in out


def test_doctor_reads_the_settings_file_and_the_bed(capsys, nothing_found, ldraw, blender):
    settings.save(settings.Settings(ldraw_dir=str(ldraw), blender_path=str(blender), bed_mm=(180.0, 180.0, 150.5)))
    code, out = run_cli(capsys, "doctor")
    assert code == 0 and "Bed:     180 x 180 x 150.5 mm" in out


def test_doctor_json_when_everything_is_found(capsys, monkeypatch, nothing_found, ldraw, blender):
    from cxscale.core import report
    from cxscale.core.paths import home

    monkeypatch.setenv("LDRAW_DIR", str(ldraw))
    monkeypatch.setenv("BLENDER", str(blender))
    code, out = run_cli(capsys, "doctor", "--json")
    assert code == 0
    import platform

    assert json.loads(out) == {"version": __version__, "python": platform.python_version(),
                               "system": f"{platform.system()} {platform.release()} ({platform.machine()})",
                               # (written with ~ where they are in the home folder, as pytest's are on Windows)
                               "home": report.tidy(home()), "ldraw": report.tidy(ldraw), "blender": report.tidy(blender),
                               "bed_mm": [256.0, 256.0, 256.0]}


def test_doctor_json_gives_null_for_what_is_missing(capsys, nothing_found):
    code, out = run_cli(capsys, "doctor", "--json")
    data = json.loads(out)
    assert code == 1 and data["ldraw"] is None and data["blender"] is None


# -- part ------------------------------------------------------------------------------------------------------

def test_part_builds_one_part_and_says_where_the_stl_is(capsys, remeshed):
    code, out = run_cli(capsys, "part", "cube")
    lines = out.strip().splitlines()
    assert code == 0 and lines[0].startswith("cube Test Cube: ok, ") and "0 holes widened" in lines[0]
    assert lines[1].endswith("cube.stl") and "2x" in lines[1]
    assert Path(lines[1]).is_file() and remeshed.calls == 1


def test_part_is_twice_the_size_at_2x_and_defaults_to_normal(capsys, remeshed):
    code, out = run_cli(capsys, "part", "cube", "--json")
    r = json.loads(out)
    assert code == 0 and r["status"] == "ok" and r["watertight"]
    assert r["dims_mm"] == pytest.approx([16, 16, 16], abs=0.2)             # 20 LDU x 0.4 mm x 2
    assert "0.2mm" in r["file"]


def test_part_takes_a_scale_and_a_clearance(capsys, remeshed):
    code, out = run_cli(capsys, "part", "cube", "--scale", "3.5", "--clearance", "tight", "--json")
    r = json.loads(out)
    assert code == 0 and r["dims_mm"] == pytest.approx([28, 28, 28], abs=0.3)
    assert "3.5x" in r["file"] and "0.1mm" in r["file"]
    assert remeshed.voxels == [pytest.approx(0.18)]          # 3.5x: held at 3x's voxel (base_voxel)


def test_part_takes_a_negative_clearance_by_name_or_number(capsys, remeshed):
    code, out = run_cli(capsys, "part", "cube", "--clearance", "press", "--json")
    assert code == 0 and "-0.05mm" in json.loads(out)["file"]
    code, out = run_cli(capsys, "part", "cube", "--clearance", "-0.1", "--json")
    assert code == 0 and "-0.1mm" in json.loads(out)["file"]


def test_part_json_is_the_whole_result(capsys, remeshed):
    code, out = run_cli(capsys, "part", "cube", "--json")
    r = json.loads(out)
    assert code == 0 and r["pid"] == "cube" and r["name"] == "Test Cube" and r["studs_eased"] == 0
    assert r["error"] is None and r["file"].endswith("cube.stl")


def test_part_says_so_when_the_library_has_no_such_part(capsys, remeshed):
    code, out = run_cli(capsys, "part", "nosuchpart")
    assert code == 1 and out.startswith("nosuchpart: missing (") and remeshed.calls == 0    # (no gap for a name)


def test_part_json_for_an_unknown_part(capsys, remeshed):
    code, out = run_cli(capsys, "part", "nosuchpart", "--json")
    r = json.loads(out)
    assert code == 1 and r["status"] == "missing" and r["file"] is None and r["error"]


def test_part_refuses_an_id_that_is_not_valid(capsys, remeshed):
    code, out = run_cli(capsys, "part", "../etc/passwd")
    assert code == 1 and "not a valid part id" in out and remeshed.calls == 0


def test_part_refuses_a_scale_off_the_half_steps_and_an_unknown_clearance(capsys):
    for bad in (["--scale", "2.25"], ["--scale", "11"], ["--scale", "two"], ["--clearance", "sloppy"]):
        with pytest.raises(SystemExit) as e:
            cli.main(["part", "cube", *bad])
        assert e.value.code == 2
        assert "error: argument" in capsys.readouterr().err


def test_part_scale_may_carry_an_x(capsys, remeshed):
    code, out = run_cli(capsys, "part", "cube", "--scale", "3x", "--json")
    assert code == 0 and "3x" in json.loads(out)["file"]


def test_doctor_says_how_to_fix_what_is_missing(capsys, monkeypatch, nothing_found):
    from cxscale.core import firstrun

    monkeypatch.setattr(firstrun, "portable_blender", lambda *a: ("url", "file", "sha"))
    with pytest.raises(SystemExit) as e:
        cli.main(["doctor"])
    err = capsys.readouterr().err
    assert e.value.code == 1
    assert "`cxscale setup` downloads it" in err and "`cxscale setup --blender` downloads it" in err
    monkeypatch.setattr(firstrun, "portable_blender", lambda *a: None)
    with pytest.raises(SystemExit):
        cli.main(["doctor"])
    assert "blender.org" in capsys.readouterr().err


def test_a_report_writes_the_home_folder_as_a_tilde(monkeypatch, tmp_path):
    from cxscale.core import report

    monkeypatch.setattr(Path, "home", lambda: tmp_path / "alice")
    assert report.tidy(tmp_path / "alice" / ".cxscale" / "ldraw") == str(Path("~", ".cxscale", "ldraw"))   # (~\.cxscale\ldraw on Windows)
    assert report.tidy(tmp_path / "alice") == "~"
    assert report.tidy(tmp_path / "alicea" / "x") == str(tmp_path / "alicea" / "x")      # not a folder in it
    assert report.tidy("/opt/blender/blender") == "/opt/blender/blender" and report.tidy(None) is None


def test_the_window_gives_the_same_details(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from cxscale.app.server import create_app
    from cxscale.core import report

    monkeypatch.setenv("CXSCALE_HOME", str(tmp_path / "home"))
    got = TestClient(create_app()).get("/api/report", headers={"X-CXscale": "1"}).json()
    assert got == report.facts() and got["version"] == __version__ and "python" in got and "system" in got
