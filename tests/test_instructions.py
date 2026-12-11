"""Building instructions: steps kept from a model file, a picture and a page for each, the plates they name."""

import json
import re
from pathlib import Path

from PIL import Image

from cxscale.sets import importers, store
from cxscale.sets.model import SetDef
from cxscale.sets.run import build_set

from .test_plates import builder

LDR = """0 Three steps
1 4 0 0 0 1 0 0 0 1 0 0 0 1 cube.dat
0 STEP
1 1 40 0 0 1 0 0 0 1 0 0 0 1 cube.dat
1 1 80 0 0 1 0 0 0 1 0 0 0 1 cube.dat
0 STEP
1 4 0 -20 0 1 0 0 0 1 0 0 0 1 bar.dat
0 STEP
"""

MPD = """0 FILE main.ldr
1 4 0 0 0 1 0 0 0 1 0 0 0 1 base.dat
1 1 100 0 0 1 0 0 0 1 0 0 0 1 sub.ldr
0 STEP
1 4 0 -20 0 1 0 0 0 1 0 0 0 1 cube.dat
0 STEP
0 FILE sub.ldr
1 16 0 0 0 1 0 0 0 1 0 0 0 1 cube.dat
0 STEP
1 16 20 0 0 1 0 0 0 1 0 0 0 1 bar.dat
"""


def test_steps_from_an_ldr_with_three_steps():
    s = importers.from_ldr(LDR, "m", "M")
    assert [[(p.id, p.color) for p in st.pieces] for st in s.steps] == [
        [("cube", "red")], [("cube", "blue"), ("cube", "blue")], [("bar", "red")]]
    assert s.steps[1].pieces[1].matrix[3] == 80 and len(s.steps[1].pieces[0].matrix) == 16
    assert sum(len(st.pieces) for st in s.steps) == sum(p.qty for p in s.parts)


def test_a_submodels_steps_come_before_the_step_that_places_it():
    s = importers.from_ldr(MPD, "m", "M")
    got = [[(p.id, p.color, p.matrix[3]) for p in st.pieces] for st in s.steps]
    # sub.ldr's two steps (blue, from the line that placed it, and shifted by that placement), then main's two
    assert got == [[("cube", "blue", 100.0)], [("bar", "blue", 120.0)], [("base", "red", 0.0)],
                   [("cube", "red", 0.0)]]


def test_a_model_without_steps_keeps_none():
    s = importers.from_ldr("1 4 0 0 0 1 0 0 0 1 0 0 0 1 cube.dat\n1 4 20 0 0 1 0 0 0 1 0 0 0 1 cube.dat\n", "m", "M")
    assert s.steps == []


def test_a_set_saved_without_steps_still_loads():
    old = {"id": "old", "name": "Old", "parts": [{"id": "cube", "qty": 2, "color": "red"}]}
    assert SetDef.model_validate(old).steps == []
    store.save(importers.from_ldr(LDR, "withsteps", "M"))
    assert len(store.get("withsteps").steps) == 3


def test_a_set_without_steps_writes_no_instructions(tmp_path):
    s = SetDef(id="plain", name="Plain", parts=[{"id": "cube", "qty": 2, "color": "red"}])
    r = build_set(s, 2, builder=builder(tmp_path))
    assert r.instructions is None and not (Path(r.out_dir) / "instructions").exists()


def test_a_build_writes_a_picture_and_a_page_per_step_with_the_plate_numbers(tmp_path):
    s = importers.from_ldr(LDR, "m", "M")
    r = build_set(s, 2, builder=builder(tmp_path))
    out = Path(r.out_dir)
    assert r.instructions == "instructions/index.html"
    pngs = sorted((out / "instructions").glob("step-*.png"))
    assert [p.name for p in pngs] == ["step-001.png", "step-002.png", "step-003.png"]
    with Image.open(pngs[0]) as first:
        assert first.size == (800, 600)
    page = (out / r.instructions).read_text(encoding="utf-8")
    assert page.count("<section") == 3 and "Step 3 of 3" in page and 'src="http' not in page
    by = {(b.id, b.color): b.plate_numbers for b in r.parts}
    assert by["cube", "blue"] and by["bar", "red"]
    step2 = re.search(r'<section id="step-002">.*?</section>', page, re.S).group(0)
    assert "2 &times;" in step2 and f"plate {by['cube', 'blue'][0]}" in step2
    assert json.loads((out / "manifest.json").read_text())["instructions"] == "instructions/index.html"
    # the bar for going through the steps: added by the page's own script, so without it (and on paper) every step
    # shows; nothing it needs comes from outside the page
    assert page.count("<script>") == 1 and "One at a time" in page and "@media print{.bar{display:none}" in page
    # on a phone the buttons are their arrows alone, so they keep a name of their own
    assert 'aria-label="Previous step"' in page and 'aria-label="Next step"' in page and ".bar .t{display:none}" in page
    assert page.index("</main>") < page.index("<script>") and "{" not in page.split("<script>")[0].split("</style>")[1]


def test_instructions_can_be_skipped(tmp_path):
    s = importers.from_ldr(LDR, "m", "M")
    assert build_set(s, 2, builder=builder(tmp_path / "a"), instructions=False).instructions is None
    assert build_set(s, 2, builder=builder(tmp_path / "b"), plates=False).instructions is None


FIGURE_FIRST = """0 A figure, then two steps
1 4 0 -20 0 1 0 0 0 1 0 0 0 1 bar.dat
0 STEP
1 4 0 0 0 1 0 0 0 1 0 0 0 1 cube.dat
0 STEP
1 1 40 0 0 1 0 0 0 1 0 0 0 1 cube.dat
1 1 80 0 0 1 0 0 0 1 0 0 0 1 cube.dat
0 STEP
"""


def test_a_step_of_only_minifigure_pieces_is_named_apart_so_the_rest_count_as_a_booklet_does():
    s = importers.from_ldr(FIGURE_FIRST, "m", "M")
    figure = {"bar"}.__contains__
    assert s.step_labels() == ["1", "2", "3"]                     # no way to tell: as before
    assert s.step_labels(figure) == ["Minifigure 1", "1", "2"]
    assert s.step_stems(figure) == ["minifigure-1", "step-001", "step-002"]
    assert SetDef(id="b", name="B", parts=[], booklet=[{"number": "1"}, {"number": "1"}]).step_stems(figure) == [
        "step-001", "step-002"]                                   # a booklet's numbers may repeat: by place


def test_the_minifigure_step_has_its_own_picture_plate_file_and_heading(tmp_path, monkeypatch):
    from cxscale.sets import buildinfo, run

    monkeypatch.setattr(run, "figure_test", lambda library: {"bar"}.__contains__)
    s = importers.from_ldr(FIGURE_FIRST, "m", "M")
    r = build_set(s, 2, builder=builder(tmp_path), step_files=True)
    out = Path(r.out_dir)
    assert sorted(p.name for p in (out / "instructions").glob("*.png")) == [
        "minifigure-1.png", "step-001.png", "step-002.png"]
    page = (out / r.instructions).read_text(encoding="utf-8")
    assert "<h2>Minifigure 1</h2>" in page and "Step 1 of 2" in page and "Step 2 of 2" in page
    assert "2 steps and 1 minifigure step" in page and "Step 3" not in page
    assert sorted(p.name for p in (out / "plates" / "steps").glob("*.3mf")) == [
        "minifigure-1.3mf", "step-001.3mf", "step-002.3mf"]
    assert {tuple(pl.step_labels) for pl in r.plates} == {("Minifigure 1",), ("1",), ("2",)}
    assert buildinfo.steps_text(["Minifigure 1", "1", "2", "3"]) == "Minifigure 1, steps 1-3"


def test_a_parts_drawing_triangles_are_kept_between_builds_and_read_again_when_its_file_changes(tmp_path, monkeypatch):
    import numpy as np

    from cxscale.library.ldraw import Library

    from .helpers import make_library

    lib = make_library(tmp_path / "ld")
    keep = tmp_path / "drawings"
    first = lib.drawing_triangles("cube", keep, 100)
    assert first is not None and first.shape == (12, 3, 3)
    assert lib.drawing_triangles("nope", keep, 100) is None

    again = Library(lib.root)                       # a later build: nothing loaded yet
    loads = []
    real = Library.load_part
    monkeypatch.setattr(Library, "load_part", lambda self, *a, **k: loads.append(a) or real(self, *a, **k))
    assert np.array_equal(again.drawing_triangles("cube", keep, 100), first) and loads == []
    assert again.drawing_triangles("cube", keep, 5).shape == (5, 3, 3) and len(loads) == 1  # another cap: read again

    cube = lib.resolve("cube.dat")
    cube.write_text(cube.read_text() + "\n3 16 0 0 0 1 0 0 0 1 0\n")   # one triangle more
    assert again.drawing_triangles("cube", keep, 100).shape == (13, 3, 3)


def test_the_largest_triangles_are_kept_when_a_part_has_too_many(tmp_path):
    import numpy as np

    from .helpers import make_library

    lib = make_library(tmp_path / "ld")
    tris = lib.drawing_triangles("cube", tmp_path / "drawings", 4)
    whole = np.asarray(lib.load_part("cube")[0]).reshape(-1, 3, 3)
    area = lambda t: np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1)  # noqa: E731
    assert len(tris) == 4 and area(tris).min() >= np.sort(area(whole))[-4] - 1e-9


def test_each_step_drawn_from_one_fill_of_each_triangle_is_the_same_picture_as_filling_them_all_again():
    """``layers`` and ``step_picture`` (each triangle filled once, as its number) against ``draw_step`` (every
    triangle of every step filled again, in colour), pixel for pixel: triangles crossing each other and the edge,
    thin and empty ones, a step that adds nothing and steps whose triangles lie in front of and behind earlier ones."""
    import numpy as np

    from cxscale.sets import instructions as ins

    rng = np.random.default_rng(7)
    w, h = ins.SIZE[0] * ins.SUPERSAMPLE, ins.SIZE[1] * ins.SUPERSAMPLE
    n = 1500
    polys = np.round(rng.uniform([-40, -40] * 3, [w + 40, h + 40] * 3, size=(n, 6)), 1).tolist()
    polys[3] = [100.0, 100.0, 100.0, 100.0, 300.5, 100.0]          # no area: only its edge
    polys[4] = [50.0, 50.0, 50.0, 50.0, 50.0, 50.0]                # a point
    step = rng.integers(0, 6, size=n)
    step[step == 3] = 4                                            # step 3 adds nothing
    colour = lambda: [tuple(int(c) for c in rng.integers(0, 256, 3)) for _ in range(n)]  # noqa: E731
    d = ins.Drawing(polys=polys, step=step, full=colour(), faded=colour())
    for i, (shown, mine) in enumerate(ins.layers(d, 6)):
        new = np.asarray(ins.step_picture(d, shown, mine))
        assert np.array_equal(new, np.asarray(ins.draw_step(d, i))), f"step {i} differs"
