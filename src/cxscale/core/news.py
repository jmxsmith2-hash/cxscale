"""What's new: the changelog's newest entries, for the window's What's new note.

The changelog sits beside the package in a source checkout (which is how the setup scripts install CXscale), so it
is read from there; installed some other way, there is none and the window says nothing.
"""

from __future__ import annotations

import re
from pathlib import Path

KINDS = {"new": "New", "faster": "Faster", "changed": "Changed", "fixed": "Fixed"}
MOST_VERSIONS = 3                  # the newest entries kept: someone updating after longer sees the Learn page's list


def changelog_path() -> Path:
    """CHANGELOG.md at the top of the checkout this package runs from."""
    return Path(__file__).resolve().parents[3] / "CHANGELOG.md"


def plain(md: str) -> str:
    """Markdown's emphasis, code and links taken out: "**Undo** with [uv](https://…)" → "Undo with uv"."""
    md = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", md)
    md = md.replace("**", "").replace("`", "")
    return re.sub(r"\s+", " ", md).strip()


def parse(text: str, most: int = MOST_VERSIONS) -> list[dict]:
    """The changelog's ``most`` newest versions, each ``{"version", "date", "items": [{"kind", "title", "text"}]}``,
    newest first. An item is a bullet under a ### heading; its title is the bold words it starts with (a bullet
    without them is left out: the release's own summary)."""
    versions: list[dict] = []
    kind = None
    item: list[str] | None = None

    def close() -> None:
        nonlocal item
        if item is not None and versions and kind:
            whole = " ".join(item)
            m = re.match(r"\*\*(.+?)\*\*\s*(.*)", whole, re.S)
            if m:
                title = plain(m.group(1)).rstrip(".:")
                versions[-1]["items"].append({"kind": kind, "title": title, "text": plain(m.group(2))})
        item = None

    for line in text.splitlines():
        if line.startswith("## "):
            close()
            if len(versions) == most:
                break
            head = line[3:].strip()
            name, _, date = head.partition(" · ")
            versions.append({"version": name.strip(), "date": date.strip() or None, "items": []})
            kind = None
        elif line.startswith("### "):
            close()
            kind = KINDS.get(line[4:].strip().lower())
        elif line.startswith("- "):
            close()
            item = [line[2:].strip()]
        elif item is not None and line.startswith("  ") and line.strip():
            item.append(line.strip())
        elif not line.strip():
            close()
    else:
        close()
    return [v for v in versions if v["items"]]


def whats_new(path: Path | None = None) -> list[dict]:
    """``parse`` of the changelog, or nothing when there isn't one to read."""
    try:
        return parse((path or changelog_path()).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return []
