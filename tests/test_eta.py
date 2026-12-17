"""The build's time left (``core.eta.BuildClock``): nothing while it can't be told, then a number from the work
left and the rates measured or kept."""

from cxscale.core import eta
from cxscale.core.eta import BuildClock


class Tick:
    """A clock the test moves by hand."""

    def __init__(self) -> None:
        self.t = 100.0

    def __call__(self) -> float:
        return self.t


def test_nothing_while_parts_wait_for_blender():
    t = Tick()
    c = BuildClock(rates={"cut": 1.0, "prepare": 0.2, "write": 0.3, "plates": 0.1}, now=t)
    c.solids({"a": 2.0}, waiting=1)
    assert c.left() is None                    # one part still in Blender: its time can't be told
    t.t += 30
    c.solid_made("b", 4.0)
    assert c.left() is not None


def test_kept_rates_give_a_number_at_once():
    t = Tick()
    c = BuildClock(rates={"cut": 1.0, "prepare": 0.2, "write": 0.5, "plates": 0.1}, now=t)
    assert c.left() is None                    # not yet told what there is to do
    c.solids({"a": 2.0, "b": 3.0}, waiting=0)
    c.plan(["a", "b"], ["a", "b"])
    # cut 5 MB at 1 s/MB, prepare 5 MB at 0.2, write 5 MB at 0.5, plates 5 MB at 0.1
    assert abs(c.left() - (5 + 1 + 2.5 + 0.5)) < 1e-6


def test_no_number_on_a_new_computer_until_the_cut_has_a_pace():
    t = Tick()
    c = BuildClock(rates={}, now=t)
    c.solids({p: 1.0 for p in "abcdefghij"}, waiting=0)
    c.plan(list("abcdefghij"), list("abcdefghij"))
    assert c.left() is None
    for p in "abc":                            # 3 MB in 6 s: 2 s a MB
        t.t += 2
        c.cut(p)
    left = c.left()
    assert left is not None
    cut, later = 7 * 2.0, 10 * 2.0 * (eta.RATIOS["prepare"] + eta.RATIOS["write"] + eta.RATIOS["plates"])
    assert abs(left - (cut + later)) < 1e-6


def test_a_stage_running_well_over_withdraws_the_number():
    t = Tick()
    c = BuildClock(rates={"cut": 1.0, "prepare": 1.0, "write": 1.0, "plates": 1.0}, now=t)
    c.solids({"a": 4.0}, waiting=0)
    c.plan(["a"], ["a"])
    c.cut("a")
    c.stage("prepare")
    assert abs(c.left() - 12.0) < 1e-6
    t.t += 4 * eta.OVERRUN + 3                 # well past the 4 s worked out for it, and nothing done
    assert c.left() is None


def test_the_instructions_have_no_number():
    t = Tick()
    c = BuildClock(rates={"cut": 1.0, "prepare": 1.0, "write": 1.0, "plates": 1.0}, now=t)
    c.solids({}, waiting=0)
    c.stage("instructions")
    assert c.left() is None


def test_rates_kept_for_the_next_build():
    t = Tick()
    c = BuildClock(rates={}, now=t)
    c.solids({"a": 2.0, "b": 2.0}, waiting=0)
    c.plan(["a", "b"], ["a", "b"])
    t.t += 4
    c.cut("a")
    t.t += 4
    c.cut("b")                                 # 4 MB in 8 s
    c.stage("prepare")
    t.t += 2
    c.advance("a")
    c.advance("b")                             # 4 MB in 2 s
    c.stage("write")
    t.t += 1
    c.stage("plates")
    t.t += 2
    c.finish()
    kept = eta.load_rates()
    assert abs(kept["cut"] - 2.0) < 1e-3 and abs(kept["prepare"] - 0.5) < 1e-3
    assert abs(kept["write"] - 0.25) < 1e-3 and abs(kept["plates"] - 0.5) < 1e-3
    assert BuildClock(now=t).rates == kept


def test_the_plates_count_down_to_the_end():
    """The plates say nothing of how far they are: their time is counted down, not held at half."""
    t = Tick()
    c = BuildClock(rates={"cut": 1.0, "prepare": 1.0, "write": 1.0, "plates": 1.0}, now=t)
    c.solids({}, waiting=0)
    c.cached("a", 4.0)
    c.plan(["a"], ["a"])
    c.stage("plates")
    assert abs(c.left() - 4.0) < 1e-6
    t.t += 3
    assert abs(c.left() - 1.0) < 1e-6
