"""Holes whose rim is not flat, filled with the least surface over them when that is one or two flat pieces
(solids.cap_bent_holes)."""

import numpy as np
import pytest
import trimesh

from cxscale.library import solids


def without(mesh: trimesh.Trimesh, drop: np.ndarray) -> trimesh.Trimesh:
    return trimesh.Trimesh(mesh.vertices, mesh.faces[~drop], process=False)


def box_with_bent_hole() -> trimesh.Trimesh:
    """A unit box missing the faces next to one of its edges, on both sides of it: an L-shaped hole around the fold."""
    box = trimesh.creation.box((1, 1, 1))
    c = box.triangles_center
    top = np.isclose(c[:, 2], 0.5) & (c[:, 0] > 0)      # half the top, by the x = 0.5 edge ...
    side = np.isclose(c[:, 0], 0.5) & (c[:, 2] > 0)     # ... and half the x = 0.5 side, by the same edge
    drop = np.zeros(len(box.faces), bool)
    drop[np.flatnonzero(top)[:1]] = True
    drop[np.flatnonzero(side)[:1]] = True
    return without(box, drop)


def test_an_l_shaped_hole_round_a_fold_gets_its_two_flat_pieces_back():
    mesh = box_with_bent_hole()
    loops = solids._rims(mesh)
    assert loops is not None and len(loops) == 1
    assert solids.cap_flat_holes(mesh) is mesh          # not flat: the flat caps leave it
    filled = solids.cap_bent_holes(mesh)
    assert filled is not mesh and filled.is_watertight
    solid = solids.closed_solid(filled)
    assert solid is not None and solid.volume == pytest.approx(1.0, rel=1e-9)


def test_the_least_surface_over_a_bent_square_is_its_two_flat_halves():
    pts = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 1]], float)    # three corners on the floor, one up
    tri = solids._least_surface(pts)
    assert len(tri) == 2 and solids._flat_pieces(pts, tri) == 2
    area = sum(np.linalg.norm(np.cross(pts[b] - pts[a], pts[c] - pts[a])) / 2 for a, b, c in tri)
    # split along the floor's diagonal: half the floor and a slanted half (0.5 + 0.866), not two slanted halves
    # (0.707 each) along the other
    assert area == pytest.approx(0.5 + np.sqrt(3) / 2)


def test_a_hole_that_would_need_many_pieces_is_left_for_the_remesh():
    ball = trimesh.creation.icosphere(3)
    mesh = without(ball, ball.triangles_center[:, 2] > 0.8)   # a curved cap off the top
    assert solids.cap_bent_holes(mesh) is mesh


def test_a_flat_hole_is_not_its_to_fill():
    box = trimesh.creation.box((1, 1, 1))
    mesh = without(box, np.isclose(box.triangles_center[:, 2], 0.5))   # the whole top off: a flat square hole
    assert solids.cap_bent_holes(mesh) is mesh


def test_a_part_with_a_bent_hole_is_made_exact_and_checked_for_folds(monkeypatch):
    checked = []
    real = solids._folded
    monkeypatch.setattr(solids, "_folded", lambda s: checked.append(1) or real(s))
    solid = solids.exact_solid(box_with_bent_hole(), 1.0)
    assert solid is not None and solid.volume == pytest.approx(1.0, rel=1e-9)
    assert checked
