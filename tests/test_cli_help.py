"""``cxscale -h`` lists every command once, in its group; a mistyped command gets the nearest real one."""
import pytest

from cxscale import cli


def test_every_command_is_in_one_group():
    names = set(cli.parser()._subparsers._group_actions[0].choices)
    grouped = [n for _, group in cli.COMMAND_GROUPS for n in group]
    assert sorted(grouped) == sorted(names) and len(grouped) == len(set(grouped))


def test_the_help_lists_them_by_group(capsys):
    with pytest.raises(SystemExit):
        cli.main(["-h"])
    out = capsys.readouterr().out
    assert "usage: cxscale [-h] [--version] <command> ..." in out
    assert out.index("Add a set") < out.index("    fetch") < out.index("Your sets") < out.index("    sets ")
    assert "{scales," not in out


def test_a_typo_gets_the_nearest_command(capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["biuld", "x"])
    assert e.value.code == 2
    assert "Did you mean cxscale build?" in capsys.readouterr().err


@pytest.mark.parametrize(("word", "meant"), [("check", "doctor"), ("install", "setup"), ("list", "sets"),
                                             ("LS", "sets"), ("start", "app")])
def test_a_word_people_try_gets_the_command_they_mean(capsys, word, meant):
    with pytest.raises(SystemExit):
        cli.main([word])
    assert f"Did you mean cxscale {meant}?" in capsys.readouterr().err


def test_the_aliases_name_real_commands_that_are_not_themselves_commands():
    assert set(cli.ALIASES.values()) <= set(cli.COMMANDS) and not set(cli.ALIASES) & set(cli.COMMANDS)


def test_asking_for_a_tutorial_finds_the_tour(capsys):
    with pytest.raises(SystemExit):
        cli.main(["tutorial"])
    assert "Did you mean cxscale tour?" in capsys.readouterr().err


def test_help_is_the_help(capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["help"])
    assert e.value.code == 0 and "Add a set" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        cli.main(["help", "build"])
    assert "usage: cxscale build" in capsys.readouterr().out


class _Terminal:
    """A stand-in for a terminal's stdout: what is printed, and isatty() as asked."""

    def __init__(self, tty: bool):
        self.tty, self.text = tty, []

    def write(self, s: str) -> int:
        self.text.append(s)
        return len(s)

    def flush(self) -> None:
        pass

    def isatty(self) -> bool:
        return self.tty


@pytest.mark.parametrize(("tty", "open_it", "said"), [(True, False, "Open that address in your browser."),
                                                       (True, True, "It opens in a window."), (False, False, None)])
def test_starting_the_app_at_a_terminal_says_where_to_begin(monkeypatch, tmp_path, tty, open_it, said):
    import argparse

    import uvicorn

    from cxscale.app import window

    monkeypatch.setenv("CXSCALE_HOME", str(tmp_path))
    monkeypatch.setattr(cli, "_port_free", lambda port: True)
    monkeypatch.setattr(uvicorn.Server, "run", lambda self: None)
    monkeypatch.setattr(window, "open_window", lambda *a, **k: None)
    out = _Terminal(tty)
    monkeypatch.setattr("sys.stdout", out)
    assert cli.cmd_app(argparse.Namespace(port=8799), open_it=open_it) == 0
    text = "".join(out.text)
    assert "CXscale on http://127.0.0.1:8799/" in text
    if said:
        assert said in text and "cxscale help" in text and "tour" in text
    else:
        assert "New to CXscale" not in text


def test_the_command_line_starts_without_the_3d_libraries():
    """Help, --version, sets, doctor and the like answer in a fraction of a second: making the command line (its help
    names the Bambu Lab printers) doesn't load trimesh, which takes a good part of a second."""
    import subprocess
    import sys

    code = ("import sys; from cxscale import cli\n"
            "try: cli.main(['--version'])\n"
            "except SystemExit: pass\n"
            "print(sorted(m for m in ('trimesh', 'scipy', 'manifold3d') if m in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip().splitlines()[-1] == "[]"


def test_no_sets_says_how_to_add_one_with_commands_that_are_there(capsys, monkeypatch):
    from cxscale.sets import store
    monkeypatch.setattr(store, "list_sets", lambda: [])
    with pytest.raises(SystemExit) as e:
        cli.main(["sets"])
    assert e.value.code == 0
    out = capsys.readouterr().out
    assert out.startswith("No sets yet.")
    names = set(cli.parser()._subparsers._group_actions[0].choices)
    named = [line.split()[1] for line in out.splitlines() if line.startswith("  cxscale ")]
    assert named == ["example", "fetch", "import"] and set(named) <= names
    with pytest.raises(SystemExit):
        cli.main(["sets", "--json"])
    assert capsys.readouterr().out.strip() == "[]"         # a script still gets []
