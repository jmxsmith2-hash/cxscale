"""The fold check (``solids._folded``) gives a solid the same answer on every build: trimesh's ``contains`` tries a
doubtful point again along a random direction, and those draws are seeded the same each time."""

import numpy as np
import trimesh

from cxscale.library.solids import _steady_rays


def test_the_retries_draw_the_same_each_time_and_leave_trimesh_as_it_was():
    was = trimesh.util.random_generator()
    with _steady_rays():
        a = trimesh.util.random_generator().random(3)
    trimesh.util.random_generator().random(3)       # the process's own draws go on in between
    with _steady_rays():
        b = trimesh.util.random_generator().random(3)
    assert np.array_equal(a, b)
    assert trimesh.util.random_generator() is was
