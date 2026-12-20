"""A whole minifigure at any scale, every print painted in filament, ready for Bambu Studio.

    the standard parts from LDraw, built hires (48 sided curves) at the scale      [library/build.py]
    -> every joint given room: each socket part has the part that plugs into it, grown by the clearance,
       taken out of it, with both parts where they sit in the assembled figure      [body.JOINTS]
    -> each print you clicked on a photo painted onto the faces it covers           [photo.py]
       (or LDraw's own print, when you name a printed part like 973p01)
    -> stood up to print, laid out on plates, one filament slot per color         [<name>.3mf]

Taking the real plug out of the real socket, rather than widening a cylinder of the nominal size, keeps the gap
right whatever the remesh did to either surface.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path

import manifold3d
import numpy as np
import trimesh
from pydantic import BaseModel, Field, field_validator
from trimesh.iteration import reduce_cascade

from cxscale.core import settings as settings_mod
from cxscale.core.paths import builds_dir, clear_folder
from cxscale.core.scale import check_scale, label, mm_per_ldu
from cxscale.core.settings import Settings
from cxscale.core.tolerance import Tolerance, parse
from cxscale.library import orient, paint
from cxscale.library.build import PAINT_SLACK_MM, PartBuilder
from cxscale.library.geometry import compose, is_solid, load_mesh, manifold, mesh_of, volume
from cxscale.library.voxel import fine_voxel
from cxscale.minifigure import body, custom, knob, photo, wrist
from cxscale.outputs import estimate
from cxscale.outputs.threemf import Filament, MeshBlock, Plate, mesh_block
from cxscale.sets import colors, print_colors

FOLDER = "minifigures"
UPRIGHT = trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0])    # LDraw's up is -y; a slicer's is +z
FRONT_UP = trimesh.transformations.rotation_matrix(np.pi, [0, 1, 0])        # on its back: LDraw's front (-z) to +z
PLATE_GAP_MM = 15.0     # between parts: their tree supports and brims spread past them
LAY_FLAT = ("torso", "hips", "leg_left", "leg_right")   # laid on their backs when printed on the front only
# stood on a flat end (LDraw's way to it): an arm on the end of its sleeve, so the hand's hole prints round, and a hand
# on the end of its post, so the post does
ON_END = {"arm_left": ((0.0, 1.0, -1.0), "on the end of its sleeve"),
          "arm_right": ((0.0, 1.0, -1.0), "on the end of its sleeve"),
          "hand_left": ((0.0, 0.0, 1.0), "on the end of its post"), "hand_right": ((0.0, 0.0, 1.0), "on the end of its post")}
# an arm on its sleeve has its pin out sideways, and the barb that clicks into the torso hangs 0.6 mm below the pin's
# neck there: it gets supports, or its lowest edge starts in mid-air
SUPPORTED = ("on the end of its sleeve",)
END_FLAT = 0.999        # a face of that end looks this nearly that way ...
END_SHARE = 0.03        # ... and the end is at least this share of the part's largest side (no flat end: upright)
# a minifigure file prints finer than a set, with supports (a torso is hollow, a hand hangs out), and flushes into
# each part's own infill, so a color change wastes less
PRINT_SETTINGS: dict[str, object] = {
    "layer_height": "0.12", "enable_support": "1", "support_type": "tree(auto)",
    "support_on_build_plate_only": "0", "flush_into_infill": "1",
}
NOZZLE_MM = 0.4             # a printed line no thinner than this survives (see photo.majority)
VISIBLE_EPS_MM = 0.02       # a face's ray toward you starts this far out, so it doesn't hit the face itself
NOT_FILAMENT = ("trans-", "chrome-", "pearl-", "metallic-", "glitter-", "speckle-", "glow-", "satin-", "opal-",
                "flat-silver", "flat-dark-gold")   # LDraw finishes a photo's color is not named after
NAME = re.compile(r"[^A-Za-z0-9_-]+")
Progress = Callable[[int, int, str], None]


CRUMB_MM3 = 0.01
PLUG_WITHIN_MM = 0.005    # what is cut room for may be this far off: a fifth of its faces, a fortieth of a normal clearance
SKIN_SLACK_MM = 0.15    # make_room: how far LDraw may draw two parts' faces into each other and still be "touching"


def _directions() -> np.ndarray:
    """26 directions: the axes, the edge diagonals and the corner diagonals of a cube."""
    d = np.array([(x, y, z) for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1) if (x, y, z) != (0, 0, 0)],
                 dtype=float)
    return d / np.linalg.norm(d, axis=1)[:, None]


def _grown(m: manifold3d.Manifold, by: float) -> manifold3d.Manifold:
    """``m`` moved ``by`` along each of the 26 directions, all together. With manifold3d 4 it is the Minkowski sum
    with their hull, which fills in between them too: manifold3d 4 unions the moved copies into ever smaller pieces
    where their faces lie in one plane (an arm's room for its hand ran to 9 GB and didn't finish; the sum takes under
    a second and leaves the same room). Before 4 there is no Minkowski sum, and the copies union cleanly."""
    if hasattr(m, "minkowski_sum"):
        return m.minkowski_sum(manifold3d.Manifold.hull_points(np.vstack([np.zeros((1, 3)), _directions() * by])))
    return reduce_cascade(lambda a, b: a + b, [m, *(m.translate(d * by) for d in _directions())])


class PrintSpec(BaseModel):
    photo: str
    corners: list[tuple[float, float]] = Field(min_length=4, max_length=4)   # pixels: TL, TR, BR, BL as seen


class ModelSpec(BaseModel):
    """Your own 3D model (hair, a hat, an accessory) on the figure: see ``minifigure.custom``."""
    file: str                           # an STL, 3MF or OBJ: millimeters at 1x, or LDraw units with ``ldu``
    name: str = ""                      # shown in the report and on the plate; the file's name by default
    color: str = "light-bluish-gray"
    on: str = "head"                    # "head", "hand_left" or "hand_right": whose placement it takes
    ldu: bool = False

    @field_validator("on")
    @classmethod
    def _known_place(cls, v: str) -> str:
        if v not in custom.ON:
            raise ValueError(f"a model goes on the head or in a hand, not {v!r} (use {', '.join(custom.ON)})")
        return v


class MinifigureSpec(BaseModel):
    name: str = "minifigure"
    scale: float = 4.0
    clearance: str = "normal"
    filaments: list[str] = []           # what you have loaded (names or #RRGGBB); the parts' colors are added
    parts: dict[str, str] = {}          # slot -> LDraw id, over body.PARTS
    colors: dict[str, str] = {}         # slot -> color name or #RRGGBB, over body.DEFAULT_COLORS
    prints: dict[str, PrintSpec] = {}   # region (body.REGIONS) -> the photo and the four corners on it
    extras: list[dict[str, str]] = []   # more LDraw parts (hair, hats, accessories): {"id": ..., "color": ...}
    models: list[ModelSpec] = []        # your own models, for what LDraw doesn't have
    joints: bool = True

    @field_validator("prints")
    @classmethod
    def _known_regions(cls, v: dict[str, PrintSpec]) -> dict[str, PrintSpec]:
        bad = sorted(set(v) - set(body.REGIONS))
        if bad:
            raise ValueError(f"unknown print area {', '.join(bad)} (use {', '.join(body.REGIONS)})")
        return v

    @field_validator("parts", "colors")
    @classmethod
    def _known_slots(cls, v: dict[str, str]) -> dict[str, str]:
        bad = sorted(set(v) - set(body.PARTS))
        if bad:
            raise ValueError(f"unknown part {', '.join(bad)} (use {', '.join(body.PARTS)})")
        return v


class FigPart(BaseModel):
    slot: str
    pid: str
    name: str = ""
    status: str = "ok"
    color: str = ""
    dims_mm: list[float] | None = None
    joints_cut: list[str] = []
    painted_faces: int = 0
    print_colors: list[str] = []
    grams: float = 0.0
    minutes: float = 0.0
    error: str | None = None


class FigBuild(BaseModel):
    name: str
    out_dir: str
    file_3mf: str | None
    scale: float
    clearance: str
    clearance_mm: float
    filaments: list[str]
    parts: list[FigPart]
    previews: dict[str, str]
    warnings: list[str]
    totals: dict[str, float]


def color_hex(c: str) -> str:
    """A color name CXscale knows (``red``, ``light-gray``) or ``#RRGGBB``, as ``#RRGGBB``."""
    c = c.strip()
    if c.startswith("#"):
        return photo.rgb_hex(photo.hex_rgb(c))
    name = colors.normalize(c)
    if name not in colors.HEX or name == colors.UNKNOWN:
        raise ValueError(f"not a color CXscale knows: {c!r} (a name like red or light-gray, or #RRGGBB)")
    return colors.HEX[name].upper()


def _name_of(hex_color: str) -> str:
    for name, h in colors.HEX.items():
        if h.upper() == hex_color.upper():
            return name
    return hex_color


def suggest_named(img: np.ndarray, corners: list[tuple[float, float]], k: int = 6) -> list[dict]:
    """The photo's main colors inside the corners, each named by its nearest LDraw color, shades of one color
    added together: ``{"hex", "share", "nearest"}``, most common first."""
    names = [n for n in colors.HEX if n != colors.UNKNOWN and not n.startswith(NOT_FILAMENT)]
    hexes = [colors.HEX[n] for n in names]
    merged: dict[str, dict] = {}
    for h, share in photo.suggest(img, corners, k):
        n = names[nearest(h, hexes)]
        if n in merged:
            merged[n]["share"] = round(merged[n]["share"] + share, 3)
        else:
            merged[n] = {"hex": h, "share": round(share, 3), "nearest": n}
    return sorted(merged.values(), key=lambda c: -c["share"])


def nearest(hex_color: str, palette: list[str]) -> int:
    """The index of the palette color that looks most like ``hex_color``."""
    want = photo.lab(np.array(photo.hex_rgb(hex_color), dtype=float))
    pal = photo.lab(np.array([photo.hex_rgb(c) for c in palette], dtype=float))
    return int(((pal - want) ** 2).sum(axis=1).argmin())


def out_folder(spec: MinifigureSpec) -> Path:
    tol = parse(spec.clearance)
    return builds_dir() / FOLDER / f"{NAME.sub('-', spec.name).strip('-') or 'minifigure'}-{label(spec.scale)}-{tol.value}"


# -- joints -------------------------------------------------------------------------------------------------------
def _inside(socket: trimesh.Trimesh, skin_mm: float) -> manifold3d.Manifold | None:
    """The socket's convex hull, every face moved ``skin_mm`` in: the room inside the part's outline, less its skin."""
    from scipy.spatial import ConvexHull, HalfspaceIntersection, QhullError

    try:
        hull = ConvexHull(np.asarray(socket.convex_hull.vertices, dtype=float))
        planes = hull.equations.copy()               # n.x + d <= 0 inside, n of unit length
        planes[:, 3] += skin_mm
        center = hull.points[hull.vertices].mean(axis=0)
        if (planes[:, :3] @ center + planes[:, 3] >= 0).any():
            return None                              # too thin for the skin: nothing is inside it
        # (not trimesh's hull: that came out open for a torso, and the whole plug was then cut room for)
        inside = manifold3d.Manifold.hull_points(HalfspaceIntersection(planes, center).intersections)
    except (QhullError, ValueError):
        return None
    return inside if inside.status() == manifold3d.Error.NoError and inside.volume() > 0 else None


def _fit_ams(own: int, painted: paint.Paint, mesh: trimesh.Trimesh, palette: list[str],
             settings: Settings) -> tuple[paint.Paint, str | None]:
    """A part's paint job with its colors merged down to the AMS (``print_colors.fit_slots``), and the note;
    as it is when ``settings.merge_prints`` is off (the figure's own warning then says it needs a spool swap)."""
    if not settings.merge_prints:
        return painted, None
    return print_colors.fit_slots(own, painted, mesh.area_faces, lambda i: palette[i - 1],
                                   lambda i: _name_of(palette[i - 1]), settings.ams_slots)


def make_room(socket: trimesh.Trimesh, plug: trimesh.Trimesh, clearance_mm: float,
              skin_mm: float | None = None) -> tuple[trimesh.Trimesh, bool]:
    """``socket`` with the part of ``plug`` (in the same frame) that goes into it, grown by ``clearance_mm`` every
    way, taken out of it.

    Only what goes in is cut room for: the shoulder pin in its hole, the hips' posts, the neck in the head. Where
    the plug just lies against the socket's outside (an arm's flat inner face on the torso's side, the hips' top
    on the torso's bottom), the socket is left as it is, as on a real minifigure: growing those faces too carved the
    arm's outline into the torso's side. So the plug is first cut down to the socket's convex hull with every face
    moved ``skin_mm`` in (by default the clearance, plus 0.15 mm for the faces LDraw draws a hair into each other).

    The plug is grown by taking it out again moved ``clearance_mm`` along 26 directions (with manifold3d 4, and
    everywhere between them: see ``_grown``): the gap is at least 92% of the clearance in any direction.
    """
    lo, hi = socket.bounds[0] - 2 * clearance_mm, socket.bounds[1] + 2 * clearance_mm
    if (plug.bounds[1] < lo).any() or (plug.bounds[0] > hi).any():
        return socket, False
    if not is_solid(socket) or not is_solid(plug):
        return socket, False
    skin = clearance_mm + SKIN_SLACK_MM if skin_mm is None else skin_mm
    whole = manifold(plug).simplify(PLUG_WITHIN_MM)         # it is taken out 27 times over
    inner = _inside(socket, skin)
    if inner is None:
        near = whole ^ manifold(trimesh.creation.box(bounds=[lo, hi]))
    else:
        near = whole ^ inner
        if near.num_tri():
            # back out through the skin along the pin, so the mouth of the hole gets its room too: only the plug
            # within ``skin`` of what goes in comes back (a ring that wide around the hole, like a chamfer)
            near = whole ^ _grown(near, skin)
    if not near.num_tri() or near.volume() <= 0:
        return socket, False
    if hasattr(near, "minkowski_sum"):          # manifold3d 4: see _grown
        left = manifold(socket) - _grown(near, clearance_mm)
    else:   # one after another, not joined first: they nearly cover each other, and most of each is gone by its turn
        left = manifold(socket) - near
        for d in _directions():
            left = left - near.translate(d * clearance_mm)
    if left.status() != manifold3d.Error.NoError or left.volume() <= 0:
        return socket, False
    # slivers of no volume left where the plug's faces lay on the socket's
    left = compose([p for p in left.decompose() if p.volume() > CRUMB_MM3])
    if left.volume() <= 0:
        return socket, False
    return mesh_of(left), bool(abs(left.volume() - volume(socket)) > 1e-6)


# -- painting -----------------------------------------------------------------------------------------------------
def visible(mesh: trimesh.Trimesh, faces: np.ndarray, toward: np.ndarray) -> np.ndarray:
    """Which of ``faces`` can be seen from far off along ``toward`` (no other face of the mesh in the way)."""
    if not len(faces):
        return np.zeros(0, dtype=bool)
    origins = mesh.triangles_center[faces] + toward * VISIBLE_EPS_MM
    dirs = np.repeat(toward[None], len(faces), axis=0)
    return ~mesh.ray.intersects_any(origins, dirs)


def paint_region(mesh: trimesh.Trimesh, to_region_ldu: Callable[[np.ndarray], np.ndarray], region: body.Region,
                 pp: photo.PhotoPrint, slot_of: list[int], own_slot: int) -> paint.Paint:
    """The faces of one part that a photo print covers: face -> filament slot (or tree), 0 for the part's own.

    ``to_region_ldu`` takes points of the mesh (mm) to the region's frame (LDU); ``slot_of`` is the filament slot
    of each of the print's palette colors.
    """
    toward = np.array(region.facing, dtype=float)
    normals = mesh.face_normals
    cand = np.flatnonzero(normals @ toward >= region.min_facing)
    cand = cand[visible(mesh, cand, toward)]
    lut = np.array([0 if s == own_slot else s for s in slot_of] + [0], dtype=np.int64)   # last: OUTSIDE

    def colors_at(points: np.ndarray) -> np.ndarray:
        p = to_region_ldu(points)
        across = p[:, region.across]
        view = np.c_[-across if region.mirror else across, p[:, 1]]
        return lut[pp.at(view)]                        # OUTSIDE (-1) picks the last entry: the part's own

    out: paint.Paint = {}
    corners = mesh.triangles
    for i in cand.tolist():
        tree = paint._tree(corners[i], colors_at)           # noqa: SLF001 - the same trees as LDraw's prints
        if tree != [0]:
            out[i] = tree[0] if len(tree) == 1 else tree
    return out


def ldraw_paint(mesh: trimesh.Trimesh, real: str, corner_mm: np.ndarray, scale: float, library,
                settings: Settings, palette: list[str], own_slot: int) -> paint.Paint:
    """LDraw's own print of part ``real`` (when it is a printed part) looked up again on ``mesh``, which may have
    been cut since it was built, with each LDraw color moved to the nearest filament slot."""
    got = library.load_painted(real) if library is not None else None
    if got is None:
        return {}
    tris, codes = got
    used = sorted(set(codes.tolist()))
    to_slot = [0]
    for code in used:
        c = library.color(code)
        s = nearest(c[1], palette) + 1 if c else own_slot
        to_slot.append(0 if s == own_slot else s)
    mm = mm_per_ldu(scale)
    voxel = fine_voxel(settings, scale, float(mesh.extents.max()), float(mesh.area), False)
    faces = paint.paint_faces(mesh.vertices, mesh.faces, tris * mm - corner_mm, np.searchsorted(used, codes) + 1,
                              tol_mm=2 * voxel + PAINT_SLACK_MM)
    out: paint.Paint = {}
    for f, t in faces.items():
        m = to_slot[t] if isinstance(t, int) else [x if x < 0 else to_slot[x] for x in t]
        if m != 0 and m != [0]:
            out[f] = m
    return out


def _merge(a: paint.Paint, b: paint.Paint) -> paint.Paint:
    out = dict(a)
    for f, t in b.items():
        if t != 0:
            out[f] = t
    return out


def standing(slot: str, mesh: trimesh.Trimesh, painted: paint.Paint | None) -> tuple[np.ndarray, str]:
    """How a figure's part stands on the plate: a 4x4 from LDraw's frame, and a word for it (``ON_END``, ``LAY_FLAT``,
    else upright)."""
    if slot in ON_END:
        way, label = ON_END[slot]
        down = np.asarray(way, dtype=float) / np.linalg.norm(way)
        at = mesh.triangles_center @ down
        end = (mesh.face_normals @ down > END_FLAT) & (at > at.max() - 0.02)
        side = np.sort(mesh.extents)
        if float(mesh.area_faces[end].sum()) >= END_SHARE * side[1] * side[2]:
            x = np.array([1.0, 0.0, 0.0]) if abs(down[0]) < 0.5 else np.array([0.0, 1.0, 0.0])
            x -= down * (x @ down)
            x /= np.linalg.norm(x)
            turn = np.eye(4)
            turn[:3, :3] = np.vstack([x, np.cross(-down, x), -down])
            return turn, label
    if slot in LAY_FLAT and printed_on_front(mesh, painted or {}):
        return FRONT_UP, "on its back, print up"
    return UPRIGHT, "upright"


def printed_on_front(mesh: trimesh.Trimesh, painted: paint.Paint) -> bool:
    """Is the print on the front only (its faces turned to LDraw's -z)? Such a part prints on its back, so the
    print is in its top few layers instead of changing filament all the way up."""
    if not painted:
        return False
    faces = np.fromiter(painted.keys(), dtype=np.int64)
    n = mesh.face_normals[faces]
    w = mesh.area_faces[faces]
    return bool((n[:, 2] < -0.5).all() or float((n[:, 2] * w).sum() / w.sum()) < -0.9)


def _to_ldu(mm: float, shift: np.ndarray) -> Callable[[np.ndarray], np.ndarray]:
    """Points of a part's mesh (mm, at its corner) to a region's frame (LDU)."""
    return lambda pts: pts / mm + shift


def is_standard_head(pid: str) -> bool:
    """Is this the standard round head (3626, printed or not), rather than a molded one like C-3PO's?"""
    return pid.strip().lower().startswith("3626")


def head_shape(library, pid: str) -> tuple[float, tuple[tuple[float, float], ...]]:
    """How far below its origin a head's neck ends (LDU), and where the four corners of a photo of it go."""
    if is_standard_head(pid) or library is None:
        return body.STANDARD_HEAD_BOTTOM, body.head_quad((0, 0), (0, 0), True)
    real = library.resolve_part(pid)
    loaded = library.load_part(real) if real else None
    if loaded is None or not len(loaded[0]):
        return body.STANDARD_HEAD_BOTTOM, body.head_quad((0, 0), (0, 0), True)
    pts = np.asarray(loaded[0], dtype=np.float64).reshape(-1, 3)
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    return float(hi[1]), body.head_quad(lo.tolist(), hi.tolist(), False)


def plate_groups(blocks: list[tuple[str, int, MeshBlock]]) -> list[int]:
    """A plate group for each part: the parts of one color share plates (torso and arms, head and hands, hips
    and legs). Every layer of a plate goes through every color any part on it needs at that height, so a yellow
    hand beside a red torso would add a change on every plain red layer; parts of one color only change
    filament where they are printed on."""
    order = list(dict.fromkeys(slot for _, slot, _ in blocks))
    return [order.index(slot) for _, slot, _ in blocks]


# -- the build ----------------------------------------------------------------------------------------------------
def build_minifigure(spec: MinifigureSpec, builder: PartBuilder | None = None, settings: Settings | None = None,
                  progress: Progress | None = None, out: Path | None = None) -> FigBuild:
    settings = settings or settings_mod.load()
    builder = builder or PartBuilder(settings, hires=True)
    scale = check_scale(spec.scale)
    tol: Tolerance = parse(spec.clearance)
    mm = mm_per_ldu(scale)
    out = out or out_folder(spec)
    clear_folder(out)
    (out / "prints").mkdir(parents=True, exist_ok=True)
    warnings: list[str] = []

    # your own models: refused here, before the slow part, when a file can't be used
    own_models = [(m, custom.load(m.file, m.ldu)) for m in spec.models]

    # filaments: yours, then any part color that is not one of them
    palette = [color_hex(c) for c in spec.filaments]
    part_hex = {slot: color_hex(spec.colors.get(slot, body.DEFAULT_COLORS[slot])) for slot in body.PARTS}
    extras = [(e.get("id", ""), color_hex(e.get("color", "light-bluish-gray"))) for e in spec.extras]
    for h in [*part_hex.values(), *(h for _, h in extras), *(color_hex(m.color) for m, _ in own_models)]:
        if h not in palette:
            palette.append(h)
    slot_of_hex = {h: i + 1 for i, h in enumerate(palette)}

    # the head: a molded one (C-3PO) is drawn from its neck, not its top, and a photo of it is its own shape
    head_bottom, head_box = head_shape(builder.library, spec.parts.get("head", body.PARTS["head"]))
    quads = {k: (head_box if k.startswith("head") else r.quad) for k, r in body.REGIONS.items()}

    # the photo prints
    prints: dict[str, photo.PhotoPrint] = {}
    previews: dict[str, str] = {}
    for key, ps in spec.prints.items():
        region = body.REGIONS[key]
        try:
            img = photo.load(ps.photo)
            feature_px = photo.px_per_ldu(ps.corners, quads[key]) * NOZZLE_MM / mm   # photo px per nozzle width
            pp = photo.PhotoPrint(img, ps.corners, quads[key], palette, px_per_feature=feature_px)
        except (OSError, ValueError) as e:
            warnings.append(f"{region.title}: the print could not be read ({e}), so it is left plain")
            continue
        prints[key] = pp
        fn = f"prints/{key}.png"
        pp.flat().save(out / fn)
        previews[key] = fn
        if pp.px_per_ldu * 0.1 < 1.0:
            warnings.append(f"{region.title}: the photo has {pp.px_per_ldu:.1f} pixels per LDU, so lines thinner than "
                            f"{1 / pp.px_per_ldu:.1f} LDU ({1 / pp.px_per_ldu * mm:.2f} mm at {label(scale)}) are lost;"
                            " a closer or sharper photo keeps more")

    # the parts
    pid_of = {slot: spec.parts.get(slot, body.PARTS[slot]) for slot in body.PARTS}
    pids = list(dict.fromkeys([*pid_of.values(), *(pid for pid, _ in extras if pid)]))
    total = len(body.PARTS) + len(extras) + len(own_models) + 2
    if progress:
        progress(0, total, f"Building {len(pids)} parts at {label(scale)} (hires)")
    built = {r.pid: r for r in builder.build(pids, scale, tol)}
    place = body.placements(head_bottom)
    meshes: dict[str, trimesh.Trimesh] = {}
    results: dict[str, FigPart] = {}
    corner: dict[str, np.ndarray] = {}
    for slot in body.PARTS:
        r = built[pid_of[slot]]
        fp = FigPart(slot=slot, pid=pid_of[slot], name=r.name, status=r.status, color=_name_of(part_hex[slot]),
                     error=r.error)
        results[slot] = fp
        if r.status != "ok" or not r.file:
            warnings.append(f"{body.SLOT_NAMES[slot]} ({pid_of[slot]}): {r.status}" + (f" ({r.error})" if r.error else ""))
            continue
        meshes[slot] = load_mesh(r.file).copy()
        corner[slot] = np.array(r.corner_mm or [0, 0, 0], dtype=float)

    def to_figure(slot: str) -> np.ndarray:
        """A slot's mesh (mm, moved to its corner) -> the figure frame (mm)."""
        m = place[slot].copy()
        m[:3, 3] *= mm
        return m @ trimesh.transformations.translation_matrix(corner[slot])

    # joints
    step = 1
    if spec.joints and tol.mm > 0:
        for slot in ("arm_left", "arm_right"):      # first: the torso's room is cut for the pins as they print
            if slot in meshes:
                snaps = knob.printable(meshes[slot], corner[slot], mm, tol.mm, slot == "arm_left")
                meshes[slot] = meshes[slot] if snaps is None else snaps
        for slot in ("hand_left", "hand_right"):    # and the hands' posts, so the arms' bores get a groove to click into
            if slot in meshes:
                snaps = wrist.printable(meshes[slot], corner[slot], mm, tol.mm)
                meshes[slot] = meshes[slot] if snaps is None else snaps
        for socket, plug in body.JOINTS:
            if socket not in meshes or plug not in meshes:
                continue
            if progress:
                progress(step, total, f"Room for the {body.SLOT_NAMES[plug].lower()} in the {body.SLOT_NAMES[socket].lower()}")
            moved = meshes[plug].copy().apply_transform(np.linalg.inv(to_figure(socket)) @ to_figure(plug))
            cut, ok = make_room(meshes[socket], moved, tol.mm)
            if ok:
                meshes[socket] = cut
                results[socket].joints_cut.append(plug)
            else:
                warnings.append(f"{body.SLOT_NAMES[socket]}: no room could be made for the "
                                f"{body.SLOT_NAMES[plug].lower()}, so that joint is as LDraw draws it")
    elif spec.joints:
        warnings.append(f"the clearance is {tol.value} ({tol.mm:g} mm), so the joints are left as LDraw draws them")
    step += 1

    # paint, stand up, write
    fils = [Filament(_name_of(h), h) for h in palette]
    blocks: list[tuple[str, int, MeshBlock]] = []
    for slot in body.PARTS:
        if slot not in meshes:
            continue
        if progress:
            progress(step, total, f"Painting the {body.SLOT_NAMES[slot].lower()}")
        step += 1
        mesh = meshes[slot]
        own = slot_of_hex[part_hex[slot]]
        painted: paint.Paint = {}
        r = built[pid_of[slot]]
        if r.paint_colors:          # a printed LDraw part: its own print, under any photo print you clicked
            painted = ldraw_paint(mesh, r.ldraw_id or r.pid, corner[slot], scale, builder.library, settings,
                                  palette, own)
        for key, pp in prints.items():
            region = body.REGIONS[key]
            offs = dict(region.parts)
            if slot not in offs:
                continue
            shift = corner[slot] / mm + np.array(offs[slot], dtype=float)
            painted = _merge(painted, paint_region(mesh, _to_ldu(mm, shift), region, pp,
                                                   [slot_of_hex[h] for h in palette], own))
        painted, merged = _fit_ams(own, painted, mesh, palette, settings)
        if merged:
            warnings.append(f"{body.SLOT_NAMES[slot]}: {merged}")
        used = sorted(paint.colors_used(painted))
        fp = results[slot]
        fp.painted_faces = len(painted)
        fp.print_colors = [_name_of(palette[s - 1]) for s in used]
        stood = mesh.copy()
        stood.apply_transform(standing(slot, mesh, painted)[0])
        stood.apply_translation(-stood.bounds[0])
        fp.dims_mm = [round(float(v), 2) for v in stood.extents]
        vol = float(stood.volume) if stood.is_watertight else float(abs(stood.volume))
        fp.grams = round(estimate.filament_g(vol, settings, float(stood.area)), 1)
        fp.minutes = round(estimate.minutes(vol, settings, float(stood.area), float(stood.extents[2])), 1)
        blocks.append((f"{body.SLOT_NAMES[slot]} ({fp.pid}) {label(scale)}", own, mesh_block(stood, painted or None)))
    for pid, h in extras:
        got = built.get(pid)
        if got is None or got.status != "ok" or not got.file:
            warnings.append(f"extra part {pid}: " + (f"{got.status} ({got.error})" if got else "not built"))
            continue
        r = got
        mesh = load_mesh(got.file).copy()
        own = slot_of_hex[h]
        painted = (ldraw_paint(mesh, r.ldraw_id or r.pid, np.array(r.corner_mm or [0, 0, 0], dtype=float), scale,
                               builder.library, settings, palette, own) if r.paint_colors else {})
        painted, merged = _fit_ams(own, painted, mesh, palette, settings)
        if merged:
            warnings.append(f"{r.name} ({pid}): {merged}")
        mesh.apply_transform(UPRIGHT)
        mesh.apply_translation(-mesh.bounds[0])
        blocks.append((f"{r.name} ({pid}) {label(scale)}", own, mesh_block(mesh, painted or None)))
        vol = float(abs(mesh.volume))
        results[f"extra:{pid}"] = FigPart(slot="extra", pid=pid, name=r.name, color=_name_of(h),
                                          dims_mm=[round(float(v), 2) for v in mesh.extents],
                                          painted_faces=len(painted),
                                          grams=round(estimate.filament_g(vol, settings, float(mesh.area)), 1),
                                          minutes=round(estimate.minutes(vol, settings, float(mesh.area), float(mesh.extents[2])), 1))

    for n, (m, raw) in enumerate(own_models):
        title = m.name.strip() or Path(m.file).stem
        if progress:
            progress(step, total, f"Placing {title}")
        step += 1
        h = color_hex(m.color)
        mesh = custom.in_ldraw(raw, scale)
        if m.on in meshes:        # is it where the figure's own part for that place is? (its origin goes there)
            moved = mesh.copy().apply_transform(custom.to_figure(m.on, place, mm))
            there = meshes[m.on].copy().apply_transform(to_figure(m.on))
            if not custom.near(moved, there, 4 * mm_per_ldu(scale)):
                warnings.append(f"{title}: it is nowhere near {custom.ON[m.on]}. Its origin (0, 0, 0) belongs at "
                                + ("the center of the top of the head, under the stud" if m.on == "head" else
                                   "the middle of the hand's grip") + ", with z up and the front toward -y")
        chosen = orient.choose(mesh, None, mm=mm_per_ldu(scale))
        stood = orient.oriented(mesh, chosen.rotation)
        own = slot_of_hex[h]
        blocks.append((f"{title} (your model) {label(scale)}", own, mesh_block(stood, None)))
        vol = float(abs(stood.volume))
        results[f"model:{title}:{n}"] = FigPart(
            slot="model", pid=title, name=Path(m.file).name, color=_name_of(h),
            dims_mm=[round(float(v), 2) for v in stood.extents],
            grams=round(estimate.filament_g(vol, settings, float(stood.area)), 1),
            minutes=round(estimate.minutes(vol, settings, float(stood.area), float(stood.extents[2])), 1))

    file_3mf = None
    if blocks:
        fn = f"{NAME.sub('-', spec.name).strip('-') or 'minifigure'}_{label(scale)}.3mf"
        about = {"Scale": label(scale), "Clearance": f"{tol.value} ({tol.mm:g} mm per wall)"}
        gap = max(PLATE_GAP_MM, settings.plate_gap_mm)     # the user's spacing, if roomier than the supports need
        with Plate(out / fn, f"{spec.name} {label(scale)}", fils, about, PRINT_SETTINGS, gap, settings.bed_mm) as plate:
            for (title, fil_slot, block), group in zip(blocks, plate_groups(blocks), strict=True):
                plate.add(block, title, fil_slot, group)
            if len(plate.slots_used) > settings.ams_slots:
                warnings.append(f"the figure uses {len(plate.slots_used)} filaments; with {settings.ams_slots} AMS "
                                "slots Bambu Studio will ask you to swap spools, or print it a color at a time")
        file_3mf = fn
    if progress:
        progress(total, total, "done")
    parts = list(results.values())
    totals = {"parts": float(sum(p.status == "ok" for p in parts)), "filaments": float(len(palette)),
              "filament_g": round(sum(p.grams for p in parts), 1),
              "hours": round(sum(p.minutes for p in parts) / 60.0, 1)}
    report = FigBuild(name=spec.name, out_dir=str(out), file_3mf=file_3mf, scale=scale, clearance=tol.value,
                      clearance_mm=tol.mm, filaments=[_name_of(h) for h in palette], parts=parts, previews=previews,
                      warnings=warnings, totals=totals)
    (out / "minifigure.json").write_text(spec.model_dump_json(indent=1), encoding="utf-8")
    (out / "manifest.json").write_text(json.dumps(report.model_dump(), indent=1), encoding="utf-8")
    return report
