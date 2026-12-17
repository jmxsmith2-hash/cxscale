"""The stud emblem: an SVG engraved into every stud top, above a scale, without touching the stud's side."""

import numpy as np
import pytest
import shapely
import trimesh

from cxscale.core import settings as settings_mod
from cxscale.core.scale import mm_per_ldu
from cxscale.library import emblem, measure
from cxscale.library.build import PartBuilder
from cxscale.outputs import coupon

from .helpers import PassThroughRemesher, make_library

MM = mm_per_ldu(3.24)
R = 6 * MM
TOP = 4 * MM

# a C open to the right with a bar inside it, in a 100 x 100 viewBox that is the stud's top
C_AND_BAR = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
  <path d="M 72.94 82.77 A 40 40 0 1 1 72.94 17.23 L 67.21 25.43 A 30 30 0 1 0 67.21 74.57 Z"/>
  <rect x="45" y="40" width="20" height="20"/>
</svg>"""
RING = """<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10">
  <circle cx="0" cy="0" r="10"/><circle cx="0" cy="0" r="5"/>
</svg>"""


@pytest.fixture
def svg(tmp_path):
    p = tmp_path / "logo.svg"
    p.write_text(C_AND_BAR, encoding="utf-8")
    return p


def cyl(r: float, z0: float, z1: float, x: float = 0.0) -> trimesh.Trimesh:
    c = trimesh.creation.cylinder(radius=r, height=z1 - z0, sections=96)
    c.apply_translation([x, 0, (z0 + z1) / 2])
    return c


def brick(n: int = 1) -> tuple[trimesh.Trimesh, list[dict]]:
    """n studs in a row on a plate, studs up (+z); LDraw runs a stud's body along -a, so a points down."""
    xs = [(i - (n - 1) / 2) * 20 for i in range(n)]
    plate = trimesh.creation.box(extents=[20 * n * MM, 20 * MM, 8 * MM])
    plate.apply_translation([0, 0, -4 * MM])
    parts = [plate, *[cyl(R, -MM, TOP, x * MM) for x in xs]]
    specs = [{"kind": "stud", "c": [x, 0, 0], "a": [0, 0, -1], "x": [1, 0, 0], "z": [0, 1, 0], "r": 6.0, "len": 4.0}
             for x in xs]
    return trimesh.boolean.union(parts, engine="manifold"), specs


def test_the_viewbox_is_the_stud_top_and_the_drawing_comes_the_right_way_up(svg):
    o = emblem.load_outline(svg)
    whole = shapely.union_all(o)
    assert whole.bounds[0] == pytest.approx(-0.8, abs=0.01)          # the C's outer radius 40 of a 50 half-box
    assert whole.contains(shapely.Point(0.2, 0.0))                     # the bar is right of center
    assert not whole.contains(shapely.Point(0.7, 0.0))                 # the C's gap is on the right
    assert max(np.hypot(*np.asarray(p.exterior.coords).T).max() for p in o) <= emblem.MAX_REACH + 1e-9


def test_without_a_viewbox_it_is_centered_and_fitted_and_a_shape_inside_a_shape_is_a_hole(tmp_path):
    p = tmp_path / "ring.svg"
    p.write_text(RING, encoding="utf-8")
    o = emblem.load_outline(p)
    assert len(o) == 1 and len(o[0].interiors) == 1
    assert o[0].bounds[2] == pytest.approx(emblem.WIDTH_SHARE, abs=0.01)


def test_a_drawing_of_lines_only_is_refused(tmp_path):
    p = tmp_path / "lines.svg"
    p.write_text('<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0 L10 10" stroke="black"/></svg>',
                 encoding="utf-8")
    with pytest.raises(emblem.EmblemError):
        emblem.load_outline(p)


def test_every_stud_is_engraved_to_the_depth_and_the_side_is_untouched(svg):
    part, specs = brick(2)
    o = emblem.load_outline(svg)
    cut, n = emblem.engrave_studs(part, specs, MM, o, depth=0.6)
    area = sum(p.area for p in o) * R ** 2
    assert n == 2 and cut.is_watertight
    assert part.volume - cut.volume == pytest.approx(2 * area * 0.6, rel=0.02)
    for s in specs:
        x = s["c"][0] * MM
        assert not cut.contains([[x - 0.7 * R, 0, TOP - 0.3]])[0]       # the C is cut
        assert cut.contains([[x - 0.7 * R, 0, TOP - 0.7]])[0]           # ... only 0.6 mm deep
        assert cut.contains([[x + 0.7 * R, 0, TOP - 0.3]])[0]           # its gap is left
        d = measure.post_radii(cut, np.array([x, 0, TOP / 2]), np.array([0, 0, 1.0]), 1.2 * R)
        assert np.abs(d - R).max() < 0.02


def test_an_open_stud_and_a_covered_stud_stay_plain(svg):
    part, specs = brick(1)
    o = emblem.load_outline(svg)
    hollow = trimesh.boolean.difference([part, cyl(4 * MM, -0.5 * MM, 5 * MM)], engine="manifold")
    assert emblem.engrave_studs(hollow, specs, MM, o)[1] == 0
    lid = trimesh.creation.box(extents=[20 * MM, 20 * MM, 2])
    lid.apply_translation([0, 0, TOP + 0.5])
    covered = trimesh.boolean.union([part, lid], engine="manifold")
    cut, n = emblem.engrave_studs(covered, specs, MM, o)
    assert n == 0 and cut.volume == pytest.approx(covered.volume)


def test_a_stud_whose_top_is_not_where_ldraw_says_is_left_alone(svg):
    part, specs = brick(1)
    short = dict(specs[0], len=8.0)          # LDraw says 8 LDU tall; the solid is 4
    assert emblem.engrave_studs(part, [short], MM, emblem.load_outline(svg))[1] == 0


def test_every_scale_gets_it_by_default_and_a_higher_start_is_kept(svg):
    assert all(emblem.applies(s, str(svg)) for s in (1.0, 2.0, 3.0, 3.24, 10.0))
    assert not emblem.applies(3.24, "") and not emblem.applies(3.24, str(svg) + ".gone")
    assert emblem.applies(3.0, str(svg), min_scale=3.0) and not emblem.applies(2.5, str(svg), min_scale=3.0)


def test_the_emblem_has_its_own_cache_folder_and_plain_scales_keep_theirs(svg, tmp_path):
    from cxscale.core.tolerance import Tolerance

    plain = PartBuilder(library=make_library(tmp_path / "ld"), remesher=PassThroughRemesher())
    marked = PartBuilder(settings=settings_mod.Settings(emblem_svg=str(svg)), library=plain.library,
                         remesher=PassThroughRemesher())
    assert marked.part_dir(3.24, Tolerance.NORMAL) != plain.part_dir(3.24, Tolerance.NORMAL)
    assert "-e" in marked.part_dir(3.24, Tolerance.NORMAL).name
    assert marked.part_dir(1.0, Tolerance.NORMAL) != plain.part_dir(1.0, Tolerance.NORMAL)     # every scale now
    later = PartBuilder(settings=settings_mod.Settings(emblem_svg=str(svg), emblem_min_scale=3.5),
                        library=plain.library, remesher=PassThroughRemesher())
    assert later.part_dir(3.24, Tolerance.NORMAL) == plain.part_dir(3.24, Tolerance.NORMAL)
    r = marked.build(["cube"], 3.24, Tolerance.NORMAL)[0]      # the cube's stud has no solid: nothing to engrave
    assert r.status == "ok" and r.studs_engraved == 0


def test_the_test_fit_coupon_carries_the_emblem_from_the_minimum(svg):
    plain, plain3 = coupon.make(3.24, 0.2), coupon.make(3.0, 0.2)
    settings_mod.save(settings_mod.Settings(emblem_svg=str(svg), emblem_min_scale=3.24))
    marked = coupon.make(3.24, 0.2)
    four = 4 * emblem.DEPTH_MM * sum(p.area for p in emblem.load_outline(svg)) * R ** 2
    assert plain.volume - marked.volume == pytest.approx(four, rel=0.03)
    assert coupon.make(3.0, 0.2).volume == pytest.approx(plain3.volume)


def test_the_cli_keeps_a_copy_of_the_emblem_and_turns_it_off(svg, capsys):
    import json

    from .test_app_cli import run_cli

    code, out = run_cli(capsys, "emblem", "set", str(svg), "--depth", "0.5", "--json")
    v = json.loads(out)
    assert code == 0 and v["svg"].endswith("emblem.svg") and v["depth_mm"] == 0.5 and v["from_scale"] == 1.0
    svg.unlink()                                       # the kept copy does not need the original
    assert settings_mod.load().emblem_svg == v["svg"] and emblem.applies(3.24, v["svg"])
    code, out = run_cli(capsys, "emblem", "off")
    assert code == 0 and "off" in out and settings_mod.load().emblem_svg == ""
    code, _ = run_cli(capsys, "emblem", "set", str(svg))      # gone now
    assert code == 2


def test_the_window_takes_an_svg_and_refuses_one_it_cannot_engrave():
    from fastapi.testclient import TestClient

    from cxscale.app.server import create_app

    client, h = TestClient(create_app()), {"X-CXscale": "1"}
    assert client.get("/api/state").json()["emblem"]["on"] is False
    r = client.put("/api/emblem", json={"svg": C_AND_BAR, "filename": "cx.svg"}, headers=h)
    assert r.status_code == 200 and r.json()["on"] and client.get("/api/state").json()["emblem"]["on"]
    bad = client.put("/api/emblem", json={"svg": "<svg xmlns='http://www.w3.org/2000/svg'/>", "filename": "x.svg"},
                     headers=h)
    assert bad.status_code == 400 and "x.svg" in bad.json()["detail"]
    assert client.get("/api/state").json()["emblem"]["on"]          # the good one is kept
    assert client.put("/api/emblem", json={"svg": None}, headers=h).json()["on"] is False


def test_the_same_drawing_with_windows_line_endings_is_the_same_emblem(svg, tmp_path):
    lf, crlf = tmp_path / "lf.svg", tmp_path / "crlf.svg"
    lf.write_bytes(C_AND_BAR.encode())
    crlf.write_bytes(C_AND_BAR.replace("\n", "\r\n").encode())
    assert emblem.fingerprint(crlf) == emblem.fingerprint(lf) == emblem.fingerprint(svg)
    other = tmp_path / "other.svg"
    other.write_text(RING, encoding="utf-8")
    assert emblem.fingerprint(other) != emblem.fingerprint(svg)
