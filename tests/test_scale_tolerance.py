import pytest

from cxscale.core import scale, tolerance
from cxscale.core.tolerance import Tolerance


def test_scales_are_one_to_ten_in_halves():
    assert scale.SCALES[0] == 1.0 and scale.SCALES[-1] == 10.0
    assert len(scale.SCALES) == 20
    halves = [s for s in scale.SCALES if s not in scale.EXTRA_SCALES]
    assert all(b - a == 0.5 for a, b in zip(halves, halves[1:], strict=False))


def test_extra_scale_3_24():
    assert 3.24 in scale.SCALES and scale.SCALES == sorted(set(scale.SCALES))
    assert scale.check_scale(3.24) == 3.24
    assert scale.label(3.24) == "3.24x"
    assert scale.mm_per_ldu(3.24) == pytest.approx(1.296)
    with pytest.raises(ValueError, match="3.24"):
        scale.check_scale(3.2)


@pytest.mark.parametrize("bad", [0.5, 1.25, 10.5, 11, 0, "x", None])
def test_other_scales_are_refused(bad):
    with pytest.raises(ValueError):
        scale.check_scale(bad)


def test_a_real_brick_is_point_four_mm_per_ldu():
    assert scale.mm_per_ldu(1) == 0.4
    assert scale.mm_per_ldu(2) == 0.8
    assert scale.mm_per_ldu(3.5) == pytest.approx(1.4)
    assert scale.label(3.5) == "3.5x" and scale.label(2) == "2x"


def test_presets_run_three_tenths_either_way():
    assert [t.mm for t in Tolerance] == [-0.3, -0.2, -0.15, -0.1, -0.05, 0.0, 0.05, 0.1, 0.15, 0.2, 0.3]


@pytest.mark.parametrize("text,want", [("tight", Tolerance.TIGHT), ("LOOSE", Tolerance.LOOSE),
                                       ("0.15", Tolerance.EASY), ("0.2", Tolerance.NORMAL), (" 0.1 ", Tolerance.TIGHT),
                                       ("zero", Tolerance.ZERO), ("0", Tolerance.ZERO), ("0.05", Tolerance.SNUG),
                                       ("Snug", Tolerance.SNUG),
                                       ("-0.05", Tolerance.PRESS), ("firm", Tolerance.FIRM), ("-0.1", Tolerance.FIRM),
                                       ("grip", Tolerance.GRIP), ("-0.15", Tolerance.GRIP), ("Wedge", Tolerance.WEDGE),
                                       ("-0.2", Tolerance.WEDGE), ("jam", Tolerance.JAM), ("-0.3", Tolerance.JAM)])
def test_parse(text, want):
    assert tolerance.parse(text) is want


def test_parse_refuses_other_values():
    with pytest.raises(ValueError):
        tolerance.parse("0.25")


def test_a_scales_own_setting_beats_the_default():
    grid = {"3.5x": Tolerance.LOOSE}
    assert tolerance.resolve(Tolerance.NORMAL, grid, 3.5) is Tolerance.LOOSE
    assert tolerance.resolve(Tolerance.NORMAL, grid, 4) is Tolerance.NORMAL
