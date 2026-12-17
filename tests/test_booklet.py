"""Steps from a set's printed instructions: a 3MF for each step, the step list, and reading LEGO's PDF."""

import io
import zipfile
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from cxscale.core import settings as settings_mod
from cxscale.core.tolerance import Tolerance
from cxscale.sets import booklet, stepplates, store
from cxscale.sets.model import BookletStep, SetDef
from cxscale.sets.run import build_set

from .test_by_step import BED, RULES, item, stepped
from .test_plates import builder

N = Tolerance.NORMAL


@pytest.fixture(autouse=True)
def plain():
    settings_mod.save(settings_mod.Settings(split_big=False))


def booklet_set() -> SetDef:
    """The stepped set's pieces with no model file: its steps come from the booklet (book 1, pages 4 to 6)."""
    return SetDef(id="paper", name="Paper", parts=[
        {"id": "cube", "qty": 3, "color": "red"}, {"id": "cube", "qty": 2, "color": "blue"},
        {"id": "bar", "qty": 1, "color": "blue"}],
        booklet=[BookletStep(number="1", page=4, parts=[{"id": "cube", "qty": 2, "color": "red"}]),
                 BookletStep(number="2", page=5, bag=1, parts=[{"id": "cube", "color": "blue"},
                                                                {"id": "bar", "color": "blue"}]),
                 BookletStep(number="3", page=6, parts=[{"id": "cube", "color": "red"}])])


# ------------------------------------------------------------------------------------------ a file for each step

def test_each_step_is_planned_on_its_own():
    items = [item(s, 1 + s % 2, size=10) for s in range(5)]
    together = stepplates.plan(items, BED, 6.0, 4, RULES)
    apart = stepplates.plan(items, BED, 6.0, 4, RULES, per_step=True)
    assert any(len(g.steps) > 1 for g in together)
    assert all(len(g.steps) == 1 for g in apart)
    assert [g.steps[0] for g in apart] == sorted(g.steps[0] for g in apart)


@pytest.mark.parametrize("make", [stepped, booklet_set])
def test_a_build_gives_each_step_a_file_of_its_own(tmp_path, make):
    s = make()
    store.save(s)
    r = build_set(s, 1, N, builder=builder(tmp_path), by_step=True, step_files=True)
    folder = Path(r.out_dir) / "plates" / "steps"
    assert sorted(p.name for p in folder.iterdir()) == ["not_in_a_step.3mf", "step-001.3mf", "step-002.3mf",
                                                        "step-003.3mf"][:len(list(folder.iterdir()))]
    assert [p.number for p in r.plates] == list(range(1, len(r.plates) + 1))      # numbered through the files
    for p in r.plates:
        assert len(p.steps) == 1
        want = "not_in_a_step" if p.steps[0] > len(s.step_pieces()) else f"step-{p.steps[0]:03d}"
        assert p.file == f"plates/steps/{want}.3mf"
        with zipfile.ZipFile(Path(r.out_dir) / p.file) as z:
            assert len(z.read("Metadata/model_settings.config").decode().split("<plate>")) - 1 >= p.file_plate
    assert sum(p.pieces for p in r.plates) == r.accounting["pieces"] == r.accounting["on_plates"]
    assert r.plate_files[0] == "plates/steps/step-001.3mf"
    page = (Path(r.out_dir) / r.instructions).read_text(encoding="utf-8")       # each step links its file
    assert "../plates/steps/step-001.3mf" in page


def test_the_step_files_switch_alone_makes_step_files(tmp_path):
    # the window's switch saves step_files but leaves plates_by_step as it was: that must be enough
    settings_mod.save(settings_mod.Settings(split_big=False, step_files=True, plates_by_step=False))
    s = booklet_set()
    store.save(s)
    r = build_set(s, 1, N, builder=builder(tmp_path))
    assert r.plates and all(p.file.startswith("plates/steps/") for p in r.plates)
    off = build_set(s, 1, N, builder=builder(tmp_path / "b"), by_step=False)     # turned off for this build
    assert not any(p.file.startswith("plates/steps/") for p in off.plates)


def test_a_booklet_set_without_step_files_still_builds_by_step(tmp_path):
    s = booklet_set()
    store.save(s)
    r = build_set(s, 1, N, builder=builder(tmp_path), by_step=True)
    assert all(p.file == "plates/by_step.3mf" for p in r.plates)
    assert r.plates[0].steps[0] == 1 and sum(p.pieces for p in r.plates) == 6
    page = (Path(r.out_dir) / r.instructions).read_text(encoding="utf-8")
    assert "page 5, bag 1" in page and "printed instructions" in page


def test_step_files_change_the_build(tmp_path):
    s = booklet_set()
    store.save(s)
    one = build_set(s, 1, N, builder=builder(tmp_path / "a"), by_step=True)
    each = build_set(s, 1, N, builder=builder(tmp_path / "b"), by_step=True, step_files=True)
    assert one.fingerprint != each.fingerprint and not each.unchanged


# ------------------------------------------------------------------------------------------------ the step list

def test_the_step_list_goes_out_and_back_the_same():
    s = booklet_set()
    text = booklet.to_csv(s)
    assert text.splitlines()[0] == "step,part,colour,qty,bag,book,page"
    assert booklet.from_csv(text) == s.booklet


def test_a_step_list_is_checked_against_the_set():
    s = booklet_set()
    got = booklet.check(s, booklet.from_csv("step,part,colour,qty\n1,cube,red,5\n1,tile,green,1\n"))
    assert not got.ok and "set has 3" in got.over[0] and "tile" in got.unknown[0]
    left = booklet.check(s, booklet.from_csv("step,part,color,qty\n1,cube,red,1\n"))
    assert left.ok and ("cube", "red", 2) in left.left and "in no step" in left.lines()[-1]
    with pytest.raises(booklet.StepListError):
        booklet.from_csv("part,qty\ncube,1\n")
    with pytest.raises(booklet.StepListError):
        booklet.from_csv("step,part,qty\n1,cube,two\n")


def test_the_window_and_command_line(tmp_path, capsys):
    from fastapi.testclient import TestClient

    from cxscale import cli
    from cxscale.app.server import create_app

    s = booklet_set().model_copy(update={"booklet": []})
    store.save(s)
    c, h = TestClient(create_app()), {"X-CXscale": "1"}
    assert c.put("/api/settings/step-files", json={"on": True}, headers=h).json() == {"step_files": True}
    assert c.get("/api/state").json()["setup"]["step_files"] is True
    r = c.put("/api/sets/paper/booklet", json={"text": booklet.to_csv(booklet_set())}, headers=h).json()
    assert r["step_files"] == 3 and r["unstepped"] == 1       # the building order card: 3 files + not_in_a_step
    assert r["steps"] == 3 and r["booklet"] == 3 and r["problems"] == [
        "1 piece in no step (they go on the plates after the last step): 1 x cube blue"]
    assert c.get("/api/sets/paper/booklet.csv").text == booklet.to_csv(booklet_set())
    bad = c.put("/api/sets/paper/booklet", json={"text": "step,part,colour,qty\n1,cube,red,9\n"}, headers=h)
    assert bad.status_code == 400
    assert c.delete("/api/sets/paper/booklet", headers=h).json()["booklet"] == 0
    assert c.post("/api/sets/paper/booklet/read", json={"files": ["aGVsbG8="]}, headers=h).status_code == 400

    def run(argv):
        with pytest.raises(SystemExit) as e:
            cli.main(argv)
        return e.value.code

    csv = tmp_path / "steps.csv"
    csv.write_text(booklet.to_csv(booklet_set()), encoding="utf-8")
    assert run(["steps", "paper", "--list", str(csv)]) == 0
    assert len(store.get("paper").booklet) == 3
    assert run(["steps", "paper", "--export", str(tmp_path / "out.csv")]) == 0
    assert (tmp_path / "out.csv").read_text(encoding="utf-8") == booklet.to_csv(booklet_set())
    capsys.readouterr()
    with pytest.raises(SystemExit):
        cli.main(["build", "paper", "--help"])
    assert "--step-files" in capsys.readouterr().out


# ----------------------------------------------------------------------------------------- reading LEGO's PDF

def png(rgb, size) -> bytes:
    img = Image.new("RGBA", (size[0] * 4, size[1] * 4), (0, 0, 0, 0))
    img.paste(Image.new("RGBA", img.size, (*rgb, 255)))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


RED_CUBE = png((201, 26, 9), (20, 20))
BLUE_BAR = png((0, 85, 191), (40, 12))
GREEN = png((35, 120, 65), (16, 26))


def fake_pdf() -> bytes:
    """Two steps the way LEGO lays them out (a box of pieces, "2x" under each, the step number below the box),
    a page number on each page, and a parts list page at the back."""
    import pymupdf

    doc = pymupdf.open()

    def step_page(number: int, pieces: list[tuple[bytes, int]], page_no: int) -> None:
        page = doc.new_page(width=595, height=842)
        x = 40.0
        page.draw_rect(pymupdf.Rect(30, 30, 40 + 70 * len(pieces), 110), color=None, fill=(0.85, 0.92, 1.0))
        for pic, n in pieces:
            page.insert_image(pymupdf.Rect(x, 40, x + 50, 80), stream=pic)
            page.insert_text((x, 95), f"{n}x", fontsize=8)
            x += 70
        page.insert_text((32, 150), str(number), fontsize=26)
        page.insert_image(pymupdf.Rect(100, 200, 500, 700), stream=png((200, 200, 200), (100, 100)))   # the model
        page.insert_text((560, 830), str(page_no), fontsize=8)

    step_page(1, [(RED_CUBE, 2)], 2)
    step_page(2, [(BLUE_BAR, 1), (RED_CUBE, 1)], 3)
    page = doc.new_page(width=595, height=842)
    for k, (pic, n, element) in enumerate([(RED_CUBE, 3, "300121"), (BLUE_BAR, 1, "4211001"),
                                           (GREEN, 5, "302028"), (GREEN, 4, "302029")]):
        x = 40 + 120 * k
        page.insert_image(pymupdf.Rect(x, 40, x + 50, 80), stream=pic)
        page.insert_text((x, 95), f"{n}x", fontsize=8)
        page.insert_text((x, 108), element, fontsize=7)
    page.insert_text((560, 830), "4", fontsize=8)
    return doc.tobytes()


def test_the_pdf_reader_finds_steps_pieces_and_the_parts_list():
    got = booklet.read_pdf(fake_pdf())
    assert [n for n, _ in got.steps] == ["1", "2"] and [p for _, p in got.steps] == [1, 2]
    assert [(c.step, c.count) for c in got.callouts] == [("1", 2), ("2", 1), ("2", 1)]
    assert sorted((e.count, e.element) for e in got.inventory) == [(1, "4211001"), (3, "300121"), (4, "302029"),
                                                                   (5, "302028")]
    red = got.callouts[0].picture
    assert red.rgb[0] > 150 and red.rgb[2] < 60 and red.mask.mean() > 0.5
    assert not got.notes


def test_pieces_read_are_matched_to_the_set_by_count_and_colour(tmp_path):
    s = SetDef(id="read", name="Read", parts=[
        {"id": "cube", "qty": 3, "color": "red"}, {"id": "bar", "qty": 1, "color": "blue"},
        {"id": "cube", "qty": 5, "color": "green"}])
    reading = booklet.match(s, [booklet.read_pdf(fake_pdf())])
    parts = {(p.in_steps, p.in_list): p.part for p in reading.pieces}
    assert parts[3, 3] == ("cube", "red") and parts[1, 1] == ("bar", "blue")
    assert [(st.number, [(p.id, p.color, p.qty) for p in st.parts]) for st in reading.booklet] == [
        ("1", [("cube", "red", 2)]), ("2", [("bar", "blue", 1), ("cube", "red", 1)])]
    assert reading.check.ok and ("cube", "green", 5) in reading.check.left
    page = booklet.review_page(s, reading, tmp_path / "review")
    text = page.read_text(encoding="utf-8")
    assert "pictures/piece-" in text and "in no step" in text
    assert len(list((tmp_path / "review" / "pictures").iterdir())) == len(reading.pieces)


def test_reading_a_set_keeps_the_pdf_and_gives_the_set_its_steps():
    s = SetDef(id="read2", name="Read", parts=[
        {"id": "cube", "qty": 3, "color": "red"}, {"id": "bar", "qty": 1, "color": "blue"}])
    store.save(s)
    s2, reading, review = booklet.read_set("read2", [fake_pdf()])
    assert len(s2.booklet) == 2 and store.get("read2").booklet == s2.booklet
    assert review.is_file() and (store.booklet_dir("read2") / "book-1.pdf").is_file()
    assert np.isclose(sum(p.in_steps for p in reading.pieces), 4)


def test_a_pictures_only_booklet_is_refused_and_the_steps_kept():
    import pymupdf

    s = SetDef(id="read3", name="Read", parts=[{"id": "cube", "qty": 3, "color": "red"}])
    store.save(s)
    store.set_booklet("read3", booklet.from_csv("step,part,colour,qty\n1,cube,red,3\n"))
    doc = pymupdf.open()
    page = doc.new_page()
    page.draw_rect(pymupdf.Rect(100, 100, 200, 200), color=(0, 0, 0), fill=(0.5, 0.5, 0.5))  # a picture, no text
    with pytest.raises(booklet.StepListError, match="pictures only"):
        booklet.read_set("read3", [doc.tobytes()])
    assert [st.number for st in store.get("read3").booklet] == ["1"]


def test_a_step_file_can_be_opened_in_bambu_studio_and_nothing_beside_it():
    from cxscale.app.server import PLATE_FILE

    for ok in ("plates/steps/step-001.3mf", "plates/steps/step-0123_2.3mf", "plates/steps/not_in_a_step.3mf",
               "plates/steps/minifigure-1.3mf", "plates/steps/minifigure-2_2.3mf"):
        assert PLATE_FILE.match(ok), ok
    for bad in ("plates/steps/../red.3mf", "plates/steps/red.3mf", "plates/steps/step-1.3mf", "plates/sub/step-001.3mf",
                "plates/steps/step-001.3mf/../../manifest.json"):
        assert not PLATE_FILE.match(bad), bad


def test_the_building_order_choice_sets_both_settings_at_once():
    from fastapi.testclient import TestClient

    from cxscale.app.server import create_app

    c, h = TestClient(create_app()), {"X-CXscale": "1"}
    want = {"colour": (False, False), "step": (True, False), "files": (True, True)}
    for mode, (by_step, files) in want.items():
        got = c.put("/api/settings/step-plates", json={"mode": mode}, headers=h).json()
        assert got == {"plates_by_step": by_step, "step_files": files}
        setup = c.get("/api/state").json()["setup"]
        assert (setup["plates_by_step"], setup["step_files"]) == (by_step, files)
    assert c.put("/api/settings/step-plates", json={"mode": "sideways"}, headers=h).status_code == 422
    assert c.put("/api/settings/step-plates", json={"mode": "colour"}).status_code == 403   # no header
