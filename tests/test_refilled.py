"""Flat patches holding slivers triangulated afresh over their own corners (solids._refilled)."""

import numpy as np
import pytest
import trimesh

from cxscale.library import solids

ZIG = 0.0005    # the outline's corners along one side are this far off a straight line: far less than TINY_MM


def block(lift: float = 0.0) -> trimesh.Trimesh:
    """A 4 x 1 x 1 block whose front edge has five corners almost in a line (two of them 0.0005 mm out from it).
    Its top is drawn with two slivers along that edge (each over three of those corners) and a fan from the back
    corner; the bottom is a plain fan. ``lift`` raises the top's corner at x = 1 off the top's plane."""
    front = [(x, -ZIG if x % 2 else 0.0) for x in range(5)]         # (0,0) (1,-z) (2,0) (3,-z) (4,0)
    outline = front + [(4, 1), (0, 1)]
    n = len(outline)
    verts = [(x, y, 0.0) for x, y in outline] + [(x, y, 1.0) for x, y in outline]
    verts[n + 1] = (1, -ZIG, 1.0 + lift)
    back = 6                                    # (0, 1)
    bottom = [(back, i + 1, i) for i in range(5)]
    top = [(n + 0, n + 1, n + 2), (n + 2, n + 3, n + 4),                         # the slivers
           (n + back, n + 0, n + 2), (n + back, n + 2, n + 4), (n + back, n + 4, n + 5)]
    walls = []
    for i in range(n):
        j = (i + 1) % n
        walls += [(i, j, n + j), (i, n + j, n + i)]
    mesh = trimesh.Trimesh(np.asarray(verts, float), np.asarray(bottom + top + walls), process=False)
    trimesh.repair.fix_winding(mesh)
    if mesh.volume < 0:
        mesh.invert()
    return mesh


def test_the_slivers_on_a_flat_face_are_triangulated_away_and_the_shape_kept():
    mesh = block()
    assert mesh.is_watertight and solids._slivers(mesh) == 2
    refilled = solids._refilled(mesh)
    assert refilled is not mesh and solids._slivers(refilled) == 0
    assert refilled.is_watertight and refilled.is_winding_consistent
    assert refilled.volume == pytest.approx(mesh.volume, rel=1e-12)
    assert len(refilled.vertices) == len(mesh.vertices)          # the patch's own corners, no new ones
    top = refilled.triangles_center[:, 2] > 1 - 1e-9
    assert (refilled.face_normals[top][:, 2] > 0).all()           # facing out like the faces around it


def test_a_sliver_off_the_flat_face_beside_it_is_left():
    mesh = block(lift=0.0015)         # a sliver still, but its corner is off the top's plane by more than TINY_MM / 2
    assert solids._slivers(mesh) == 2
    refilled = solids._refilled(mesh)
    assert solids._slivers(refilled) == 1          # the other sliver's patch is flat, and only it is triangulated afresh
    assert refilled.volume == pytest.approx(mesh.volume, rel=1e-12)


def test_a_mesh_without_slivers_is_left():
    box = trimesh.creation.box((1, 1, 1))
    assert solids._refilled(box) is box
