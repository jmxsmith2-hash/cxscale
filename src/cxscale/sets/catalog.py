"""A set's parts list by its number with no account and no key, from the CSV files Rebrickable publishes for
download (rebrickable.com/downloads): free to use with Rebrickable named as the source, and to be downloaded by a
program at most once a day.

The files are kept in the cache and only read from then on. They are downloaded the first time a set is looked up,
and again when a number isn't in them and they are over a day old (a new set), or when they are a month old. A file
downloaded less than a day ago is not downloaded again, unless the copy turns out to be damaged.

Parts and colors are numbered as LDraw numbers them through Rebrickable's own mappings, as its API gives them.
"""

from __future__ import annotations

import csv
import gzip
import http.client
import json
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from collections import Counter
from collections.abc import Callable, Iterator
from pathlib import Path

from cxscale import __version__
from cxscale.core.partid import valid_pid
from cxscale.core.paths import cache_dir
from cxscale.sets import colors
from cxscale.sets.importers import ImportError_, ImportReport
from cxscale.sets.model import SetDef, SetPart, number_in

BASE = "https://cdn.rebrickable.com/media/downloads"
# each file and the columns read from it: a download without them is not taken
FILES = {
    "sets": ("set_num", "name", "year"),
    "inventories": ("id", "version", "set_num"),
    "inventory_parts": ("inventory_id", "part_num", "color_id", "quantity", "is_spare"),
    "inventory_minifigs": ("inventory_id", "fig_num", "quantity"),
    "inventory_sets": ("inventory_id", "set_num", "quantity"),
    "colors": ("id", "name"),
    "color_mappings": ("id", "ext_system", "ext_id"),
    "part_mappings": ("part_num", "ext_system", "ext_id"),
    "part_relationships": ("rel_type", "child_part_num", "parent_part_num"),
}
DAY = 86400.0
STALE = 30 * DAY                    # older than this, a newer copy is fetched (when it can be)
MAX_BYTES = 300 * 1024 * 1024       # no one file is anywhere near this
CHUNK = 256 * 1024
NUMBER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,29}$")
MAX_DEPTH = 4                       # sets packed inside sets
LDRAW = "ld"                        # LDraw, in the mappings' ext_system

_lock = threading.Lock()
_progress: dict = {}


class CatalogError(ImportError_):
    """The lists couldn't be downloaded or read."""


class NotListed(CatalogError):
    """The lists have no set of that number."""


def folder() -> Path:
    return cache_dir() / "rebrickable"


def progress() -> dict:
    """Where a download is (``{}`` when none is running): the file, its number of ``of``, and the bytes so far."""
    return dict(_progress)


def number(text: str) -> str:
    """A set number as Rebrickable writes it: ``42115`` or a link to its page is ``42115-1``."""
    n = number_in(text).strip()
    if not NUMBER.match(n):
        raise ImportError_(f"{text.strip()!r} isn't a set number (like 42115-1)")
    return n if "-" in n else n + "-1"


def fetched_at() -> float | None:
    """When the copy kept here was downloaded, or None when there is none (or not all of it)."""
    root = folder()
    if not all((root / f"{name}.csv.gz").is_file() for name in FILES):
        return None
    try:
        return float(json.loads((root / "fetched.json").read_text(encoding="utf-8"))["at"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _open(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": f"CXscale/{__version__}"})
    return urllib.request.urlopen(req, timeout=60)      # noqa: S310 - a fixed https host


def _check(path: Path, columns: tuple[str, ...]) -> None:
    """The download is a whole gzip of a CSV with the columns CXscale reads."""
    try:
        with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as f:
            head = next(csv.reader(f), [])
            while f.read(1 << 20):          # to the end: a cut download fails its checksum here
                pass
    except (OSError, EOFError, zlib.error, UnicodeDecodeError, csv.Error) as e:
        raise CatalogError(f"Rebrickable's {path.name.removesuffix('.part')} didn't download whole ({e}): try again") from None
    if not set(columns) <= set(head):
        raise CatalogError(f"Rebrickable's {path.name.removesuffix('.part')} isn't laid out as CXscale reads it: "
                           "add the set from a file for now, and report this")


def _download_one(name: str, dest: Path, index: int) -> None:
    part = dest.with_name(dest.name + ".part")
    try:
        with _open(f"{BASE}/{name}.csv.gz") as r:
            host = urllib.parse.urlsplit(r.geturl()).hostname or ""
            if not (host == "rebrickable.com" or host.endswith(".rebrickable.com")):
                raise CatalogError("Rebrickable sent the download somewhere else: not taken")
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            with part.open("wb") as out:
                while chunk := r.read(CHUNK):
                    done += len(chunk)
                    if done > MAX_BYTES:
                        raise CatalogError("Rebrickable sent more than a parts list's worth")
                    out.write(chunk)
                    _progress.update(file=name, index=index, of=len(FILES), done=done, total=total)
        _check(part, FILES[name])
        os.replace(part, dest)
    except urllib.error.HTTPError as e:
        raise CatalogError(f"Rebrickable answered {e.code} to the download: try again later") from None
    except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError) as e:
        raise CatalogError(f"couldn't download Rebrickable's parts lists: {getattr(e, 'reason', e)}") from None
    finally:
        part.unlink(missing_ok=True)


def download(now: Callable[[], float] = time.time) -> None:
    """Get a new copy of every file. They are gathered beside the kept ones and put in their place only once all are
    there, so a lookup never mixes two days' lists. A file gathered in the last day is not asked for again."""
    root = folder()
    new = root / "new"
    new.mkdir(parents=True, exist_ok=True)
    try:
        for index, name in enumerate(FILES, 1):
            dest = new / f"{name}.csv.gz"
            if dest.is_file() and now() - dest.stat().st_mtime < DAY:
                continue
            _download_one(name, dest, index)
        (root / "fetched.json").unlink(missing_ok=True)      # (stopped half way: the copy is not all one day's)
        for name in FILES:
            os.replace(new / f"{name}.csv.gz", root / f"{name}.csv.gz")
        (root / "fetched.json").write_text(json.dumps({"at": now()}), encoding="utf-8")
        shutil.rmtree(new, ignore_errors=True)
    finally:
        _progress.clear()


def _rows(name: str, column: str | None = None, wanted: set[str] | None = None) -> Iterator[dict[str, str]]:
    """A file's rows; with ``wanted``, only those whose ``column`` is one of them. When that is the file's first
    column the other lines are passed over unread, which is what makes a million lines quick."""
    path = folder() / f"{name}.csv.gz"
    try:
        with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as f:
            head = next(csv.reader([f.readline()]))
            lines: Iterator[str] = f
            if wanted is not None and column == head[0]:
                lines = (ln for ln in f if ln.partition(",")[0].strip('"') in wanted)
            for values in csv.reader(lines):
                row = dict(zip(head, values, strict=False))
                if wanted is None or row.get(column or "") in wanted:
                    yield row
    except (OSError, EOFError, zlib.error, UnicodeDecodeError, csv.Error, StopIteration) as e:
        (folder() / "fetched.json").unlink(missing_ok=True)      # damaged here: download it again next time
        raise CatalogError(f"the kept copy of {name}.csv can't be read ({e}): try again") from None


def _yes(text: str) -> bool:
    return text.strip().lower() in ("t", "true", "1", "yes")


def _count(text: str) -> int:
    try:
        return max(0, int(text))
    except ValueError:
        return 0


def _inventories(numbers: set[str]) -> dict[str, str]:
    """Each set's (or minifigure's) inventory id: its first version, the set as it came out."""
    best: dict[str, tuple[int, str]] = {}
    for r in _rows("inventories", "set_num", numbers):
        version = _count(r["version"])
        if r["set_num"] not in best or version < best[r["set_num"]][0]:
            best[r["set_num"]] = (version, r["id"])
    return {n: i for n, (_, i) in best.items()}


def _contents(set_num: str) -> Counter[tuple[str, str]]:
    """(Rebrickable part, Rebrickable color) -> pieces: the set's parts, spares left out, with its minifigures'
    parts and those of any sets packed inside it."""
    counts: Counter[tuple[str, str]] = Counter()
    wanted: dict[str, int] = {set_num: 1}       # number -> how many of it
    for _ in range(MAX_DEPTH):
        if not wanted:
            break
        ids = _inventories(set(wanted))
        times: Counter[str] = Counter()         # inventory id -> how many times over
        for n, i in ids.items():
            times[i] += wanted[n]
        for r in _rows("inventory_parts", "inventory_id", set(times)):
            qty = _count(r["quantity"])
            if qty and not _yes(r["is_spare"]):
                counts[(r["part_num"], r["color_id"])] += qty * times[r["inventory_id"]]
        inside: Counter[str] = Counter()
        for name, column in (("inventory_minifigs", "fig_num"), ("inventory_sets", "set_num")):
            for r in _rows(name, "inventory_id", set(times)):
                if r[column] != set_num:
                    inside[r[column]] += _count(r["quantity"]) * times[r["inventory_id"]]
        wanted = dict(inside)
    return counts


def _colors(ids: set[str], qty: Counter[str], report: ImportReport) -> dict[str, str]:
    """Rebrickable color id -> CXscale's color: by the LDraw code it maps to, else by its name."""
    codes: dict[str, list[tuple[bool, str]]] = {}
    for r in _rows("color_mappings", "id", ids):
        if r["ext_system"].strip().lower() in (LDRAW, "ldraw"):
            codes.setdefault(r["id"], []).append((not _yes(r.get("is_export_id", "")), r["ext_id"]))
    names = {r["id"]: r["name"] for r in _rows("colors", "id", ids)}
    out: dict[str, str] = {}
    for i in ids:
        found = next((c for _, code in sorted(codes.get(i, []), key=lambda t: t[0])
                      if (c := colors.normalize(code)) != colors.UNKNOWN), colors.UNKNOWN)
        if found == colors.UNKNOWN:
            label = names.get(i) or i
            found = colors.normalize(names.get(i))
            if found == colors.UNKNOWN:
                report.add("color_unknown", label, pieces=qty[i])
            else:
                report.add("color_guess", label, found, qty[i])
        out[i] = found
    return out


def _mappings(nums: set[str]) -> dict[str, list[str]]:
    """Rebrickable part -> the numbers LDraw has for it, the preferred first."""
    found: dict[str, list[tuple[bool, str]]] = {}
    for r in _rows("part_mappings", "part_num", nums):
        if r["ext_system"].strip().lower() in (LDRAW, "ldraw"):
            found.setdefault(r["part_num"], []).append((not _yes(r.get("is_export_id", "")), r["ext_id"].strip().lower()))
    return {n: [i for _, i in sorted(v, key=lambda t: t[0])] for n, v in found.items()}


def _relatives(nums: set[str]) -> dict[str, list[tuple[str, str]]]:
    """For parts LDraw doesn't have: the parts that can stand in, the closest first, as (kind, Rebrickable part).
    A mold or alternate is the same brick; the part a print or pattern is made on is that brick left plain."""
    found: dict[str, list[tuple[int, str, str]]] = {}
    for r in _rows("part_relationships"):
        kind, child, parent = r["rel_type"].strip().upper(), r["child_part_num"], r["parent_part_num"]
        if kind in ("M", "A"):
            for a, b in ((child, parent), (parent, child)):
                if a in nums:
                    found.setdefault(a, []).append((0 if kind == "M" else 1, "mold", b))
        elif kind in ("P", "T") and child in nums:
            found.setdefault(child, []).append((2, "plain", parent))
    return {n: [(k, p) for _, k, p in sorted(v)] for n, v in found.items()}


def _part_ids(nums: set[str], qty: Counter[str], root: Path | None, report: ImportReport) -> dict[str, str]:
    """Rebrickable part -> the part number to build. With an LDraw library to look in, a part it doesn't have is
    swapped for one it has that is the same brick (said in ``report``)."""
    from cxscale.sets.importers import _in_library

    mapped = _mappings(nums)

    def candidates(num: str) -> list[str]:
        return [c for c in dict.fromkeys([*mapped.get(num, []), num.strip().lower()]) if valid_pid(c)]

    def there(num: str) -> str:
        assert root is not None
        return next((c for c in candidates(num) if _in_library(root, c)), "")

    out: dict[str, str] = {}
    lost: set[str] = set()
    for n in nums:
        first = (candidates(n) or [""])[0]
        out[n] = first if root is None else there(n) or first
        if root is not None and not there(n):
            lost.add(n)
    if not lost:
        return out
    near = _relatives(lost)
    mapped.update(_mappings({p for v in near.values() for _, p in v} - set(mapped)))
    for n in sorted(lost):
        stand_in = next(((kind, c) for kind, p in near.get(n, []) if (c := there(p))), None)
        if stand_in is None:
            if out[n]:
                report.add("part_id", n, out[n], qty[n])
        else:
            out[n] = stand_in[1]
            report.add("plain" if stand_in[0] == "plain" else "mold", n, stand_in[1], qty[n])
    return out


def _read(num: str, set_id: str | None, root: Path | None, report: ImportReport) -> SetDef:
    info = next(_rows("sets", "set_num", {num}), None)
    if info is None:
        raise NotListed(f"Rebrickable lists no set {num}")
    counts = _contents(num)
    if not counts:
        raise NotListed(f"Rebrickable lists no parts for {num}")
    by_part: Counter[str] = Counter()
    by_color: Counter[str] = Counter()
    for (p, c), n in counts.items():
        by_part[p] += n
        by_color[c] += n
    ids = _part_ids(set(by_part), by_part, root, report)
    names = _colors(set(by_color), by_color, report)
    built: Counter[tuple[str, str]] = Counter()
    skipped: list[str] = []
    for (p, c), n in counts.items():
        if not ids.get(p):
            skipped.append(p)
            report.add("dropped", p, "not a part number CXscale can look up", n)
            continue
        built[(ids[p], names[c])] += n
    if not built:
        raise ImportError_(f"no part of {num} could be read")
    s = SetDef(id=set_id or num, name=(info.get("name") or num)[:80],
               parts=[SetPart(id=pid, qty=n, color=c) for (pid, c), n in sorted(built.items())])
    s.notes = f"From Rebrickable ({num}, {info.get('year', '')})."
    if skipped:
        s.notes += " Skipped: " + ", ".join(sorted(set(skipped))[:20])
    return s


def lookup(text: str, set_id: str | None = None, report: ImportReport | None = None,
           now: Callable[[], float] = time.time) -> SetDef:
    """The set of this number, from the kept lists, downloading them when there are none, when they are a month old,
    or when the number isn't in them and they are a day old. With a newer copy out of reach, the kept one is used."""
    from cxscale.core import settings

    num = number(text)
    report = report if report is not None else ImportReport()
    root = settings.ldraw_dir()
    with _lock:
        at = fetched_at()
        if at is None:
            download(now)
        elif now() - at > STALE:
            try:
                download(now)
            except CatalogError:
                pass
        try:
            return _read(num, set_id, root, report)
        except NotListed:
            at = fetched_at()
            if at is None or now() - at < DAY:
                raise
            report.notes.clear()
            download(now)
            return _read(num, set_id, root, report)


def find(text: str, set_id: str | None = None, report: ImportReport | None = None) -> SetDef:
    """The set of this number by whichever way answers: Rebrickable's API when a key is kept (it is live, and needs
    no download), else its published lists (:func:`lookup`), and when those can't answer either, the LDraw library's
    model of the set (about 1,500 sets, with their building steps). When none has it, the lists' own reason is
    given."""
    from cxscale.core import settings
    from cxscale.sets import importers, omr

    num = number(text)
    report = report if report is not None else ImportReport()
    if key := settings.rebrickable_key(settings.load()):
        try:
            return importers.from_rebrickable(num, key, set_id, report)
        except ValueError:                  # a key it no longer takes, or the API out of reach
            report.notes.clear()
    try:
        return lookup(num, set_id, report)
    except CatalogError as e:
        why = e
    report.notes.clear()
    try:
        found, name, model = omr.fetch(num)
        return importers.from_ldr(model, set_id or found.number, found.name, report, fallback=name)
    except (LookupError, omr.OmrError, ValueError):
        report.notes.clear()
    raise why
