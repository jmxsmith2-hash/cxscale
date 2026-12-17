"""A set's model found by its number: first on this computer, in the LDraw folders (BrickLink Studio's included),
then in the LDraw library's official models (the Official Model Repository, library.ldraw.org/omr), downloaded, to import as a set (building steps and all) or to put a parts list's
pieces in place in the 3D model (``store.place``).

The repository lists its sets 25 to a page in the order of their numbers, each linking to the set's page, which
links to its model file. So a set is found by a binary search of the list (about six pages for its 1,500 sets),
then its page, then the file. The sets seen on the way are kept in the cache (``omr_index.json``), so a set looked
up before (or near one) is found at once. Only the set number goes out; nothing about you.
"""

from __future__ import annotations

import html
import json
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from pydantic import BaseModel

from cxscale import __version__
from cxscale.core.paths import cache_dir
from cxscale.sets.model import number_in

BASE = "https://library.ldraw.org"
PER_PAGE = 25
INDEX_FILE = "omr_index.json"
INDEX_DAYS = 30             # how long a set seen in the list is trusted to be at its page
MAX_BYTES = 64 * 1024 * 1024
NUMBER = re.compile(r"^\d{1,7}(-\d{1,3})?$")
ROW = re.compile(r"record\.(\d+)\.column\.number.*?fi-ta-text-item[^>]*>\s*([^<]+?)\s*<", re.S)
NAME = re.compile(r"record\.(\d+)\.column\.name.*?fi-ta-text-item[^>]*>\s*([^<]+?)\s*<", re.S)
TOTAL = re.compile(r"of\s+([\d,]+)\s+results")
FILE = re.compile(r'href="(https://library\.ldraw\.org/media/omr_models/\d+/([^"?]+\.(?:mpd|ldr)))(?:\?[^"]*)?"', re.I)
PICTURE = re.compile(r'src="(https://library\.ldraw\.org/media/omr_models/\d+/([^"?/]+\.png))(?:\?[^"]*)?"', re.I)


class OmrError(Exception):
    """The repository couldn't be reached or read."""


class Found(BaseModel):
    number: str
    name: str = ""
    page: str               # the set's page on library.ldraw.org, or the file on this computer
    file: str = ""          # its model file
    where: str = "library"  # library (library.ldraw.org) | computer (an LDraw folder here)


MODEL_SUFFIXES = (".mpd", ".ldr", ".io")
SKIP_DIRS = {"parts", "p", "s", "48", "8", "textures", "unofficial", "lsynth"}     # parts, not models: thousands of files
MAX_FILES = 50_000          # looked at in a computer's LDraw folders before giving up
MAX_DEPTH = 4


def _named(stem: str, want: str) -> bool:
    """Is a file with this name (no suffix) the model of set ``want`` (``8017-1``)? ``8017-1``, ``8017``,
    ``8017-1 - Darth Vader's TIE Fighter``, ``8017 Darth Vader's TIE Fighter`` are; ``80170``, ``8017-2`` aren't."""
    s = stem.strip().lower()
    bare = want[:-2] if want.endswith("-1") else want
    return any(s == n or (s.startswith(n) and not s[len(n)].isalnum() and s[len(n)] != "-")
               for n in dict.fromkeys((want, bare)))


def local(number: str, roots: list | None = None):
    """The set's model file in the LDraw folders on this computer (the one CXscale uses, and BrickLink Studio's and
    the others it knows), or None. Files named after the set number count; the parts folders are skipped."""
    from pathlib import Path

    from cxscale.core import settings as settings_mod

    want = normalize(number)
    if roots is None:
        here = settings_mod.ldraw_dir()
        roots = [p for p in dict.fromkeys([here, *map(Path, settings_mod.LDRAW_GUESSES)]) if p is not None]
    seen = 0
    for root in roots:
        if not Path(root).is_dir():
            continue
        stack = [(Path(root), 0)]
        while stack:
            folder, depth = stack.pop()
            try:
                entries = sorted(folder.iterdir())
            except OSError:
                continue
            for e in entries:
                seen += 1
                if seen > MAX_FILES:
                    return None
                if e.is_dir():
                    if depth < MAX_DEPTH and e.name.lower() not in SKIP_DIRS:
                        stack.append((e, depth + 1))
                elif e.suffix.lower() in MODEL_SUFFIXES and _named(e.stem, want):
                    return e
    return None


def normalize(number: str) -> str:
    """A set number as the repository writes it: ``30434`` is ``30434-1``."""
    n = number_in(number).lower()
    if not NUMBER.match(n):
        raise ValueError(f"{number!r} isn't a set number (like 10019-1)")
    return n if "-" in n else n + "-1"


def guess(*texts: str) -> str:
    """The set number in a set's id or name, as the repository writes it ("" when there is none)."""
    for t in texts:
        m = re.search(r"(?<!\d)(\d{3,7})(-\d{1,3})?(?!\d)", t or "")
        if m:
            return m.group(1) + (m.group(2) or "-1")
    return ""


def _get(url: str, limit: int = 4 * 1024 * 1024) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": f"CXscale/{__version__}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = r.read(limit + 1)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        why = getattr(e, "reason", None) or e
        raise OmrError(f"couldn't reach library.ldraw.org ({why})") from None
    if len(data) > limit:
        raise OmrError("library.ldraw.org sent more than a model's worth")
    return data


def _rows(page: str) -> list[tuple[str, str, int]]:
    """(number, name, the set's page id) of each set on a page of the list, in its order."""
    names = {int(i): html.unescape(n) for i, n in NAME.findall(page)}
    return [(html.unescape(n).strip().lower(), names.get(int(i), ""), int(i)) for i, n in ROW.findall(page)]


def _index() -> dict:
    try:
        kept = json.loads((cache_dir() / INDEX_FILE).read_text(encoding="utf-8"))
        return kept if isinstance(kept, dict) and isinstance(kept.get("sets"), dict) else {"sets": {}}
    except (OSError, ValueError):
        return {"sets": {}}


def _keep(index: dict, rows: list[tuple[str, str, int]]) -> None:
    now = time.time()
    for number, name, sid in rows:
        index["sets"][number] = {"name": name, "id": sid, "at": now}
    try:
        (cache_dir() / INDEX_FILE).write_text(json.dumps(index), encoding="utf-8")
    except OSError:
        pass


def _order(number: str) -> tuple[int, ...]:
    """Where a set number comes in the repository's list: by number (106, 9396, 10133, 75895), not as text."""
    return tuple(int(n) for n in re.findall(r"\d+", number)) or (10**12,)   # no number at all: last


def find(number: str) -> Found | None:
    """The set's entry in the repository, or None when it has no model of that set."""
    want = normalize(number)
    index = _index()
    hit = index["sets"].get(want)
    if hit and time.time() - hit.get("at", 0) < INDEX_DAYS * 86400:
        return Found(number=want, name=hit["name"], page=f"{BASE}/omr/sets/{hit['id']}")
    pages: dict[int, list[tuple[str, str, int]]] = {}
    last = 1                                 # the list's last page, from the first page's count

    def page(n: int) -> list[tuple[str, str, int]]:
        nonlocal last
        if n not in pages:
            text = _get(f"{BASE}/omr/sets?page={n}").decode("utf-8", errors="replace")
            pages[n] = _rows(text)
            if n == 1 and (m := TOTAL.search(text)):
                last = max(1, math.ceil(int(m.group(1).replace(",", "")) / PER_PAGE))
            _keep(index, pages[n])
        return pages[n]

    if not page(1):
        raise OmrError("library.ldraw.org's list of sets has changed: it can't be read")
    lo, hi, at = 1, last, 1
    while lo <= hi:                          # the page whose numbers go around it
        at = (lo + hi) // 2
        rows = page(at)
        if not rows or _order(want) < _order(rows[0][0]):
            hi = at - 1
        elif _order(want) > _order(rows[-1][0]):
            lo = at + 1
        else:
            break
    for n in (at, at - 1, at + 1):           # and the pages beside it: the site may sort a little differently
        if 1 <= n <= last:
            for num, name, sid in page(n):
                if num == want:
                    return Found(number=want, name=name, page=f"{BASE}/omr/sets/{sid}")
    return None


def download(found: Found) -> tuple[str, str]:
    """(the model file's name, its text): the set's main model (named after its number) when it has several."""
    page = _get(found.page).decode("utf-8", errors="replace")
    files = FILE.findall(page)
    pictures = not files
    if pictures:            # the page as it is since 2026: each model's picture only, its file beside it (.mpd or .ldr)
        files = [(u.removesuffix(".png") + ".mpd", n.removesuffix(".png") + ".mpd") for u, n in PICTURE.findall(page)]
    if not files:
        raise OmrError(f"{found.number}'s page on library.ldraw.org has no model file to download")
    named = [(u, urllib.parse.unquote(n)) for u, n in dict.fromkeys(files)]
    stem = lambda n: n.rsplit(".", 1)[0].lower()        # noqa: E731
    url, name = next(((u, n) for u, n in named if stem(n) == found.number), None) or \
        next(((u, n) for u, n in named if stem(n).startswith(found.number)), named[0])
    try:
        raw = _get(html.unescape(url), MAX_BYTES)
    except OmrError:
        if not pictures:
            raise
        url, name = url.removesuffix(".mpd") + ".ldr", name.removesuffix(".mpd") + ".ldr"
        raw = _get(html.unescape(url), MAX_BYTES)
    text = raw.decode("utf-8-sig") if raw[:3] == b"\xef\xbb\xbf" or _utf8(raw) else raw.decode("latin-1")
    return name, text


def _utf8(raw: bytes) -> bool:
    try:
        raw.decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


def fetch(number: str) -> tuple[Found, str, str]:
    """The set's model, from this computer's LDraw folders (``local``) or else the repository: (its entry, the
    file's name, its text; a Studio .io's model as .mpd text). LookupError when neither has it."""
    from cxscale.sets import importers

    path = local(number)
    if path is not None:
        raw = path.read_bytes()
        if path.suffix.lower() == ".io":
            text, name = importers.io_text(raw), path.stem + ".mpd"
        else:
            text, name = raw.decode("utf-8-sig", errors="replace"), path.name
        title = importers.model_title(text) or path.stem
        return Found(number=normalize(number), name=title, page=str(path), file=path.name, where="computer"), name, text
    found = find(number)
    if found is None:
        raise LookupError(f"no model of {normalize(number)} in this computer's LDraw folders or the LDraw library's "
                          "official models")
    name, text = download(found)
    return found.model_copy(update={"file": name}), name, text
