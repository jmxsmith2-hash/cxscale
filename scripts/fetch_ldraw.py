"""The LDraw parts library's download, started by the setup scripts while the rest of CXscale installs, so the two
don't wait for each other. Only the standard library: CXscale isn't installed yet when this runs.

    python scripts/fetch_ldraw.py --check    exit 0 (and print the folder) when CXscale will find a library already
    python scripts/fetch_ldraw.py            download complete.zip into <home>/ldraw-download/, carrying on from
                                             what an earlier try left; progress goes to progress.txt beside it

``cxscale setup`` then unpacks the finished zip without downloading it again (core/firstrun.py). The places looked
in are core/settings.py's LDRAW_GUESSES (tests/test_firstrun.py keeps the two lists the same).
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

LDRAW_URL = os.environ.get("CXSCALE_LDRAW_URL") or "https://library.ldraw.org/library/updates/complete.zip"   # (a mirror, or a test's server)
CHUNK = 1 << 20
LDRAW_GUESSES = [
    r"C:\Program Files\Studio 2.0\ldraw",
    r"C:\Program Files (x86)\Studio 2.0\ldraw",
    r"C:\LDraw",
    str(Path.home() / "LDraw"),
    "/Applications/Studio 2.0/ldraw",
    str(Path.home() / "ldraw"),
    "/usr/share/ldraw",
    "/usr/local/share/ldraw",
]


def home() -> Path:
    return Path(os.environ.get("CXSCALE_HOME") or Path.home() / ".cxscale")


def found() -> Path | None:
    """The library CXscale would use, as core/settings.py's ldraw_dir() looks for it, or None."""
    saved = ""
    try:
        saved = json.loads((home() / "settings.json").read_text(encoding="utf-8")).get("ldraw_dir") or ""
    except (OSError, ValueError, AttributeError):
        pass
    for cand in (saved, os.environ.get("LDRAW_DIR", ""), str(home() / "ldraw"), *LDRAW_GUESSES):
        if cand and (Path(cand) / "parts").is_dir():
            return Path(cand)
    return None


def fetch(dest: Path, said: Path) -> None:
    """``complete.zip`` into ``dest``, from where an earlier try stopped where the server allows; ``said`` gets
    "done total" (bytes) as it goes, and "done" or "failed: why" at the end."""
    have = dest.stat().st_size if dest.is_file() else 0
    headers = {"User-Agent": "CXscale-setup"}
    if have:
        headers["Range"] = f"bytes={have}-"
    last = 0.0
    try:
        try:
            r = urllib.request.urlopen(urllib.request.Request(LDRAW_URL, headers=headers), timeout=30)
        except urllib.error.HTTPError as e:
            if e.code == 416 and have:
                said.write_text("done")
                return
            raise
        with r:
            resumed = bool(have) and r.status == 206
            done = have if resumed else 0
            size = int(r.headers.get("Content-Length") or 0)
            total = size + done if size else 0
            with dest.open("ab" if resumed else "wb") as out:
                while chunk := r.read(CHUNK):
                    out.write(chunk)
                    done += len(chunk)
                    if time.monotonic() - last > 0.5:
                        said.write_text(f"{done} {total}")
                        last = time.monotonic()
            if total and done < total:
                raise OSError(f"the connection closed after {done // CHUNK} of {total // CHUNK} MB")
        said.write_text("done")
    except (urllib.error.URLError, OSError, ValueError) as e:
        said.write_text(f"failed: {e}")
        raise SystemExit(1) from None


def main(argv: list[str]) -> int:
    if "--check" in argv:
        where = found()
        if where:
            print(where)
        return 0 if where else 1
    work = home() / "ldraw-download"
    work.mkdir(parents=True, exist_ok=True)
    fetch(work / "complete.zip", work / "progress.txt")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
