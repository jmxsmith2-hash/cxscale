"""Building instructions: one picture per step of the model a set was imported from, and a page that shows them.

Each step is an isometric drawing of the model so far (LDraw's -y is up), made with Pillow: every piece's
triangles from the LDraw library, placed with the piece's matrix, sorted back to front and filled in the piece's
colour, shaded by the angle of the face to a light. The pieces a step adds are drawn at full strength and the
earlier ones faded. All the triangles of the model are projected and sorted once; a step draws the ones of its
pieces and the earlier steps' from that one list, so the cost grows with the steps but never re-projects.
Each triangle is filled once, as its number, into a picture of which triangle shows at each pixel (``layers``),
carried from step to step; a step's picture is that coloured in (``step_picture``). The pixels are the same as
filling every triangle of every step again in colour (``draw_step``), which took most of the time.
A part is drawn from at most ``triangle_budget / pieces`` of its largest triangles (never fewer than ``MIN_TRIS``),
which keeps a 400 piece model quick.
"""

from __future__ import annotations

import base64
import html
import io
import os
from collections import deque
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from cxscale.core.paths import cache_dir
from cxscale.library.ldraw import Library
from cxscale.sets import colors
from cxscale.sets.model import FIGURE_STEP, SetDef, Step

FOLDER = "instructions"
INDEX = "index.html"
SIZE = (800, 600)               # a step's picture, in pixels
SUPERSAMPLE = 2                 # drawn this many times bigger and shrunk, which smooths the edges
BACKGROUND = (246, 246, 243)
FADE = 0.55                     # how far earlier pieces are mixed towards the background
LIGHT = np.array([0.35, 0.85, 0.4])      # towards the light, y up
LIGHT = LIGHT / np.linalg.norm(LIGHT)
TRIANGLE_BUDGET = 90000
MIN_TRIS = 120
MAX_TRIS = 2500
DRAW_THREADS = min(4, os.cpu_count() or 1)     # steps drawn at once (more gains little: the drawing itself holds Python)
PNG_LEVEL = 6                   # a step picture's packing: 9 (or optimize) was 3x slower for 1% smaller files

Progress = Callable[[int, int, str], None]


@dataclass
class Drawing:
    """A model's triangles, projected and sorted back to front, each with the step that adds it."""
    polys: list[list[float]]        # x0, y0, x1, y1, x2, y2 for each triangle, in sorted order
    step: np.ndarray                # the step index of each triangle
    full: list[tuple[int, int, int]]
    faded: list[tuple[int, int, int]]
    inks: tuple[np.ndarray, np.ndarray] | None = None    # full and faded as Pillow's ink numbers (draw_step's)
    tables: tuple[np.ndarray, np.ndarray] | None = None   # full and faded as rows of bytes; faded ends with the
                                                          # background, for a pixel no triangle covers (-1)


def _rgb(hexcode: str) -> np.ndarray:
    h = hexcode.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float64)


def _part_triangles(library: Library, cache: dict[str, np.ndarray | None], pid: str, cap: int) -> np.ndarray | None:
    """A part's triangles in LDU (cached by part id, and on disk between builds), keeping its ``cap`` largest when it
    has more."""
    if pid not in cache:
        cache[pid] = library.drawing_triangles(pid, cache_dir() / "drawings", MAX_TRIS)
    tris = cache[pid]
    if tris is not None and len(tris) > cap:
        tris = tris[np.argsort(-_areas(tris))[:cap]]
    return tris


def _areas(tris: np.ndarray) -> np.ndarray:
    return np.linalg.norm(np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]), axis=1)


def _project(points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Isometric: points (..., 3) in LDraw space -> screen (x, y down) and depth (bigger is nearer the viewer)."""
    x, up, z = points[..., 0], -points[..., 1], points[..., 2]
    sx = (x - z) * 0.8660254
    sy = (x + z) * 0.5 - up
    return np.stack([sx, sy], axis=-1), x + z + up


def prepare(steps: list[Step], library: Library, triangle_budget: int = TRIANGLE_BUDGET) -> Drawing | None:
    """Project and sort the model's triangles. None when none of its parts could be drawn."""
    pieces = [(i, p) for i, st in enumerate(steps) for p in st.pieces]
    cap = max(MIN_TRIS, min(MAX_TRIS, triangle_budget // max(1, len(pieces))))
    cache: dict[str, np.ndarray | None] = {}
    pts: list[np.ndarray] = []
    shade: list[np.ndarray] = []
    owner: list[np.ndarray] = []
    colour: list[np.ndarray] = []
    for i, p in pieces:
        tris = _part_triangles(library, cache, p.id, cap)
        if tris is None:
            continue
        m = np.array(p.matrix, dtype=np.float64).reshape(4, 4)
        world = tris @ m[:3, :3].T + m[:3, 3]
        n = np.cross(world[:, 1] - world[:, 0], world[:, 2] - world[:, 0])
        length = np.linalg.norm(n, axis=1)
        n = n / np.where(length == 0, 1, length)[:, None]
        n[:, 1] *= -1                                   # y up
        pts.append(world)
        shade.append(0.5 + 0.5 * np.abs(n @ LIGHT))
        owner.append(np.full(len(world), i))
        colour.append(np.tile(_rgb(colors.hex_of(p.color)), (len(world), 1)))
    if not pts:
        return None
    world = np.concatenate(pts)
    screen, depth = _project(world)
    order = np.argsort(depth.mean(axis=1), kind="stable")             # far to near
    screen, step = screen[order], np.concatenate(owner)[order]
    base = np.concatenate(colour)[order] * np.concatenate(shade)[order][:, None]
    bg = np.array(BACKGROUND, dtype=np.float64)
    faded = base * (1 - FADE) + bg * FADE
    lo, hi = screen.reshape(-1, 2).min(axis=0), screen.reshape(-1, 2).max(axis=0)
    span = np.maximum(hi - lo, 1e-6)
    margin = 0.06
    k = min(SIZE[0] * SUPERSAMPLE * (1 - 2 * margin) / span[0], SIZE[1] * SUPERSAMPLE * (1 - 2 * margin) / span[1])
    offset = np.array(SIZE, dtype=np.float64) * SUPERSAMPLE / 2 - (lo + hi) / 2 * k
    xy = (screen * k + offset).reshape(len(screen), 6)
    return Drawing(
        polys=np.round(xy, 1).tolist(), step=step,
        full=[tuple(int(c) for c in row) for row in np.clip(base, 0, 255)],       # type: ignore[misc]
        faded=[tuple(int(c) for c in row) for row in np.clip(faded, 0, 255)])     # type: ignore[misc]


def _inks(d: Drawing, dr: ImageDraw.ImageDraw) -> tuple[np.ndarray, np.ndarray]:
    """Each triangle's colour, full and faded, as Pillow's own ink numbers: worked out once per colour, not once a
    triangle (``ImageDraw.polygon`` converts its colour on every call, which took as long as the drawing)."""
    seen: dict[tuple[int, int, int], int] = {}

    def ink(c: tuple[int, int, int]) -> int:
        if c not in seen:
            seen[c] = dr.draw.draw_ink(c)
        return seen[c]
    return (np.array([ink(c) for c in d.full], dtype=np.int64),
            np.array([ink(c) for c in d.faded], dtype=np.int64))


def draw_step(d: Drawing, index: int) -> Image.Image:
    """The model as it is after step ``index`` (from 0).

    Each triangle is filled, edge included, in its colour: what ``ImageDraw.polygon(xy, fill=c, outline=c)`` does
    (one filled polygon, as the outline is the same ink), called on Pillow's drawing directly with the ink worked out
    beforehand, so the pictures are the same, pixel for pixel."""
    big = (SIZE[0] * SUPERSAMPLE, SIZE[1] * SUPERSAMPLE)
    img = Image.new("RGB", big, BACKGROUND)
    dr = ImageDraw.Draw(img)
    if d.inks is None:
        d.inks = _inks(d, dr)
    full, faded = d.inks
    sel = np.flatnonzero(d.step <= index)
    inks = np.where(d.step[sel] == index, full[sel], faded[sel]).tolist()
    polys, fill = d.polys, dr.draw.draw_polygon
    for i, k in zip(sel.tolist(), inks, strict=True):
        fill(polys[i], k, 1)
    return img.resize(SIZE, Image.Resampling.LANCZOS)


def layers(d: Drawing, count: int) -> Iterator[tuple[np.ndarray, np.ndarray]]:
    """Step by step (``count`` of them), which triangle shows at each pixel of the drawing (its number; -1 where
    none does) and the triangles the step adds.

    Filled far to near, a pixel is the colour of the last triangle over it, which is the one with the highest
    number. So each step's triangles are filled once, as their numbers, and kept with the earlier steps' by the
    larger number at each pixel: the same pixels as filling them all again for every step, from one fill each.
    The array given is the one carried on: copy it to keep it past the next step."""
    big = (SIZE[0] * SUPERSAMPLE, SIZE[1] * SUPERSAMPLE)
    shown = np.full((big[1], big[0]), -1, dtype=np.int32)
    order = np.argsort(d.step, kind="stable")             # by step; in each, far to near as they were
    bounds = np.searchsorted(d.step[order], np.arange(count + 1))
    for i in range(count):
        mine = order[bounds[i]:bounds[i + 1]]
        if len(mine):
            layer = Image.new("I", big, -1)
            fill = ImageDraw.Draw(layer).draw.draw_polygon
            polys = d.polys
            for j in mine.tolist():
                fill(polys[j], j, 1)
            np.maximum(shown, np.asarray(layer), out=shown)
        yield shown, mine


def step_picture(d: Drawing, shown: np.ndarray, mine: np.ndarray) -> Image.Image:
    """A step's picture from ``layers``: its own triangles in full colour, the earlier ones faded, shrunk to
    ``SIZE``. The same pixels as ``draw_step``."""
    if d.tables is None:
        d.tables = (np.array(d.full, dtype=np.uint8).reshape(-1, 3),
                    np.array([*d.faded, BACKGROUND], dtype=np.uint8).reshape(-1, 3))
    full, faded = d.tables
    table = faded.copy()
    table[mine] = full[mine]
    return Image.fromarray(table[shown], "RGB").resize(SIZE, Image.Resampling.LANCZOS)


def _swatch(color: str) -> str:
    return f'<span class="sw" style="background:{colors.hex_of(color)}" title="{html.escape(color)}"></span>'


def _plates_text(numbers: list[int]) -> str:
    if not numbers:
        return "own file only (not on a plate)"
    return "plate " + ", ".join(str(n) for n in numbers) if len(numbers) == 1 else \
        "plates " + ", ".join(str(n) for n in numbers)


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}: building instructions</title>
<style>
body{{font:16px/1.45 system-ui,sans-serif;margin:0;background:#f6f6f3;color:#1d1d1b}}
main{{max-width:880px;margin:0 auto;padding:16px}}
section{{background:#fff;border:1px solid #d8d8d2;border-radius:8px;padding:16px;margin:0 0 16px;break-inside:avoid}}
h1{{font-size:1.5rem}} h2{{font-size:1.1rem;margin:0 0 8px}}
img{{max-width:100%;height:auto;display:block}}
table{{border-collapse:collapse;margin-top:8px}} td,th{{text-align:left;padding:2px 12px 2px 0;vertical-align:middle}}
.sw{{display:inline-block;width:1em;height:1em;border:1px solid #888;border-radius:3px;vertical-align:-2px;margin-right:6px}}
.q{{font-variant-numeric:tabular-nums}}
@media (prefers-color-scheme: dark){{body{{background:#1b1b19;color:#eee}}section{{background:#262624;border-color:#444}}}}
@media print{{body{{background:#fff}}section{{page-break-inside:avoid}}}}
{stepper_css}</style></head><body><main>
<h1>{title}: building instructions</h1>
<p>{intro} Plate numbers are those of plates.txt in this build.</p>
{sections}
</main>{stepper}</body></html>
"""

# Going through the steps while building: a bar that stays at the top with the step in view, Previous and Next
# (and the arrow keys), One at a time (a step fills the page) and the step you were at when you come back. Without
# scripts, and on paper, the page is every step one after another, as it was.
STEPPER_CSS = """.bar{position:sticky;top:0;z-index:2;display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center;
margin:0 -16px 16px;padding:8px 16px;background:#f6f6f3;border-bottom:1px solid #d8d8d2}
.bar button{font:inherit;padding:6px 14px;border-radius:6px;border:1px solid #b5b5ad;background:#fff;color:inherit;cursor:pointer}
.bar button:disabled{opacity:.45;cursor:default}.bar .where{font-weight:600;min-width:9em}.bar label{margin-left:auto}
body.one main>section:not(.on),body.one main>h1+p{display:none}
@media (max-width:480px){.bar{gap:8px}.bar .t{display:none}.bar button{padding:6px 16px}.bar .where{min-width:0;flex:1;text-align:center}
.bar label{margin-left:0}}
@media (prefers-color-scheme: dark){.bar{background:#1b1b19;border-color:#444}.bar button{background:#262624;border-color:#555}}
@media print{.bar{display:none}body.one main>section,body.one main>h1+p{display:block!important}}
"""
STEPPER = """<script>
(() => {
  const steps = [...document.querySelectorAll("main > section")];
  if (steps.length < 2) return;
  const key = "cxscale.instructions." + location.pathname, oneKey = "cxscale.instructions.one";
  const store = { get: k => { try { return localStorage.getItem(k); } catch (e) { return null; } },
                  set: (k, v) => { try { localStorage.setItem(k, v); } catch (e) {} } };
  const bar = document.createElement("nav");
  bar.className = "bar"; bar.setAttribute("aria-label", "Steps");
  bar.innerHTML = '<button type="button" data-go="-1" aria-label="Previous step">&larr;<span class="t"> Previous</span></button>'
    + '<span class="where" aria-live="polite"></span>'
    + '<button type="button" data-go="1" aria-label="Next step"><span class="t">Next </span>&rarr;</button>'
    + '<label><input type="checkbox"> One at a time</label>';
  document.querySelector("main").prepend(bar);
  const [prev, next] = bar.querySelectorAll("button"), where = bar.querySelector(".where"), one = bar.querySelector("input");
  let at = 0;
  const show = i => {
    at = Math.max(0, Math.min(steps.length - 1, i));
    steps.forEach((s, j) => s.classList.toggle("on", j === at));
    where.textContent = steps[at].querySelector("h2").textContent;
    prev.disabled = at === 0; next.disabled = at === steps.length - 1;
    store.set(key, steps[at].id);
    history.replaceState(null, "", "#" + steps[at].id);
  };
  const go = i => {
    show(i);
    if (one.checked) window.scrollTo(0, 0);
    else steps[at].scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  };
  bar.addEventListener("click", e => { const b = e.target.closest("button"); if (b) go(at + Number(b.dataset.go)); });
  one.onchange = () => { document.body.classList.toggle("one", one.checked); store.set(oneKey, one.checked ? "1" : ""); go(at); };
  document.addEventListener("keydown", e => {
    if (e.altKey || e.ctrlKey || e.metaKey || e.target.closest("input, textarea")) return;
    if (e.key === "ArrowRight" || (one.checked && e.key === " ")) { e.preventDefault(); go(at + 1); }
    else if (e.key === "ArrowLeft") { e.preventDefault(); go(at - 1); }
  });
  // scrolling through the page: the bar names the step at the top of the window
  addEventListener("scroll", () => {
    if (one.checked) return;
    const top = bar.getBoundingClientRect().bottom + 8;
    let i = steps.findIndex(s => s.getBoundingClientRect().bottom > top);
    if (i >= 0 && i !== at) show(i);
  }, { passive: true });
  const wanted = (location.hash && document.getElementById(location.hash.slice(1))) || document.getElementById(store.get(key) || "");
  one.checked = store.get(oneKey) === "1";
  document.body.classList.toggle("one", one.checked);
  const start = Math.max(0, steps.indexOf(wanted));
  show(start);
  if (start && !one.checked) steps[start].scrollIntoView();
})();
</script>"""


def _table(counts: dict[tuple[str, str], int], library: Library, plates_of: dict[tuple[str, str], list[int]]) -> str:
    rows = "".join(
        f'<tr><td class="q">{n} &times;</td><td>{html.escape(pid)}</td>'
        f"<td>{html.escape(library.name(library.resolve_part(pid) or pid))}</td>"
        f"<td>{_swatch(color)}{html.escape(color.replace('-', ' '))}</td>"
        f"<td>{html.escape(_plates_text(plates_of.get((pid, color), [])))}</td></tr>"
        for (pid, color), n in counts.items())
    return (f"<table><thead><tr><th>Qty</th><th>Part</th><th>Name</th><th>Colour</th><th>Printed on</th></tr></thead>"
            f"<tbody>{rows}</tbody></table>")


def _files_line(files: list[str]) -> str:
    """"Plate file: plates/steps/step-004.3mf", a link from the instructions folder."""
    if not files:
        return ""
    links = ", ".join(f'<a href="../{html.escape(f)}">{html.escape(f)}</a>' for f in files)
    return f'<p class="file">Plate file{"s" if len(files) > 1 else ""}: {links}</p>'


def write(steps: list[Step], library: Library, out: Path, title: str,
          plates_of: dict[tuple[str, str], list[int]], progress: Progress | None = None,
          files_of_step: dict[int, list[str]] | None = None, labels: list[str] | None = None,
          stems: list[str] | None = None) -> str | None:
    """Write ``out/instructions``: ``step-001.png`` ... and ``index.html`` (the pictures inside it too, so the one
    file opens anywhere). ``plates_of`` gives the plate numbers of each (part id, colour); ``files_of_step`` the
    plate file(s) of each step (0 is the first) when each step has its own. ``labels`` and ``stems`` name the steps
    (``SetDef.step_labels`` / ``step_stems``: "Minifigure 1" and its picture "minifigure-1.png", then "1", "2" ...);
    by default they count from 1. Returns the page's path relative to ``out``, or None when no part of the model
    could be drawn."""
    drawing = prepare(steps, library)
    if drawing is None:
        return None
    labels = labels or [str(n) for n in range(1, len(steps) + 1)]
    stems = stems or [f"step-{n:03d}" for n in range(1, len(steps) + 1)]
    building = sum(not lab.startswith(FIGURE_STEP) for lab in labels)
    figures = len(labels) - building
    folder = out / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    for old in [*folder.glob("step-*.png"), *folder.glob("minifigure-*.png")]:     # none left from an older build
        old.unlink(missing_ok=True)
    headings = [lab if lab.startswith(FIGURE_STEP) else f"Step {lab} of {building}" for lab in labels]

    def picture(i: int, shown: np.ndarray, mine: np.ndarray) -> str:
        """Step ``i``'s picture, coloured in, shrunk, saved, and as base64 for the page. Pillow lets other threads
        run while it shrinks and packs a picture, so several steps are finished at once while the next is filled.
        Packed at zlib's usual level: the same pixels (PNG loses nothing) about three times as quickly as
        ``optimize``, for a file about 1% bigger."""
        buf = io.BytesIO()
        step_picture(drawing, shown, mine).save(buf, "PNG", compress_level=PNG_LEVEL)
        (folder / f"{stems[i]}.png").write_bytes(buf.getvalue())
        return base64.b64encode(buf.getvalue()).decode("ascii")

    pictures: dict[int, str] = {}
    n_threads = max(1, min(DRAW_THREADS, len(steps)))
    with ThreadPoolExecutor(n_threads, thread_name_prefix="instructions") as pool:
        waiting: deque[tuple[int, Future[str]]] = deque()

        def finish_one() -> None:
            i, fut = waiting.popleft()
            pictures[i] = fut.result()
            if progress:
                h = headings[min(i + 1, len(steps) - 1)]
                progress(i + 1, len(steps), f"Drawing {h[:1].lower()}{h[1:]}")

        for i, (shown, mine) in enumerate(layers(drawing, len(steps))):
            waiting.append((i, pool.submit(picture, i, shown.copy(), mine)))
            while len(waiting) > n_threads:                # a step in hand for each thread, not all of them at once
                finish_one()
        while waiting:
            finish_one()
    sections = []
    for i, st in enumerate(steps):
        heading = headings[i]
        data = pictures[i]
        counts: dict[tuple[str, str], int] = {}
        for p in st.pieces:
            counts[p.id, p.color] = counts.get((p.id, p.color), 0) + 1
        sections.append(
            f'<section id="{stems[i]}"><h2>{html.escape(heading)}</h2>'
            f'<img src="data:image/png;base64,{data}" alt="{html.escape(heading)}" width="{SIZE[0]}" '
            f'height="{SIZE[1]}">'
            f"{_files_line((files_of_step or {}).get(i, []))}{_table(counts, library, plates_of)}</section>")
    (folder / INDEX).write_text(
        PAGE.format(title=html.escape(title), stepper_css=STEPPER_CSS, stepper=STEPPER,
                    intro=MODEL_INTRO.format(count=f"{building} steps" + (
                        f" and {figures} minifigure step{'s' if figures > 1 else ''}" if figures else "")),
                    sections="\n".join(sections)), encoding="utf-8")
    return f"{FOLDER}/{INDEX}"


MODEL_INTRO = "{count}. The pieces a step adds are in colour, the ones already built are faded."
BOOKLET_INTRO = ("{count} steps, from the set's printed instructions: each step's pieces, and where they are printed. "
                 "Follow the booklet's pictures to build; the page numbers are the booklet's.")


def write_booklet(s: SetDef, library: Library, out: Path, plates_of: dict[tuple[str, str], list[int]],
                  files_of_step: dict[int, list[str]] | None = None) -> str:
    """The page for a set whose steps come from its printed booklet (``SetDef.booklet``, no positions, so no
    pictures): each step's pieces, its plates, and its plate file(s). Returns its path relative to ``out``."""
    folder = out / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    books = len({st.book for st in s.booklet})
    sections = []
    for i, st in enumerate(s.booklet):
        counts: dict[tuple[str, str], int] = {}
        for p in st.parts:
            counts[p.id, p.color] = counts.get((p.id, p.color), 0) + p.qty
        where = ", ".join(x for x in (f"book {st.book}" if books > 1 else "",
                                      f"page {st.page}" if st.page else "",
                                      f"bag {st.bag}" if st.bag else "") if x)
        sections.append(
            f'<section id="step-{i + 1}"><h2>Step {html.escape(st.number)}'
            f'{f" <small>({html.escape(where)})</small>" if where else ""}</h2>'
            f"{_files_line((files_of_step or {}).get(i, []))}"
            f"{_table(counts, library, plates_of) if counts else '<p>No new pieces in this step.</p>'}</section>")
    page = PAGE.format(title=html.escape(s.name), stepper_css=STEPPER_CSS, stepper=STEPPER, intro=html.escape(BOOKLET_INTRO.format(count=len(s.booklet))),
                       sections="\n".join(sections))
    (folder / INDEX).write_text(page, encoding="utf-8")
    return f"{FOLDER}/{INDEX}"
