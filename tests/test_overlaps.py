"""Faces drawn over each other in one plane are resolved, so the part skips the voxel remesh (library/overlaps.py)."""

import time

import numpy as np
import pytest
import trimesh

from cxscale.core.tolerance import Tolerance
from cxscale.library import overlaps, solids
from cxscale.library.build import PartBuilder
from cxscale.library.overlaps import resolve_overlaps
from cxscale.library.solids import closed_solid

from .test_closed_parts import Spy, box, library

REACH = 1e-6


def welded(*meshes: trimesh.Trimesh) -> trimesh.Trimesh:
    """The meshes as one, their corners in one place made one corner (as ``geometry.weld`` does)."""
    m = trimesh.util.concatenate(meshes)
    m.merge_vertices()
    return trimesh.Trimesh(m.vertices, m.faces, process=False)


def plate_with_square() -> trimesh.Trimesh:
    """A 2 x 2 x 1 box whose top is drawn around a 1 x 1 square in its middle, with the square drawn too."""
    plate = trimesh.creation.box((2, 2, 1), trimesh.transformations.translation_matrix((0, 0, -0.5)))
    keep = ~np.isclose(plate.triangles_center[:, 2], 0)
    outer = [(-1, -1), (1, -1), (1, 1), (-1, 1)]
    inner = [(-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)]
    pts = np.array([(x, y, 0) for x, y in outer + inner], float)
    ring = [[i, (i + 1) % 4, 4 + i] for i in range(4)] + [[(i + 1) % 4, 4 + (i + 1) % 4, 4 + i] for i in range(4)]
    top = trimesh.Trimesh(pts, ring + [[4, 5, 6], [4, 6, 7]], process=False)
    return welded(trimesh.Trimesh(plate.vertices, plate.faces[keep], process=False), top)


def counts(mesh: trimesh.Trimesh) -> np.ndarray:
    return np.unique(np.sort(mesh.edges, axis=1), axis=0, return_counts=True)[1]


def solid_of(mesh: trimesh.Trimesh) -> trimesh.Trimesh | None:
    return closed_solid(solids.cap_flat_holes(resolve_overlaps(mesh, REACH)))


def test_a_mesh_with_no_edge_in_three_faces_is_left_as_it_is():
    cube = trimesh.creation.box((1, 1, 1))
    assert resolve_overlaps(cube, REACH) is cube


def test_a_face_drawn_twice_with_other_triangles_is_kept_once():
    cube = trimesh.creation.box((1, 1, 1))
    top = np.flatnonzero(np.isclose(cube.triangles_center[:, 2], 0.5))
    corners = np.unique(cube.faces[top])              # the top again, cut along its other diagonal
    order = corners[np.argsort(np.arctan2(*cube.vertices[corners][:, :2].T[::-1]))]
    again = trimesh.Trimesh(cube.vertices, [[order[0], order[1], order[2]], [order[0], order[2], order[3]]], process=False)
    mesh = welded(cube, again)
    assert (counts(mesh) > 2).any() and closed_solid(mesh) is None
    solid = solid_of(mesh)
    assert solid is not None and solid.volume == pytest.approx(1.0, rel=1e-9)


def test_two_boxes_with_a_face_each_at_the_joint_lose_the_inside_wall():
    low = trimesh.creation.box((1, 1, 1))
    high = trimesh.creation.box((1, 1, 1), trimesh.transformations.translation_matrix((0, 0, 1)))
    mesh = welded(low, high)
    assert (counts(mesh) > 2).any()
    solid = solid_of(mesh)
    assert solid is not None and solid.volume == pytest.approx(2.0, rel=1e-9)
    assert len(solid.split(only_watertight=False)) == 1


def test_a_stud_on_a_face_that_runs_on_under_it_loses_the_face_under_it():
    plate = plate_with_square()
    stud = trimesh.creation.box((1, 1, 1), trimesh.transformations.translation_matrix((0, 0, 0.5)))
    open_stud = trimesh.Trimesh(stud.vertices, stud.faces[~np.isclose(stud.triangles_center[:, 2], 0)],
                                process=False)       # the stud's walls and top, standing on the plate's top
    mesh = welded(plate, open_stud)
    assert (counts(mesh) == 3).any()
    solid = solid_of(mesh)
    assert solid is not None and solid.volume == pytest.approx(2 * 2 * 1 + 1, rel=1e-9)


def test_two_boxes_that_meet_along_an_edge_only_are_left_for_the_remesh():
    a = trimesh.creation.box((1, 1, 1))
    b = trimesh.creation.box((1, 1, 1), trimesh.transformations.translation_matrix((1, 1, 0)))
    mesh = welded(a, b)
    assert (counts(mesh) == 4).any()
    assert resolve_overlaps(mesh, REACH) is mesh      # every way around, the shared edge keeps four faces


def test_an_ldraw_part_with_its_top_drawn_twice_is_made_without_the_remesher(tmp_path):
    spy = Spy()
    # a 20 LDU cube, and its y = 20 face again as two triangles cut along its other diagonal
    again = "3 16 0 20 0 20 20 0 0 20 20\n3 16 20 20 0 20 20 20 0 20 20\n"
    b = PartBuilder(library=library(tmp_path / "ld", {"twice": box(0, 0, 0) + again}), remesher=spy)
    r = b.build(["twice"], 1, Tolerance.NORMAL)[0]
    assert spy.calls == 0 and r.solid == "exact"
    assert r.volume_mm3 == pytest.approx(20 ** 3 * 0.4 ** 3, abs=0.1)


def test_a_solid_folded_through_itself_is_told_from_a_true_one():
    a = trimesh.creation.box((1, 1, 1))
    b = trimesh.creation.box((1, 1, 1), trimesh.transformations.translation_matrix((0.5, 0, 0)))
    folded = trimesh.util.concatenate([a, b])         # one surface through the other: half of each is in both
    assert not solids._folded(a) and not solids._folded(trimesh.creation.icosphere(3))
    assert solids._folded(folded)


def test_cells_that_share_no_edge_are_solved_apart():
    """Two far apart problems have the answer each has alone, and one with no answer leaves the whole undecided."""
    cell = np.array([[0, 1, 2], [0, 1, 3], [1, 2, 3], [0, 2, 3], [0, 1, 2]])       # a tetrahedron, its bottom twice
    tags = np.array([-1, -1, -1, -1, 0])                     # ... the second time as a cell: not to be kept
    open_cell = cell[[1, 2, 3, 4]]                           # a tetrahedron whose bottom is a cell: to be kept
    both = np.vstack([cell, open_cell + 4])
    chosen = overlaps._choose(both, np.concatenate([tags, [-1, -1, -1, 1]]), 2)
    assert chosen is not None and chosen.tolist() == [False, True]
    torn = np.vstack([both, [[8, 9, 10], [8, 9, 11], [8, 9, 10]]])     # three faces on an edge, two of one cell
    assert overlaps._choose(torn, np.concatenate([tags, [-1, -1, -1, 1, 2, -1, 2]]), 3) is None


def test_a_great_many_cells_take_no_great_time():
    n = 30_000
    cell = np.array([[0, 1, 3], [1, 2, 3], [0, 2, 3], [0, 1, 2]])
    faces = (cell[None] + 4 * np.arange(n)[:, None, None]).reshape(-1, 3)
    tags = np.tile([-1, -1, -1, 0], n)
    tags[3::4] = np.arange(n)
    began = time.perf_counter()
    chosen = overlaps._choose(faces, tags, n)
    assert chosen is not None and chosen.all() and time.perf_counter() - began < 20
