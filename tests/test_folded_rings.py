"""A tube open against a folded ceiling (under a slope), closed by a ring flat on each side of the fold
(solids.cap_folded_rings)."""

import numpy as np
import pytest
import shapely
import trimesh

from cxscale.library import solids

CORNERS = 16
OUTER, INNER = 2.0, 1.0


def top(x: np.ndarray, slope: float, wave: float, bend: float = 0.0) -> np.ndarray:
    """The ceiling's height: flat at 3 where x < 0, rising at ``slope`` past the fold at x = 0; ``wave`` bends it more,
    and ``bend`` curves it all (a curved slope)."""
    return 3 + slope * np.maximum(x, 0) + wave * np.sin(3 * x) + bend * x ** 2


def tube(slope: float = 0.5, wave: float = 0.0, bend: float = 0.0) -> trimesh.Trimesh:
    """A tube standing on y = 0 (its foot a flat ring), open at the top, where it meets the ceiling ``top``: the outer
    and inner walls end at the ceiling, with nothing between them there."""
    a = np.linspace(0, 2 * np.pi, CORNERS, endpoint=False)
    verts, faces = [], []
    for r in (OUTER, INNER):
        x, z = r * np.cos(a), r * np.sin(a)
        verts += [np.stack([x, np.zeros_like(x), z], 1), np.stack([x, top(x, slope, wave, bend), z], 1)]
    verts = np.vstack(verts)            # outer foot, outer top, inner foot, inner top: CORNERS each
    k = np.arange(CORNERS)
    nxt = (k + 1) % CORNERS
    of, ot, inf, it = 0, CORNERS, 2 * CORNERS, 3 * CORNERS
    for foot, head in ((of, ot), (inf, it)):          # the walls
        faces += [np.stack([foot + k, foot + nxt, head + nxt], 1), np.stack([foot + k, head + nxt, head + k], 1)]
    faces += [np.stack([of + k, inf + nxt, of + nxt], 1), np.stack([of + k, inf + k, inf + nxt], 1)]   # the foot
    return trimesh.Trimesh(verts, np.vstack(faces), process=False)


def volume_under(slope: float) -> float:
    """The volume between y = 0 and the ceiling over the tube's ring (its walls are upright)."""
    a = np.linspace(0, 2 * np.pi, CORNERS, endpoint=False)
    ring = shapely.Polygon(np.stack([OUTER * np.cos(a), OUTER * np.sin(a)], 1),
                           [np.stack([INNER * np.cos(a), INNER * np.sin(a)], 1)])
    past = ring.intersection(shapely.box(0, -10, 10, 10))       # the part of the ring past the fold
    return 3 * ring.area + slope * past.area * past.centroid.x


def test_a_tube_open_against_a_fold_gets_a_ring_flat_on_each_side():
    mesh = tube()
    assert solids.cap_flat_holes(mesh) is mesh          # the rims are not flat: the flat caps leave them
    ringed = solids.cap_folded_rings(mesh)
    assert ringed is not mesh and ringed.is_watertight
    added = ringed.faces[len(mesh.faces):]
    assert np.isin(added, np.arange(CORNERS, 2 * CORNERS)).any() and added.max() < len(mesh.vertices)   # no new corners
    solid = solids.closed_solid(ringed)
    assert solid is not None and solid.volume == pytest.approx(volume_under(0.5), rel=1e-9)


def test_a_tube_open_against_a_flat_slant_gets_a_flat_ring():
    mesh = tube(slope=0.0)
    mesh.vertices[:, 1] += 0.3 * mesh.vertices[:, 0] * (mesh.vertices[:, 1] > 0)    # the whole ceiling slanted
    assert solids.cap_flat_holes(mesh) is not mesh                    # flat: the flat caps ring it already ...
    ringed = solids.cap_folded_rings(mesh)
    assert ringed is not mesh and ringed.is_watertight              # ... and so does this
    assert solids.closed_solid(ringed).volume == pytest.approx(solids.closed_solid(solids.cap_flat_holes(mesh)).volume)


def test_a_tube_open_against_a_ceiling_bent_more_than_once_is_left():
    mesh = tube(wave=0.2)
    assert solids.cap_folded_rings(mesh) is mesh


def test_a_hole_with_no_rim_inside_it_is_left():
    mesh = tube()
    lone = trimesh.Trimesh(mesh.vertices, mesh.faces[: 2 * CORNERS], process=False)     # the outer wall alone
    assert solids.cap_folded_rings(lone) is lone


def test_a_part_with_a_tube_under_a_fold_is_made_exact_and_checked_for_folds(monkeypatch):
    checked = []
    real = solids._folded
    monkeypatch.setattr(solids, "_folded", lambda s: checked.append(1) or real(s))
    solid = solids.exact_solid(tube(), 1.0)
    assert solid is not None and solid.volume == pytest.approx(volume_under(0.5), rel=1e-9)
    assert checked


def test_a_tube_open_against_a_curved_ceiling_gets_a_strip_from_rim_to_rim():
    mesh = tube(slope=0.0, bend=0.3)                    # a curved slope: no plane, nor two, holds the rims
    assert solids.cap_folded_rings(mesh) is mesh
    stripped = solids.cap_curved_rings(mesh)
    assert stripped is not mesh and stripped.is_watertight
    assert stripped.faces[len(mesh.faces):].max() < len(mesh.vertices)              # no new corners
    a = np.linspace(0, 2 * np.pi, CORNERS, endpoint=False)
    ring = shapely.Polygon(np.stack([OUTER * np.cos(a), OUTER * np.sin(a)], 1),
                           [np.stack([INNER * np.cos(a), INNER * np.sin(a)], 1)])
    xs = np.linspace(-OUTER, OUTER, 801)
    x, z = (g.ravel() for g in np.meshgrid(xs, xs))
    under = top(x[shapely.contains_xy(ring, x, z)], 0.0, 0.0, 0.3).sum() * (xs[1] - xs[0]) ** 2   # under the curve
    solid = solids.exact_solid(mesh, 1.0)
    # the strip runs straight from rim to rim, across the curve: a little over it, not more than 1%
    assert solid is not None and under < solid.volume < 1.01 * under


def test_a_strip_joins_only_a_rim_with_the_one_inside_it():
    mesh = tube(slope=0.0, bend=0.3)
    lone = trimesh.Trimesh(mesh.vertices, mesh.faces[: 2 * CORNERS], process=False)     # the outer wall alone
    assert solids.cap_curved_rings(lone) is lone
