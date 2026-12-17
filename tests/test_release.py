"""A release hangs together: one version everywhere, its changelog section, and the release scripts (RELEASING.md)."""

import importlib.util
import re
import tomllib
from pathlib import Path

from cxscale import __version__

ROOT = Path(__file__).parents[1]


def _script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_version_is_the_same_everywhere_and_has_its_changelog_section():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["version"] == __version__
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    releases = re.findall(r"^## (\d+\.\d+\.\d+) · \d{4}-\d{2}-\d{2}$", changelog, re.M)
    assert releases[0] == __version__, "the newest release in CHANGELOG.md is not this version"
    assert changelog.index("## Unreleased") < changelog.index(f"## {__version__} ")


def test_release_notes_are_that_versions_section_only():
    notes = _script("release_notes").notes
    text = "# Changelog\n\n## Unreleased\n\n## 1.1.0 · 2027-01-02\n\n- new\n\n## 1.0.0 · 2026-11-28\n\n- old\n"
    assert notes("1.1.0", text) == "- new\n"
    assert notes("1.0.0", text) == "- old\n"
    assert notes("1.0", text) is None and notes("2.0.0", text) is None
    assert notes(__version__, (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))


def test_set_repo_takes_only_an_owner_and_name():
    slug = _script("set_repo").SLUG
    assert slug.fullmatch("you/cxscale") and slug.fullmatch("some-org/cx.scale_2")
    for bad in ("cxscale", "https://github.com/you/cxscale", "you/cx scale", "-you/cxscale", "you/cxscale/x"):
        assert not slug.fullmatch(bad), bad
