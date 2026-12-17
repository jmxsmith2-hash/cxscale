"""A finished build is kept as it is unless something it is made from changed, and says what did when it isn't."""
from cxscale.core import settings as settings_mod
from cxscale.core.tolerance import Tolerance
from cxscale.sets.run import build_set

from .test_fast_rebuild import SET, builder


def test_settings_a_build_is_not_made_from_leave_it_as_it_is(tmp_path):
    b = builder(tmp_path)
    st = settings_mod.load()
    first = build_set(SET, 2, Tolerance.NORMAL, builder=b, settings=st)
    assert not first.unchanged and first.built_again_for == []
    other = st.model_copy(update={"filament_on_hand": {"Red": 500.0}, "spool_price": 25.0, "currency": "€",
                                  "rebrickable_api_key": "x", "clearance_by_scale": {"5x": Tolerance.LOOSE}})
    assert build_set(SET, 2, Tolerance.NORMAL, builder=b, settings=other).unchanged


def test_a_build_made_again_says_why(tmp_path):
    b = builder(tmp_path)
    st = settings_mod.load()
    build_set(SET, 2, Tolerance.NORMAL, builder=b, settings=st)
    again = build_set(SET, 2, Tolerance.NORMAL, builder=b, settings=st, gap_mm=9)
    assert not again.unchanged and again.built_again_for == ["the space between parts on a plate"]
    wider = st.model_copy(update={"bed_mm": (180.0, 180.0, 180.0)})
    assert build_set(SET, 2, Tolerance.NORMAL, builder=b, settings=wider, gap_mm=9).built_again_for == [
        "the printer's bed size"]
    assert build_set(SET, 2, Tolerance.NORMAL, builder=b, settings=wider, gap_mm=9, force=True).built_again_for == [
        "your request"]
