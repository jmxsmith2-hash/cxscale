"""What's new: the changelog's newest entries, read for the window."""

from pathlib import Path

from fastapi.testclient import TestClient

from cxscale.core import news

LOG = """# Changelog

## Unreleased

### New

- **Shiny thing.** It does
  [this](https://example.com) and `that`.
- Not bold: left out.

### Faster

- **Quicker.** Twice as quick.

## 1.1.0 · 2026-12-10

### Fixed

- **A bug:** gone.

## 1.0.0 · 2026-12-05

The first release.

- A summary bullet, not an entry.

### New

- **Old thing.** Old.
"""


def test_the_newest_versions_with_their_entries():
    got = news.parse(LOG)
    assert [(v["version"], v["date"]) for v in got] == [("Unreleased", None), ("1.1.0", "2026-12-10"),
                                                        ("1.0.0", "2026-12-05")]
    assert got[0]["items"] == [{"kind": "New", "title": "Shiny thing", "text": "It does this and that."},
                               {"kind": "Faster", "title": "Quicker", "text": "Twice as quick."}]
    assert got[1]["items"] == [{"kind": "Fixed", "title": "A bug", "text": "gone."}]
    assert got[2]["items"] == [{"kind": "New", "title": "Old thing", "text": "Old."}]     # not the summary bullet


def test_only_the_newest_are_kept():
    assert [v["version"] for v in news.parse(LOG, most=2)] == ["Unreleased", "1.1.0"]


def test_no_changelog_says_nothing(tmp_path):
    assert news.whats_new(tmp_path / "missing.md") == []


def test_the_real_changelog_is_found_and_read():
    assert news.changelog_path() == Path(__file__).resolve().parents[1] / "CHANGELOG.md"
    got = news.whats_new()
    assert got and all(it["title"] and it["kind"] in news.KINDS.values() for v in got for it in v["items"])


def test_the_window_reads_it():
    from cxscale.app.server import create_app

    r = TestClient(create_app()).get("/api/whats-new", headers={"X-CXscale": "1"}).json()
    assert r["versions"] and r["version"]
