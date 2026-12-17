"""Packing footprints on plates: inside the margins, the gap between every two, fewer plates than rows, repeatable."""

import itertools

from cxscale.outputs import packing
from cxscale.outputs.threemf import layout

BED = (256.0, 256.0)
MIXED = ([(60.0, 20.0)] * 8 + [(30.0, 30.0)] * 12 + [(100.0, 15.0)] * 4 + [(12.0, 12.0)] * 40 + [(200.0, 40.0)] * 2
         + [(45.0, 70.0)] * 6)


def boxes(sizes, spots):
    out = []
    for (w, d), s in zip(sizes, spots, strict=True):
        if s is not None:
            out.append((s.plate, s.x, s.y, d if s.turned else w, w if s.turned else d))
    return out


def check(sizes, spots, gap, bed=BED, margin=packing.MARGIN_MM):
    got = boxes(sizes, spots)
    for _plate, x, y, w, d in got:
        assert x >= margin - 1e-6 and y >= margin - 1e-6
        assert x + w <= bed[0] - margin + 1e-6 and y + d <= bed[1] - margin + 1e-6
    for (p1, x1, y1, w1, d1), (p2, x2, y2, w2, d2) in itertools.combinations(got, 2):
        if p1 == p2:
            apart = x1 + w1 + gap <= x2 + 1e-6 or x2 + w2 + gap <= x1 + 1e-6 or y1 + d1 + gap <= y2 + 1e-6 \
                or y2 + d2 + gap <= y1 + 1e-6
            assert apart, f"{(x1, y1, w1, d1)} and {(x2, y2, w2, d2)} are closer than {gap}"


def test_nothing_overlaps_and_the_gap_and_margins_hold_at_every_spacing():
    for gap in (2.0, 3.0, 6.0, 12.0, 30.0):
        spots = packing.pack(MIXED, BED, gap)
        assert all(s is not None for s in spots)
        check(MIXED, spots, gap)


def test_the_same_input_gives_the_same_plates():
    assert packing.pack(MIXED, BED, 6.0) == packing.pack(list(MIXED), BED, 6.0)


def test_it_packs_better_than_rows():
    rows = layout(MIXED, BED)
    rows_plates = max(p for p, _, _ in rows) + 1
    got = packing.pack(MIXED, BED, 6.0)
    plates = max(s.plate for s in got if s) + 1
    assert plates < rows_plates or (plates == rows_plates and _area(got) < _area_rows(rows))


def _area(spots):
    return sum(s.x + s.y for s in spots if s)          # a tighter packing sits nearer the corner


def _area_rows(rows):
    return sum(x + y for _, x, y in rows)


def test_a_wider_gap_never_needs_fewer_plates():
    counts = [max(s.plate for s in packing.pack(MIXED, BED, g) if s) + 1 for g in (3.0, 6.0, 12.0)]
    assert counts == sorted(counts)


def test_a_footprint_turns_to_fit():
    spots = packing.pack([(240.0, 100.0), (100.0, 240.0)], BED, 6.0)
    assert all(s is not None for s in spots) and any(s.turned for s in spots)
    check([(240.0, 100.0), (100.0, 240.0)], spots, 6.0)


def test_one_too_big_for_the_bed_gets_no_plate_and_the_rest_still_do():
    sizes = [(30.0, 30.0), (300.0, 20.0), (250.0, 250.0), (30.0, 30.0)]
    spots = packing.pack(sizes, BED, 6.0)
    assert spots[1] is None and spots[2] is None           # 250 + 2 x 6 margin is more than the bed
    assert spots[0] is not None and spots[3] is not None
    assert not packing.fits((300.0, 20.0), BED) and packing.fits((244.0, 244.0), BED)


def test_the_tower_corner_stays_empty_and_keeps_the_gap():
    corner = (256.0 - 6.0 - 70.0, 256.0 - 6.0 - 70.0)
    sizes = [(40.0, 40.0)] * 30
    spots = packing.pack(sizes, BED, 6.0, keepout=corner)
    check(sizes, spots, 6.0)
    for _plate, x, y, w, d in boxes(sizes, spots):
        assert x + w + 6.0 <= corner[0] + 1e-6 or y + d + 6.0 <= corner[1] + 1e-6
    free = packing.pack(sizes, BED, 6.0)
    assert max(s.plate for s in spots if s) >= max(s.plate for s in free if s)


def test_nothing_in_nothing_out():
    assert packing.pack([], BED, 6.0) == []


def placed_shapes(sizes, spots, outlines):
    """Each copy's real outline on its plate: (plate, polygon)."""
    out = []
    for (w, d), s, o in zip(sizes, spots, outlines, strict=True):
        if s is None:
            continue
        if s.angle:
            turned = packing.turn(o, s.angle)
            out.append((s.plate, turned - turned.min(axis=0) + [s.x, s.y]))
        else:
            out.append((s.plate, packing._box(s.x, s.y, *((d, w) if s.turned else (w, d)))))
    return out


def check_exact(shapes, gap, bed=BED, margin=packing.MARGIN_MM):
    for _plate, poly in shapes:
        assert poly.min() >= margin - 1e-6 and poly[:, 0].max() <= bed[0] - margin + 1e-6
        assert poly[:, 1].max() <= bed[1] - margin + 1e-6
    for (p1, a), (p2, b) in itertools.combinations(shapes, 2):
        if p1 == p2:
            assert packing.apart(a, b) >= gap - 1e-6


def test_a_plate_too_long_for_the_bed_lies_across_it_and_small_parts_fill_the_corners():
    long_ = packing.outline(packing._box(0, 0, 259.2, 51.84))         # Plate 2 x 10 at 3.24x
    sizes = [(259.2, 51.84)] * 2 + [(52.0, 26.0)] * 12
    outlines = [long_] * 2 + [None] * 12
    spots = packing.pack(sizes, BED, 6.0, outlines=outlines)
    assert all(s is not None for s in spots)
    assert all(0 < s.angle < 180 and s.angle % 90 for s in spots[:2])
    across = {s.plate for s in spots[:2]}
    assert any(s.plate in across for s in spots[2:])                     # the corners are used
    check_exact(placed_shapes(sizes, spots, [o if o is not None else None for o in outlines]), 6.0)


def test_several_thin_long_copies_share_a_plate_and_keep_the_gap():
    thin = packing.outline(packing._box(0, 0, 259.0, 10.0))
    sizes = [(259.0, 10.0)] * 4
    spots = packing.pack(sizes, BED, 6.0, outlines=[thin] * 4)
    assert all(s is not None and s.angle for s in spots)
    assert len({s.plate for s in spots}) < 4
    check_exact(placed_shapes(sizes, spots, [thin] * 4), 6.0)


def test_one_that_fits_at_no_angle_is_still_too_big():
    for w, d in ((259.2, 259.2), (311.0, 155.5)):
        o = packing.outline(packing._box(0, 0, w, d))
        assert packing.angle_to_fit(o, BED) is None and not packing.fits_somehow(o, BED)
        assert packing.pack([(w, d)], BED, 6.0, outlines=[o]) == [None]
    assert packing.angle_to_fit(packing.outline(packing._box(0, 0, 100, 50)), BED) is None   # fits straight


def test_a_part_across_the_plate_keeps_clear_of_the_prime_tower():
    corner = (256.0 - 6.0 - 70.0, 256.0 - 6.0 - 70.0)
    long_ = packing.outline(packing._box(0, 0, 259.2, 51.84))
    spots = packing.pack([(259.2, 51.84)], BED, 6.0, keepout=corner, outlines=[long_])
    (plate, poly), = placed_shapes([(259.2, 51.84)], spots, [long_])
    tower = packing._box(corner[0], corner[1], 256.0 - 6.0 - corner[0], 256.0 - 6.0 - corner[1])
    assert packing.apart(poly, tower) >= 6.0 - 1e-6


def test_the_quick_side_test_never_says_a_spot_is_further_than_it_is():
    """``beyond_sides`` is a lower bound of ``distance``, and a spot found with it is the one measuring finds."""
    import random

    import numpy as np

    from cxscale.outputs import packing

    rnd = random.Random(11)
    for _ in range(40):
        poly = packing.outline(np.array([[rnd.uniform(0, 80), rnd.uniform(0, 80)] for _ in range(rnd.randint(3, 12))]))
        pts = np.array([[rnd.uniform(-40, 120), rnd.uniform(-40, 120)] for _ in range(300)])
        exact = packing.distance(pts, poly)
        quick = packing.beyond_sides(pts, poly)
        assert (quick <= exact + 1e-9).all()
        assert (quick[exact == 0] <= 1e-9).all()

    def slow_spot(sheet, shape):                  # the spot as it was found before: every corner measured
        w, d = (float(v) for v in shape.max(axis=0))
        hi_x, hi_y = sheet.bed[0] - sheet.margin - w, sheet.bed[1] - sheet.margin - d
        if hi_x < sheet.margin - packing.EPS or hi_y < sheet.margin - packing.EPS:
            return None
        hi_x, hi_y = max(hi_x, sheet.margin), max(hi_y, sheet.margin)
        xs = np.unique(np.append(np.arange(sheet.margin, hi_x, packing.STEP_MM), hi_x))
        ys = np.unique(np.append(np.arange(sheet.margin, hi_y, packing.STEP_MM), hi_y))
        gx, gy = np.meshgrid(xs, ys)
        corners = np.stack([gx.ravel(), gy.ravel()], axis=1)
        ok = np.ones(len(corners), dtype=bool)
        for other in sheet.shapes:
            no_fit = packing.outline((other[:, None, :] - shape[None, :, :]).reshape(-1, 2))
            ok &= packing.distance(corners, no_fit) >= sheet.gap - packing.GAP_TOLERANCE
        hit = np.flatnonzero(ok)
        return None if not len(hit) else (float(corners[hit[0], 0]), float(corners[hit[0], 1]))

    for _ in range(25):
        sheet = packing._Sheet((256.0, 256.0), rnd.choice([2.0, 6.0]), packing.MARGIN_MM, None)
        for _ in range(rnd.randint(1, 5)):
            a = rnd.uniform(0, 180)
            shape = packing.turn(np.array([[0, 0], [rnd.uniform(20, 300), 0], [rnd.uniform(20, 300), rnd.uniform(5, 40)],
                                           [0, rnd.uniform(5, 40)]], float), a)
            shape = packing.outline(shape - shape.min(axis=0))
            want = slow_spot(sheet, shape)
            assert sheet.spot(shape) == want
            if want is not None:
                sheet.put(shape, want)
