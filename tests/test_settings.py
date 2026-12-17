import json

import pytest
from pydantic import ValidationError

from cxscale.core import settings
from cxscale.core.paths import home
from cxscale.core.settings import Settings


@pytest.fixture(autouse=True)
def no_guesses(monkeypatch):
    """Only what a test sets up can be found, not whatever this machine has."""
    monkeypatch.setattr(settings, "LDRAW_GUESSES", [])
    monkeypatch.setattr(settings, "BLENDER_GUESSES", [])


def library(path):
    (path / "parts").mkdir(parents=True)
    return path


def exe(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("")
    return path


# -- LDraw -----------------------------------------------------------------------------------------------------

def test_the_settings_file_comes_before_the_environment_for_ldraw(monkeypatch, tmp_path):
    mine, other = library(tmp_path / "mine"), library(tmp_path / "other")
    monkeypatch.setenv("LDRAW_DIR", str(other))
    assert settings.ldraw_dir(Settings(ldraw_dir=str(mine))) == mine


def test_the_environment_comes_before_the_guesses_for_ldraw(monkeypatch, tmp_path):
    env, guess = library(tmp_path / "env"), library(tmp_path / "guess")
    monkeypatch.setattr(settings, "LDRAW_GUESSES", [str(guess)])
    monkeypatch.setenv("LDRAW_DIR", str(env))
    assert settings.ldraw_dir(Settings()) == env


def test_the_first_guess_that_exists_is_taken_for_ldraw(monkeypatch, tmp_path):
    second, third = library(tmp_path / "second"), library(tmp_path / "third")
    monkeypatch.setattr(settings, "LDRAW_GUESSES", [str(tmp_path / "nowhere"), str(second), str(third)])
    assert settings.ldraw_dir(Settings()) == second


def test_a_folder_without_parts_is_not_ldraw(monkeypatch, tmp_path):
    (tmp_path / "bare").mkdir()
    real = library(tmp_path / "real")
    monkeypatch.setattr(settings, "LDRAW_GUESSES", [str(real)])
    monkeypatch.setenv("LDRAW_DIR", str(tmp_path / "bare"))
    assert settings.ldraw_dir(Settings(ldraw_dir=str(tmp_path / "bare"))) == real          # both skipped, the guess wins
    monkeypatch.setattr(settings, "LDRAW_GUESSES", [str(tmp_path / "bare")])
    assert settings.ldraw_dir(Settings()) is None


def test_a_file_called_parts_is_not_a_parts_folder(tmp_path):
    (tmp_path / "ld").mkdir()
    (tmp_path / "ld" / "parts").write_text("")
    assert settings.ldraw_dir(Settings(ldraw_dir=str(tmp_path / "ld"))) is None


def test_ldraw_is_none_when_nothing_is_set(tmp_path):
    assert settings.ldraw_dir(Settings()) is None


def test_ldraw_reads_the_saved_settings_when_none_are_passed(tmp_path):
    mine = library(tmp_path / "mine")
    settings.save(Settings(ldraw_dir=str(mine)))
    assert settings.ldraw_dir() == mine


# -- Blender ---------------------------------------------------------------------------------------------------

def test_the_settings_file_comes_before_the_environment_for_blender(monkeypatch, tmp_path):
    mine, other = exe(tmp_path / "mine" / "blender.exe"), exe(tmp_path / "other" / "blender.exe")
    monkeypatch.setenv("BLENDER", str(other))
    assert settings.blender_path(Settings(blender_path=str(mine))) == mine


def test_the_environment_comes_before_the_guesses_for_blender(monkeypatch, tmp_path):
    env, guess = exe(tmp_path / "env" / "blender.exe"), exe(tmp_path / "Blender 4.2" / "blender.exe")
    monkeypatch.setattr(settings, "BLENDER_GUESSES", [str(tmp_path / "Blender *" / "blender.exe")])
    monkeypatch.setenv("BLENDER", str(env))
    assert settings.blender_path(Settings()) == env and guess.is_file()


def test_a_setting_that_is_not_a_file_falls_through_to_the_next(monkeypatch, tmp_path):
    env = exe(tmp_path / "env" / "blender.exe")
    monkeypatch.setenv("BLENDER", str(env))
    assert settings.blender_path(Settings(blender_path=str(tmp_path / "gone.exe"))) == env
    monkeypatch.setenv("BLENDER", str(tmp_path / "env"))                    # a folder is not Blender either
    assert settings.blender_path(Settings()) is None


def test_the_newest_blender_wins_when_several_match_a_guess(monkeypatch, tmp_path):
    for v in ("3.6", "4.2", "4.0"):
        exe(tmp_path / f"Blender {v}" / "blender.exe")
    monkeypatch.setattr(settings, "BLENDER_GUESSES", [str(tmp_path / "Blender *" / "blender.exe")])
    assert settings.blender_path(Settings()) == tmp_path / "Blender 4.2" / "blender.exe"


def test_the_first_guess_with_a_match_is_used_for_blender(monkeypatch, tmp_path):
    exe(tmp_path / "a" / "Blender 5.0" / "blender.exe")
    only = exe(tmp_path / "b" / "blender")
    monkeypatch.setattr(settings, "BLENDER_GUESSES", [str(tmp_path / "none" / "*"), str(tmp_path / "b" / "blender"),
                                                       str(tmp_path / "a" / "Blender *" / "blender.exe")])
    assert settings.blender_path(Settings()) == only


def test_blender_is_none_when_nothing_matches(tmp_path):
    assert settings.blender_path(Settings()) is None


# -- load and save ---------------------------------------------------------------------------------------------

def test_a_missing_settings_file_gives_the_defaults():
    assert not (home() / "settings.json").exists()
    s = settings.load()
    assert s == Settings() and s.ams_slots == 4 and s.bed_mm == (256.0, 256.0, 256.0) and s.ldraw_dir == ""


@pytest.mark.parametrize("text", ["", "{not json", "[1, 2]", '{"ams_slots": 0}', '{"bed_mm": "wide"}', "\u0000\u0001"])
def test_a_corrupt_settings_file_gives_the_defaults(text):
    (home() / "settings.json").write_text(text, encoding="utf-8")
    assert settings.load() == Settings()


def test_a_settings_file_may_name_only_what_it_changes():
    (home() / "settings.json").write_text(json.dumps({"ams_slots": 8}), encoding="utf-8")
    s = settings.load()
    assert s.ams_slots == 8 and s.max_triangles == Settings().max_triangles


def test_saving_then_loading_gives_the_same_settings():
    s = Settings(ldraw_dir="C:/ld", blender_path="C:/b.exe", bed_mm=(180.0, 180.0, 180.0), ams_slots=8,
                 voxel_mm_per_scale=0.1, max_triangles=5000, max_voxels_across=300, filament_density_g_cm3=1.27,
                 infill_factor=0.2, prebuild_min_free_gb=5.0, flow_mm3_per_s=12.0)
    settings.save(s)
    assert settings.load() == s
    assert json.loads((home() / "settings.json").read_text(encoding="utf-8"))["ams_slots"] == 8


@pytest.mark.parametrize("bad", [
    {"ams_slots": 0}, {"ams_slots": -1}, {"voxel_mm_per_scale": 0}, {"max_triangles": 0}, {"max_voxels_across": 99},
    {"filament_density_g_cm3": 0}, {"infill_factor": 0}, {"infill_factor": 1.5}, {"prebuild_min_free_gb": -1},
    {"flow_mm3_per_s": 0}, {"bed_mm": (256.0, 256.0)}, {"bed_mm": "big"}, {"ams_slots": "many"},
])
def test_the_validators_refuse_bad_values(bad):
    with pytest.raises(ValidationError):
        Settings(**bad)


@pytest.mark.parametrize("edge", [{"ams_slots": 1}, {"max_voxels_across": 100}, {"infill_factor": 1}, {"prebuild_min_free_gb": 0}])
def test_the_validators_take_the_edges(edge):
    assert Settings(**edge)


def test_blender_4_10_is_newer_than_blender_4_2(tmp_path, monkeypatch):
    for version in ("4.2", "4.10", "4.9"):
        folder = tmp_path / f"Blender {version}"
        folder.mkdir()
        (folder / "blender.exe").write_text("")
    monkeypatch.setattr(settings, "BLENDER_GUESSES", [str(tmp_path / "Blender *" / "blender.exe")])
    assert settings.blender_path(Settings()) == tmp_path / "Blender 4.10" / "blender.exe"


def test_settings_saved_under_the_first_estimate_move_to_the_new_rate_once():

    old = {"flow_mm3_per_s": 6.0, "printer": "P2S",
           "printers": {"Mine": {"flow_mm3_per_s": 6.0}, "Tuned": {"flow_mm3_per_s": 4.5}}}
    up = settings._upgraded(old)
    assert up["flow_mm3_per_s"] == settings.FLOW and up["estimate_version"] == settings.ESTIMATE_VERSION
    assert up["printers"]["Mine"]["flow_mm3_per_s"] == settings.FLOW
    assert up["printers"]["Tuned"]["flow_mm3_per_s"] == 4.5                              # set by you: kept
    assert old["flow_mm3_per_s"] == 6.0                                                   # the dict read is left alone
    assert settings._upgraded(dict(up, flow_mm3_per_s=6.0))["flow_mm3_per_s"] == 6.0     # 6 set after: kept
    settings._file().parent.mkdir(parents=True, exist_ok=True)
    settings._file().write_text(json.dumps({"flow_mm3_per_s": 6.0}), encoding="utf-8")
    assert settings.load().flow_mm3_per_s == settings.FLOW
