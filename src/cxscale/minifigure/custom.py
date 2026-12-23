"""Your own 3D model on a minifigure: hair, a hat or an accessory LDraw doesn't have.

The file (STL, 3MF or OBJ) is taken as millimeters at 1x, the original size, and grows with the figure; a file drawn
in LDraw units says ``ldu``. It is read the way a 3D printer's slicer would: it must load, have faces and be
closed (small holes are filled in), and be a sane size. Its frame is the usual one for 3D printing: z up, the
front toward -y, x across, so an upright hat is modeled upright. Its origin is where it goes:

- ``head``: the center of the top of the head, under the stud (where LDraw's own hats and hair have theirs).
- ``hand_left`` / ``hand_right``: the middle of the hand's grip, with up going up through the fist, as for
  LDraw's lightsaber hilts.

It is placed with that slot's own placement in the figure (``body.placements``), so it sits where a part there
would. No room is cut for it: it is printed as it is, standing the way ``library.orient`` finds best.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

import numpy as np
import trimesh

from cxscale.core.scale import MM_PER_LDU_REAL

SUFFIXES = (".stl", ".3mf", ".obj")
MAX_MM_1X = 200.0           # the longest side of a model at 1x: bigger is a file in the wrong units
MIN_MM_1X = 1.0             # smaller is nothing a printer could make at 1x, so most likely meters or LDU
MAX_3MF_BYTES = 500 * 1024 * 1024     # a .3mf is a zip: one that unpacks to more than this is not a hat or hair
ON = {"head": "the head", "hand_left": "the left hand", "hand_right": "the right hand"}
# a model frame (z up, front -y) to LDraw's (y down, front -z): a turn, so nothing is mirrored
TO_LDRAW = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, -1.0], [0.0, 1.0, 0.0]])
# where the middle of a hand's grip is, in the hand part's frame (3820's own note: grip at y -0.8229, z -9.8948)
GRIP_IN_HAND = np.array([0.0, -0.8229, -9.8948])


def load(path: Path | str, ldu: bool = False) -> trimesh.Trimesh:
    """The model at 1x, in millimeters, in the model frame (z up). Raises ``ValueError`` saying in plain English
    what is wrong when the file can't be used."""
    p = Path(path)
    shown = p.name
    if p.suffix.lower() not in SUFFIXES:
        raise ValueError(f"{shown}: CXscale reads STL, 3MF and OBJ files for your own model")
    if not p.is_file():
        raise ValueError(f"{shown} isn't there any more: add it again")
    if p.suffix.lower() == ".3mf" and _unpacked_bytes(p) > MAX_3MF_BYTES:
        raise ValueError(f"{shown} unpacks to far more than a mini figure's hair or hat: not opening it")
    try:
        loaded = trimesh.load(p, force="mesh")
    except Exception as e:  # noqa: BLE001 - trimesh raises whatever the format's reader does
        raise ValueError(f"{shown} could not be read as a 3D model ({e})") from None
    if not isinstance(loaded, trimesh.Trimesh) or not len(loaded.faces):
        raise ValueError(f"{shown} has no surface in it: it needs a solid 3D model")
    mesh = loaded.copy()
    mesh.merge_vertices()
    mesh.update_faces(mesh.nondegenerate_faces())
    mesh.remove_unreferenced_vertices()
    if not len(mesh.faces):
        raise ValueError(f"{shown} has no surface in it: it needs a solid 3D model")
    if not mesh.is_watertight:
        trimesh.repair.fix_winding(mesh)
        trimesh.repair.fill_holes(mesh)
        if not mesh.is_watertight:
            raise ValueError(f"{shown} has holes CXscale can't close, so it can't be printed as a solid: repair "
                             "it in your 3D program (or Bambu Studio's repair) and add it again")
    trimesh.repair.fix_normals(mesh)
    if mesh.volume < 0:
        mesh.invert()
    if ldu:
        mesh.apply_scale(MM_PER_LDU_REAL)
    longest = float(mesh.extents.max())
    if longest >= MAX_MM_1X:
        units = "" if ldu else " If it is drawn in LDraw units, check that option."
        raise ValueError(f"{shown} is {longest:.0f} mm long at 1x: over {MAX_MM_1X:.0f} mm is too big for a mini figure, "
                         f"as the file is taken as millimeters at the original size.{units}")
    if longest < MIN_MM_1X:
        raise ValueError(f"{shown} is only {longest:.2f} mm long at 1x, too small to be a mini figure's hair or hat: "
                         "is it drawn in meters or inches? Scale it up to millimeters and add it again")
    return mesh


def _unpacked_bytes(path: Path) -> int:
    """What a zip says its files unpack to; 0 when it isn't one (the loader then says what is wrong)."""
    try:
        with zipfile.ZipFile(path) as z:
            return sum(i.file_size for i in z.infolist())
    except (OSError, zipfile.BadZipFile):
        return 0


def in_ldraw(mesh_1x_mm: trimesh.Trimesh, scale: float) -> trimesh.Trimesh:
    """The model grown to the figure's ``scale`` and turned into LDraw's frame (y down, front -z), in mm, still
    about its own origin."""
    out = mesh_1x_mm.copy()
    out.apply_scale(scale)
    out.vertices = np.asarray(out.vertices) @ TO_LDRAW.T      # a turn (determinant 1): the faces keep their winding
    return out


def to_figure(on: str, place: dict[str, np.ndarray], mm: float) -> np.ndarray:
    """The 4x4 that takes a model's points (LDraw frame, mm, about its origin) to the figure's frame (mm)."""
    if on not in ON:
        raise ValueError(f"a model goes on the head or in a hand, not {on!r} (use {', '.join(ON)})")
    m = place[on].copy()
    m[:3, 3] *= mm
    if on != "head":
        m = m @ trimesh.transformations.translation_matrix(GRIP_IN_HAND * mm)
    return np.asarray(m)


def near(model: trimesh.Trimesh, slot_mesh: trimesh.Trimesh, margin_mm: float) -> bool:
    """Do the two (in one frame) come within ``margin_mm`` of each other, by their bounding boxes?"""
    lo = np.maximum(model.bounds[0], slot_mesh.bounds[0])
    hi = np.minimum(model.bounds[1], slot_mesh.bounds[1])
    return bool((hi - lo >= -margin_mm).all())
