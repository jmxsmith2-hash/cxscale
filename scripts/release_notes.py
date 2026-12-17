"""A release's notes from CHANGELOG.md, for GitHub: python scripts/release_notes.py 1.0.0 > NOTES.md"""

from __future__ import annotations

import re
import sys
from pathlib import Path

CHANGELOG = Path(__file__).resolve().parents[1] / "CHANGELOG.md"


def notes(version: str, text: str) -> str | None:
    """The section under ``## <version> ...``, up to the next release's heading, without its own heading."""
    m = re.search(rf"^## {re.escape(version)}(?: [^\n]*)?\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    return m[1].strip() + "\n" if m else None


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    out = notes(argv[0].lstrip("v"), CHANGELOG.read_text(encoding="utf-8"))
    if out is None:
        print(f"CHANGELOG.md has no section for {argv[0]}", file=sys.stderr)
        return 1
    sys.stdout.write(out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
