"""A part too big for the bed is cut into pieces that fit, with pins to line them up (outputs/split.py)."""

from pathlib import Path

import numpy as np
import pytest
import trimesh

from cxscale.core.settings import Settings
from cxscale.core.tolerance import Tolerance
from cxscale.outputs import packing, split
from cxscale.sets import progress, store
from cxscale.sets.model import SetDef
from cxscale.sets.run import build_set

from .test_plates import box_dat, builder

ROOM = (100.0, 100.0)


def fits(outline, height):
    return packing.fits_somehow(outline, ROOM) and height <= 100


def plates(outlines):
    return packing.plates_together(outlines, ROOM)


def all_fit(cut):
    return all(fits(packing.outline(p.vertices), p.extents[2]) for p in cut.pieces)


def standing(mesh):
    mesh.apply_translation(-mesh.bounds[0])
    return mesh


LIMIT = (ROOM[0] - 13, ROOM[1] - 13, 100.0)


def test_a_long_bar_is_cut_evenly_and_pinned_with_nothing_lost():
    bar = standing(trimesh.creation.box((240, 30, 20)))
    cut = split.split(bar, LIMIT, fits, 0.2)
    assert cut is not None and len(cut.pieces) == 3 and all_fit(cut)
    assert all(p.is_watertight and p.bounds[0][2] == pytest.approx(0) for p in cut.pieces)
    assert cut.pins == 4 and cut.glued == 0                     # two a cut, so the pieces can't turn
    width, length = cut.pin_mm
    holes = cut.pins * np.pi * (width / 2 + 0.2) ** 2 * (length + 0.4)
    assert sum(p.volume for p in cut.pieces) == pytest.approx(bar.volume - holes, rel=0.01)
    assert cut.pin.is_watertight and cut.pin.bounds[0][2] == pytest.approx(0)


def test_a_tall_part_is_cut_across_its_height_and_each_piece_stands_on_the_bed():
    tower = standing(trimesh.creation.box((30, 30, 250)))
    cut = split.split(tower, LIMIT, fits, 0.2)
    assert cut is not None and len(cut.pieces) == 3 and all(p.extents[2] <= 100 for p in cut.pieces)
    assert {normal for normal, _ in cut.planes} == {(0.0, 0.0, 1.0)}


def test_a_square_a_little_too_big_is_three_pieces_and_not_a_grid_of_four():
    tile = standing(trimesh.creation.box((92, 92, 20)))
    cut = split.split(tile, LIMIT, fits, 0.2, plates)
    assert cut is not None and len(cut.pieces) == 3 and all_fit(cut)
    assert all(p.is_watertight for p in cut.pieces)
    assert cut.glued == 0


def test_what_is_cut_off_prints_beside_the_part_it_was_cut_from():
    """110 x 52 cut evenly is two 55 x 52, which take two plates; cut further along, both go on one."""
    plate = standing(trimesh.creation.box((110, 52, 20)))
    cut = split.split(plate, LIMIT, fits, 0.2, plates)
    assert cut is not None and len(cut.pieces) == 2 and all_fit(cut)
    assert plates([packing.outline(p.vertices) for p in cut.pieces]) == 1
    assert cut.pieces[0].volume > 1.5 * cut.pieces[1].volume               # piece 1 is the biggest
    assert cut.pins == 2 and cut.glued == 0


def test_loose_bits_a_cut_leaves_are_pieces_of_their_own():
    """A U whose legs are cut through: the ends come apart, so each is a piece of its own."""
    slot = trimesh.creation.box((140, 20, 30), transform=trimesh.transformations.translation_matrix([10, 0, 0]))
    u = trimesh.boolean.difference([trimesh.creation.box((150, 60, 20)), slot], engine="manifold")
    cut = split.split(standing(u), LIMIT, fits, 0.2, plates)
    assert cut is not None and all_fit(cut) and all(p.body_count == 1 for p in cut.pieces)
    assert sum(p.volume for p in cut.pieces) < u.volume


def test_a_wall_too_thin_for_a_pin_is_only_glued():
    wall = standing(trimesh.creation.box((240, 2, 20)))
    cut = split.split(wall, LIMIT, fits, 0.2)
    assert cut is not None and len(cut.pieces) == 2 and cut.pins == 0 and cut.pin is None and cut.glued == 1      # (they lie across the plate)


def test_a_part_needing_too_many_pieces_is_left_whole():
    road = standing(trimesh.creation.box((2000, 2000, 5)))
    assert split.split(road, LIMIT, fits, 0.2) is None


def huge_set():
    return SetDef(id="cut", name="Cut", parts=[{"id": "huge", "qty": 2, "color": "red"},
                                               {"id": "cube", "qty": 3, "color": "red"}])


def test_a_set_build_puts_every_piece_and_pin_on_the_plates(tmp_path):
    s = huge_set()
    r = build_set(s, 2, builder=builder(tmp_path))
    huge = next(p for p in r.parts if p.id == "huge")
    assert huge.pieces >= 2 and huge.too_big == 0 and huge.on_plates == 2 and huge.pieces_file
    assert (Path(r.out_dir) / huge.pieces_file).is_file()
    on = {}
    for pl in r.plates:
        for x in pl.parts:
            if x.id == "huge":
                on[x.piece] = on.get(x.piece, 0) + x.copies
    assert {k for k in on if k.startswith("piece")} == {f"piece {k} of {huge.pieces}" for k in range(1, huge.pieces + 1)}
    assert all(on[f"piece {k} of {huge.pieces}"] == 2 for k in range(1, huge.pieces + 1))
    assert on.get("pin", 0) == 2 * huge.pins
    assert r.accounting["cut_in_pieces"] == 2 and r.accounting["too_big"] == 0
    assert "cut into pieces" in r.plate_summary and any("too big for the bed, so it is cut" in w for w in r.warnings)
    text = (Path(r.out_dir) / "plates" / "plates.txt").read_text(encoding="utf-8")
    assert f"piece 1 of {huge.pieces}" in text


def test_a_cut_parts_pieces_and_pins_are_kept_together(tmp_path):
    """Each copy's pieces, and its pins, are on one plate (or the next one when they need two), whatever else fits."""
    b = builder(tmp_path)
    (tmp_path / "ld" / "parts" / "wide.dat").write_text(box_dat(390, 20, 190), encoding="latin-1")
    s = SetDef(id="near", name="Near", parts=[{"id": "wide", "qty": 2, "color": "red"},
                                              {"id": "cube", "qty": 30, "color": "red"},
                                              {"id": "cube", "qty": 4, "color": "blue"}])
    r = build_set(s, 2, builder=b)
    wide = next(p for p in r.parts if p.id == "wide")
    assert wide.pieces == 2 and wide.pins == 2 and sum(wide.piece_shares) == pytest.approx(1, abs=0.001)
    on = [pl for pl in r.plates if any(x.id == "wide" for x in pl.parts)]
    assert len(on) == 2                                                    # a plate for each copy
    for pl in on:
        assert {x.piece: x.copies for x in pl.parts if x.id == "wide"} == {"piece 1 of 2": 1, "piece 2 of 2": 1, "pin": 2}
    assert any(x.id == "cube" for pl in on for x in pl.parts)              # the room left is still used
    assert r.accounting["on_plates"] == r.accounting["pieces"]


def test_splitting_can_be_turned_off(tmp_path):
    r = build_set(huge_set(), 2, builder=builder(tmp_path), settings=Settings(split_big=False))
    huge = next(p for p in r.parts if p.id == "huge")
    assert huge.pieces == 0 and huge.too_big == 2 and not huge.pieces_file


def test_the_tracker_counts_a_cut_parts_pieces(tmp_path):
    s = huge_set()
    store.save(s)
    r = build_set(s, 2, builder=builder(tmp_path))
    huge = next(p for p in r.parts if p.id == "huge")
    v = progress.view("cut", 2, Tolerance.NORMAL)
    assert v.pieces_on_plates == sum(pl.pieces for pl in r.plates)
    plate = next(pl for pl in r.plates if any(x.piece == f"piece 1 of {huge.pieces}" for x in pl.parts))
    progress.check_off("cut", 2, Tolerance.NORMAL, plate.number)
    v = progress.fail("cut", 2, Tolerance.NORMAL, "huge", "red", 1, f"piece 1 of {huge.pieces}")
    assert v.failed[0]["piece"] == f"piece 1 of {huge.pieces}"
    path, own = progress.reprint("cut", 2, Tolerance.NORMAL)
    assert path is None and own == [f"1 x huge piece 1 of {huge.pieces} from {huge.pieces_file}"]
