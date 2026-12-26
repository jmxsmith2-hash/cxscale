"""Making a set from a parts list (Rebrickable/BrickLink CSV), a BrickLink wanted list (.xml), an LDraw model
(.ldr, .mpd), a BrickLink Studio model (.io), or Rebrickable's API for a set number (``from_rebrickable``, with
a key; ``catalog`` does the same with no key, from the files Rebrickable publishes).

A Studio .io is a zip with the model inside as LDraw text (``model.ldr``). Studio locks the zip with a
password that every Studio install uses and that Studio's own community tools publish; it is tried after
none. An .io that still can't be opened (a newer Studio's encryption) says to export the model as .ldr.
"""

from __future__ import annotations

import csv
import io
import json
import lzma
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
import zlib
from collections import Counter
from pathlib import Path

import numpy as np
from pydantic import BaseModel

from cxscale.core.partid import valid_pid
from cxscale.sets import colors
from cxscale.sets.model import MAX_QTY, SetDef, SetPart, Step, StepPiece, number_in

MAX_DEPTH = 12


class ImportError_(ValueError):
    """The file could not be read as a parts list or model."""


class Note(BaseModel):
    kind: str           # dropped | part_id | mold | plain | color_guess | color_unknown
    what: str           # the part or color as the source gave it
    used: str = ""      # what was used instead ("" when it was dropped)
    pieces: int = 0     # pieces it affects


class ImportReport(BaseModel):
    """What an import could not match, so nothing is dropped or guessed without saying. Pass one in and read it back."""
    notes: list[Note] = []

    def add(self, kind: str, what: str, used: str = "", pieces: int = 0) -> None:
        for n in self.notes:
            if (n.kind, n.what, n.used) == (kind, what, used):
                n.pieces += pieces
                return
        self.notes.append(Note(kind=kind, what=what, used=used, pieces=pieces))

    def lines(self) -> list[str]:
        """One plain line per note."""
        out = []
        for n in self.notes:
            many = f" ({n.pieces} piece{'' if n.pieces == 1 else 's'})" if n.pieces else ""
            if n.kind == "dropped":
                out.append(f"left out: {n.what}{many}: {n.used}")
            elif n.kind == "part_id":
                out.append(f"part {n.what}: not in your LDraw library and Rebrickable gives no LDraw number for it; "
                           f"kept as {n.used}{many}, so it will be missing from the build")
            elif n.kind == "mold":
                out.append(f"part {n.what}: not in your LDraw library; {n.used}, the same brick from another mold, "
                           f"is built in its place{many}")
            elif n.kind == "plain":
                out.append(f"part {n.what}: its print isn't in your LDraw library; {n.used} is built plain{many}")
            elif n.kind == "color_guess":
                out.append(f"color {n.what}: no LDraw match, used {n.used}{many}")
            else:
                out.append(f"color {n.what}: not known, left as unknown{many}")
        return out


def _pid_from_ref(ref: str) -> str:
    base = ref.replace("\\", "/").rsplit("/", 1)[-1].strip().lower()
    return base[:-4] if base.endswith(".dat") else base


def _qty(raw) -> tuple[int | None, str]:
    """A quantity as a parts list gives it ("2", "2.0"), or None and why it can't be used."""
    try:
        q = float(str(raw).strip())
    except (TypeError, ValueError):
        return None, "no usable quantity"
    if q != q or q in (float("inf"), float("-inf")):
        return None, "no usable quantity"
    if q < 1:
        return None, "quantity under 1"
    if q > MAX_QTY:
        return None, f"more than {MAX_QTY:,} pieces"
    return int(q), ""


def _first_why(report: ImportReport) -> str:
    n = next((n for n in report.notes if n.kind == "dropped"), None)
    return f" ({n.what}: {n.used})" if n else ""


def _dialect(text: str) -> str:
    """The CSV's separator: a comma, or the semicolon or tab a spreadsheet saves with in some countries."""
    head = next((line for line in text.splitlines() if line.strip()), "")
    counts = {d: head.count(d) for d in (",", ";", "\t")}
    best = max(counts, key=lambda d: counts[d])
    return best if counts[best] else ","


def from_csv(text: str, set_id: str, name: str, report: ImportReport | None = None) -> SetDef:
    """Columns (any case): Part or Part Num, Color, Quantity; spare parts are skipped. Separated by commas, or by
    semicolons or tabs (as a spreadsheet saves one in some countries)."""
    text = text.lstrip("﻿")
    body = "\n".join(line for line in text.splitlines() if line.strip())     # blank lines (before the header, say)
    rows = list(csv.DictReader(io.StringIO(body), delimiter=_dialect(body)))
    if not rows:
        raise ImportError_("the CSV has no rows")
    keys = {k.strip().lower().replace("_", " "): k for k in rows[0] if isinstance(k, str)}
    part_k = keys.get("part") or keys.get("part num") or keys.get("design id") or keys.get("partnum")
    qty_k = keys.get("quantity") or keys.get("qty")
    if not part_k or not qty_k:
        raise ImportError_("the CSV needs a Part column and a Quantity column")
    color_k = keys.get("color") or keys.get("colour")
    spare_k = keys.get("is spare") or keys.get("spare")
    report = report if report is not None else ImportReport()
    parts: list[SetPart] = []
    skipped: list[str] = []
    for r in rows:
        if spare_k and str(r.get(spare_k, "")).strip().lower() in ("true", "1", "yes"):
            continue
        pid = str(r.get(part_k) or "").strip().lower()
        qty, why = _qty(r.get(qty_k))
        if qty is None or not valid_pid(pid):
            skipped.append(pid or "?")
            report.add("dropped", pid or "?", why or "not a part number", qty or 0)
            continue
        raw = r.get(color_k) if color_k else None
        color = colors.normalize(raw)
        if color == colors.UNKNOWN and str(raw or "").strip().lower() not in ("", "unknown"):
            report.add("color_unknown", str(raw).strip(), pieces=qty)
        parts.append(SetPart(id=pid, qty=qty, color=color))
    if not parts:
        raise ImportError_("no usable rows in the CSV" + _first_why(report))
    s = SetDef(id=set_id, name=name, parts=parts)
    if skipped:
        s.notes = "Skipped rows: " + ", ".join(skipped[:20])
    return s


BRICKLINK_TYPES = {"M": "a mini figure", "S": "a set", "G": "gear", "B": "a book", "C": "a catalog",
                   "I": "instructions", "O": "a box", "U": "an unsorted lot"}


def from_bricklink_xml(text: str, set_id: str, name: str, report: ImportReport | None = None) -> SetDef:
    """A BrickLink wanted list or inventory (``<INVENTORY><ITEM>``, as BrickLink and Studio save one): each
    part's ``ITEMID``, its ``COLOR`` as BrickLink numbers colors, and its ``MINQTY`` (or ``QTY``). Items that
    aren't parts (mini figures, sets, gear) are left out and said."""
    text = text.lstrip("\ufeff")
    if re.search(r"<!(DOCTYPE|ENTITY)", text, re.IGNORECASE):
        raise ImportError_("the XML declares its own entities; save the wanted list from BrickLink again")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as e:
        raise ImportError_(f"the XML can't be read: {e}") from None
    for el in root.iter():                  # a namespace (``{http://...}ITEM``) doesn't change what an item is
        if isinstance(el.tag, str) and "}" in el.tag:
            el.tag = el.tag.rsplit("}", 1)[1]
    items = [root] if root.tag.upper() == "ITEM" else [el for el in root.iter() if el.tag.upper() == "ITEM"]
    if not items:
        raise ImportError_("the XML has no <ITEM>s: it isn't a BrickLink wanted list")
    report = report if report is not None else ImportReport()
    parts: list[SetPart] = []
    skipped: list[str] = []

    def field(item: ET.Element, *tags: str) -> str:
        for child in item:
            if child.tag.upper() in tags and (child.text or "").strip():
                return (child.text or "").strip()
        return ""

    for item in items:
        pid = field(item, "ITEMID").lower()
        kind = field(item, "ITEMTYPE").upper() or "P"
        qty, why = _qty(field(item, "MINQTY", "QTY", "QUANTITY") or "1")
        if kind != "P":
            report.add("dropped", pid or "?", f"{BRICKLINK_TYPES.get(kind, 'not a part')}, not a part", qty or 0)
            continue
        if qty is None or not valid_pid(pid):
            skipped.append(pid or "?")
            report.add("dropped", pid or "?", why or "not a part number", qty or 0)
            continue
        raw = field(item, "COLOR", "COLOR")
        color = colors.of_bricklink(raw)
        if color == colors.UNKNOWN and raw not in ("", "0"):
            report.add("color_unknown", f"BrickLink {raw}" if raw.isdigit() else raw, pieces=qty)
        parts.append(SetPart(id=pid, qty=qty, color=color))
    if not parts:
        raise ImportError_("no parts in the wanted list" + _first_why(report))
    s = SetDef(id=set_id, name=name, parts=parts)
    if skipped:
        s.notes = "Skipped items: " + ", ".join(skipped[:20])
    return s


def _sections(text: str) -> dict[str, list[tuple[str, str]]]:
    """An .mpd's files (or the whole .ldr as one): name -> [(color code, referenced file)]."""
    out: dict[str, list[tuple[str, str]]] = {}
    current = "main"
    out[current] = []
    first_named = False
    for raw in text.splitlines():
        t = raw.split()
        if not t:
            continue
        if t[0] == "0" and len(t) > 2 and t[1].upper() == "FILE":
            current = " ".join(t[2:]).strip().lower()
            if not first_named:
                first_named = True
                out.pop("main", None)     # the first FILE is the model; anything before it is a header
            out.setdefault(current, [])
        elif t[0] == "1" and len(t) >= 15:
            try:
                ok = all(np.isfinite([float(x) for x in t[2:14]]))
            except ValueError:
                ok = False
            # a line whose numbers can't be read places nothing (as an LDraw viewer has it): kept to be said
            out[current].append((t[1], " ".join(t[14:]).lower()) if ok else ("bad", " ".join(t[14:]).lower()))
    return out


def _step_sections(text: str) -> dict[str, list[tuple[str, tuple[str, np.ndarray, str] | None]]]:
    """Like :func:`_sections`, but keeping order and the step marks: name -> [("piece", (code, matrix, ref)) or ("step", None)]."""
    out: dict[str, list[tuple[str, tuple[str, np.ndarray, str] | None]]] = {}
    current = "main"
    out[current] = []
    first_named = False
    for raw in text.splitlines():
        t = raw.split()
        if not t:
            continue
        if t[0] == "0" and len(t) > 2 and t[1].upper() == "FILE":
            current = " ".join(t[2:]).strip().lower()
            if not first_named:
                first_named = True
                out.pop("main", None)
            out.setdefault(current, [])
        elif t[0] == "0" and len(t) > 1 and t[1].upper() in ("STEP", "ROTSTEP"):
            out[current].append(("step", None))
        elif t[0] == "1" and len(t) >= 15:
            try:
                v = [float(x) for x in t[2:14]]
            except ValueError:
                continue
            if not all(np.isfinite(v)):         # nan or inf: no place to put it
                continue
            m = np.array([[v[3], v[4], v[5], v[0]], [v[6], v[7], v[8], v[1]], [v[9], v[10], v[11], v[2]],
                          [0.0, 0.0, 0.0, 1.0]])
            out[current].append(("piece", (t[1], m, " ".join(t[14:]).lower())))
    return out


def parse_steps(text: str) -> list[Step]:
    """The building steps of an LDraw model: the pieces each ``0 STEP`` (or ``0 ROTSTEP``) closes, in order.

    A sub-model (an .mpd file the model places) is built where it is placed: its own steps come first, as steps
    of their own and in the sub-model's order, then the step that places it carries on with its other pieces.
    The pieces left after a model's last STEP make a last step. Each piece's matrix is its placement in the
    main model, sub-models' placements multiplied through. A model with no STEP lines is one step.
    """
    sections = _step_sections(text)
    main = next(iter(sections))
    steps: list[Step] = []

    def walk(section: str, parent: np.ndarray, inherit: str, depth: int) -> None:
        if depth > MAX_DEPTH:
            raise ImportError_("sub-models nest too deeply (or call themselves)")
        current: list[StepPiece] = []

        def close() -> None:
            nonlocal current
            if current:
                steps.append(Step(pieces=current))
            current = []

        for kind, item in sections[section]:
            if kind == "step":
                close()
                continue
            assert item is not None
            code, m, ref = item
            color = inherit if code in ("16", "24") else colors.normalize(code)
            world = parent @ m
            if ref in sections:
                walk(ref, world, color, depth + 1)
            else:
                pid = _pid_from_ref(ref)
                if valid_pid(pid):
                    current.append(StepPiece(id=pid, color=color, matrix=[round(float(x), 4) for x in world[:4].ravel()]))
        close()

    walk(main, np.eye(4), colors.UNKNOWN, 0)
    return steps


UNTITLED = re.compile(r"^(untitled( model)?|new model|model|main( model)?)$", re.I)   # (main: the official models' first file)
LDRAW_META = ("name:", "author:", "file", "nofile", "step", "!", "//", "bfc", "rotstep", "clear", "pause",
              "save", "write", "print", "ghost", "mlcad", "lpub", "buffexchange", "group")


def model_title(text: str) -> str:
    """The title LDraw puts on a model's first line (after ``0 FILE``), or "" when it has none or only says
    it is untitled, as Studio's and LDCad's new models do."""
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if not line.startswith("0"):
            return ""                       # a part or a command came first: the model has no title
        rest = line[1:].strip()
        if rest.lower().startswith("file "):
            continue                        # the .mpd's first file: its title is on the next line
        if not rest or rest.lower().startswith(LDRAW_META):
            return ""
        title = " ".join(rest.split())[:80].rstrip()     # (a set's name is at most 80 characters)
        return "" if UNTITLED.match(title) else title
    return ""


def from_ldr(text: str, set_id: str, name: str, report: ImportReport | None = None, fallback: str = "") -> SetDef:
    """Count the parts of a model, following sub-models, with each part's color. With no ``name``, the set
    takes the model's own title, else ``fallback`` (the file's name), else its id."""
    sections = _sections(text)
    main = next(iter(sections))
    report = report if report is not None else ImportReport()
    counts: Counter[tuple[str, str]] = Counter()

    def walk(section: str, mult: int, inherit: str, depth: int) -> None:
        if depth > MAX_DEPTH:
            raise ImportError_("sub-models nest too deeply (or call themselves)")
        for code, ref in sections[section]:
            if code == "bad":
                report.add("dropped", ref, "its line's numbers can't be read", mult)
                continue
            color = inherit if code in ("16", "24") else colors.normalize(code)
            if ref in sections:
                walk(ref, mult, color, depth + 1)
            else:
                pid = _pid_from_ref(ref)
                if valid_pid(pid):
                    counts[(pid, color)] += mult
                    if color == colors.UNKNOWN and code not in ("16", "24"):
                        report.add("color_unknown", f"code {code}", pieces=mult)
                    elif code.lower().startswith("0x"):
                        report.add("color_guess", code, color, mult)
                else:       # a custom or Studio-only part (or a line that isn't a part) has no LDraw file to use
                    report.add("dropped", ref, "not a part number CXscale can look up", mult)

    walk(main, 1, colors.UNKNOWN, 0)
    if not counts:
        raise ImportError_("no parts found: is this an .ldr or .mpd file?")
    parts = [SetPart(id=pid, qty=n, color=color) for (pid, color), n in sorted(counts.items())]
    steps = parse_steps(text)
    name = name or model_title(text) or fallback or set_id
    if len(steps) > 1:
        return SetDef(id=set_id, name=name, parts=parts, steps=steps)
    # no STEP lines: no building steps, but each piece still has its place (for the 3D model and the stickers)
    places = [st for st in steps if st.pieces]
    return SetDef(id=set_id, name=name, parts=parts, placed=places, placed_own=bool(places))


IO_PASSWORDS = (None, b"soho0909")
IO_MODELS = ("model.ldr", "model2.ldr")        # the model, then the copy newer Studios keep beside it
MAX_IO_BYTES = 64 * 1024 * 1024


def from_io(data: bytes, set_id: str, name: str, report: ImportReport | None = None, fallback: str = "") -> SetDef:
    """A BrickLink Studio .io: the LDraw model inside it, counted as :func:`from_ldr` counts one."""
    return from_ldr(io_text(data), set_id, name, report, fallback)


def io_text(data: bytes) -> str:
    """The LDraw model inside a BrickLink Studio .io."""
    export = "export the model from Studio as .ldr (File, Export as, LDraw) and import that"
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ImportError_(f"this .io isn't a Studio file CXscale can open: {export}") from None
    with z:
        names = {n.lower(): n for n in z.namelist()}
        inside = next((names[m] for m in IO_MODELS if m in names), None) or \
            next((n for low, n in names.items() if low.endswith((".ldr", ".mpd"))), None)
        if inside is None:
            raise ImportError_(f"no LDraw model in this .io: {export}")
        if z.getinfo(inside).file_size > MAX_IO_BYTES:
            raise ImportError_("the model in this .io is too big to read")
        for pwd in IO_PASSWORDS:
            try:
                raw = z.read(inside, pwd=pwd)
                break
            except RuntimeError:            # it needs a password, or another one
                continue
            except NotImplementedError:     # a newer encryption (or compression) than zipfile reads
                raise ImportError_(f"this .io uses an encryption CXscale can't read: {export}") from None
            except (zipfile.BadZipFile, zlib.error, lzma.LZMAError, EOFError, OSError):
                raise ImportError_(f"this .io is damaged (it may not have downloaded or copied whole): {export}") from None
        else:
            raise ImportError_(f"this .io is locked with a password CXscale doesn't know: {export}")
    return raw.decode("utf-8-sig", errors="replace")


def model_steps(filename: str, text: str = "", data: bytes | None = None) -> list[Step]:
    """Where a model file (.ldr, .mpd, or a Studio .io's bytes) puts each piece, step by step (one step when it has
    no STEP lines)."""
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext == "io":
        text = io_text(data or b"")
    elif ext not in ("ldr", "mpd", "dat"):
        raise ImportError_("a model file is an .ldr, .mpd or Studio .io")
    try:
        steps = [st for st in parse_steps(text) if st.pieces]
    except (ValueError, StopIteration, IndexError):
        steps = []
    if not steps:
        raise ImportError_("no pieces with places found: is this an .ldr, .mpd or .io model?")
    return steps


REBRICKABLE = "https://rebrickable.com/api/v3/lego"


def _get(url: str, key: str) -> dict:
    req = urllib.request.Request(url, headers={"Authorization": f"key {key}", "Accept": "application/json",
                                               "User-Agent": "CXscale"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:      # noqa: S310 - a fixed https host
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise ImportError_("Rebrickable refused the API key: check it (rebrickable.com, Settings, API)") from None
        if e.code == 404:
            raise ImportError_("Rebrickable has no set of that number (it ends in -1, like 42115-1)") from None
        raise ImportError_(f"Rebrickable answered {e.code}: try again later") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ImportError_(f"couldn't reach Rebrickable: {getattr(e, 'reason', e)}") from None


def _pages(url: str, key: str) -> list[dict]:
    out: list[dict] = []
    next_url: str | None = url
    while next_url:
        page = _get(next_url, key)
        out += page.get("results", [])
        next_url = page.get("next")
        if next_url and not next_url.startswith(REBRICKABLE):
            raise ImportError_("Rebrickable sent an unexpected link")
    return out


def _ldraw_id(part: dict) -> str:
    """Rebrickable's part, as LDraw numbers it when the two differ."""
    ext = (part.get("external_ids") or {}).get("LDraw") or []
    return str(ext[0] if ext else part.get("part_num", "")).strip().lower()


def _has_ldraw_id(part: dict) -> bool:
    return bool((part.get("external_ids") or {}).get("LDraw"))


def _ldraw_root() -> Path | None:
    from cxscale.core import settings
    return settings.ldraw_dir()


def _in_library(root: Path, pid: str) -> bool:
    return any((root / "parts" / f"{n}.dat").is_file() for n in dict.fromkeys((pid, pid.lower())))


def from_rebrickable(set_num: str, key: str, set_id: str | None = None,
                     report: ImportReport | None = None) -> SetDef:
    """The set's parts list from Rebrickable (spares left out, its minifigures' parts in), by set number."""
    num = number_in(set_num)
    if "-" not in num:
        num += "-1"
    q = urllib.parse.quote(num, safe="")
    info = _get(f"{REBRICKABLE}/sets/{q}/", key)
    report = report if report is not None else ImportReport()
    counts: Counter[tuple[str, str]] = Counter()
    skipped: list[str] = []
    root = _ldraw_root()

    def add(rows: list[dict], times: int) -> None:
        for r in rows:
            if r.get("is_spare"):
                continue
            part = r.get("part") or {}
            pid = _ldraw_id(part)
            qty = int(r.get("quantity", 1)) * times
            color = r.get("color") or {}
            ldraw_color = ((color.get("external_ids") or {}).get("LDraw") or {}).get("ext_ids") or []
            name = colors.normalize(ldraw_color[0]) if ldraw_color else colors.UNKNOWN
            if name == colors.UNKNOWN:      # no LDraw color (or one not in the table): go by Rebrickable's name
                name = colors.normalize(color.get("name"))
                cname = str(color.get("name") or color.get("id") or "?")
                if name == colors.UNKNOWN:
                    report.add("color_unknown", cname, pieces=qty)
                else:
                    report.add("color_guess", cname, name, qty)
            if not valid_pid(pid):
                skipped.append(pid or "?")
                report.add("dropped", pid or "?", "not a part number CXscale can look up", qty)
                continue
            # Rebrickable gives an LDraw number only where it differs from its own, so its own is usually right:
            # it is only worth saying when the library (if there is one) doesn't have it
            if not _has_ldraw_id(part) and root is not None and not _in_library(root, pid):
                report.add("part_id", str(part.get("part_num", pid)), pid, qty)
            counts[(pid, name)] += qty

    add(_pages(f"{REBRICKABLE}/sets/{q}/parts/?page_size=1000&inc_part_details=1", key), 1)
    for fig in _pages(f"{REBRICKABLE}/sets/{q}/minifigures/?page_size=1000", key):
        fq = urllib.parse.quote(str(fig.get("set_num", "")), safe="")
        if fq:
            add(_pages(f"{REBRICKABLE}/minifigures/{fq}/parts/?page_size=1000&inc_part_details=1", key),
                int(fig.get("quantity", 1)))
    if not counts:
        raise ImportError_(f"Rebrickable lists no parts for {num}")
    s = SetDef(id=set_id or num, name=str(info.get("name") or num),
               parts=[SetPart(id=pid, qty=n, color=c) for (pid, c), n in sorted(counts.items())])
    s.notes = f"From Rebrickable ({num}, {info.get('year', '')})."
    if skipped:
        s.notes += " Skipped: " + ", ".join(skipped[:20])
    return s


def from_text(text: str, set_id: str, name: str, filename: str, report: ImportReport | None = None) -> SetDef:
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext == "io":
        raise ImportError_("a Studio .io is a zip, not text: import it as a file (from_io)")
    stem = Path(filename).stem if filename else ""
    if ext in ("ldr", "mpd", "dat"):
        return from_ldr(text, set_id, name, report, fallback=stem)
    if ext == "csv":
        return from_csv(text, set_id, name or stem or set_id, report)
    if ext == "xml":
        return from_bricklink_xml(text, set_id, name or stem or set_id, report)
    raise ImportError_("use a .csv parts list, a BrickLink wanted list (.xml) or an .ldr/.mpd model")
