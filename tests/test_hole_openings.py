"""Narrowing or tidying a hole must not wall off what opens into it, or dish the face round an axle hole."""

import numpy as np
import pytest
import trimesh

from cxscale.library import fits, interference
from cxscale.library.geometry import boolean

MM = 0.4 * 3.24
SPEC = {"kind": "axle", "c": np.zeros(3), "a": np.array([0.0, 0.0, 1.0]), "x": np.array([1.0, 0.0, 0.0]),
        "z": np.array([0.0, 1.0, 0.0])}


def _slotted() -> trimesh.Trimesh:
    """A slab with an axle hole and a slot, narrower than the cross's arm, that opens into one arm's end."""
    slab = trimesh.creation.box(extents=(30, 30, 10))
    slot = trimesh.creation.box(extents=(2 * 2 * MM, 5, 12))
    slot.apply_translation((0, 6 * MM + 2, 0))
    return boolean("difference", [slab, fits.cutter(SPEC, MM, 0.0, 20), slot])


@pytest.mark.parametrize("target", [0.2, 0.0, -0.15])
def test_an_opening_into_a_hole_stays_open(target):
    mesh = _slotted()
    if target > 0:
        mesh = boolean("difference", [mesh, fits.cutter(SPEC, MM, target, 20)])
    out, _ = interference.fill_bores(mesh, [(fits._hole_tool(SPEC, MM, 20), SPEC["c"], SPEC["a"], SPEC["x"])],
                                     target, 0.225)
    assert out.is_watertight
    # just past the end of the arm, where a whole ring would lie
    assert not out.contains([(0.0, 6 * MM + target + 0.15, 0.0)])[0]


def test_a_press_fit_still_narrows_the_walls():
    out, built = interference.fill_bores(_slotted(), [(fits._hole_tool(SPEC, MM, 20), SPEC["c"], SPEC["a"], SPEC["x"])],
                                         -0.15, 0.225)
    assert built == 1
    assert out.contains([(2 * MM - 0.07, 4 * MM, 0.0)])[0]      # the side of an arm has come in


def test_an_axle_holes_lead_follows_the_cross():
    mesh = boolean("difference", [trimesh.creation.box(extents=(30, 30, 10)), fits.cutter(SPEC, MM, 0.2, 20)])
    out, done = fits.ease_holes(mesh, [SPEC], [0.2], MM, 20)
    assert done["mouths"] == 2
    assert out.contains([(3.5 * MM, 3.5 * MM, 4.95)])[0]        # the corner beside the cross is still level
    assert not out.contains([(2 * MM + 0.3, 3 * MM, 4.95)])[0]  # the side of an arm is beveled
