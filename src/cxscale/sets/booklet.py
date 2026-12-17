"""Building steps from a set's printed instructions: the pieces each step adds, for a set with no model file.

LEGO's instruction PDFs (lego.com) draw every step the same way: a box of the step's new pieces, each a small picture
with its count under it ("2x"), and the step's number in big type just below the box. Sub-assemblies have their own
smaller step numbers inside a frame. At the back of the last booklet is the set's parts list: each piece's picture,
its count and its element id. The text is real text and the pictures are separate images, so ``read_pdf`` reads all
of that by position (PyMuPDF):

1. counts: spans "2x" (``COUNT``); element ids: 6 to 7 digit spans on the parts list pages;
2. step numbers: whole numbers in the book's step-number type (the biggest type that most pages with counts have);
   sub-step numbers (smaller, still bigger than the counts) belong to the main step they sit in;
3. each count's picture: the image just above it (or, on a page with no separate images, the page drawn there);
4. each count's step: the step number nearest below its box, else the nearest on the page.

``match`` then sorts the pictures into pieces (the same image, or one that looks the same) and gives each piece one
part and colour of the set (``SetDef.parts``), by its count in the parts list, its colour and its outline against
the part's own outline drawn from LDraw. The answer is a ``booklet`` for the set and a ``Reading`` of how sure each
piece is; ``review_page`` shows both, picture beside part, and a step list (``to_csv``/``from_csv``) can be
fixed by hand and loaded again. ``check`` compares any booklet with the set's parts list.
"""

from __future__ import annotations

import csv
import html
import io
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from cxscale.sets import colors
from cxscale.sets.model import BookletStep, SetDef, SetPart

COUNT = re.compile(r"^(\d{1,3})\s*[x×X]$")
ELEMENT = re.compile(r"^\d{6,8}$")
NUMBER = re.compile(r"^\d{1,4}$")
CSV_HEADER = ["step", "part", "colour", "qty", "bag", "book", "page"]
DPI = 150                       # pictures are drawn from the page at this
MASK = 48                       # outlines are compared at this many pixels across
BIG_IMAGE = 0.4                 # an image wider or taller than this share of the page is a step's picture, not a piece
UNSURE = 0.35                   # a piece whose best part is nearer than this to its second best is marked unsure

Progress = Callable[[int, int, str], None]


# ---------------------------------------------------------------------------------------------- the step list file

@dataclass
class Check:
    """A booklet against the set's parts list."""
    over: list[str] = field(default_factory=list)      # pieces the steps use more of than the set has: errors
    unknown: list[str] = field(default_factory=list)   # pieces the set doesn't have at all: errors
    left: list[tuple[str, str, int]] = field(default_factory=list)  # (id, colour, copies) no step adds: spares

    @property
    def ok(self) -> bool:
        return not self.over and not self.unknown

    def lines(self) -> list[str]:
        out = [*self.unknown, *self.over]
        if self.left:
            n = sum(c for _, _, c in self.left)
            out.append(f"{n} piece{'' if n == 1 else 's'} in no step (they go on the plates after the last step): "
                       + ", ".join(f"{c} x {pid} {col}" for pid, col, c in self.left[:12])
                       + (" ..." if len(self.left) > 12 else ""))
        return out


def check(s: SetDef, booklet: Sequence[BookletStep]) -> Check:
    """What the booklet uses of the set's parts list: too many of a piece, a piece not in the set, and the rest."""
    have = {(p.id, p.color): p.qty for p in s.parts}
    used: dict[tuple[str, str], int] = {}
    for st in booklet:
        for p in st.parts:
            used[p.id, p.color] = used.get((p.id, p.color), 0) + p.qty
    out = Check()
    for key, n in used.items():
        if key not in have:
            out.unknown.append(f"{key[0]} in {key[1]}: the steps use {n}, the set has none")
        elif n > have[key]:
            out.over.append(f"{key[0]} in {key[1]}: the steps use {n}, the set has {have[key]}")
    out.left = [(pid, col, n - used.get((pid, col), 0)) for (pid, col), n in have.items()
                if n > used.get((pid, col), 0)]
    return out


def to_csv(s: SetDef, booklet: Sequence[BookletStep] | None = None) -> str:
    """The step list: a line for each part and colour each step adds (``CSV_HEADER``)."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(CSV_HEADER)
    for st in s.booklet if booklet is None else booklet:
        if not st.parts:
            w.writerow([st.number, "", "", 0, st.bag or "", st.book, st.page or ""])
        for p in st.parts:
            w.writerow([st.number, p.id, p.color, p.qty, st.bag or "", st.book, st.page or ""])
    return buf.getvalue()


class StepListError(ValueError):
    pass


def from_csv(text: str) -> list[BookletStep]:
    """A step list back (``to_csv``'s columns; "color" or "colour", and only step, part and qty are needed). Lines of
    one step need not be together, but steps come in the order they first appear."""
    rows = list(csv.DictReader(io.StringIO(text.lstrip("﻿"))))
    if not rows:
        raise StepListError("the step list is empty")
    keys = {k.strip().lower(): k for k in rows[0] if k}
    for need in ("step", "part"):
        if need not in keys:
            raise StepListError(f"the step list has no {need!r} column (it needs step, part, colour and qty)")

    def get(row: dict, name: str) -> str:
        k = keys.get(name) or (keys.get("color") if name == "colour" else None)
        return (row.get(k) or "").strip() if k else ""

    steps: dict[tuple[int, str], BookletStep] = {}
    for n, row in enumerate(rows, start=2):
        number = get(row, "step")
        if not number:
            raise StepListError(f"line {n}: no step")
        try:
            book = int(get(row, "book") or 1)
            page = int(get(row, "page") or 0)
            bag = int(b) if (b := get(row, "bag")) else None
            qty = int(get(row, "qty") or 1)
        except ValueError:
            raise StepListError(f"line {n}: book, page, bag and qty are whole numbers") from None
        st = steps.setdefault((book, number), BookletStep(number=number, book=book, page=page, bag=bag))
        pid = get(row, "part")
        if pid and qty > 0:
            try:
                st.parts.append(SetPart(id=pid, qty=qty, color=get(row, "colour") or colors.UNKNOWN))
            except ValueError as e:
                raise StepListError(f"line {n}: {e}") from None
    return list(steps.values())


# ------------------------------------------------------------------------------------------------ reading the PDF

@dataclass
class Span:
    text: str
    box: tuple[float, float, float, float]
    size: float


@dataclass
class Picture:
    """A piece's picture: drawn from the page, its outline (``mask``), median colour, and the image's digest."""
    page: int
    box: tuple[float, float, float, float]
    digest: str                     # the image's own (same image, same piece); "" for a part of a drawn page
    rgb: tuple[int, int, int]
    mask: np.ndarray                # MASK x MASK booleans, the piece's outline scaled to fill it
    png: bytes                      # the picture, for the review page
    aspect: float


@dataclass
class Callout:
    """One piece in a step's box: how many, its picture, and the step it goes with."""
    book: int
    page: int
    step: str
    count: int
    picture: Picture
    sub: bool = False               # in a sub-assembly (its own little step numbers)
    group: int = -1                 # its piece (``match``)


@dataclass
class Entry:
    """A line of the parts list at the back: how many of a piece the set has, its element id and its picture."""
    count: int
    element: str
    picture: Picture
    group: int = -1


@dataclass
class BookRead:
    book: int
    pages: int
    steps: list[tuple[str, int]]            # each main step's number and page, in order
    callouts: list[Callout]
    inventory: list[Entry]
    notes: list[str]


def _spans(page) -> list[Span]:
    out = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            for sp in line["spans"]:
                t = sp["text"].strip()
                if t:
                    out.append(Span(t, tuple(sp["bbox"]), round(sp["size"] * 2) / 2))
    # a count can come as two spans ("2" and "x"): join a number with an "x" just after it
    joined: list[Span] = []
    for sp in out:
        if joined and sp.text in ("x", "×", "X") and NUMBER.match(joined[-1].text) \
                and abs(sp.box[1] - joined[-1].box[1]) < 2 and 0 <= sp.box[0] - joined[-1].box[2] < 4:
            prev = joined.pop()
            joined.append(Span(prev.text + "x", (prev.box[0], prev.box[1], sp.box[2], max(prev.box[3], sp.box[3])),
                               prev.size))
        else:
            joined.append(sp)
    return joined


def _picture(page, number: int, box: tuple[float, float, float, float], digest: str) -> Picture | None:
    """The piece in ``box`` of the page, drawn: what differs from the box's edge colour is the piece."""
    import pymupdf

    x0, y0, x1, y1 = box
    if x1 - x0 < 2 or y1 - y0 < 2:
        return None
    pad = max(3.0, 0.1 * max(x1 - x0, y1 - y0))        # room round it: its edge is the background, not the piece
    clip = pymupdf.Rect(x0 - pad, y0 - pad, x1 + pad, y1 + pad) & page.rect
    pix = page.get_pixmap(clip=clip, dpi=DPI, alpha=False)
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    a = np.asarray(img, dtype=np.int16)
    edge = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
    bg = np.median(edge, axis=0)
    on = np.abs(a - bg).sum(axis=2) > 40
    if on.sum() < 12:
        return None
    ys, xs = np.nonzero(on)
    crop = on[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    med = np.median(a[on], axis=0)
    rgb = (int(med[0]), int(med[1]), int(med[2]))
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return Picture(page=number, box=box, digest=digest, rgb=rgb, mask=_square(crop), png=buf.getvalue(),
                   aspect=crop.shape[1] / crop.shape[0])


def _square(mask: np.ndarray) -> np.ndarray:
    """A mask scaled, keeping its shape, to fill ``MASK`` x ``MASK`` (centred)."""
    h, w = mask.shape
    k = MASK / max(h, w)
    small = Image.fromarray(mask.astype(np.uint8) * 255).resize((max(1, round(w * k)), max(1, round(h * k))),
                                                                  Image.Resampling.BILINEAR)
    out = Image.new("L", (MASK, MASK), 0)
    out.paste(small, ((MASK - small.width) // 2, (MASK - small.height) // 2))
    return np.asarray(out) > 100


def _boxes(page) -> list[tuple[float, float, float, float]]:
    """Filled shapes on the page that could be a step's parts box (not the whole page)."""
    w, h = page.rect.width, page.rect.height
    out = []
    for d in page.get_drawings():
        if d.get("fill") is None:
            continue
        r = d["rect"]
        if 10 < r.width < 0.95 * w and 10 < r.height < 0.95 * h:
            out.append((r.x0, r.y0, r.x1, r.y1))
    return out


def _inside(p: tuple[float, float, float, float], box: tuple[float, float, float, float], pad: float = 1.0) -> bool:
    return box[0] - pad <= p[0] and box[1] - pad <= p[1] and p[2] <= box[2] + pad and p[3] <= box[3] + pad


def _image_above(images: list[tuple[tuple[float, float, float, float], str]], sp: Span, page_w: float,
                 page_h: float, taken: set[int]) -> int | None:
    """The image a count is under: its bottom at or a little below the count's top, overlapping it sideways."""
    best, best_d = None, 1e9
    h = sp.box[3] - sp.box[1]
    for k, (b, _d) in enumerate(images):
        if k in taken or b[2] - b[0] > BIG_IMAGE * page_w or b[3] - b[1] > BIG_IMAGE * page_h:
            continue
        if b[3] > sp.box[1] + 0.8 * h or b[3] < sp.box[1] - 12 * h:
            continue
        if b[2] < sp.box[0] - 2 * h or b[0] > sp.box[2] + 2 * h:
            continue
        d = (sp.box[1] - b[3]) + 0.5 * abs(b[0] - sp.box[0])
        if d < best_d:
            best, best_d = k, d
    return best


class _Finder:
    """A page's images, and which of them a count has already been given."""

    def __init__(self, page, number: int) -> None:
        self.page, self.number = page, number
        self.w, self.h = page.rect.width, page.rect.height
        self.images = [(tuple(i["bbox"]), i["digest"].hex() if isinstance(i.get("digest"), bytes)
                        else str(i.get("digest") or "")) for i in page.get_image_info(hashes=True, xrefs=True)]
        self.taken: set[int] = set()
        self.drawn = 0                  # counts with no image above them: cut from the drawn page

    def picture(self, sp: Span) -> Picture | None:
        k = _image_above(self.images, sp, self.w, self.h, self.taken)
        if k is None:
            self.drawn += 1
            return _picture(self.page, self.number, _guess_box(sp), "")
        self.taken.add(k)
        box, digest = self.images[k]
        return _picture(self.page, self.number, box, digest)


def _guess_box(sp: Span) -> tuple[float, float, float, float]:
    """Where a count's piece is drawn when the page has no image there: a square-ish area just above it."""
    h = sp.box[3] - sp.box[1]
    return (sp.box[0] - 0.5 * h, sp.box[1] - 5 * h, sp.box[0] + 5 * h, sp.box[1] + 0.2 * h)


def _step_sizes(pages: list[list[Span]], with_counts: list[int]) -> tuple[float, float | None]:
    """The step numbers' type size, and the sub-steps' (None when there are none): the biggest size whole numbers
    have on at least a quarter of the pages with counts, then the next size down still bigger than the counts."""
    on_pages: dict[float, set[int]] = {}
    count_sizes = [sp.size for n in with_counts for sp in pages[n] if COUNT.match(sp.text)]
    floor = (np.median(count_sizes) if count_sizes else 6.0) * 1.25
    for n in with_counts:
        for sp in pages[n]:
            if NUMBER.match(sp.text) and sp.size > floor:
                on_pages.setdefault(sp.size, set()).add(n)
    if not on_pages:
        return 0.0, None
    need = max(1, len(with_counts) // 4)
    common = [s for s, ns in on_pages.items() if len(ns) >= need] or [max(on_pages, key=lambda s: len(on_pages[s]))]
    main = max(common)
    lower = [s for s, ns in on_pages.items() if floor < s < main * 0.9 and len(ns) >= 2]
    return main, max(lower) if lower else None


def read_pdf(source: Path | bytes, book: int = 1, progress: Progress | None = None) -> BookRead:
    """One booklet: its steps, the pieces each step's box shows, and its parts list if it has one."""
    import pymupdf

    doc = pymupdf.open(stream=source, filetype="pdf") if isinstance(source, bytes) else pymupdf.open(source)
    notes: list[str] = []
    pages = [_spans(doc[k]) for k in range(len(doc))]
    is_inventory = [sum(1 for sp in sps if ELEMENT.match(sp.text)) >= 4 and
                    sum(1 for sp in sps if COUNT.match(sp.text)) >= 4 for sps in pages]
    with_counts = [n for n, sps in enumerate(pages) if not is_inventory[n] and any(COUNT.match(sp.text) for sp in sps)]
    main_size, sub_size = _step_sizes(pages, with_counts)
    if not main_size:
        notes.append(f"book {book}: no step numbers found (the pages may be pictures only)")

    callouts: list[Callout] = []
    inventory: list[Entry] = []
    steps: list[tuple[str, int]] = []
    last_main: str | None = None
    pending: list[Callout] = []             # sub-assembly pieces before any main step: the first one's
    drawn_only = 0
    for n in range(len(doc)):
        page = doc[n]
        if progress:
            progress(n, len(doc), f"Reading book {book}, page {n + 1} of {len(doc)}")
        sps = pages[n]
        counts = [sp for sp in sps if COUNT.match(sp.text)]
        if not counts:
            continue
        finder = _Finder(page, n + 1)
        picture_for = finder.picture

        if is_inventory[n]:
            elements = [sp for sp in sps if ELEMENT.match(sp.text)]
            for el in elements:
                above = [c for c in counts if c.box[3] <= el.box[1] + 2 and abs(c.box[0] - el.box[0]) < 3 * (
                    el.box[3] - el.box[1]) and el.box[1] - c.box[3] < 4 * (el.box[3] - el.box[1])]
                if not above:
                    continue
                c = max(above, key=lambda c: c.box[3])
                pic = picture_for(c)
                if pic is not None:
                    inventory.append(Entry(int(COUNT.match(c.text).group(1)), el.text, pic))      # type: ignore[union-attr]
            drawn_only += finder.drawn
            continue

        bottom = 0.94 * page.rect.height    # (page numbers sit below this)
        mains = [sp for sp in sps if NUMBER.match(sp.text) and abs(sp.size - main_size) < 0.6 and sp.box[1] < bottom]
        subs = [sp for sp in sps if sub_size and NUMBER.match(sp.text) and abs(sp.size - sub_size) < 0.6
                and sp.box[1] < bottom]
        for sp in sorted(mains, key=lambda s: (s.box[1], s.box[0])):
            if not steps or sp.text != steps[-1][0]:
                steps.append((sp.text, n + 1))
        boxes = _boxes(page)
        for c in counts:
            pic = picture_for(c)
            if pic is None:
                notes.append(f"book {book} page {n + 1}: a count '{c.text}' with no piece drawn above it")
                continue
            holder = min((b for b in boxes if _inside(c.box, b)), key=lambda b: (b[2] - b[0]) * (b[3] - b[1]),
                         default=(pic.box[0], pic.box[1], c.box[2], c.box[3]))
            number, sub = _step_of(holder, mains, subs)
            if number is None:
                number = last_main
            co = Callout(book, n + 1, number or "", int(COUNT.match(c.text).group(1)), pic, sub)  # type: ignore[union-attr]
            if number is None:
                pending.append(co)
            else:
                callouts.append(co)
        if mains:
            last_main = max(mains, key=lambda s: (s.box[1], s.box[0])).text
            if pending:
                first = min(mains, key=lambda s: (s.box[1], s.box[0])).text
                for co in pending:
                    co.step = first
                callouts.extend(pending)
                pending = []
        drawn_only += finder.drawn
    callouts.extend(pending)
    if drawn_only:
        notes.append(f"book {book}: {drawn_only} piece{'s' if drawn_only > 1 else ''} had no image of its own, "
                     "so were cut from the drawn page (check them)")
    _check_order(steps, book, notes)
    return BookRead(book, len(doc), steps, callouts, inventory, notes)


def _step_of(box: tuple[float, float, float, float], mains: list[Span], subs: list[Span]) -> tuple[str | None, bool]:
    """The step a parts box belongs to: the number just below its left edge, else the nearest. A sub-step's box
    belongs to the main step it sits in: the nearest main number above it on the page."""
    def dist(sp: Span) -> float:
        dx, dy = sp.box[0] - box[0], sp.box[1] - box[3]
        return abs(dx) + (abs(dy) if dy >= -2 else 3 * abs(dy) + 50)
    near = sorted([(dist(sp), sp, False) for sp in mains] + [(dist(sp), sp, True) for sp in subs],
                  key=lambda t: t[0])
    if not near:
        return None, False
    _, sp, is_sub = near[0]
    if not is_sub:
        return sp.text, False
    above = [m for m in mains if m.box[1] <= sp.box[1] + 2]
    if above:
        return max(above, key=lambda m: (m.box[1], int(m.text))).text, True
    return None, True


def _check_order(steps: list[tuple[str, int]], book: int, notes: list[str]) -> None:
    nums = [int(s) for s, _ in steps]
    gaps = [(a, b) for a, b in zip(nums, nums[1:], strict=False) if b != a + 1]
    if gaps:
        notes.append(f"book {book}: the step numbers jump " + ", ".join(f"{a} to {b}" for a, b in gaps[:8])
                     + (" ..." if len(gaps) > 8 else "") + " (a step not read, or one read twice)")


# ----------------------------------------------------------------------------------------- pictures to set parts

def _hash_distance(a: Picture, b: Picture) -> float:
    """How different two pieces' pictures are: outline (share of pixels that differ) plus colour."""
    shape = float(np.mean(a.mask != b.mask))
    col = float(np.abs(np.subtract(a.rgb, b.rgb)).sum()) / 765
    return shape + col


def _groups(pictures: list[Picture], same: float = 0.12) -> list[int]:
    """A group number for each picture: the same image, or near enough the same outline and colour."""
    out: list[int] = []
    firsts: list[Picture] = []
    by_digest: dict[str, int] = {}
    for p in pictures:
        if p.digest and p.digest in by_digest:
            out.append(by_digest[p.digest])
            continue
        best = min(range(len(firsts)), key=lambda g: _hash_distance(p, firsts[g]), default=None)
        if best is not None and _hash_distance(p, firsts[best]) < same:
            g = best
        else:
            g = len(firsts)
            firsts.append(p)
        if p.digest:
            by_digest[p.digest] = g
        out.append(g)
    return out


def _lab(rgb: Sequence[float]) -> np.ndarray:
    from cxscale.minifigure.photo import lab

    return lab(np.asarray([rgb], dtype=np.float64))[0]


def _outlines(library, pid: str) -> list[np.ndarray]:
    """The part's outline seen as the instructions draw it, turned four ways and upside down: ``MASK`` squares."""
    from cxscale.sets import instructions

    tris = instructions._part_triangles(library, {}, pid, 400) if library is not None else None
    if tris is None:
        return []
    out = []
    for flip in (False, True):
        for quarter in range(4):
            a = quarter * np.pi / 2
            rot = np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
            if flip:
                rot = np.diag([1.0, -1.0, -1.0]) @ rot
            screen, _ = instructions._project(tris @ rot.T)
            lo, hi = screen.reshape(-1, 2).min(axis=0), screen.reshape(-1, 2).max(axis=0)
            span = max(float((hi - lo).max()), 1e-6)
            big = 4 * MASK
            img = Image.new("L", (big, big), 0)
            dr = ImageDraw.Draw(img)
            xy = (screen - lo) / span * (big - 1)
            for t in xy.reshape(-1, 6).tolist():
                dr.polygon(t, fill=255)
            m = np.asarray(img) > 0
            ys, xs = np.nonzero(m)
            if len(ys):
                out.append(_square(m[ys.min():ys.max() + 1, xs.min():xs.max() + 1]))
    return out


def _shape_cost(pic: Picture, outlines: list[np.ndarray]) -> float:
    """1 - the best overlap (intersection over union) of the picture's outline with one of the part's."""
    if not outlines:
        return 0.5
    best = 0.0
    for o in outlines:
        union = np.logical_or(o, pic.mask).sum()
        if union:
            best = max(best, np.logical_and(o, pic.mask).sum() / union)
    return 1.0 - float(best)


@dataclass
class Piece:
    """One kind of piece the booklet shows (pictures grouped), and the part of the set it was matched to."""
    group: int
    picture: Picture
    in_steps: int                   # copies the steps' boxes add up to
    in_list: int | None             # copies the parts list at the back says (None: not in it)
    element: str = ""
    part: tuple[str, str] | None = None     # (id, colour) of the set, or None when no part was left for it
    cost: float = 0.0
    margin: float = 0.0             # how much worse the second best part was
    others: list[tuple[str, str]] = field(default_factory=list)   # the next best parts, for the review

    @property
    def unsure(self) -> bool:
        return self.part is None or self.margin < UNSURE or (self.in_list is not None and self.in_list != self.in_steps)


@dataclass
class Reading:
    """What ``match`` made of a set's booklets."""
    books: list[BookRead]
    pieces: list[Piece]
    booklet: list[BookletStep]
    check: Check
    notes: list[str]

    def summary(self) -> str:
        unsure = sum(1 for p in self.pieces if p.unsure)
        return (f"{len(self.booklet)} steps, {sum(p.in_steps for p in self.pieces)} pieces in {len(self.pieces)} kinds"
                + (f"; {unsure} kind{'s' if unsure != 1 else ''} to check" if unsure else "; every kind matched"))


def match(s: SetDef, books: list[BookRead], library=None) -> Reading:
    """Give each kind of piece the booklets show a part and colour of the set, and make the set's booklet."""
    from scipy.optimize import linear_sum_assignment

    callouts = [c for b in books for c in b.callouts]
    entries = [e for b in books for e in b.inventory]
    groups = _groups([c.picture for c in callouts] + [e.picture for e in entries])
    for c, g in zip(callouts, groups[:len(callouts)], strict=True):
        c.group = g
    for e, g in zip(entries, groups[len(callouts):], strict=True):
        e.group = g
    pieces: dict[int, Piece] = {}
    for c in callouts:
        pc = pieces.setdefault(c.group, Piece(c.group, c.picture, 0, None))
        pc.in_steps += c.count
    for e in entries:
        pc = pieces.setdefault(e.group, Piece(e.group, e.picture, 0, None))
        pc.in_list = (pc.in_list or 0) + e.count
        pc.element = pc.element or e.element
    kinds = sorted(pieces.values(), key=lambda p: p.group)

    lines = [(p.id, p.color, p.qty) for p in s.parts]
    labs = [_lab(colors_rgb(c)) for _, c, _ in lines]
    shapes: dict[str, list[np.ndarray]] = {}
    cost = np.zeros((len(kinds), len(lines)))
    for i, pc in enumerate(kinds):
        want = pc.in_list if pc.in_list is not None else pc.in_steps
        lab = _lab(pc.picture.rgb)
        for j, (pid, _col, qty) in enumerate(lines):
            if pid not in shapes:
                shapes[pid] = _outlines(library, pid)
            colour = float(np.linalg.norm((lab - labs[j]) * [0.5, 1, 1])) / 40
            count = 0.0 if want == qty else min(1.5, 0.4 + abs(want - qty) / max(want, qty))
            cost[i, j] = colour + count + 1.2 * _shape_cost(pc.picture, shapes[pid])
    if kinds and lines:
        rows, cols = linear_sum_assignment(cost)
        for i, j in zip(rows, cols, strict=True):
            pc = kinds[i]
            pc.part, pc.cost = (lines[j][0], lines[j][1]), float(cost[i, j])
            order = np.argsort(cost[i])
            rest = [k for k in order if k != j]
            pc.margin = float(cost[i, rest[0]] - cost[i, j]) if rest else 9.0
            pc.others = [(lines[k][0], lines[k][1]) for k in rest[:4]]
    part_of = {pc.group: pc.part for pc in kinds}

    booklet: list[BookletStep] = []
    for b in books:
        index: dict[str, BookletStep] = {}
        for number, page in b.steps:
            index[number] = BookletStep(number=number, book=b.book, page=page)
            booklet.append(index[number])
        for c in b.callouts:
            part = part_of.get(c.group)
            if part is None:
                continue
            st = index.get(c.step)
            if st is None:
                st = index[c.step] = BookletStep(number=c.step or "?", book=b.book, page=c.page)
                booklet.append(st)
            st.parts.append(SetPart(id=part[0], color=part[1], qty=c.count))
    for st in booklet:                              # one line per part and colour in a step
        merged: dict[tuple[str, str], int] = {}
        for p in st.parts:
            merged[p.id, p.color] = merged.get((p.id, p.color), 0) + p.qty
        st.parts = [SetPart(id=k[0], color=k[1], qty=n) for k, n in merged.items()]
    notes = [n for b in books for n in b.notes]
    if not entries:
        notes.append("no parts list found at the back: the counts are the steps' own")
    return Reading(books, kinds, booklet, check(s, booklet), notes)


def colors_rgb(name: str) -> tuple[int, int, int]:
    h = colors.hex_of(name).lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def read(s: SetDef, pdfs: Sequence[Path | bytes], library=None, progress: Progress | None = None) -> Reading:
    """Read the set's booklets (in order: book 1 first) and match their pieces to its parts list."""
    books = [read_pdf(src, k, progress) for k, src in enumerate(pdfs, start=1)]
    return match(s, books, library)


# ----------------------------------------------------------------------------------------------- the review page

def review_page(s: SetDef, reading: Reading, folder: Path, library=None) -> Path:
    """``folder/review.html``: each kind of piece's picture beside the part it was matched to (unsure ones first),
    then each step's pieces. The pictures are files beside it."""
    folder.mkdir(parents=True, exist_ok=True)
    pics = folder / "pictures"
    pics.mkdir(exist_ok=True)

    def name(pid: str) -> str:
        return library.name(library.resolve_part(pid) or pid) if library is not None else ""

    def sw(col: str) -> str:
        return f'<span class="sw" style="background:{colors.hex_of(col)}"></span>'

    rows = []
    for pc in sorted(reading.pieces, key=lambda p: (not p.unsure, p.group)):
        f = f"piece-{pc.group:03d}.png"
        (pics / f).write_bytes(pc.picture.png)
        part = (f"{sw(pc.part[1])}<b>{html.escape(pc.part[0])}</b> {html.escape(name(pc.part[0]))} "
                f"({html.escape(pc.part[1].replace('-', ' '))})" if pc.part else "<b>no part left for it</b>")
        counts = f"{pc.in_steps} in the steps" + (f", {pc.in_list} in the parts list" if pc.in_list is not None else "")
        others = ", ".join(f"{html.escape(a)} {html.escape(b)}" for a, b in pc.others[:3])
        rows.append(f'<tr class="{"unsure" if pc.unsure else ""}"><td><img src="pictures/{f}" alt=""></td>'
                    f"<td>{part}<br><small>{counts}{f'; element {pc.element}' if pc.element else ''}"
                    f"; page {pc.picture.page}; next best: {others}</small></td></tr>")
    steps = "".join(
        f"<li><b>Step {html.escape(st.label(len(reading.books)))}</b>"
        f"{f' (page {st.page})' if st.page else ''}: "
        + (", ".join(f"{p.qty} x {sw(p.color)}{html.escape(p.id)}" for p in st.parts) or "no new pieces")
        + "</li>" for st in reading.booklet)
    problems = "".join(f"<li>{html.escape(x)}</li>" for x in [*reading.check.lines(), *reading.notes])
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{html.escape(s.name)}: steps read</title>
<style>body{{font:15px/1.45 system-ui,sans-serif;margin:0;background:#f6f6f3;color:#1d1d1b}}
main{{max-width:960px;margin:0 auto;padding:16px}} td{{padding:4px 10px;vertical-align:middle;border-bottom:1px solid #ddd}}
img{{max-width:110px;max-height:90px}} tr.unsure{{background:#fff1d6}}
.sw{{display:inline-block;width:.9em;height:.9em;border:1px solid #888;border-radius:3px;margin:0 4px -1px 0}}
@media (prefers-color-scheme: dark){{body{{background:#1b1b19;color:#eee}} tr.unsure{{background:#4a3a14}}}}</style>
</head><body><main><h1>{html.escape(s.name)}: steps read from the instructions</h1>
<p>{html.escape(reading.summary())}. Pieces to check are first, shaded. To fix one, download the step list, change
its part or colour, and load it again.</p>
{f"<h2>To look at</h2><ul>{problems}</ul>" if problems else ""}
<h2>Pieces</h2><table>{''.join(rows)}</table><h2>Steps</h2><ol>{steps}</ol></main></body></html>"""
    out = folder / "review.html"
    out.write_text(page, encoding="utf-8")
    return out


# ------------------------------------------------------------------------------------------ for the window and CLI

def read_set(set_id: str, pdfs: Sequence[bytes], progress: Progress | None = None
             ) -> tuple[SetDef, Reading, Path]:
    """Read a set's booklets (book 1 first), keep them and the review page in ``store.booklet_dir``, and give the
    set the steps read. Returns the set, the reading and the review page."""
    from cxscale.sets import model3d, store

    s = store.get(set_id)
    folder = store.booklet_dir(s.id)
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("book-*.pdf"):
        old.unlink()
    for k, data in enumerate(pdfs, start=1):
        (folder / f"book-{k}.pdf").write_bytes(data)
    library = model3d._library()
    reading = read(s, list(pdfs), library, progress)
    if not reading.booklet:
        # Older booklets (before about 2010) are scanned pictures with no text and no parts boxes: nothing to read,
        # and the set keeps whatever steps it had (a step list written by hand, say)
        raise StepListError(PICTURES_ONLY)
    review = review_page(s, reading, folder, library)
    s = store.set_booklet(s.id, reading.booklet)
    return s, reading, review


PICTURES_ONLY = ("no step numbers could be read: these instructions are pictures only (older LEGO booklets are), "
                 "so the steps have to be written as a step list (CSV: step, part, colour, qty) and loaded; "
                 "the set's steps are unchanged")


def load_list(set_id: str, text: str) -> tuple[SetDef, Check]:
    """A step list (``from_csv``) as the set's steps; refused when it uses pieces the set hasn't got."""
    from cxscale.sets import store

    s = store.get(set_id)
    steps = from_csv(text)
    found = check(s, steps)
    if not found.ok:
        raise StepListError("; ".join([*found.unknown, *found.over][:6]))
    return store.set_booklet(s.id, steps), found
