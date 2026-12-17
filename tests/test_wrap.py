"""Prints drawn on the facets of LDraw's circle are laid on the true surface (``rounding.wrap``)."""

import math
from pathlib import Path

import numpy as np
import pytest
import trimesh

from cxscale.library import rounding
from cxscale.library.geometry import weld
from cxscale.library.ldraw import Library

R, H = 13.0, 13.0       # a minifigure head's wall: radius 13, 13 high


def _corner(i: int, r: float = 1.0) -> tuple[float, float]:
    """Corner ``i`` of LDraw's 16 sided circle, to four decimals as its files have it."""
    return round(r * math.cos(i * math.pi / 8), 4), round(r * math.sin(i * math.pi / 8), 4)


def _open_edges(tris: np.ndarray) -> int:
    v, f = weld(tris)
    _, counts = np.unique(trimesh.Trimesh(v, f, process=False).edges_sorted, axis=0, return_counts=True)
    return int((counts == 1).sum())


def _edge_points(tris: np.ndarray) -> np.ndarray:
    """Every corner and every side's middle."""
    return np.concatenate([tris.reshape(-1, 3), ((tris + np.roll(tris, -1, axis=1)) / 2).reshape(-1, 3)])


def _write_head(root: Path) -> None:
    """A can like a printed minifigure head: the back half a 2-4cyli, the front half drawn by hand on the 16-gon's
    facets, with a print on the middle six (four triangles around an odd point, in color 4) and the two next to
    the cylinder fanned to meet its full-height side; discs on top and bottom."""
    (root / "p").mkdir(parents=True)
    (root / "parts").mkdir()
    half = [f"4 16 {a[0]} 1 {a[1]} {b[0]} 1 {b[1]} {b[0]} 0 {b[1]} {a[0]} 0 {a[1]}"
            for a, b in ((_corner(i), _corner(i + 1)) for i in range(8))]
    disc = [f"3 16 0 0 0 {a[0]} 0 {a[1]} {b[0]} 0 {b[1]}" for a, b in ((_corner(i), _corner(i + 1)) for i in range(16))]
    (root / "p" / "2-4cyli.dat").write_text("0 Cylinder 0.5\n" + "\n".join(half) + "\n")
    (root / "p" / "4-4disc.dat").write_text("0 Disc 1.0\n" + "\n".join(disc) + "\n")

    def at(i: int, t: float, y: float) -> str:
        """The point a fraction ``t`` along facet ``i`` at height ``y``, as a print's file gives it."""
        a, b = np.array(_corner(i)) * R, np.array(_corner(i + 1)) * R
        return f"{round(a[0] + t * (b[0] - a[0]), 4)} {y} {round(a[1] + t * (b[1] - a[1]), 4)}"

    lines = [f"1 16 0 0 0 {R} 0 0 0 {H} 0 0 0 {R} 2-4cyli.dat",
             f"1 16 0 0 0 {R} 0 0 0 1 0 0 0 {R} 4-4disc.dat",
             f"1 16 0 {H} 0 {R} 0 0 0 -1 0 0 0 {R} 4-4disc.dat"]
    y1, y2, mid = 3.7, 8.3, (0.37, 5.9)
    lines += [f"3 16 {at(8, 0, 0)} {at(8, 0, H)} {at(8, 1, y2)}", f"3 16 {at(8, 0, 0)} {at(8, 1, y2)} {at(8, 1, y1)}",
              f"3 16 {at(8, 0, 0)} {at(8, 1, y1)} {at(8, 1, 0)}", f"3 16 {at(8, 0, H)} {at(8, 1, H)} {at(8, 1, y2)}",
              f"3 16 {at(15, 0, y2)} {at(15, 1, H)} {at(15, 1, 0)}", f"3 16 {at(15, 0, y1)} {at(15, 0, y2)} {at(15, 1, 0)}",
              f"3 16 {at(15, 0, 0)} {at(15, 0, y1)} {at(15, 1, 0)}", f"3 16 {at(15, 0, y2)} {at(15, 0, H)} {at(15, 1, H)}"]
    for i in range(9, 15):
        p = at(i, *mid)
        lines += [f"4 16 {at(i, 0, H)} {at(i, 1, H)} {at(i, 1, y2)} {at(i, 0, y2)}",
                  f"4 16 {at(i, 0, y1)} {at(i, 1, y1)} {at(i, 1, 0)} {at(i, 0, 0)}",
                  f"3 4 {at(i, 0, y1)} {p} {at(i, 1, y1)}",
                  f"3 4 {at(i, 1, y1)} {p} {at(i, 1, y2)}",
                  f"3 4 {at(i, 1, y2)} {p} {at(i, 0, y2)}",
                  f"3 4 {at(i, 0, y2)} {p} {at(i, 0, y1)}"]
    (root / "parts" / "head.dat").write_text("0 Printed can\n" + "\n".join(lines) + "\n")


def test_a_print_drawn_on_the_16_gon_is_laid_on_the_circle_and_stays_closed(tmp_path):
    _write_head(tmp_path)
    flat, _ = Library(tmp_path, round_curves=False).load_part("head")
    lib = Library(tmp_path)
    rnd, _ = lib.load_part("head")
    assert _open_edges(flat) == 0
    assert _open_edges(rnd) == 0
    assert lib._wrapped["head"]
    sag = lib._sag.get("head", rounding.SAG_LDU)            # a print may need a coarser rounding to wrap
    pts = _edge_points(rnd)
    r = np.hypot(pts[:, 0], pts[:, 2])
    wall = (r > R - 1) & (pts[:, 1] > 0) & (pts[:, 1] < H)
    assert R - r[wall].max() > -1e-3                        # nothing sticks out
    assert (R - r[wall]).max() < sag           # and the front is as round as the back
    assert rounding.signed_volume(rnd) == pytest.approx(rounding.signed_volume(flat), rel=0.05)
    # the print lies on the shape it is painted on
    painted, codes = lib.load_painted("head")
    assert set(codes.tolist()) == {4}
    pr = np.hypot(_edge_points(painted)[:, 0], _edge_points(painted)[:, 2])
    assert (R - pr).max() < sag and R - pr.max() > -1e-3
    assert (np.abs(np.hypot(painted[..., 0], painted[..., 2]) - R) < 1e-3).all()     # LDraw keeps 4 decimals


def _unit_cylinder() -> rounding.Surface:
    xf = np.eye(4)
    xf[0, 0], xf[1, 1], xf[2, 2] = R, H, R
    surface = rounding.Surface.of("2-4cyli.dat", xf, 16)
    assert surface is not None
    return surface


def test_a_polygon_off_the_facets_is_left_as_drawn():
    (ax, az), (bx, bz) = _corner(9, R), _corner(10, R)
    inward = 1 - 3 * rounding.WRAP_LDU / R      # three times the tolerance inside the facet
    poly = np.array([[ax, 2.0, az], [bx, 2.0, bz], [bx, 5.0, bz], [ax, 5.0, az]])
    poly[:, [0, 2]] *= inward
    laid, cut = rounding.wrap([poly], [_unit_cylinder()])
    assert laid == [None] and cut == []
    # the same polygon on the facet goes onto the circle
    laid, cut = rounding.wrap([poly / np.array([inward, 1, inward])], [_unit_cylinder()])
    assert laid[0] is not None and cut


def test_a_print_on_a_torus_facet_goes_onto_the_torus():
    tube = 0.625
    xf = np.diag([8.0, -6.4, 8.0, 1.0])
    xf[1, 3] = 4.0
    surface = rounding.Surface.of("t04o6250.dat", xf, 16)
    assert surface is not None
    step = math.pi / 8

    def on(theta: float, phi: float) -> np.ndarray:
        rho = 1 + tube * math.cos(phi)
        return (xf[:3, :3] @ np.array([rho * math.cos(theta), tube * math.sin(phi), rho * math.sin(theta)])
                + xf[:3, 3])

    c = [np.round(on(t, p), 4) for t, p in ((step, step), (2 * step, step), (2 * step, 2 * step), (step, 2 * step))]
    odd = np.round(0.3 * c[0] + 0.2 * c[1] + 0.1 * c[2] + 0.4 * c[3], 4)     # a print's point on the flat facet
    polys = [np.array([c[0], c[1], odd]), np.array([c[1], c[2], odd]), np.array([c[2], c[3], odd]),
             np.array([c[3], c[0], odd])]
    laid, _ = rounding.wrap(polys, [surface])
    assert all(w is not None for w in laid)
    tris = np.array([t for w in laid if w is not None for t in w])
    loc = (tris.reshape(-1, 3) - xf[:3, 3]) / np.array([8.0, -6.4, 8.0])
    tube_r = np.hypot(np.hypot(loc[:, 0], loc[:, 2]) - 1, loc[:, 1])
    assert tube_r == pytest.approx(tube, abs=1e-3)          # LDraw's corners are four decimals off
    # a patch: open only around its rim, the facet's four sides
    v, f = weld(tris)
    edges, counts = np.unique(trimesh.Trimesh(v, f, process=False).edges_sorted, axis=0, return_counts=True)
    ends = (v[edges[counts == 1]].reshape(-1, 3) - xf[:3, 3]) / np.array([8.0, -6.4, 8.0])
    theta = np.arctan2(ends[:, 2], ends[:, 0]) / step
    phi = np.arctan2(ends[:, 1], np.hypot(ends[:, 0], ends[:, 2]) - 1) / step
    # the rim between the corners is laid on the torus too, to a few thousandths of a LDU
    assert ((np.abs(theta - np.round(theta)) < 4e-3) | (np.abs(phi - np.round(phi)) < 4e-3)).all()
    corners = {tuple(np.round(p, 4)) for p in c}
    assert corners <= {tuple(np.round(p, 4)) for p in tris.reshape(-1, 3)}    # the facet's corners stay put


@pytest.mark.real
def test_a_printed_minifigure_head_is_as_round_as_the_plain_one(monkeypatch):
    from cxscale.core import settings

    root = settings.ldraw_dir()
    if root is None:
        pytest.skip("LDraw not found")
    lib = Library(root)
    plain, _ = lib.load_part("3626c")
    printed, _ = lib.load_part("3626cps2")
    for tris in (plain, printed):
        pts = _edge_points(tris)
        r = np.hypot(pts[:, 0], pts[:, 2])
        wall = (np.abs(r - 13) < 0.6) & (pts[:, 1] > 4.05) & (pts[:, 1] < 16.95)
        assert (13 - r[wall]).max() < 0.02
        # the tube around the top (radius 5 across, 4 along Y, around a circle of radius 8 at y = 4)
        top = (r > 8.05) & (pts[:, 1] < 3.95) & (np.hypot((r - 8) / 5, (pts[:, 1] - 4) / 4) > 0.8)
        assert (1 - np.hypot((r[top] - 8) / 5, (pts[top, 1] - 4) / 4)).max() < 0.01
    # and no more open than it was with its print as drawn
    monkeypatch.setattr(rounding, "wrap", lambda polys, surfaces, straight=None: ([None] * len(polys), []))
    drawn, _ = Library(root).load_part("3626cps2")
    assert rounding.open_length(printed) <= rounding.open_length(drawn) + 1e-3
