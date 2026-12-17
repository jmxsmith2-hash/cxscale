"""What of a part would print in mid-air, standing as it stands on the plate: found the way a slicer finds it, by layers.

A face looking straight down is usually a ceiling that bridges from wall to wall, so ``orient`` leaves those out of
the area to support. Two kinds don't bridge, and they are looked for here:

- an island: a piece of a layer with nothing under any of it (the bottom of a clip that hangs lower than its arm)
- a cantilever: a piece of a layer reaching out past what is under it, held at one end only (a hinge's finger). What
  lies between the places that hold it is a bridge, so the reach is measured from the hull of what it touches.

And a third, from the faces rather than the layers: a slope underneath flatter than the slicer's 30 degrees that runs
far out (``slope_mm``), held all along its foot. Each layer of it stands out less than a line's width over the one
below, so the layers never see it, but it is the underside of an inverted slope (3747a, 26 degrees), a dish upside
down (3960ps2) or 58846's tapered edge, and Bambu Studio calls it a floating cantilever and supports it.

Each layer is compared with the one below, and with those ``FAR`` layers below: an underside that climbs a few degrees
gains only a millimeter a layer, and the fourteen layers of it droop all the same (a hinge's finger at 8 degrees, the
whole underside of a wedge at 18).
"""

from __future__ import annotations

from dataclasses import dataclass

import manifold3d
import numpy as np
import trimesh

from cxscale.library.geometry import is_solid, manifold

LAYER_MM = 0.2
LINE_MM = 0.45                  # a line's width: a layer may stand out this far over the one below
TIP = 6                         # layers: what begins as a point is seen when it is this tall
FAR = (10, 30)
GAIN_MM = LAYER_MM / np.tan(np.radians(30.0))           # what a 30 degree slope (the slicer's threshold) gains in one
HOLD_MM = 0.6                   # a piece is held where it comes this close to the layer below
ISLAND_MM2 = 0.5                # (printed size) anything that begins in mid-air needs support, whatever its share ...
REACH_MM = 6.0                  # ... and so does what reaches out further than this: Bambu Studio's own limit
LEAST_MM2 = 0.3                 # a piece smaller than this is a fleck of the mesh
REACH_LEAST_MM2 = 10.0          # ... and one smaller than this droops too little to matter, held at one end
TOWARD = np.cos(np.radians(30.0))                       # a face looking down more steeply than this slopes enough
SIMPLE_MM = 0.02                # the part is looked at with no more corners than this needs (an emblem has thousands)
NONE_MM = 0.05                  # a piece narrower than twice this is not printed
FLAT_DEG = 2.0                  # an underside flatter than this is a ceiling, which bridges ...
STEEP_DEG = 30.0                # ... and one steeper than this the slicer prints without support
SLOPE_MM = 12.0                 # a slope between them needs support when it runs out further than this ...
SLOPE_LEAST_MM2 = 100.0         # ... and is this big (8017 at 3.24x: the real ones run 31 to 77 mm, a hole's top 6)


@dataclass(frozen=True)
class Hanging:
    """Islands (their area, mm squared), the longest cantilever (mm) and the furthest a shallow slope underneath
    runs out (mm, ``slope_run``)."""
    island_mm2: float = 0.0
    reach_mm: float = 0.0
    slope_mm: float = 0.0

    @property
    def needs_support(self) -> bool:
        return self.island_mm2 > ISLAND_MM2 or self.reach_mm > REACH_MM or self.slope_mm > SLOPE_MM


def hanging(mesh: trimesh.Trimesh) -> Hanging | None:
    """What hangs in mid-air of ``mesh``, standing as it prints (z up, its lowest point on the plate); None for a mesh
    that is not a solid, which has no sections to look at."""
    if not len(mesh.faces) or not is_solid(mesh):
        return None
    solid = manifold(mesh).translate((0.0, 0.0, -float(mesh.bounds[0][2]))).simplify(SIMPLE_MM)
    layers = int(np.ceil(float(mesh.extents[2]) / LAYER_MM))
    kept: dict[int, manifold3d.CrossSection] = {}

    def section(k: int) -> manifold3d.CrossSection:
        if k not in kept:
            kept[k] = solid.slice((k + 0.5) * LAYER_MM).simplify(SIMPLE_MM)
        return kept[k]

    island = {1: 0.0, TIP: 0.0}         # (found twice, most of them)
    reach = 0.0
    flat, tips = _layers_to_look_at(mesh, layers)
    for k in sorted(flat | tips):
        now = section(k)
        for back, out, thin in ((1, LINE_MM, 0.2), (TIP, 1.0, 0.1), *((n, n * GAIN_MM, 1.0) for n in FAR)):
            if k < back or k not in (tips if back == TIP else flat) or (back in FAR and k % 3):
                continue                    # (two millimeters' worth: every third layer sees it all)
            low = section(k - back)
            bare = now - low
            # nothing new, or only a slope's thin rim: spares the slow offset of the whole section
            if bare.area() < LEAST_MM2 or bare.offset(-thin, manifold3d.JoinType.Miter).is_empty():
                continue
            lo_x, lo_y, hi_x, hi_y = bare.bounds()
            pad = 2 * out + HOLD_MM
            near = manifold3d.CrossSection.square((hi_x - lo_x + 2 * pad, hi_y - lo_y + 2 * pad))
            low = low ^ near.translate((lo_x - pad, lo_y - pad))
            for piece in (bare - low.offset(out, manifold3d.JoinType.Miter)).decompose():
                if piece.area() < LEAST_MM2 or piece.offset(-NONE_MM, manifold3d.JoinType.Miter).is_empty():
                    continue
                held = piece.offset(out + HOLD_MM - LINE_MM + 0.15, manifold3d.JoinType.Miter) ^ low
                if held.is_empty():
                    if back not in FAR:
                        island[back] += piece.area()
                elif back in FAR or (back == 1 and piece.area() >= REACH_LEAST_MM2):
                    reach = max(reach, _reach(piece, held) - (0.0 if back == 1 else out))
    return Hanging(round(float(max(island.values())), 2), round(float(max(reach, 0.0)), 2), round(slope_run(mesh), 2))


def slope_run(mesh: trimesh.Trimesh) -> float:
    """How far out (mm) the furthest reaching slope underneath ``mesh`` runs, of those flatter than ``STEEP_DEG`` but
    not flat (``FLAT_DEG``) and of ``SLOPE_LEAST_MM2`` or more: each joined patch of such faces, its height over the
    tangent of its average slope. Not its length: an axle lying down has a long, narrow one under it."""
    z0 = float(mesh.bounds[0][2])
    normals = np.asarray(mesh.face_normals)
    tilt = 90.0 - np.degrees(np.arcsin(np.clip(-normals[:, 2], -1.0, 1.0)))       # the face's slope from flat
    area = np.asarray(mesh.area_faces)
    chosen = (normals[:, 2] < 0) & (tilt > FLAT_DEG) & (tilt < STEEP_DEG)
    chosen &= np.asarray(mesh.triangles_center)[:, 2] - z0 > 0.3                  # (not the face on the plate)
    faces = np.nonzero(chosen)[0]
    if not len(faces):
        return 0.0
    pairs = np.asarray(mesh.face_adjacency)
    pairs = pairs[chosen[pairs[:, 0]] & chosen[pairs[:, 1]]]
    z = np.asarray(mesh.vertices)[np.asarray(mesh.faces)][:, :, 2]
    out = 0.0
    for patch in trimesh.graph.connected_components(pairs, nodes=faces, min_len=1):
        a = area[patch]
        if a.sum() < SLOPE_LEAST_MM2:
            continue
        rise = float(z[patch].max() - z[patch].min())
        out = max(out, rise / float(np.tan(np.radians(np.average(tilt[patch], weights=a)))))
    return out


def _layers_to_look_at(mesh: trimesh.Trimesh, layers: int) -> tuple[set[int], set[int]]:
    """The layers where something can begin to hang: those a near-flat underside is in, and those ``TIP`` layers above
    a point lower than all around it (the rest of the part only goes on from the layer below)."""
    z = np.asarray(mesh.vertices)[:, 2] - float(mesh.bounds[0][2])
    f = np.asarray(mesh.faces)
    low, high = z[f].min(axis=1), z[f].max(axis=1)
    down = (np.asarray(mesh.face_normals)[:, 2] <= -TOWARD) & (high > 0.05) & (np.asarray(mesh.area_faces) > 1e-9)
    begin, end = np.floor(low[down] / LAYER_MM - 0.5).astype(int), np.floor(high[down] / LAYER_MM - 0.5).astype(int)
    out: set[int] = set()
    for a, b in np.unique(np.stack([begin, end], axis=1), axis=0).tolist():
        out.update(range(a, b + 2))
    out |= {k + i for k in out for i in range(1, FAR[-1]) if (k + i) % 3 == 0}      # (see ``FAR``)
    lowest = z.copy()                   # the lowest corner of the faces around each corner
    for i in range(3):
        np.minimum.at(lowest, f[:, i], low)
    pits = np.unique(np.floor(z[(lowest >= z - 1e-4) & (z > 0.05)] / LAYER_MM - 0.5).astype(int))
    out.update((pits + 1).tolist())
    return {k for k in out if 1 <= k < layers}, {k for k in (pits + TIP).tolist() if 1 <= k < layers}


def _reach(piece: manifold3d.CrossSection, held: manifold3d.CrossSection) -> float:
    """How far ``piece`` goes from the hull of where it is held."""
    rings = held.hull().to_polygons()
    if not len(rings):
        return 0.0
    hull = np.asarray(rings[0], dtype=float)
    points = np.asarray(piece.hull().to_polygons()[0], dtype=float)      # (the farthest from a hull is a corner of its own)
    along = np.roll(hull, -1, axis=0) - hull
    to = points[:, None] - hull
    t = np.clip((to * along).sum(axis=2) / np.maximum((along ** 2).sum(axis=1), 1e-12), 0.0, 1.0)
    away = np.linalg.norm(to - t[:, :, None] * along, axis=2).min(axis=1)
    inside = (along[:, 0] * to[:, :, 1] - along[:, 1] * to[:, :, 0] >= -1e-9).all(axis=1)
    return float(np.where(inside, 0.0, away).max())
