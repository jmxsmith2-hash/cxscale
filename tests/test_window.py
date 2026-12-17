"""Opening the window picks a browser and its arguments; no test here ever starts a real browser."""

import subprocess
import types
from pathlib import Path

import pytest

from cxscale.app import window

URL = "http://127.0.0.1:8765/"


def fake_exe(path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("")
    return str(path)


@pytest.fixture
def windows(monkeypatch, tmp_path):
    """Windows with three program folders of its own and no browser on the PATH; returns the folders."""
    monkeypatch.setattr(window, "sys", types.SimpleNamespace(platform="win32"))
    monkeypatch.setattr(window.shutil, "which", lambda name: None)
    bases = {"ProgramFiles(x86)": tmp_path / "x86", "ProgramFiles": tmp_path / "pf", "LOCALAPPDATA": tmp_path / "local"}
    for key, base in bases.items():
        monkeypatch.setenv(key, str(base))
    return bases


@pytest.fixture
def launched(monkeypatch):
    """Every Popen call is recorded instead of run."""
    calls = []
    monkeypatch.setattr(window.subprocess, "Popen", lambda args, **kw: calls.append((args, kw)))
    return calls


@pytest.fixture
def tabs(monkeypatch):
    """webbrowser.open is recorded instead of run."""
    opened = []
    monkeypatch.setattr("webbrowser.open", lambda url: opened.append(url) or True)
    return opened


EDGE = "Microsoft/Edge/Application/msedge.exe"
CHROME = "Google/Chrome/Application/chrome.exe"


def test_edge_is_found_in_program_files(windows):
    exe = fake_exe(windows["ProgramFiles"] / EDGE)
    assert window.app_browser() == exe


def test_chrome_is_found_when_there_is_no_edge(windows):
    exe = fake_exe(windows["LOCALAPPDATA"] / CHROME)
    assert window.app_browser() == exe


def test_edge_comes_before_chrome_in_the_same_folder(windows):
    chrome = fake_exe(windows["ProgramFiles"] / CHROME)
    edge = fake_exe(windows["ProgramFiles"] / EDGE)
    assert window.app_browser() == edge and edge != chrome


def test_program_files_x86_is_looked_in_first(windows):
    fake_exe(windows["ProgramFiles"] / EDGE)
    x86 = fake_exe(windows["ProgramFiles(x86)"] / EDGE)
    assert window.app_browser() == x86


def test_a_folder_with_the_browsers_name_is_not_a_browser(windows):
    (windows["ProgramFiles"] / EDGE).mkdir(parents=True)
    assert window.app_browser() is None


def test_nothing_is_found_when_there_is_no_edge_or_chrome_on_windows(windows):
    assert window.app_browser() is None


def test_windows_falls_back_to_a_browser_on_the_path(windows, monkeypatch):
    monkeypatch.setattr(window.shutil, "which", lambda name: "/usr/bin/chromium" if name == "chromium" else None)
    assert window.app_browser() == "/usr/bin/chromium"


def test_a_missing_environment_variable_is_skipped(windows, monkeypatch):
    monkeypatch.delenv("ProgramFiles(x86)")
    monkeypatch.delenv("LOCALAPPDATA")
    exe = fake_exe(windows["ProgramFiles"] / CHROME)
    assert window.app_browser() == exe


def test_a_mac_looks_for_chrome_then_edge(monkeypatch):
    monkeypatch.setattr(window, "sys", types.SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(window.shutil, "which", lambda name: None)
    there = {Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")}
    monkeypatch.setattr(window.Path, "is_file", lambda self: self in there)
    assert window.app_browser() == "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"
    there.add(Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"))
    assert window.app_browser() == "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def test_linux_takes_the_first_of_chrome_chromium_and_edge_on_the_path(monkeypatch):
    monkeypatch.setattr(window, "sys", types.SimpleNamespace(platform="linux"))
    on_path = {"chromium-browser": "/usr/bin/chromium-browser", "microsoft-edge": "/usr/bin/microsoft-edge"}
    monkeypatch.setattr(window.shutil, "which", lambda name: on_path.get(name))
    assert window.app_browser() == "/usr/bin/chromium-browser"
    monkeypatch.setattr(window.shutil, "which", lambda name: None)
    assert window.app_browser() is None


def test_the_window_is_the_page_as_an_app_with_its_own_profile(windows, launched, tabs, tmp_path):
    exe = fake_exe(windows["ProgramFiles"] / EDGE)
    assert window.open_window(URL, tmp_path / "profile") is True
    [(args, kw)] = launched
    assert args == [exe, f"--app={URL}", "--window-size=1100,860", f"--user-data-dir={tmp_path / 'profile'}",
                    "--no-first-run", "--no-default-browser-check"]
    assert kw["stdout"] == subprocess.DEVNULL and kw["stderr"] == subprocess.DEVNULL
    assert tabs == []


def test_a_browser_tab_is_the_fallback_when_there_is_no_edge_or_chrome(windows, launched, tabs, tmp_path):
    assert window.open_window(URL, tmp_path / "profile") is True
    assert launched == [] and tabs == [URL]


def test_a_browser_tab_is_the_fallback_when_the_browser_will_not_start(windows, monkeypatch, tabs, tmp_path):
    fake_exe(windows["ProgramFiles"] / EDGE)

    def refuse(args, **kw):
        raise OSError("no")

    monkeypatch.setattr(window.subprocess, "Popen", refuse)
    assert window.open_window(URL, tmp_path / "profile") is True
    assert tabs == [URL]


def test_the_fallback_says_when_not_even_a_tab_opened(windows, monkeypatch, launched, tmp_path):
    monkeypatch.setattr("webbrowser.open", lambda url: False)
    assert window.open_window(URL, tmp_path / "profile") is False


def test_a_folder_opens_in_explorer_on_windows(monkeypatch, tmp_path):
    shown = []
    monkeypatch.setattr(window, "sys", types.SimpleNamespace(platform="win32"))
    monkeypatch.setattr(window.os, "startfile", shown.append, raising=False)
    assert window.open_folder(tmp_path) is True and shown == [tmp_path]


@pytest.mark.parametrize("platform,opener", [("darwin", "open"), ("linux", "xdg-open")])
def test_a_folder_opens_with_the_file_manager_elsewhere(monkeypatch, launched, tmp_path, platform, opener):
    monkeypatch.setattr(window, "sys", types.SimpleNamespace(platform=platform))
    assert window.open_folder(tmp_path) is True
    assert launched[0][0] == [opener, str(tmp_path)]


def test_a_folder_that_will_not_open_is_reported(monkeypatch, tmp_path):
    def refuse(path):
        raise OSError("no")

    monkeypatch.setattr(window, "sys", types.SimpleNamespace(platform="win32"))
    monkeypatch.setattr(window.os, "startfile", refuse, raising=False)
    assert window.open_folder(tmp_path) is False
