"""Fitting a printed part's colours into the AMS."""

from __future__ import annotations

import numpy as np

from cxscale.library.paint import SPLIT
from cxscale.sets import print_colours as pc

OWN = "#05131D"         # black
# 1 dark grey and 2 mid-dark grey are near the part colour and each other; 3 white is a small, loud detail
SIX = [("#6C6E68", 400.0), ("#707268", 90.0), ("#FFFFFF", 60.0), ("#C91A09", 40.0), ("#237841", 30.0)]


def test_six_colours_fit_four():
    to = pc.fit_print(OWN, SIX, 4)
    assert to[0] == 0
    assert len({*to.values()}) == 4
    assert to[2] == 1                       # the near-duplicate shade goes into the bigger one it looks like
    assert to[3] == 3                       # the small white detail keeps its own filament


def test_small_high_contrast_beats_large_near_duplicate():
    to = pc.fit_print(OWN, [("#C91A09", 500.0), ("#CC1D0C", 400.0), ("#FFFFFF", 2.0)], 3)
    assert to[3] == 3 and to[2] == 1


def test_a_small_detail_that_stands_out_outlasts_a_bigger_shade_beside_another():
    """Vader's torso (973psz at 3.24x, black): the red buttons (5 mm2) stay, and the metallic silver goes into the
    pearl grey next to it, though silver covers 20 times as much. By area alone the buttons went first."""
    prints = [("#237841", 16.2), ("#C91A09", 4.7), ("#6C6E68", 571.3), ("#A5A9B4", 95.5), ("#9CA3A8", 126.0)]
    to = pc.fit_print("#05131D", prints, 4)
    assert to[2] == 2 and to[4] == 5


def test_part_within_limit_is_unchanged():
    to = pc.fit_print(OWN, SIX[:3], 4)
    assert to == {0: 0, 1: 1, 2: 2, 3: 3}


def test_own_colour_is_kept_even_when_a_print_is_tiny_beside_it():
    to = pc.fit_print(OWN, [("#06141E", 100.0), ("#FFFFFF", 50.0)], 2)
    assert to[1] == 0 and to[2] == 2        # a print that looks like the part colour is the part colour


def test_deterministic():
    assert pc.fit_print(OWN, SIX, 3) == pc.fit_print(OWN, SIX, 3)
    equal = [("#FF0000", 10.0), ("#00FF00", 10.0), ("#0000FF", 10.0)]
    assert pc.fit_print(OWN, equal, 2) == pc.fit_print(OWN, list(equal), 2)


def test_areas_count_whole_faces_and_tree_leaves():
    painted = {0: 1, 1: [SPLIT, 2, 2, 0, SPLIT, 1, 1, 1, 1]}
    got = pc.painted_areas(painted, [8.0, 16.0])
    assert got[1] == 8.0 + 4 * 1.0          # a whole face, and the four 1/16 pieces of the middle quarter
    assert got[2] == 8.0
    assert np.isclose(got[0], 4.0)


def test_remap_keeps_faces_and_split_markers():
    painted = {3: 2, 5: [SPLIT, 1, 2, 3, 1], 9: [SPLIT, 2, 2, 2, 2]}
    out = pc.remap(painted, {1: 1, 2: 1, 3: 0})
    assert set(out) == set(painted)
    assert out[3] == 1
    assert out[5] == [SPLIT, 1, 1, 0, 1]
    assert out[9] == 1                      # a tree of one colour is that colour


def test_reduce_part_renumbers_and_notes():
    painted = {0: 1, 1: 2, 2: 3, 3: [SPLIT, 4, 5, 5, 4], 4: 5}
    hexes = ["#6C6E68", "#707268", "#FFFFFF", "#C91A09", "#237841"]
    codes = [72, 71, 15, 4, 2]
    areas = [400.0, 90.0, 60.0, 40.0, 30.0]
    kept, new, note = pc.reduce_part(OWN, codes, hexes, painted, areas, 4, ["dark", "mid", "white", "red", "green"])
    assert len(kept) == 3 and 15 in kept        # own + 3 prints; the white detail stays
    assert set(new) == set(painted)
    assert max(pc.painted_areas(new, areas)) <= len(kept)
    assert note and "from 6 to 4" in note and "mid merged into dark" in note


def test_reduce_part_within_limit_is_untouched():
    painted = {0: 1, 1: 2}
    kept, new, note = pc.reduce_part(OWN, [4, 15], ["#C91A09", "#FFFFFF"], painted, [1.0, 1.0], 4)
    assert kept == [4, 15] and new is painted and note is None


def test_fit_slots_merges_slots_and_turns_own_into_zero():
    palette = ["#05131D", "#6C6E68", "#707268", "#FFFFFF", "#C91A09"]
    painted = {0: 2, 1: 3, 2: 4, 3: 5}
    out, note = pc.fit_slots(1, painted, [100.0, 20.0, 5.0, 10.0], lambda i: palette[i - 1],
                             lambda i: f"c{i}", 3)
    assert set(out) == set(painted)
    assert len({v for v in out.values() if v} | {1}) <= 3
    assert out[1] == 2 and note and "c3 merged into c2" in note
