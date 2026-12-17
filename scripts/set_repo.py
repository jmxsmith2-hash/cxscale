"""Point every link in the repository at a new GitHub repository: python scripts/set_repo.py OWNER/NAME

The README's CI badge and clone command, and the project's URLs in pyproject.toml, name the repository. Run this
once after making the new repository, then commit. It changes only files git tracks, and says what it changed.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CURRENT = "jmxsmith2-hash/cxscale"      # what the links say now; this script rewrites itself too
SLUG = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}")


def main(argv: list[str]) -> int:
    if len(argv) != 1 or not SLUG.fullmatch(argv[0]) or argv[0].endswith(".git"):
        print(__doc__.strip().splitlines()[0])
        return 2
    new = argv[0]
    if new == CURRENT:
        print(f"The links already point at {new}.")
        return 0
    tracked = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    changed = []
    for name in filter(None, tracked.decode("utf-8").split("\0")):
        path = ROOT / name
        if not path.is_file() or path.suffix.lower() not in (".md", ".toml", ".py", ".yml", ".yaml", ".txt", ".cfg"):
            continue
        text = path.read_bytes().decode("utf-8")          # as bytes: the file keeps its own line endings
        if CURRENT in text:
            path.write_bytes(text.replace(CURRENT, new).encode("utf-8"))
            changed.append(name)
    for name in changed:
        print("  " + name)
    print(f"Pointed {len(changed)} files at github.com/{new}. Check with `git diff`, then commit.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
