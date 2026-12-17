"""Gear teeth: each flank moves in by half the clearance, so two gears together have the whole backlash."""

from functools import lru_cache

import numpy as np
import pytest
import trimesh

from cxscale.library import fits
from cxscale.library.geometry import hole_axes
from cxscale.library.ldraw import fit_kind

from .helpers import make_library

OVERRIDES = {"extra_holes": {}, "abs_holes": {}}
N, ROOT, TIP, THICK, WIDTH = 12, 10.0, 14.0, 4.0, 3.0   # mm: 12 square teeth on a 10 mm hub


@lru_cache(maxsize=4)
def gear(n: int = N, width: float = WIDTH) -> trimesh.Trimesh:
    """A spur gear with square teeth, z from 0 to THICK, tooth 0 along +x. Dense, like the remeshed parts."""
    hub = trimesh.creation.cylinder(radius=ROOT, height=THICK, sections=120)
    hub.apply_translation([0, 0, THICK / 2])
    parts = [hub]
    for k in range(n):
        tooth = trimesh.creation.box(extents=[TIP - ROOT + 1, width, THICK])
        tooth.apply_translation([(TIP + ROOT - 1) / 2, 0, THICK / 2])
        tooth.apply_transform(trimesh.transformations.rotation_matrix(2 * np.pi * k / n, [0, 0, 1]))
        parts.append(tooth)
    g = trimesh.boolean.union(parts, engine="manifold")
    return g.subdivide_to_size(0.5)


def tooth_specs(n: int = N, jitter: float = 0.0) -> list[dict]:
    out = []
    for k in range(n):
        th = 2 * np.pi * (k + (jitter if k % 2 else 0.0)) / n
        o = [np.cos(th), np.sin(th), 0.0]
        out.append({"kind": "tooth", "c": [ROOT * o[0], ROOT * o[1], THICK / 2], "a": o,
                    "x": [o[1], -o[0], 0.0], "z": [0.0, 0.0, 1.0]})
    return out


def width_at(mesh: trimesh.Trimesh, radius: float) -> float:
    """Width of the +x tooth, measured along a straight line across it."""
    ys = np.linspace(-WIDTH, WIDTH, 1201)
    pts = np.column_stack([np.full_like(ys, radius), ys, np.full_like(ys, THICK / 2)])
    return float(mesh.contains(pts).sum() * (ys[1] - ys[0]))


@pytest.mark.parametrize("tol", [0.1, 0.2, 0.3])
def test_each_flank_moves_in_by_half_the_clearance(tol):
    g = gear()
    cut, done = fits.cut_clearance(g, "g", tooth_specs(), 1.0, tol, OVERRIDES)
    assert done["teeth"] == N
    before, after = width_at(g, 12.5), width_at(cut, 12.5)
    assert before == pytest.approx(WIDTH, abs=0.02)
    assert before - after == pytest.approx(tol, abs=0.02)        # two flanks of tol / 2
    assert cut.is_watertight


def test_the_hub_and_the_gap_floor_do_not_move():
    g = gear()
    cut, _ = fits.cut_clearance(g, "g", tooth_specs(), 1.0, 0.3, OVERRIDES)
    gap = np.array([[ROOT + 0.05, 0.0, THICK / 2]])
    th = np.pi / N                                            # the middle of a gap
    gap = np.array([[(ROOT + 0.05) * np.cos(th), (ROOT + 0.05) * np.sin(th), THICK / 2],
                    [(ROOT - 0.05) * np.cos(th), (ROOT - 0.05) * np.sin(th), THICK / 2],
                    [3.0, 0.0, THICK / 2]])
    assert g.contains(gap).tolist() == cut.contains(gap).tolist() == [False, True, True]
    assert cut.bounds[1][2] == pytest.approx(THICK) and cut.bounds[0][2] == pytest.approx(0.0)


def test_the_thinning_fades_in_from_the_root_and_removes_about_the_expected_volume():
    g = gear()
    cut, _ = fits.cut_clearance(g, "g", tooth_specs(), 1.0, 0.2, OVERRIDES)
    # 12 teeth x two flanks x 0.1 mm x 4 mm tall x the part of the 4 mm of tooth that is fully thinned (3.5)
    assert g.volume - cut.volume == pytest.approx(12 * 0.2 * THICK * 3.5, rel=0.12)


def test_a_part_without_teeth_is_left_alone():
    disc = trimesh.creation.cylinder(radius=ROOT, height=THICK)
    cut, done = fits.cut_clearance(disc, "g", tooth_specs(), 1.0, 0.2, OVERRIDES)
    assert done["teeth"] == 0 and cut is disc


def test_a_solid_disc_is_not_mistaken_for_teeth():
    disc = trimesh.creation.cylinder(radius=TIP, height=THICK)
    assert fits.cut_clearance(disc, "g", tooth_specs(), 1.0, 0.2, OVERRIDES)[1]["teeth"] == 0


def test_too_few_or_unevenly_spaced_teeth_are_not_a_gear():
    g = gear()
    assert fits.cut_clearance(g, "g", tooth_specs()[:5], 1.0, 0.2, OVERRIDES)[1]["teeth"] == 0
    assert fits.cut_clearance(g, "g", tooth_specs(jitter=0.4), 1.0, 0.2, OVERRIDES)[1]["teeth"] == 0


def test_a_thin_tooth_is_never_thinned_away():
    g = gear(width=0.3)
    cut, done = fits.cut_clearance(g, "g", tooth_specs(), 1.0, 0.3, OVERRIDES)
    assert cut.is_watertight and cut.volume > 0 and cut.volume <= g.volume
    assert width_at(cut, 12.5) >= 0.3 * 0.55                  # at most 0.4 of each half-width comes off a flank


def test_ldraw_tooth_references_become_teeth_pointing_out(tmp_path):
    lib = make_library(tmp_path / "ld")
    (lib.root / "p" / "tooth8.dat").write_text("0 Tooth\n", encoding="latin-1")
    lines = ["0 Gear"]
    for k in range(8):
        th = 2 * np.pi * k / 8
        c, s = np.cos(th), np.sin(th)
        lines.append(f"1 16 {7 * c:.4f} {7 * s:.4f} 0 {s:.4f} {c:.4f} 0 {-c:.4f} {s:.4f} 0 0 0 1 tooth8.dat")
    lines.append("4 16 0 0 0 20 0 0 20 20 0 0 20 0")
    (lib.root / "parts" / "gear.dat").write_text("\n".join(lines) + "\n", encoding="latin-1")
    _, holes = lib.load_part("gear")
    teeth = [s for s in hole_axes(holes) if s["kind"] == "tooth"]
    assert len(teeth) == 8
    for s in teeth:
        assert np.allclose(s["a"], np.asarray(s["c"]) / 7, atol=1e-3)     # +Y points out from the axle


def test_only_known_tooth_primitives_count():
    assert fit_kind("tooth16.dat") == "tooth" and fit_kind("s\\toothb20.dat") == "tooth"
    assert fit_kind("toothl.dat") is None and fit_kind("tooth.dat") is None


def test_a_coarse_mesh_gets_the_full_thinning_too():
    """Decimated parts have long flat flanks with no vertices in the middle: the faces are split first."""
    hub = trimesh.creation.cylinder(radius=ROOT, height=THICK, sections=120)
    hub.apply_translation([0, 0, THICK / 2])
    teeth = []
    for k in range(N):
        tooth = trimesh.creation.box(extents=[TIP - ROOT + 1, WIDTH, THICK])
        tooth.apply_translation([(TIP + ROOT - 1) / 2, 0, THICK / 2])
        tooth.apply_transform(trimesh.transformations.rotation_matrix(2 * np.pi * k / N, [0, 0, 1]))
        teeth.append(tooth)
    coarse = trimesh.boolean.union([hub, *teeth], engine="manifold")
    assert len(coarse.faces) < 3000
    cut, done = fits.cut_clearance(coarse, "g", tooth_specs(), 1.0, 0.3, OVERRIDES)
    assert done["teeth"] == N and cut.is_watertight
    assert width_at(coarse, 12.5) - width_at(cut, 12.5) == pytest.approx(0.3, abs=0.03)
    assert len(cut.faces) < 60_000
