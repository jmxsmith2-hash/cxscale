"""The quicker stand-ins in ``library.geometry`` give exactly what trimesh's own code gives: the STL reader the
same corners, faces and normals as ``trimesh.load``, the winding fix the same faces flipped as
``trimesh.repair.fix_winding``."""

import numpy as np
import trimesh

from cxscale.library.geometry import _read_stl, fix_winding, load_mesh, volume


def _shapes() -> list[trimesh.Trimesh]:
    ring = trimesh.creation.annulus(r_min=2, r_max=5, height=3, sections=24)
    return [trimesh.creation.icosphere(subdivisions=3),
            trimesh.util.concatenate([trimesh.creation.box(), ring.apply_translation([9, 0, 0])])]


def _flip_some(faces: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    f = faces.copy()
    m = rng.random(len(f)) < 0.3
    f[m] = f[m][:, ::-1]
    return f


def test_a_binary_stl_reads_as_trimesh_reads_it(tmp_path):
    for i, mesh in enumerate(_shapes()):
        path = tmp_path / f"{i}.stl"
        mesh.export(path)
        ours, theirs = _read_stl(path), trimesh.load(path, process=False)
        assert np.array_equal(ours.vertices, theirs.vertices) and ours.vertices.dtype == theirs.vertices.dtype
        assert np.array_equal(ours.faces, theirs.faces)
        assert np.array_equal(ours.face_normals, theirs.face_normals)
        assert np.array_equal(load_mesh(path).vertices, theirs.vertices)


def test_an_ascii_stl_is_left_to_trimesh(tmp_path):
    path = tmp_path / "a.stl"
    path.write_bytes(trimesh.exchange.stl.export_stl_ascii(trimesh.creation.box()).encode())
    assert np.array_equal(_read_stl(path).vertices, trimesh.load(path, process=False).vertices)


def test_the_same_faces_flipped_as_trimesh():
    rng = np.random.default_rng(3)
    for mesh in _shapes():
        base = mesh.faces.copy()
        k = rng.choice(len(base), 6)
        odd = base.copy()
        odd[k, 2] = odd[k, 1]                                   # repeated corners
        variants = [_flip_some(base, rng),
                    np.vstack([base, base[k][:, ::-1]]),        # faces twice over
                    _flip_some(odd, rng)]
        for faces in variants:
            theirs = trimesh.Trimesh(mesh.vertices, faces.copy(), process=False)
            ours = trimesh.Trimesh(mesh.vertices, faces.copy(), process=False)
            trimesh.repair.fix_winding(theirs)
            fix_winding(ours)
            assert np.array_equal(ours.faces, theirs.faces)


def test_an_empty_mesh_has_no_volume():
    # trimesh 5.2 raises on the volume of a mesh with no faces; a cut that takes nothing away gives one
    assert volume(trimesh.Trimesh()) == 0.0
    assert abs(volume(trimesh.creation.box()) - 1.0) < 1e-9
