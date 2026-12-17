"""True round curves for LDraw's circle primitives (library/rounding.py) and the loader that uses them."""

import math
from pathlib import Path

import numpy as np
import pytest
import trimesh

from cxscale.library import rounding
from cxscale.library.geometry import weld
from cxscale.library.ldraw import Library

C, S = math.cos(math.pi / 8), math.sin(math.pi / 8)     # LDraw's 16 sided circle, 4 decimals in its files


def _ring(r: float) -> list[tuple[float, float]]:
    return [(round(r * math.cos(i * math.pi / 8), 4), round(r * math.sin(i * math.pi / 8), 4)) for i in range(17)]


def _write_primitives(root: Path) -> None:
    """A 16 sided unit cylinder, disc and 2-wide ring, written the way LDraw's own p/ files are."""
    p = root / "p"
    p.mkdir(parents=True)
    pts = _ring(1)
    cyl = [f"4 16 {a[0]} 1 {a[1]} {b[0]} 1 {b[1]} {b[0]} 0 {b[1]} {a[0]} 0 {a[1]}" for a, b in zip(pts, pts[1:], strict=False)]
    disc = [f"3 16 0 0 0 {a[0]} 0 {a[1]} {b[0]} 0 {b[1]}" for a, b in zip(pts, pts[1:], strict=False)]
    out = _ring(2)
    ring = [f"4 16 {o[0]} 0 {o[1]} {p2[0]} 0 {p2[1]} {i2[0]} 0 {i2[1]} {i[0]} 0 {i[1]}"
            for o, p2, i, i2 in zip(out, out[1:], pts, pts[1:], strict=False)]
    (p / "4-4cyli.dat").write_text("0 Cylinder 1.0\n" + "\n".join(cyl) + "\n")
    (p / "4-4disc.dat").write_text("0 Disc 1.0\n" + "\n".join(disc) + "\n")
    (p / "4-4ring1.dat").write_text("0 Ring 1 x 1.0\n" + "\n".join(ring) + "\n")
    (root / "parts").mkdir()


def _open_edges(tris: np.ndarray) -> int:
    v, f = weld(tris)
    m = trimesh.Trimesh(v, f, process=False)
    _, counts = np.unique(m.edges_sorted, axis=0, return_counts=True)
    return int((counts == 1).sum())


def test_a_cylinder_segment_is_cut_onto_the_true_circle():
    quad = np.array([[1, 1, 0], [C, 1, S], [C, 0, S], [1, 0, 0]], dtype=float)
    out = rounding.refine(quad, "turned", scale=20)
    pts = np.concatenate(out)
    assert len(out) > 2
    assert np.hypot(pts[:, 0], pts[:, 2]) == pytest.approx(1.0, abs=1e-4)


def test_a_small_circle_is_left_as_it_is():
    quad = np.array([[1, 1, 0], [C, 1, S], [C, 0, S], [1, 0, 0]], dtype=float)
    assert len(rounding.refine(quad, "turned", scale=0.02)) == 2
    assert rounding.splits(0.01, 16) == 1


def test_bigger_circles_are_cut_finer_and_stay_within_the_sag():
    assert rounding.splits(6, 16) < rounding.splits(40, 16) <= rounding.MAX_SPLIT
    for r in (6, 20, 40):
        sides = 16 * rounding.splits(r, 16)
        assert r * (1 - math.cos(math.pi / sides)) <= rounding.SAG_LDU + 1e-9


def test_an_ndis_fans_from_its_square_corner_and_keeps_the_square_side_straight():
    tri = np.array([[C, 0, S], [1, 0, 0], [1, 0, 1]], dtype=float)     # LDraw's 1-4ndis, first triangle
    out = rounding.refine(tri, "flat", scale=40)
    pts = np.concatenate(out)
    assert all((t[0] == [1, 0, 1]).all() for t in out)
    on_circle = np.abs(np.hypot(pts[:, 0], pts[:, 2]) - 1) < 1e-4
    assert on_circle.sum() + sum((p == [1, 0, 1]).all() for p in pts) == len(pts)


def test_a_sphere_piece_is_pushed_out_to_the_radius():
    tri = np.array([[1, 0, 0], [C, S, 0], [C, 0, S]], dtype=float)
    pts = np.concatenate(rounding.refine(tri, "sphere", scale=30))
    assert np.linalg.norm(pts, axis=1) == pytest.approx(1.0, abs=1e-4)


def _torus_quads(r: float, tube_from: float, tube_to: float, tube_steps: int, major_steps: int) -> list[str]:
    """A torus primitive's quads as LDraw writes them: corners to four decimals, each quad a ring step by a tube
    step (angles in degrees; the tube angle runs from the outer equator toward +Y)."""
    def at(t: int, f: int) -> str:
        th = math.radians(22.5 * t)
        ph = math.radians(tube_from + (tube_to - tube_from) * f / tube_steps)
        rho = 1 + r * math.cos(ph)
        return f"{rho * math.cos(th):.4f} {r * math.sin(ph):.4f} {rho * math.sin(th):.4f}"
    return [f"4 16 {at(t, f)} {at(t + 1, f)} {at(t + 1, f + 1)} {at(t, f + 1)}"
            for t in range(major_steps) for f in range(tube_steps)]


def _on_torus(pts: np.ndarray, r: float) -> np.ndarray:
    return np.hypot(np.hypot(pts[:, 0], pts[:, 2]) - 1, pts[:, 1]) - r


def test_a_torus_quarter_is_cut_round_its_tube_and_along_its_big_circle_onto_the_true_torus():
    quads = _torus_quads(0.625, 0, 90, 4, 4)               # t04o6250: the outer quarter of the tube
    arcs: list[np.ndarray] = []
    out = [t for q in quads for t in rounding.refine(
        np.array(q.split()[2:], dtype=float).reshape(4, 3), "torus", scale=8, arcs=arcs)]
    pts = np.concatenate(out)
    assert len(out) > 8 * len(quads)
    assert np.abs(_on_torus(pts, 0.625)).max() < 1e-4
    # cut around the tube as well as along the big circle: a point between LDraw's four tube steps
    phi = np.degrees(np.arctan2(pts[:, 1], np.hypot(pts[:, 0], pts[:, 2]) - 1))
    assert np.abs((phi + 11.25) % 22.5 - 11.25).max() > 2
    assert any(np.ptp(a[:, 1]) > 0.1 for a in arcs)        # the tube edges are kept for ``seams``


def test_a_whole_torus_from_quarters_stays_closed_when_rounded(tmp_path):
    """Four quarters of a whole tube (t04q-like), squashed along Y as a minifigure head squashes its tori: each cuts
    the tube where it meets the next from its own file, and the ring must not come apart."""
    (tmp_path / "p").mkdir(parents=True)
    (tmp_path / "parts").mkdir()
    (tmp_path / "p" / "t04q2500.dat").write_text("0 Torus Tube 1 x 0.2500 x 0.25\n"
                                                 + "\n".join(_torus_quads(0.25, -180, 180, 16, 4)) + "\n")
    (tmp_path / "parts" / "ring.dat").write_text("\n".join([
        "0 Ring",
        "1 16 0 0 0 20 0 0 0 16 0 0 0 20 t04q2500.dat",
        "1 16 0 0 0 0 0 20 0 16 0 -20 0 0 t04q2500.dat",
        "1 16 0 0 0 -20 0 0 0 16 0 0 0 -20 t04q2500.dat",
        "1 16 0 0 0 0 0 -20 0 16 0 20 0 0 t04q2500.dat",
    ]) + "\n")
    flat, _ = Library(tmp_path, round_curves=False).load_part("ring")
    rnd, _ = Library(tmp_path).load_part("ring")
    assert _open_edges(flat) == 0
    assert len(rnd) > 8 * len(flat)
    assert _open_edges(rnd) == 0


@pytest.mark.real
def test_a_minifigure_head_stays_closed_with_its_tori_rounded_round_the_tube():
    from cxscale.core import settings

    root = settings.ldraw_dir()
    if root is None:
        pytest.skip("LDraw not found")
    flat, _ = Library(root, round_curves=False).load_part("3626c")
    rnd, _ = Library(root).load_part("3626c")
    assert _open_edges(rnd) == 0
    # the rounded top and bottom edges (the tori, tube radius 5 across and 4 along Y): every point the cut made
    # lies on the squashed tube
    pts = np.unique(np.round(rnd.reshape(-1, 3), 4), axis=0)
    rim = pts[(np.hypot(pts[:, 0], pts[:, 2]) > 8.1) & ((pts[:, 1] < 3.9) | (pts[:, 1] > 17.1))]
    center_y = np.where(rim[:, 1] < 10, 4.0, 17.0)
    tube = np.hypot((np.hypot(rim[:, 0], rim[:, 2]) - 8) / 5, (rim[:, 1] - center_y) / 4)
    assert len(rim) > 2 * len(np.unique(np.round(flat.reshape(-1, 3), 4), axis=0)) / 3
    assert tube == pytest.approx(1.0, abs=2e-3)


def _wall(path: Path, outline: list[tuple[float, float]], height: float, caps: bool) -> None:
    """A part drawn by hand, no primitives: quads standing on ``outline`` (x, z points) from y = 0 to ``height``;
    with ``caps``, a fan from the origin over the top and the bottom and the two flat sides back to the origin's
    vertical, closing it into a solid."""
    def p(x: float, y: float, z: float) -> str:
        return f"{x:.4f} {y:.4f} {z:.4f}"
    lines = ["0 Hand-drawn wall"]
    for (x0, z0), (x1, z1) in zip(outline, outline[1:], strict=False):
        lines.append(f"4 16 {p(x0, height, z0)} {p(x1, height, z1)} {p(x1, 0, z1)} {p(x0, 0, z0)}")
        if caps:
            lines.append(f"3 16 {p(0, height, 0)} {p(x1, height, z1)} {p(x0, height, z0)}")
            lines.append(f"3 16 {p(0, 0, 0)} {p(x0, 0, z0)} {p(x1, 0, z1)}")
    if caps:
        (xa, za), (xb, zb) = outline[0], outline[-1]
        lines.append(f"4 16 {p(0, height, 0)} {p(xa, height, za)} {p(xa, 0, za)} {p(0, 0, 0)}")
        lines.append(f"4 16 {p(0, 0, 0)} {p(xb, 0, zb)} {p(xb, height, zb)} {p(0, height, 0)}")
    path.write_text("\n".join(lines) + "\n")


def test_a_quarter_cylinder_drawn_by_hand_goes_round_and_stays_closed(tmp_path):
    """A quarter of a cylinder of radius 20 drawn in the part file as 8 straight steps, with a hand-drawn fan for
    its top and bottom: the run of steps is found to be a circle and cut onto it, wall and fans alike."""
    (tmp_path / "parts").mkdir()
    arc = [(20 * math.cos(math.radians(11.25 * i)), 20 * math.sin(math.radians(11.25 * i))) for i in range(9)]
    _wall(tmp_path / "parts" / "quarter.dat", arc, 10, caps=True)
    flat, _ = Library(tmp_path, round_curves=False).load_part("quarter")
    rnd, _ = Library(tmp_path).load_part("quarter")
    assert _open_edges(flat) == 0
    assert len(rnd) > 2 * len(flat)
    assert _open_edges(rnd) == 0
    pts = rnd.reshape(-1, 3)
    side = pts[np.hypot(pts[:, 0], pts[:, 2]) > 1]
    side = side[(np.abs(side[:, 0]) > 1e-3) & (np.abs(side[:, 2]) > 1e-3)]     # off the two flat sides
    assert np.hypot(side[:, 0], side[:, 2]) == pytest.approx(20.0, abs=1e-3)
    assert rounding.signed_volume(rnd) == pytest.approx(math.pi * 400 / 4 * 10, rel=2e-3)


def test_an_arc_edge_a_straight_primitive_shares_stays_straight(tmp_path):
    """One step of the quarter cylinder's wall comes from a plain (not round) primitive: that step cannot bend, so
    the hand-drawn faces leave it straight too (a sliver between them would lie on the rounded face: 41659)."""
    (tmp_path / "parts").mkdir()
    arc = [(20 * math.cos(math.radians(11.25 * i)), 20 * math.sin(math.radians(11.25 * i))) for i in range(9)]
    _wall(tmp_path / "parts" / "quarter.dat", arc, 10, caps=True)
    lines = (tmp_path / "parts" / "quarter.dat").read_text().splitlines()
    wall = lines.pop(1)                                    # the first step of the wall, into a primitive
    (tmp_path / "p").mkdir()
    (tmp_path / "p" / "step.dat").write_text("0 Step\n" + wall + "\n")
    (tmp_path / "parts" / "quarter.dat").write_text("\n".join([*lines, "1 16 0 0 0 1 0 0 0 1 0 0 0 1 step.dat"]) + "\n")
    rnd, _ = Library(tmp_path).load_part("quarter")
    assert _open_edges(rnd) == 0
    pts = rnd.reshape(-1, 3)
    a, b = np.array([arc[0][0], 10, arc[0][1]]), np.array([arc[1][0], 10, arc[1][1]])
    on_step = np.abs(np.cross(pts - a, b - a)[:, 1]) < 1e-6        # in line with the straight step (from above)
    between = ((pts - a) @ (b - a) > 1e-3) & ((pts - b) @ (a - b) > 1e-3)
    assert not (between & ~on_step & (np.abs(np.hypot(pts[:, 0], pts[:, 2]) - 20) < 1e-3)).any()
    assert len(rnd) > 2 * len(Library(tmp_path, round_curves=False).load_part("quarter")[0])


def test_evenly_stepped_edges_that_turn_unevenly_are_left_as_drawn(tmp_path):
    """Steps of one length turning by 4, 8, 12 ... degrees: not a circle, so nothing is cut."""
    (tmp_path / "parts").mkdir()
    pts, ang, x, z = [(0.0, 0.0)], 0.0, 0.0, 0.0
    for i in range(1, 6):
        ang += math.radians(4 * i)
        x, z = x + 5 * math.cos(ang), z + 5 * math.sin(ang)
        pts.append((x, z))
    _wall(tmp_path / "parts" / "bent.dat", pts, 10, caps=False)
    polys = [np.array(ln.split()[2:], dtype=float).reshape(4, 3)
             for ln in (tmp_path / "parts" / "bent.dat").read_text().splitlines()[1:]]
    assert rounding.hand_curves(polys) is None
    flat, _ = Library(tmp_path, round_curves=False).load_part("bent")
    rnd, _ = Library(tmp_path).load_part("bent")
    assert len(rnd) == len(flat)


def test_primitive_names():
    assert rounding.kind("4-4cyli.dat") == "turned"
    assert rounding.kind("48\\1-4rin14.dat") == "turned"
    assert rounding.kind("t04o6250.dat") == "torus" and rounding.kind("48/t01q3333.dat") == "torus"
    assert rounding.kind("1-4ndis.dat") == "flat"
    assert rounding.kind("1-8sphe.dat") == "sphere"
    assert rounding.kind("stud.dat") is None and rounding.kind("4-4edge.dat") is None


def test_a_cylinder_with_its_caps_and_a_ring_stays_closed_when_rounded(tmp_path):
    """A cylinder of radius 10 capped by a disc below and a ring above, and a smaller cylinder on the ring: every
    circle is shared by two primitives, each cutting it from its own file, and none may come apart."""
    _write_primitives(tmp_path)
    (tmp_path / "parts" / "drum.dat").write_text("\n".join([
        "0 Drum",
        "1 16 0 0 0 10 0 0 0 8 0 0 0 10 4-4cyli.dat",
        "1 16 0 8 0 10 0 0 0 1 0 0 0 10 4-4disc.dat",
        "1 16 0 0 0 5 0 0 0 1 0 0 0 5 4-4ring1.dat",
        "1 16 0 -4 0 5 0 0 0 4 0 0 0 5 4-4cyli.dat",
        "1 16 0 -4 0 5 0 0 0 1 0 0 0 5 4-4disc.dat",
    ]) + "\n")
    flat, _ = Library(tmp_path, round_curves=False).load_part("drum")
    rnd, _ = Library(tmp_path).load_part("drum")
    assert _open_edges(flat) == 0
    assert len(rnd) > 3 * len(flat)
    assert _open_edges(rnd) == 0
    side = np.concatenate([t for t in rnd if np.ptp(t[:, 1]) > 1e-6 and t[:, 1].min() >= 0])
    assert np.hypot(side[:, 0], side[:, 2]) == pytest.approx(10.0, abs=0.02)


def test_a_face_drawn_by_hand_against_a_rounded_cylinder_is_joined_by_slivers(tmp_path):
    """The cylinder's top is drawn in the part as a 16 sided fan: its straight sides no longer meet the rounded
    cylinder, and the gap between them is filled."""
    _write_primitives(tmp_path)
    fan = [f"3 16 0 0 0 {10 * a[0]:.4f} 0 {10 * a[1]:.4f} {10 * b[0]:.4f} 0 {10 * b[1]:.4f}"
           for a, b in zip(_ring(1), _ring(1)[1:], strict=False)]
    (tmp_path / "parts" / "can.dat").write_text("\n".join([
        "0 Can",
        "1 16 0 0 0 10 0 0 0 8 0 0 0 10 4-4cyli.dat",
        "1 16 0 8 0 10 0 0 0 1 0 0 0 10 4-4disc.dat",
        *fan,
    ]) + "\n")
    tris, _ = Library(tmp_path).load_part("can")
    assert _open_edges(tris) == 0


def test_points_cut_a_hair_apart_on_one_circle_are_joined():
    a = np.array([[1.0, 0, 0], [0.5, 0.004, 0.8], [0, 0, 1.0]])
    b = np.array([[1.0, 0, 0], [0.5, -0.004, 0.8], [0, 0, 1.0]])
    tris = np.array([[a[0], a[1], [0, 1, 0]], [b[0], b[1], [0, -1, 0]]])
    out, arcs = rounding.join(tris, [a, b])
    assert (out[0][1] == out[1][1]).all()
    assert (arcs[0][1] == arcs[1][1]).all()


def test_a_rounded_part_goes_to_blender_with_its_straight_sided_shape_beside_it(tmp_path):
    """Blender falls back to ``flat/<part>.stl`` when the rounding leaves a big part cracked; a part with no
    circles has nothing to fall back to and gets no copy. (Every part is sent to Blender here: one LDraw already
    closes otherwise skips it.)"""
    import inspect

    from cxscale.core.tolerance import Tolerance
    from cxscale.library.build import PartBuilder

    from .helpers import PassThroughRemesher

    _write_primitives(tmp_path / "ld")
    (tmp_path / "ld" / "parts" / "drum.dat").write_text("\n".join([
        "0 Drum",
        "1 16 0 0 0 10 0 0 0 8 0 0 0 10 4-4cyli.dat",
        "1 16 0 8 0 10 0 0 0 1 0 0 0 10 4-4disc.dat",
    ]) + "\n")
    (tmp_path / "ld" / "parts" / "box.dat").write_text("0 Box\n3 16 0 0 0 1 0 0 0 0 1\n")
    seen: dict = {}

    def spy(src, dst, voxel_mm, max_tris):
        seen["flat"] = sorted(p.name for p in (src / "flat").glob("*.stl"))
        PassThroughRemesher()(src, dst, voxel_mm, max_tris)

    always = {"closed": False} if "closed" in inspect.signature(PartBuilder).parameters else {}
    b = PartBuilder(library=Library(tmp_path / "ld"), remesher=spy, **always)
    b.build(["drum", "box"], 2.0, Tolerance.NORMAL)
    assert seen["flat"] == ["drum.stl"]
