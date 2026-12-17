"""A part LDraw already closes is made without the voxel remesh (library/build.py ``closed_solid``)."""

import json

import numpy as np
import pytest
import trimesh
from shapely.validation import explain_validity

from cxscale.core.settings import Settings
from cxscale.core.tolerance import Tolerance
from cxscale.library import fits, solids, voxel
from cxscale.library.build import REMESHED, PartBuilder
from cxscale.library.geometry import load_mesh
from cxscale.library.solids import closed_solid

from .helpers import PassThroughRemesher, make_library

# the six quads of a 20 LDU cube from (0, 0, 0), as in helpers.CUBE; {x} {y} {z} move it
QUADS = [
    "0 0 0 20 0 0 20 20 0 0 20 0", "0 0 20 0 20 20 20 20 20 20 0 20", "0 0 0 0 0 20 20 0 20 20 0 0",
    "0 20 0 20 20 0 20 20 20 0 20 20", "0 0 0 0 20 0 0 20 20 0 0 20", "20 0 0 20 0 20 20 20 20 20 20 0",
]


def box(dx: float, dy: float, dz: float, flip: int = -1, drop: tuple[int, ...] = ()) -> str:
    """One cube as LDraw quads, moved by (dx, dy, dz); quad ``flip`` wound the other way, the quads ``drop`` left out."""
    lines = []
    for i, q in enumerate(QUADS):
        if i in drop:
            continue
        pts = np.array(q.split(), float).reshape(4, 3) + (dx, dy, dz)
        if i == flip:
            pts = pts[::-1]
        lines.append("4 16 " + " ".join(f"{c:g}" for c in pts.ravel()))
    return "\n".join(lines) + "\n"


# a cube with a hole that is not flat: half its top and half a side are missing, either side of the edge they share
# open for good: its top left out, and a smaller square floating in the opening (the two rims, one inside the other
# in one plane but of different pieces, are not a tube's end, so no cap closes them)
CRACKED = box(0, 0, 0, drop=(3,)) + "4 16 5 20 5 15 20 5 15 20 15 5 20 15\n"
# one triangle left out on each side of an edge: an L-shaped hole around it, which ``cap_bent_holes`` fills
BENT = box(0, 0, 0, drop=(3, 5)) + "3 16 0 20 0 20 20 20 0 20 20\n3 16 20 0 0 20 0 20 20 20 20\n"


def library(root, parts: dict[str, str]):
    lib = make_library(root)
    for pid, body in parts.items():
        (lib.root / "parts" / f"{pid}.dat").write_text(f"0 Test {pid}\n" + body, encoding="latin-1")
    return lib


class Spy(PassThroughRemesher):
    """The stand-in for Blender, remembering what it was given."""

    def __init__(self):
        super().__init__()
        self.files: list[str] = []
        self.options: dict = {}
        self.exact: list[str] = []

    def __call__(self, src, dst, voxel_mm, max_tris):
        self.files += sorted(f.name for f in src.glob("*.stl"))
        self.options = json.loads((src / "remesh.json").read_text())
        self.exact += sorted(f.name for f in (src / "exact").glob("*.stl"))
        super().__call__(src, dst, voxel_mm, max_tris)


def test_two_overlapping_closed_boxes_are_joined_without_the_remesher(tmp_path):
    spy = Spy()
    # the second box overlaps the first by 10 LDU each way, and one of its faces is wound the other way
    lib = library(tmp_path / "ld", {"twobox": box(0, 0, 0) + box(10, 10, 10, flip=2)})
    b = PartBuilder(library=lib, remesher=spy)
    r = b.build(["twobox"], 1, Tolerance.NORMAL)[0]
    assert spy.calls == 0
    union = (2 * 20 ** 3 - 10 ** 3) * 0.4 ** 3          # LDU^3 to mm^3 at 1x
    solid = load_mesh(b.watertight_dir() / "twobox.stl")
    assert solid.is_watertight and solid.volume == pytest.approx(union, rel=1e-6)
    assert r.status == "ok" and r.watertight and r.solid == "exact"
    assert r.volume_mm3 == pytest.approx(union, abs=0.1)
    meta = json.loads((b.watertight_dir() / "twobox.meta.json").read_text())
    assert meta == {"ldraw_id": "twobox", "solid": "exact", "scale": 1.0}
    assert b.build(["twobox"], 1, Tolerance.LOOSE)[0].solid == "exact" and spy.calls == 0


def test_a_part_with_an_open_edge_still_goes_to_the_remesher(tmp_path):
    spy = Spy()
    lib = library(tmp_path / "ld", {"openbox": CRACKED, "twobox": box(0, 0, 0) + box(10, 10, 10)})
    b = PartBuilder(library=lib, remesher=spy)
    res = {r.pid: r for r in b.build(["openbox", "twobox"], 1, Tolerance.NORMAL)}
    assert spy.calls == 1 and spy.files == ["openbox.stl"] and spy.exact == []
    assert "decimate" not in spy.options
    assert res["openbox"].solid == "voxel" and res["twobox"].solid == "exact"


def test_a_part_missing_a_patch_round_an_edge_is_filled_and_made_exact(tmp_path):
    spy = Spy()
    r = PartBuilder(library=library(tmp_path / "ld", {"bent": BENT}), remesher=spy).build(["bent"], 1, Tolerance.NORMAL)[0]
    assert spy.calls == 0 and r.solid == "exact"
    assert r.volume_mm3 == pytest.approx(20 ** 3 * 0.4 ** 3, abs=0.1)


def test_without_closed_every_part_is_remeshed(tmp_path):
    spy = Spy()
    b = PartBuilder(library=library(tmp_path / "ld", {"twobox": box(0, 0, 0) + box(10, 10, 10)}), remesher=spy,
                    closed=False)
    assert b.build(["twobox"], 1, Tolerance.NORMAL)[0].solid == "voxel" and spy.files == ["twobox.stl"]


def test_a_closed_part_over_the_triangle_cap_goes_to_blender_to_be_decimated_only(tmp_path):
    class Decimator(Spy):
        """Blender's decimate-only path: the closed solid from exact/, and the note that it was used."""

        def __call__(self, src, dst, voxel_mm, max_tris):
            super().__call__(src, dst, voxel_mm, max_tris)
            for f in (src / "exact").glob("*.stl"):
                trimesh.load(f).export(dst / f.name)
                (dst / f"{f.stem}.decimated").touch()

    spy = Decimator()
    b = PartBuilder(settings=Settings(max_triangles=12), library=library(tmp_path / "ld", {
        "twobox": box(0, 0, 0) + box(10, 10, 10), "cube1": box(0, 0, 0)}), remesher=spy)
    res = {r.pid: r for r in b.build(["twobox", "cube1"], 1, Tolerance.NORMAL)}
    # the union has more than 12 faces: staged as usual, with the closed solid beside it to decimate first
    assert spy.calls == 1 and spy.files == ["twobox.stl"] and spy.exact == ["twobox.stl"]
    assert spy.options["decimate"] == ["twobox.stl"]
    assert res["twobox"].solid == "decimated" and res["twobox"].watertight
    assert res["twobox"].volume_mm3 == pytest.approx((2 * 20 ** 3 - 10 ** 3) * 0.4 ** 3, abs=0.1)
    assert res["cube1"].solid == "exact"       # 12 faces: under the cap


def test_closed_solid_turns_inside_out_shells_round_and_refuses_open_ones():
    a = trimesh.creation.box((2, 2, 2))
    b = trimesh.creation.box((2, 2, 2))
    b.apply_translation((1, 1, 1))
    b.invert()                                       # wound inside out
    joined = closed_solid(trimesh.util.concatenate([a, b]))
    assert joined is not None and joined.is_watertight and joined.volume == pytest.approx(15.0)
    holed = a.copy()
    holed.update_faces(np.arange(len(holed.faces)) != 0)
    assert closed_solid(trimesh.util.concatenate([holed, b])) is None
    # a sliver (three corners in a line) is what the cleanup drops, opening a slit: refused
    sliver = trimesh.Trimesh([[0, 0, 0], [1, 0, 0], [2, 0, 0], [0, 1, 0]], [[0, 1, 2], [0, 2, 3]], process=False)
    assert closed_solid(sliver) is None
    assert closed_solid(trimesh.Trimesh()) is None


def test_a_flat_hole_is_capped_and_the_part_made_without_the_remesher(tmp_path):
    spy = Spy()
    b = PartBuilder(library=library(tmp_path / "ld", {"lidless": box(0, 0, 0, drop=(3,))}), remesher=spy)
    r = b.build(["lidless"], 1, Tolerance.NORMAL)[0]          # (a hose's open end, 759, is such a hole)
    assert spy.calls == 0 and r.solid == "exact" and r.watertight
    assert r.volume_mm3 == pytest.approx(20 ** 3 * 0.4 ** 3, abs=0.1)


@pytest.mark.parametrize("turn", range(0, 360, 30))
def test_a_flat_hole_that_is_not_convex_is_capped_however_the_part_is_turned(turn):
    import shapely
    ell = shapely.Polygon([(0, 0), (3, 0), (3, 1), (1, 1), (1, 3), (0, 3)])      # an L: 5 square units
    solid = trimesh.creation.extrude_polygon(ell, 2.0)
    lidless = trimesh.Trimesh(solid.vertices, solid.faces[solid.triangles_center[:, 2] < 2 - 1e-9], process=False)
    # turned, its rim runs one way or the other around the plane it's flattened into (the cap must take either)
    lidless.apply_transform(trimesh.transformations.rotation_matrix(np.radians(turn), [1, 0, 0]))
    capped = solids.cap_flat_holes(lidless)
    assert capped is not lidless and capped.is_watertight
    assert closed_solid(capped).volume == pytest.approx(10.0)


def test_a_flat_hole_round_several_others_of_its_piece_gets_a_face_with_holes():
    import manifold3d
    hole = manifold3d.Manifold.cube([1, 1, 3])
    block = (manifold3d.Manifold.cube([6, 2, 1]) - hole.translate([1, 0.5, -1])
             - hole.translate([4, 0.5, -1]))                     # a 6 x 2 x 1 block with two square holes through it
    solid = solids._trimesh(block)
    bottomless = trimesh.Trimesh(solid.vertices, solid.faces[solid.triangles_center[:, 2] > 1e-9], process=False)
    assert len(solids._rims(bottomless)) == 3                     # the outline and the two holes' ends, in one plane
    capped = solids.cap_flat_holes(bottomless)
    assert capped is not bottomless and capped.is_watertight
    assert closed_solid(capped).volume == pytest.approx(10.0)


def _rim_report(mesh):
    """What ``cap_flat_holes`` sees: each rim's corners, its plane and outline, and how two rims overlap."""
    verts, out = np.asarray(mesh.vertices), []
    rims = solids._rims(mesh) or []
    planes = []
    for loop in rims:
        pts = verts[loop]
        center = pts.mean(axis=0)
        frame = np.linalg.svd(pts - center)[2]
        outline = solids.shapely.Polygon((pts - center) @ frame[:2].T)
        planes.append((center, frame, outline))
        out.append(f"rim {loop}: center {np.round(center, 6).tolist()} normal {frame[2].tolist()} "
                   f"off-plane {np.abs((pts - center) @ frame[2]).max():.3g} valid {outline.is_valid} "
                   f"area {outline.area:.6g} ccw {outline.exterior.is_ccw}")
    for i in range(len(planes)):
        for j in range(i + 1, len(planes)):
            (ci, fi, oi), (cj, fj, oj) = planes[i], planes[j]
            other = solids._in_frame(oj, cj, fj, ci, fi)
            out.append(f"rims {i},{j}: |n.n|-1 {abs(fi[2] @ fj[2]) - 1:.3g} gap {(cj - ci) @ fi[2]:.3g} "
                       f"other valid {other.is_valid} overlap {oi.intersection(other).area:.6g}; "
                       f"why: {explain_validity(other)}; corners {np.asarray(other.exterior.coords).tolist()}; "
                       f"frames {fi.tolist()} {fj.tolist()}")
    return "\n".join(out)


def test_a_rim_mapped_into_another_frame_closes_on_its_own_first_corner():
    """macOS's matrix math rounded the ring's closing copy of the first corner differently from the corner itself;
    the ring then closed on a spike and was invalid. The frames are the ones it had (the 2 x 2 rim's and the lid's)."""
    fi = np.array([[-0.7071067811865475, -0.7071067811865475, 0.0], [0.7071067811865475, -0.7071067811865475, 0.0],
                   [0.0, 0.0, 1.0]])
    fj = np.array([[0.7071067811865475, 0.7071067811865475, 0.0], [0.7071067811865475, -0.7071067811865475, 0.0],
                   [0.0, 0.0, 1.0]])
    pts = np.array([[-0.5, -0.5], [0.5, -0.5], [0.5, 0.5], [-0.5, 0.5]]) @ fj[:2, :2].T
    outline = solids.shapely.Polygon(pts)
    mapped = solids._in_frame(outline, np.array([0, 0, 1.0]), fj, np.array([0, 0, 1.0]), fi)
    assert mapped.is_valid and len(mapped.exterior.coords) == len(outline.exterior.coords)
    assert mapped.exterior.coords[0] == mapped.exterior.coords[-1] and mapped.area == pytest.approx(1)


def test_two_flat_holes_over_one_another_are_a_crack_and_neither_is_capped():
    lidless = trimesh.creation.box((2, 2, 2))
    top = lidless.facets_normal[:, 2].argmax()
    lidless.update_faces(~np.isin(np.arange(len(lidless.faces)), lidless.facets[top]))
    lid = trimesh.Trimesh([[-0.5, -0.5, 1], [0.5, -0.5, 1], [0.5, 0.5, 1], [-0.5, 0.5, 1]], [[0, 1, 2], [0, 2, 3]])
    both = trimesh.util.concatenate([lidless, lid])
    assert solids.cap_flat_holes(both) is both, _rim_report(both)
    assert solids.cap_flat_holes(lidless).is_watertight



def test_a_tube_open_against_a_ceiling_gets_a_ring_and_the_part_is_exact():
    brick = trimesh.creation.box((10, 10, 2))                     # z from -1 to 1
    tube = trimesh.creation.annulus(2.0, 3.0, 4, sections=48)     # z from -2 to 2
    whole_tube = tube.volume
    top = np.isclose(tube.triangles_center[:, 2], 2) & np.isclose(np.abs(tube.face_normals[:, 2]), 1)
    tube.update_faces(~top)                                       # open at the top, like stud4
    tube.remove_unreferenced_vertices()
    tube.apply_translation((0, 0, -3))                            # its open end against the brick's underside
    both = trimesh.util.concatenate([brick, tube])
    assert closed_solid(both) is None
    capped = solids.cap_flat_holes(both)
    assert len(capped.faces) == len(both.faces) + top.sum()       # the ring: the rims' own corners, no new ones
    solid = closed_solid(capped)
    assert solid is not None and solid.is_watertight
    assert solid.volume == pytest.approx(brick.volume + whole_tube, rel=1e-9)


def test_rings_only_join_two_rims_of_one_piece():
    tube = trimesh.creation.annulus(2.0, 3.0, 4, sections=48)
    top = np.isclose(tube.triangles_center[:, 2], 2) & np.isclose(np.abs(tube.face_normals[:, 2]), 1)
    tube.update_faces(~top)
    tube.remove_unreferenced_vertices()
    assert solids.cap_flat_holes(tube).is_watertight
    # the same two circles, each the open end of a separate cup: a crack, not a ring
    outer = trimesh.creation.cylinder(3.0, 4, sections=48)
    inner = trimesh.creation.cylinder(2.0, 4, sections=48)
    for cup in (outer, inner):
        cup.update_faces(~(cup.face_normals[:, 2] > 0.99))
        cup.remove_unreferenced_vertices()
    cups = trimesh.util.concatenate([outer, inner])
    assert solids.cap_flat_holes(cups) is cups

def test_a_crack_where_one_edge_meets_two_is_stitched_and_the_part_is_exact():
    cube = trimesh.creation.box((1, 1, 1))
    faces, verts = np.asarray(cube.faces), np.asarray(cube.vertices)
    top = np.flatnonzero(np.isclose(cube.triangles_center[:, 2], 0.5))[0]
    a, b, c = faces[top]
    m = len(verts)                                         # the middle of the top face's edge a-b, on the top only
    cracked = trimesh.Trimesh(np.vstack([verts, (verts[a] + verts[b]) / 2]),
                              np.vstack([np.delete(faces, top, axis=0), [[a, m, c], [m, b, c]]]), process=False)
    assert closed_solid(solids.cap_flat_holes(cracked)) is None      # a crack of no area: no cap closes it
    stitched = solids.stitch_cracks(cracked, 1e-6)
    assert np.array_equal(stitched.vertices, cracked.vertices)      # no corner moves
    solid = closed_solid(solids.cap_flat_holes(stitched))
    assert solid is not None and solid.volume == pytest.approx(1.0, rel=1e-9)
    assert solids.stitch_cracks(cube, 1e-6).is_watertight and len(solids.stitch_cracks(cube, 1e-6).faces) == 12


def test_two_holes_that_touch_at_a_corner_are_each_capped():
    cube = trimesh.creation.box((2, 2, 2)).subdivide()
    faces = np.asarray(cube.faces)
    top = np.flatnonzero(np.isclose(cube.triangles_center[:, 2], 1))
    pairs = [(i, j) for i in top for j in top if i < j and len(set(faces[i]) & set(faces[j])) == 1]
    i, j = pairs[0]                                        # two faces of the top that share one corner only
    holed = trimesh.Trimesh(cube.vertices, np.delete(faces, [i, j], axis=0), process=False)
    loops = solids._rims(holed)
    assert loops is not None and sorted(len(loop) for loop in loops) == [3, 3]
    solid = closed_solid(solids.cap_flat_holes(holed))
    assert solid is not None and solid.volume == pytest.approx(8.0, rel=1e-9)


def debris_and_slit() -> tuple[trimesh.Trimesh, float]:
    """A 20 mm box (faces of about 1.25 mm) with a slit, two triangles gone, and Blender's kind of debris: a loose
    flap, and two faces back to back on one of the box's own (its edges then have four faces). For a 0.5 mm voxel.
    Returns it and the box's volume."""
    solid = trimesh.creation.box((20, 20, 20))
    for _ in range(4):
        solid = solid.subdivide()
    near = lambda p: np.argsort(np.linalg.norm(solid.triangles_center - p, axis=1))     # noqa: E731
    slit = np.delete(np.asarray(solid.faces), near((0, 0, 10))[:2], axis=0)   # mid-top: the two faces at the center
    flap = np.array([[30, 0, 0], [30.2, 0, 0], [30, 0.2, 0]])
    n = len(solid.vertices)
    on = solid.faces[near((0, 0, -10))[0]]
    faces = np.vstack([slit, [[n, n + 1, n + 2]], [on, on[[0, 2, 1]]]])
    broken = trimesh.Trimesh(np.vstack([solid.vertices, flap]), faces, process=False)
    return broken, float(solid.volume)


def test_mend_solid_drops_debris_and_patches_a_slit():
    broken, volume = debris_and_slit()
    assert not broken.is_watertight
    mended = solids.mend_solid(broken, 0.5)
    assert mended is not None and mended.is_watertight and solids._cleaned(mended).is_watertight
    assert len(mended.split(only_watertight=False, repair=False)) == 1
    assert mended.volume == pytest.approx(volume, rel=1e-3)
    assert solids.mend_solid(trimesh.creation.box((2, 2, 2)), 0.1) is None      # closed already: nothing to do


def test_mend_solid_drops_a_big_flat_open_sheet_lying_on_the_solid():
    """47325 at 2x: Blender left a flat open sheet of 217 faces on the part's side, too many to count as debris."""
    solid = trimesh.creation.box((20, 20, 20))
    xs, zs = np.meshgrid(np.linspace(-8, 8, 11), np.linspace(-8, 8, 11), indexing="ij")
    grid = np.column_stack([xs.ravel(), np.full(xs.size, -10.0), zs.ravel()])
    i = np.arange(10)[:, None] * 11 + np.arange(10)[None, :]
    quads = np.column_stack([i.ravel(), i.ravel() + 11, i.ravel() + 12, i.ravel() + 1])
    sheet = np.vstack([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]]) + len(solid.vertices)
    assert len(sheet) > 64
    broken = trimesh.Trimesh(np.vstack([solid.vertices, grid]), np.vstack([solid.faces, sheet]), process=False)
    assert not broken.is_watertight
    mended = solids.mend_solid(broken, 0.5)
    assert mended is not None and mended.is_watertight and mended.volume == pytest.approx(8000)


def test_mend_solid_leaves_a_part_open_rather_than_drop_a_paper_thin_end_of_it():
    """47325 at 2x: Blender left the part's axle end as flat sheets, which reach far past the rest of it."""
    solid = trimesh.creation.box((20, 20, 20))
    xs, zs = np.meshgrid(np.linspace(-8, 8, 11), np.linspace(10, 40, 11), indexing="ij")
    grid = np.column_stack([xs.ravel(), np.full(xs.size, -10.0), zs.ravel()])
    i = np.arange(10)[:, None] * 11 + np.arange(10)[None, :]
    quads = np.column_stack([i.ravel(), i.ravel() + 11, i.ravel() + 12, i.ravel() + 1])
    sheet = np.vstack([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]]) + len(solid.vertices)
    broken = trimesh.Trimesh(np.vstack([solid.vertices, grid]), np.vstack([solid.faces, sheet]), process=False)
    assert solids.mend_solid(broken, 0.5) is None


def test_mend_solid_gives_up_on_a_hole_wider_than_it_patches():
    solid = trimesh.creation.box((2, 2, 2))
    top = solid.facets_normal[:, 2].argmax()
    lidless = trimesh.Trimesh(solid.vertices, np.delete(solid.faces, solid.facets[top], axis=0), process=False)
    assert solids.mend_solid(lidless, 0.1) is None        # 2 mm across is 20 voxels: more than MEND_REACH


def test_a_part_blender_leaves_open_is_mended_and_says_so(tmp_path):
    broken, volume = debris_and_slit()

    class Leaky(Spy):
        def __call__(self, src, dst, voxel_mm, max_tris):
            super().__call__(src, dst, voxel_mm, max_tris)
            broken.export(dst / "openbox.stl")

    b = PartBuilder(settings=Settings(voxel_mm_per_scale=0.12),            # the voxel at 8.5x: 0.51 mm (base_voxel)
                    library=library(tmp_path / "ld", {"openbox": CRACKED}), remesher=Leaky())
    r = b.build(["openbox"], 8.5, Tolerance.NORMAL)[0]
    meta = json.loads((b.watertight_dir() / "openbox.meta.json").read_text())
    assert meta["voxel"]["mm"] == pytest.approx(0.51) and not meta["voxel"]["geared"]
    assert {k: v for k, v in meta.items() if k != "voxel"} == {"ldraw_id": "openbox", "solid": "voxel", "scale": 8.5,
                                                               "mended": True, "made": REMESHED}
    assert r.watertight and r.volume_mm3 == pytest.approx(volume, abs=0.1)


def test_a_part_can_have_its_own_voxel_in_ldu(tmp_path):
    seen = {}

    def spy(src, dst, voxel_mm, max_tris):
        seen.update(json.loads((src / "voxels.json").read_text()))
        PassThroughRemesher()(src, dst, voxel_mm, max_tris)

    b = PartBuilder(library=library(tmp_path / "ld", {"openbox": CRACKED}), remesher=spy,
                    overrides={**fits.load_overrides(), "voxels": {"openbox": {"voxel_ldu": 0.5}}})
    b.build(["openbox"], 3.24, Tolerance.NORMAL)
    assert seen == {"openbox.stl": pytest.approx(0.5 * 0.4 * 3.24)}
    seen.clear()
    b.build(["openbox"], 8, Tolerance.NORMAL)             # its voxel is in LDU: not made again for a bigger scale
    assert seen == {} and b.fine_enough("openbox", 8)
    assert "58846" in voxel.voxel_overrides()            # the built-in one (fit_overrides.json)


def test_a_sliver_with_long_sides_is_flipped_away_and_the_shape_kept():
    # a corner a hair off the long side of its face (as the join leaves where a round stud meets a brick)
    v = np.array([[0.0, 0, 0], [10, 0, 0], [5, 0.0005, 0], [5, -5, 0]])
    m = trimesh.Trimesh(v, [[0, 1, 2], [1, 0, 3]], process=False)
    assert solids._slivers(m) == 1
    out = solids._flipped(m)
    assert solids._slivers(out) == 0
    assert out.area == pytest.approx(m.area)
    assert (out.face_normals @ m.face_normals[1] > 0).all()        # nothing folded over
