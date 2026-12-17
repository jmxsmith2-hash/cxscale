"""Help rebuild a set's 3D model from its printed instructions, a step at a time.

A set read from LEGO's PDFs (``cxscale steps``) knows each step's pieces but not where they go. This keeps an
LDraw model of the set, one ``0 STEP`` per booklet step, and checks it as it grows:

    python scripts/rebuild_model.py page SET STEP             the booklet's page for that step, as a PNG
    python scripts/rebuild_model.py compare SET STEP MODEL.ldr  the page beside the model built up to that step
    python scripts/rebuild_model.py check SET MODEL.ldr       each step's pieces against the booklet, pieces
                                                              inside each other, pieces touching nothing
    python scripts/rebuild_model.py use SET MODEL.ldr         make it the set's model (its 3D model page, picture
                                                              instructions and stickers), keeping the booklet

Pictures go to the set's booklet folder (``~/.cxscale/booklets/SET/rebuild``). The checks are by each piece's box
(its LDraw triangles' bounds), shrunk a little so studs in tubes don't count as inside: good for bricks and plates
square to the model, rough for hinged or angled ones, which the pictures are for.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from cxscale.library.ldraw import Library
from cxscale.sets import importers, instructions, model3d, store
from cxscale.sets.model import SetDef, Step

STUD_IN = 4.0           # LDU: a box is shrunk this much a side before two are "inside" each other (a stud is 4 tall)
TOUCH = 1.0             # LDU: boxes this close touch


def _set(set_id: str) -> SetDef:
    s = store.get(set_id)
    if not s.booklet:
        raise SystemExit(f"{s.id} has no steps from its instructions: run cxscale steps {s.id} book1.pdf first")
    return s


def _folder(s: SetDef) -> Path:
    f = store.booklet_dir(s.id) / "rebuild"
    f.mkdir(parents=True, exist_ok=True)
    return f


def _index(s: SetDef, number: str, book: int) -> int:
    for i, st in enumerate(s.booklet):
        if st.number == number and st.book == book:
            return i
    raise SystemExit(f"no step {number} in book {book}")


def page_png(s: SetDef, i: int) -> Image.Image:
    import pymupdf

    st = s.booklet[i]
    pdf = store.booklet_dir(s.id) / f"book-{st.book}.pdf"
    doc = pymupdf.open(pdf)
    pix = doc[max(0, st.page - 1)].get_pixmap(dpi=110, alpha=False)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def _model(path: Path) -> list[Step]:
    steps = importers.model_steps(path.name, path.read_text(encoding="utf-8", errors="replace"))
    if not steps:
        raise SystemExit(f"{path} places no pieces")
    return steps


def compare(s: SetDef, i: int, path: Path) -> Path:
    library = model3d._library()
    if library is None:
        raise SystemExit("no LDraw library")
    steps = _model(path)
    upto = min(i, len(steps) - 1)
    drawing = instructions.prepare(steps[:upto + 1], library)
    if drawing is None:
        raise SystemExit("none of the model's parts could be drawn")
    left, right = page_png(s, i), instructions.draw_step(drawing, upto)
    k = left.height / right.height
    right = right.resize((round(right.width * k), left.height))
    out = Image.new("RGB", (left.width + right.width, left.height), (255, 255, 255))
    out.paste(left, (0, 0))
    out.paste(right, (left.width, 0))
    f = _folder(s) / f"compare-{s.booklet[i].book}-{s.booklet[i].number}.png"
    out.save(f)
    return f


def _boxes(steps: list[Step], library: Library) -> list[tuple[int, str, str, np.ndarray, np.ndarray]]:
    """(step, part, colour, low corner, high corner) of every piece, in LDU."""
    cache: dict[str, np.ndarray | None] = {}
    out = []
    for n, st in enumerate(steps):
        for p in st.pieces:
            tris = instructions._part_triangles(library, cache, p.id, 4000)
            if tris is None:
                continue
            m = np.array(p.matrix, dtype=np.float64).reshape(4, 4)
            pts = tris.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]
            out.append((n, p.id, p.color, pts.min(axis=0), pts.max(axis=0)))
    return out


def check(s: SetDef, path: Path) -> list[str]:
    library = model3d._library()
    if library is None:
        raise SystemExit("no LDraw library")
    steps = _model(path)
    said: list[str] = []
    if len(steps) != len(s.booklet):
        said.append(f"the model has {len(steps)} steps, the booklet {len(s.booklet)}")
    for n, (st, bk) in enumerate(zip(steps, s.booklet, strict=False)):
        have: dict[tuple[str, str], int] = {}
        for p in st.pieces:
            have[p.id, p.color] = have.get((p.id, p.color), 0) + 1
        want = {(p.id, p.color): p.qty for p in bk.parts}
        if have != want:
            extra = {k: v - want.get(k, 0) for k, v in have.items() if v > want.get(k, 0)}
            short = {k: v - have.get(k, 0) for k, v in want.items() if v > have.get(k, 0)}
            said.append(f"step {bk.label()} (model step {n + 1}): "
                        + "; ".join([*(f"{v} more {k[0]} {k[1]} than the booklet" for k, v in extra.items()),
                                     *(f"{v} {k[0]} {k[1]} missing" for k, v in short.items())]))
    boxes = _boxes(steps, library)
    for a in range(len(boxes)):
        na, pa, ca, lo_a, hi_a = boxes[a]
        touching = na == 0
        for b in range(a):
            _nb, pb, cb, lo_b, hi_b = boxes[b]
            inside = np.minimum(hi_a - STUD_IN, hi_b - STUD_IN) - np.maximum(lo_a + STUD_IN, lo_b + STUD_IN)
            if (inside > 0).all():
                vol = float(np.prod(inside))
                small = min(float(np.prod(np.maximum(hi_a - lo_a - 2 * STUD_IN, 1))),
                            float(np.prod(np.maximum(hi_b - lo_b - 2 * STUD_IN, 1))))
                if vol > 0.25 * small:
                    said.append(f"step {na + 1}: {pa} {ca} is inside {pb} {cb} (piece {b + 1})")
            gap = np.maximum(lo_a - hi_b, lo_b - hi_a)
            if (gap <= TOUCH).all():
                touching = True
        if not touching:
            said.append(f"step {na + 1}: {pa} {ca} touches nothing built before it")
    return said


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="rebuild_model", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("page", "compare"):
        sp = sub.add_parser(name)
        sp.add_argument("set")
        sp.add_argument("step")
        if name == "compare":
            sp.add_argument("model", type=Path)
        sp.add_argument("--book", type=int, default=1)
    for name in ("check", "use"):
        sp = sub.add_parser(name)
        sp.add_argument("set")
        sp.add_argument("model", type=Path)
    a = ap.parse_args(argv)
    s = _set(a.set)
    if a.cmd == "page":
        i = _index(s, a.step, a.book)
        f = _folder(s) / f"page-{a.book}-{a.step}.png"
        page_png(s, i).save(f)
        print(f)
    elif a.cmd == "compare":
        print(compare(s, _index(s, a.step, a.book), a.model))
    elif a.cmd == "check":
        said = check(s, a.model)
        print("\n".join(said) if said else "every step matches the booklet; nothing inside or apart")
        return 1 if said else 0
    else:
        steps = _model(a.model)
        store.save(s.model_copy(update={"steps": steps}))
        print(f"{s.id}: the model's {len(steps)} steps are the set's now (its booklet is kept)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
