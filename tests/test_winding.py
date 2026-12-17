"""A solid by winding number for the parts Blender's remesh gets wrong (library/winding.py), and how the build uses it."""

import json

import numpy as np
import pytest
import trimesh

from cxscale.core.settings import Settings
from cxscale.core.tolerance import Tolerance
from cxscale.library import build, fits, winding
from cxscale.library.build import REMESHED, PartBuilder
from cxscale.library.geometry import weld

from .helpers import PassThroughRemesher, make_library

CCW = "0 BFC CERTIFY CCW\n"
CW = "0 BFC CERTIFY CW\n"


def cube(size: float = 20, at=(0, 0, 0), outward: bool = True, drop: tuple[int, ...] = ()) -> list[np.ndarray]:
    """A cube's six faces as quads, wound counter-clockwise seen from outside (``outward``) or from inside."""
    c = trimesh.creation.box((size, size, size))
    c.apply_translation(np.asarray(at, float) + size / 2)
    quads = []
    for i, facet in enumerate(c.facets):
        if i in drop:
            continue
        pts = _ordered(c.vertices[np.unique(c.faces[facet])], c.facets_normal[i])
        quads.append(pts if outward else pts[::-1])
    return quads


def _ordered(pts: np.ndarray, normal: np.ndarray) -> np.ndarray:
    """Four corners of a square, counter-clockwise round ``normal``."""
    center = pts.mean(axis=0)
    u = pts[0] - center
    v = np.cross(normal, u)
    ang = np.arctan2((pts - center) @ v, (pts - center) @ u)
    return pts[np.argsort(ang)]


def lines(polys: list[np.ndarray]) -> str:
    out = []
    for p in polys:
        out.append(f"{len(p)} 16 " + " ".join(f"{x:g}" for x in np.asarray(p).ravel()))
    return "\n".join(out) + "\n"


def library(root, parts: dict[str, str]):
    lib = make_library(root)
    (lib.root / "parts" / "s").mkdir()
    for name, body in parts.items():
        (lib.root / "parts" / f"{name}.dat").write_text(f"0 Test {name}\n" + body, encoding="latin-1")
    return lib


def volume(tris: np.ndarray) -> float:
    v, f = weld(tris)
    return float(trimesh.Trimesh(v, f, process=False).volume)


def test_a_cube_drawn_counter_clockwise_points_out():
    assert volume(np.array([t for q in cube() for t in (q[[0, 1, 2]], q[[0, 2, 3]])])) == pytest.approx(8000)


def test_the_loader_follows_bfc_whichever_way_a_file_is_drawn_and_placed(tmp_path):
    lib = library(tmp_path / "ld", {
        "s/cw": CW + lines(cube(outward=False)),       # clockwise, so drawn "inside out" it points out
        "s/inside": CCW + lines(cube(outward=False)),  # counter-clockwise and inside out: needs INVERTNEXT
        "plain": CCW + "1 16 0 0 0 1 0 0 0 1 0 0 0 1 s\\cw.dat\n",
        "mirrored": CCW + "1 16 0 0 0 -1 0 0 0 1 0 0 0 1 s\\cw.dat\n",     # a mirrored placement turns it round
        "inverted": CCW + "0 BFC INVERTNEXT\n1 16 0 0 0 1 0 0 0 1 0 0 0 1 s\\inside.dat\n",
        "both": CCW + "0 BFC INVERTNEXT\n1 16 0 0 0 1 0 0 0 -1 0 0 0 1 s\\inside.dat\n",
        "drawn": CW + lines(cube(outward=False)) + "0 BFC CCW\n" + lines(cube(at=(30, 0, 0))),
    })
    for pid, expect in (("plain", 8000), ("mirrored", 8000), ("inverted", 8000), ("both", 8000), ("drawn", 16000)):
        tris = winding.oriented(lib, pid)
        assert volume(tris) == pytest.approx(expect), pid
    # the loader CXscale builds with doesn't care: its faces point either way
    assert winding.oriented(lib, "nothere") is None


def test_a_file_that_doesnt_say_which_way_its_faces_point_is_refused(tmp_path):
    lib = library(tmp_path / "ld", {"s/loose": lines(cube()), "part": CCW + "1 16 0 0 0 1 0 0 0 1 0 0 0 1 s\\loose.dat\n"})
    with pytest.raises(winding.Unoriented, match="loose.dat"):
        winding.oriented(lib, "part")


def tube_faces() -> trimesh.Trimesh:
    """A 20 LDU cube with an 8 LDU square hole through it along z, faces pointing out (into the hole, inside it)."""
    import manifold3d
    outer = manifold3d.Manifold.cube((20, 20, 20))
    hole = manifold3d.Manifold.cube((8, 8, 40)).translate((6, 6, -10))
    m = (outer - hole).to_mesh()
    return trimesh.Trimesh(np.asarray(m.vert_properties)[:, :3], np.asarray(m.tri_verts), process=True)


def test_faces_turned_by_the_nearest_oriented_face():
    tube = tube_faces()
    rng = np.random.default_rng(3)
    flipped = tube.faces.copy()
    turn = rng.random(len(flipped)) < 0.5
    flipped[turn] = flipped[turn][:, ::-1]
    jumbled = trimesh.Trimesh(tube.vertices, flipped, process=False)
    out = winding.turned_like(jumbled, tube.triangles)
    assert (out.faces == tube.faces).all()
    assert out.volume == pytest.approx(20 ** 3 - 8 * 8 * 20)


def test_the_solid_keeps_a_hole_and_closes_a_side_ldraw_leaves_open():
    tube = tube_faces()
    side = np.flatnonzero(np.isclose(tube.triangles_center[:, 0], 0))      # the x = 0 side: left out
    opened = trimesh.Trimesh(tube.vertices, np.delete(tube.faces, side, axis=0), process=False)
    solid = winding.winding_solid(opened, 0.5)
    assert solid is not None and solid.is_watertight
    assert solid.volume == pytest.approx(20 ** 3 - 8 * 8 * 20, rel=0.03)
    assert solid.euler_number == 0                                     # one hole through it: kept open
    center = solid.contains([[10, 10, 10], [10, 10, 1], [3, 10, 10], [1, 1, 1]])
    assert center.tolist() == [False, False, True, True]


def test_the_lattice_is_the_one_the_level_set_samples():
    import manifold3d
    seen = []

    def sdf(x, y, z):
        seen.append((x, y, z))
        return 1.0 - np.sqrt((x - 1) ** 2 + (y - 1) ** 2 + (z - 1) ** 2)

    lo, hi = np.array([0.3, 0.2, 0.1]), np.array([2.3, 2.2, 2.1])
    manifold3d.Manifold.level_set(sdf, [*lo, *hi], 0.1)
    steps, counts = winding.lattice(lo, hi, 0.1)
    p = np.array(seen)
    u = (p - lo) / steps + 1                    # corners at whole numbers, centers half way between
    frac = u - np.floor(u)
    assert (np.isclose(frac, 0, atol=1e-6) | np.isclose(frac, 1, atol=1e-6) | np.isclose(frac, 0.5, atol=1e-6)).all()
    assert (u >= -1e-6).all() and (u <= counts - 1 + 1e-6).all()


def open_box(lib_root):
    """A certified cube with its top left out and a square floating in the opening: not closed, so not exact."""
    body = cube(drop=(3,))
    top = [q for q in cube() if np.isclose(q[:, 1], 20).all()][0]
    inner = top.copy()
    inner[:, [0, 2]] = 5 + (inner[:, [0, 2]] > 10) * 10
    return CCW + lines(body + [inner])


class Blender(PassThroughRemesher):
    """Blender as it handles a winding solid: the solid from exact/, with the note that it was used."""

    def __init__(self):
        super().__init__()
        self.options: dict = {}
        self.exact: list[str] = []

    def __call__(self, src, dst, voxel_mm, max_tris):
        self.calls += 1
        self.options = json.loads((src / "remesh.json").read_text())
        dst.mkdir(parents=True, exist_ok=True)
        for f in src.glob("*.stl"):
            ex = src / "exact" / f.name
            if f.name in self.options.get("winding", []) and ex.is_file():
                self.exact.append(f.name)
                trimesh.load(ex).export(dst / f.name)
                (dst / f"{f.stem}.winding").touch()
            else:
                trimesh.load(f).export(dst / f.name)


def test_a_listed_part_is_built_from_its_winding_solid(tmp_path):
    lib = library(tmp_path / "ld", {"openbox": open_box(tmp_path)})
    blender = Blender()
    b = PartBuilder(settings=Settings(), library=lib, remesher=blender,
                    overrides={**fits.load_overrides(), "winding": {"openbox": {"why": "test"}}})
    r = b.build(["openbox"], 1, Tolerance.NORMAL)[0]
    assert blender.options["winding"] == ["openbox.stl"] and "decimate" not in blender.options
    assert blender.exact == ["openbox.stl"]
    assert r.status == "ok" and r.solid == "winding" and r.watertight
    assert r.volume_mm3 == pytest.approx(20 ** 3 * 0.4 ** 3, rel=0.05)
    meta = json.loads((b.watertight_dir() / "openbox.meta.json").read_text())
    assert meta == {"ldraw_id": "openbox", "solid": "winding", "scale": 1.0, "winding_tried": True, "made": REMESHED}


def test_an_unlisted_or_unoriented_part_is_remeshed_as_usual(tmp_path):
    lib = library(tmp_path / "ld", {"openbox": open_box(tmp_path), "loose": open_box(tmp_path).replace(CCW, "")})
    blender = Blender()
    b = PartBuilder(library=lib, remesher=blender,
                    overrides={**fits.load_overrides(), "winding": {"loose": {"why": "test"}}})
    res = {r.pid: r for r in b.build(["openbox", "loose"], 1, Tolerance.NORMAL)}
    assert "winding" not in blender.options and blender.exact == []
    assert res["openbox"].solid == res["loose"].solid == "voxel"
    assert json.loads((b.watertight_dir() / "loose.meta.json").read_text())["winding_tried"] is True
    assert "winding_tried" not in json.loads((b.watertight_dir() / "openbox.meta.json").read_text())


def test_a_part_made_before_it_was_listed_is_made_again(tmp_path):
    lib = library(tmp_path / "ld", {"openbox": open_box(tmp_path)})
    plain = PartBuilder(library=lib, remesher=Blender(), overrides={**fits.load_overrides(), "winding": {}})
    plain.build(["openbox"], 1, Tolerance.NORMAL)
    wt = plain.watertight_dir()
    finished = list(wt.parent.glob("parts/*/*/openbox.stl"))
    assert (wt / "openbox.stl").is_file() and finished
    listed = {**fits.load_overrides(), "winding": {"openbox": {"why": "test"}}}
    b = PartBuilder(library=lib, remesher=Blender(), overrides=listed)
    assert not (wt / "openbox.stl").is_file() and not any(f.exists() for f in finished)
    assert b.build(["openbox"], 1, Tolerance.NORMAL)[0].solid == "winding"
    # made by winding number now, or tried: kept from then on
    PartBuilder(library=lib, remesher=Blender(), overrides=listed)
    assert (wt / "openbox.stl").is_file()
    meta = json.loads((wt / "openbox.meta.json").read_text())
    (wt / "openbox.meta.json").write_text(json.dumps({**meta, "solid": "voxel"}))
    PartBuilder(library=lib, remesher=Blender(), overrides=listed)
    assert (wt / "openbox.stl").is_file()


def test_the_open_ball_sockets_are_listed_with_their_seats():
    listed = build.winding_overrides()
    assert {"47325", "47296", "61053", "61054"} <= set(listed)
    seats = fits.load_overrides()["ball_seats"]
    assert seats["47325"][0]["center"] == seats["47326"][0]["center"] == [0, 0, -20]


@pytest.mark.real
def test_47325_closes_where_its_rubber_insert_sits():
    """47326 is 47325 with its rubber insert (s/47326s01): LDraw leaves 47325 open where the insert covers it."""
    import manifold3d

    from cxscale.core import settings
    from cxscale.core.scale import mm_per_ldu
    from cxscale.library.ldraw import Library

    root = settings.ldraw_dir()
    lib, mm = (Library(root) if root else None), mm_per_ldu(2)
    if lib is None or lib.part_path("47325") is None:
        pytest.skip("LDraw (with 47325) not found")

    def solid(pid):
        v, f = weld(lib.load_part(pid)[0])
        m = winding.winding_solid(winding.turned_like(trimesh.Trimesh(v * mm, f, process=False),
                                                      winding.oriented(lib, pid) * mm), 0.24)
        return manifold3d.Manifold(manifold3d.Mesh(np.asarray(m.vertices, np.float32), np.asarray(m.faces, np.uint32)))

    frame, insert, whole = solid("47325"), solid("s/47326s01"), solid("47326")
    assert frame.volume() == pytest.approx(6300, rel=0.03)            # Blender's remesh: 1,850, open
    assert ((frame + insert) ^ whole).volume() > 0.97 * whole.volume()
    assert (frame ^ insert).volume() < 0.03 * whole.volume()
