"""A tiny LDraw library and a stand-in for Blender, so the pipeline runs without either."""

from pathlib import Path

import trimesh

from cxscale.library.ldraw import Library

# a 20 x 20 x 20 LDU cube (quads), with a pin-hole primitive reference in it
CUBE = """0 Test Cube
1 16 10 10 10 1 0 0 0 1 0 0 0 1 peghole.dat
1 16 10 0 10 1 0 0 0 1 0 0 0 1 stud.dat
4 16 0 0 0 20 0 0 20 20 0 0 20 0
4 16 0 0 20 0 20 20 20 20 20 20 0 20
4 16 0 0 0 0 0 20 20 0 20 20 0 0
4 16 0 20 0 20 20 0 20 20 20 0 20 20
4 16 0 0 0 0 20 0 0 20 20 0 0 20
4 16 20 0 0 20 0 20 20 20 20 20 20 0
"""


def make_library(root: Path) -> Library:
    (root / "parts").mkdir(parents=True)
    (root / "p").mkdir()
    (root / "parts" / "cube.dat").write_text(CUBE, encoding="latin-1")
    (root / "p" / "peghole.dat").write_text("0 Peg hole\n", encoding="latin-1")
    (root / "p" / "stud.dat").write_text("0 Stud\n", encoding="latin-1")
    return Library(root)


class PassThroughRemesher:
    """Stands in for Blender: copies each STL across, and counts the calls."""

    def __init__(self):
        self.calls = 0
        self.voxels = []

    def __call__(self, src: Path, dst: Path, voxel_mm: float, max_tris: int) -> None:
        self.calls += 1
        self.voxels.append(voxel_mm)
        dst.mkdir(parents=True, exist_ok=True)
        for f in src.glob("*.stl"):
            m = trimesh.load(f, process=True)
            m.fix_normals()
            m.export(dst / f.name)
