"""Does a finished real part have the press fit it was asked for? Negative clearance (firm -0.1 mm, press -0.05 mm).

Run with ``pytest -m real``. Measured the way ``test_real_fits.py`` does it, at 2x, within 0.05 mm of the target:
holes, sockets and bores are narrower than the clearance's size, studs, tubes and gear flanks fatter by half of it.
"""

import numpy as np
import pytest
import trimesh

from cxscale.core import settings
from cxscale.core.scale import mm_per_ldu
from cxscale.core.tolerance import Tolerance
from cxscale.library import fits, gears, measure
from cxscale.library.build import PartBuilder
from cxscale.library.geometry import load_mesh, weld

pytestmark = pytest.mark.real

SCALE = 2.0
TOLS = [Tolerance.FIRM, Tolerance.PRESS]
WITHIN = 0.05             # mm


@pytest.fixture(scope="module")
def builder():
    if settings.ldraw_dir() is None or settings.blender_path() is None:
        pytest.skip("LDraw or Blender not found")
    return PartBuilder()


def finished(builder, pid, tol, scale=SCALE):
    """(the finished mesh, its fits with centres in the mesh's own millimetres, millimetres per LDU, the corner)."""
    r = builder.build([pid], scale, tol)[0]
    assert r.status == "ok" and r.watertight and r.corner_mm
    mesh = load_mesh(r.file)
    mesh.merge_vertices()
    mm = mm_per_ldu(scale)
    specs = [dict(s, c=np.asarray(s["c"], float) * mm - np.asarray(r.corner_mm), a=np.asarray(s["a"], float))
             for s in builder.stored_fits(pid, scale)]
    return mesh, specs, mm, np.asarray(r.corner_mm)


def ldraw_mesh(builder, pid, mm):
    """LDraw's own triangles in millimetres: the nominal shape (not a closed mesh)."""
    tris, _ = builder.library.load_part(builder.library.resolve_part(pid))
    v, f = weld(tris)
    return trimesh.Trimesh(v * mm, f, process=False)


@pytest.mark.parametrize("tol", TOLS)
def test_a_pin_hole_is_smaller_by_the_clearance(builder, tol):
    mesh, specs, mm, _ = finished(builder, "32316", tol)                    # beam 5: five pin holes
    target = fits.HOLE_RADIUS_LDU * mm + tol.mm                             # tol.mm is negative: a smaller hole
    assert target < fits.HOLE_RADIUS_LDU * mm
    middle = mesh.bounds.mean(axis=0)
    seen = {}
    for s in (s for s in specs if s["kind"] == "round"):
        p = s["c"] + s["a"] * float((middle - s["c"]) @ s["a"])
        d = measure.bore_radii(mesh, p, s["a"])
        if np.isfinite(d).all() and d.max() < 1.3 * (fits.HOLE_RADIUS_LDU * mm):
            seen[tuple(np.round(p, 1))] = d
    assert len(seen) == 5
    for d in seen.values():
        assert abs(np.median(d) - target) <= WITHIN and abs(d.min() - target) <= WITHIN and abs(d.max() - target) <= WITHIN


@pytest.mark.smoke
@pytest.mark.parametrize("tol", TOLS)
def test_studs_and_the_tube_are_fatter_by_half_the_clearance(builder, tol):
    mesh, specs, mm, _ = finished(builder, "3003", tol)                     # 2 x 2 brick: four studs, one tube
    found = {"stud": 0, "tube": 0}
    for s in (s for s in specs if s["kind"] in found):
        r, length = s["r"] * mm, s["len"] * mm
        d = measure.post_radii(mesh, s["c"] - s["a"] * length * 0.6, s["a"], r * 1.3)
        target = r - tol.mm * fits.SURFACE_SHARE                            # r plus half the magnitude
        assert target > r
        assert abs(np.median(d) - target) <= WITHIN and abs(d.min() - target) <= WITHIN and abs(d.max() - target) <= WITHIN
        found[s["kind"]] += 1
    assert found == {"stud": 4, "tube": 1}


@pytest.mark.parametrize("tol", TOLS)
def test_a_clip_bore_is_smaller_by_the_clearance(builder, tol):
    mesh, specs, mm, _ = finished(builder, "61252", tol)                    # plate 1 x 1 with a clip
    clip = next(s for s in specs if s["kind"] == "clip")
    d = measure.bore_radii(mesh, clip["c"], clip["a"])
    d = d[d < 2 * clip["r"] * mm]                                           # not through the open side
    target = clip["r"] * mm + tol.mm
    assert len(d) > measure.RAYS / 2 and abs(np.median(d) - target) <= WITHIN and abs(d.min() - target) <= WITHIN


@pytest.mark.parametrize("tol", TOLS)
def test_a_ball_socket_is_smaller_than_ldraw_draws_it_by_the_clearance(builder, tol):
    mesh, specs, mm, corner = finished(builder, "14704", tol)               # plate 1 x 2 with a ball socket
    socket = next(s for s in specs if s["kind"] == "socket")

    def radius(m, centre):
        d = measure.cavity_radii(m, centre)
        return float(np.median(d[(d > 4.8 * mm) & (d < 11.2 * mm)]))        # the walls about a ball's radius away

    drawn = radius(ldraw_mesh(builder, "14704", mm), socket["c"] + corner)
    assert abs(radius(mesh, socket["c"]) - drawn - tol.mm) <= WITHIN
    assert radius(mesh, socket["c"]) < drawn


@pytest.mark.parametrize("tol", TOLS)
def test_a_gear_flank_is_fatter_by_half_the_clearance_along_the_whole_tooth(builder, tol):
    mesh, specs, mm, corner = finished(builder, "3647", tol)                # 8 teeth
    drawn = ldraw_mesh(builder, "3647", mm)
    origins = np.array([s["c"] + corner for s in specs if s["kind"] == "tooth"])
    centre, axle, u, v = gears.gear_frame(origins)
    rel = origins - centre
    root = float(np.linalg.norm(rel - np.outer(rel @ axle, axle), axis=1).mean())
    at = np.asarray(drawn.vertices) - centre
    radius = np.hypot(at @ u, at @ v)
    height = float(radius.max()) - root
    along = (at @ axle)[radius > root + 0.5 * height]
    radii = np.linspace(root + (gears.FADE + 0.02) * height, root + 0.97 * height, 12)
    heights = np.linspace(along.min(), along.max(), 9)[1:-1]
    teeth = len(origins)
    before = measure.tooth_half_widths(drawn, centre, axle, u, v, teeth, radii, heights)
    after = measure.tooth_half_widths(mesh, centre - corner, axle, u, v, teeth, radii, heights)
    assert (before > 0).all() and (after > 0).all()
    taken = before - after                                                  # negative: the flank moved out
    assert (taken < 0).all()
    assert np.abs(taken - tol.mm * fits.SURFACE_SHARE).max() <= WITHIN, taken


@pytest.mark.parametrize("tol", TOLS)
@pytest.mark.parametrize("pid", ["32316", "3003", "61252", "14704", "3647"])
def test_a_press_fit_part_is_watertight_and_has_more_volume_than_the_same_part_at_zero(builder, pid, tol):
    zero = builder.build([pid], SCALE, Tolerance.ZERO)[0]
    r = builder.build([pid], SCALE, tol)[0]
    assert r.status == "ok" and r.watertight and zero.watertight
    assert r.volume_mm3 > zero.volume_mm3
    assert r.dims_mm == pytest.approx(zero.dims_mm, abs=0.2)                # fits are inside: the outside is the same size


def test_firm_has_more_volume_than_press_which_has_more_than_zero(builder):
    vol = {t: builder.build(["3003"], SCALE, t)[0].volume_mm3 for t in (Tolerance.ZERO, Tolerance.PRESS, Tolerance.FIRM)}
    assert vol[Tolerance.FIRM] > vol[Tolerance.PRESS] > vol[Tolerance.ZERO]
