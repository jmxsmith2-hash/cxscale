"""Your emblem, engraved into the top of every stud.

The emblem is an SVG of closed, filled shapes; a shape inside another becomes a hole in it (an "O", a ring).
Its colors are ignored. When the SVG has a ``viewBox``, that box is the stud's top: its center goes on the
stud's axis and its wider side spans the stud. Without one, the drawing is centered and fitted in a circle
``WIDTH_SHARE`` of the stud's radius. Either way nothing comes nearer the stud's side than ``1 - MAX_REACH``
of its radius, so the clearance on the side, and the clutch, are untouched.

It is engraved ``depth`` mm down from the stud's real top, which is found by casting rays at the solid
(the remesh can leave it up to a voxel from LDraw's). A stud gets it only when it is solid under the whole
emblem (an open stud, ``studa``, has a hole there) and has air above it. It goes on every scale from
``MIN_SCALE`` up (1x, so every stud, unless a higher start is set); below about 2x its lines are thinner than a
0.4 mm nozzle and print faintly.
"""

from __future__ import annotations

import hashlib
import io
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path

import numpy as np
import shapely
import trimesh
from shapely import affinity
from shapely.geometry import MultiPolygon, Polygon

from cxscale.library.geometry import subtract

DEPTH_MM = 0.6            # three 0.2 mm layers
WIDTH_SHARE = 0.7         # without a viewBox, the emblem fits in a circle this share of the stud's radius
MAX_REACH = 0.85          # nothing is engraved further out than this share of the stud's radius
MIN_SCALE = 1.0           # engraved on parts scaled at least this: every scale
SOLID_SHARE = 0.95        # share of the emblem's footprint that must be material (and must find the top)
AIR_MM = 1.0              # how far above the top the cutter reaches, and where the air above is checked
TOP_SLACK_LDU = 1.0       # the found top may be this far from LDraw's
GRID = 15                 # footprint samples across the emblem


class EmblemError(ValueError):
    """The SVG cannot be used as an emblem."""


def _view_box(data: bytes) -> tuple[float, float, float, float] | None:
    try:
        root = ET.fromstring(data)
        vals = [float(v) for v in root.attrib.get("viewBox", "").replace(",", " ").split()]
    except (ET.ParseError, ValueError):
        return None
    if len(vals) != 4 or vals[2] <= 0 or vals[3] <= 0:
        return None
    return vals[0], vals[1], vals[2], vals[3]


SHAPES = {"path", "rect", "circle", "ellipse", "polygon"}     # what can draw a filled area (line, polyline: no)


def _draws_nothing(data: bytes) -> bool:
    """True when the SVG plainly has no shape that could be filled: trimesh's own error for that case changes from
    version to version (an IndexError, then numpy's "need at least one array to concatenate")."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return False                       # not this function's to judge: trimesh says what's wrong with it
    return not any(e.tag.rsplit("}", 1)[-1] in SHAPES for e in root.iter())


def load_outline(path: Path | str) -> list[Polygon]:
    """The emblem's shapes in units of the stud's radius (1 = the stud's side), centered on its axis, the right way up."""
    try:
        data = Path(path).read_bytes()      # read here: trimesh leaves a file it opens locked on Windows
    except OSError as e:
        raise EmblemError(f"could not read {path}: {e}") from None
    if _draws_nothing(data):
        raise EmblemError(f"{path} has no closed, filled shapes (an outline of lines cannot be engraved)")
    try:
        drawing = trimesh.load_path(io.BytesIO(data), file_type="svg")
        polys = [p for p in getattr(drawing, "polygons_full", []) if p is not None and p.area > 0]
    except (IndexError, KeyError):         # trimesh's way of saying the drawing has nothing in it
        polys = []
    except ValueError as e:                # and newer trimesh's: numpy finding no segments to join
        if "concatenate" not in str(e):
            raise EmblemError(f"could not read {path} as an SVG: {e}") from None
        polys = []
    except Exception as e:  # noqa: BLE001 - trimesh raises plain exceptions for a bad or empty file
        raise EmblemError(f"could not read {path} as an SVG: {e or type(e).__name__}") from None
    if not polys:
        raise EmblemError(f"{path} has no closed, filled shapes (an outline of lines cannot be engraved)")
    whole = shapely.union_all(polys)
    box = _view_box(data)
    if box is not None:
        cx, cy = box[0] + box[2] / 2, box[1] + box[3] / 2
        scale = 2.0 / max(box[2], box[3])
    else:
        x0, y0, x1, y1 = whole.bounds
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        scale = WIDTH_SHARE / max(_reach(whole, cx, cy), 1e-12)
    reach = _reach(whole, cx, cy) * scale
    if reach <= 0:
        raise EmblemError(f"{path} has no size")
    scale *= min(1.0, MAX_REACH / reach)
    # SVG's y runs down: flip it, so the emblem reads the right way from above
    placed = affinity.scale(affinity.translate(whole, -cx, -cy), scale, -scale, origin=(0, 0))
    return [g for g in (placed.geoms if isinstance(placed, MultiPolygon) else [placed]) if g.area > 0]


def _reach(shape: Polygon | MultiPolygon, cx: float, cy: float) -> float:
    parts = shape.geoms if isinstance(shape, MultiPolygon) else [shape]
    pts = np.vstack([np.asarray(p.exterior.coords) for p in parts])
    return float(np.hypot(pts[:, 0] - cx, pts[:, 1] - cy).max())


def fingerprint(path: Path | str) -> str:
    """A short hash of the SVG: it goes in the cache path, so a new emblem rebuilds the parts. Line endings don't
    count: the same drawing saved on Windows (CRLF) is the same emblem, and keeps the parts already cut."""
    st = Path(path).stat()
    return _fingerprint(str(path), st.st_mtime_ns, st.st_size)


@lru_cache(maxsize=16)
def _fingerprint(path: str, mtime_ns: int, size: int) -> str:
    """Read and hashed once per version of the file: every cache lookup of every part asks for it."""
    return hashlib.sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:10]


def applies(scale: float, svg: str, min_scale: float = MIN_SCALE) -> bool:
    """Does a part at this scale get the emblem? When one is set, its file is there, and the scale is the minimum or more."""
    return bool(svg) and scale >= min_scale and Path(svg).is_file()


def _stud_frame(spec: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(the way the stud points out of the part, the emblem's x, its y). x follows the part's own x, so every
    stud on a part reads the same way; (x, y, out) are right-handed, so it reads unmirrored from above."""
    d = -np.asarray(spec["a"], float)
    d = d / np.linalg.norm(d)
    x = np.asarray(spec.get("x", [1.0, 0, 0]), float)
    x = x - d * (x @ d)
    if np.linalg.norm(x) < 1e-6:
        x = np.cross(d, np.array([1.0, 0, 0]) if abs(d[0]) < 0.9 else np.array([0, 1.0, 0]))
    x = x / np.linalg.norm(x)
    return d, x, np.cross(d, x)


def _samples(outline: list[Polygon], size: float) -> np.ndarray:
    """Points (2D, mm) spread over the emblem drawn at ``size`` mm per unit: a grid, plus one inside each shape."""
    whole = shapely.union_all([affinity.scale(p, size, size, origin=(0, 0)) for p in outline])
    x0, y0, x1, y1 = whole.bounds
    mx, my = np.meshgrid(np.linspace(x0, x1, GRID), np.linspace(y0, y1, GRID))
    gx, gy = mx.ravel(), my.ravel()
    inside = shapely.contains_xy(whole, gx, gy)
    parts = whole.geoms if isinstance(whole, MultiPolygon) else [whole]
    extra = np.array([[p.representative_point().x, p.representative_point().y] for p in parts])
    return np.vstack([np.column_stack([gx[inside], gy[inside]]), extra])


def stud_top(mesh: trimesh.Trimesh, spec: dict, mm: float, pts: np.ndarray) -> float | None:
    """How far along the stud's axis its real top is from LDraw's base (mm), or None when the emblem cannot go
    there: something sits on the stud, or the top is not found near LDraw's under most of the footprint ``pts``."""
    d, x, y = _stud_frame(spec)
    base = np.asarray(spec["c"], float) * mm
    nominal = float(spec["len"]) * mm
    starts = base + pts[:, :1] * x + pts[:, 1:] * y + d * (nominal + AIR_MM)
    if mesh.contains(starts).any():
        return None
    with np.errstate(divide="ignore", invalid="ignore"):     # sliver triangles from the remesh: harmless
        locs, rays, _ = mesh.ray.intersects_location(starts, np.tile(-d, (len(starts), 1)), multiple_hits=False)
    if len(rays) == 0:
        return None
    heights = (locs - base) @ d
    near = np.abs(heights - nominal) <= TOP_SLACK_LDU * mm
    if near.sum() < SOLID_SHARE * len(starts):
        return None                                   # a hollow (open) stud, or a top that is not flat
    return float(np.median(heights[near]))


def _cutters(outline: list[Polygon], size: float, base: np.ndarray, frame: tuple[np.ndarray, ...],
             top: float, depth: float) -> list[trimesh.Trimesh]:
    d, x, y = frame
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2] = x, y, d
    m[:3, 3] = base + d * (top - depth)
    out = []
    for p in outline:
        solid = trimesh.creation.extrude_polygon(affinity.scale(p, size, size, origin=(0, 0)), depth + AIR_MM)
        solid.apply_transform(m)
        out.append(solid)
    return out


def engrave_studs(mesh: trimesh.Trimesh, studs: list[dict], mm: float, outline: list[Polygon],
                  depth: float = DEPTH_MM) -> tuple[trimesh.Trimesh, int]:
    """Engrave ``outline`` (from ``load_outline``) into the top of each stud (specs in LDU, as stored; ``mm`` per LDU).

    Returns (mesh, how many studs got it). A stud that is open, covered or not where LDraw says stays plain;
    an open mesh, or a cut that fails, leaves the part as it was.
    """
    if not studs or not outline or depth <= 0 or not mesh.is_watertight:
        return mesh, 0
    tools: list[trimesh.Trimesh] = []
    count = 0
    for s in studs:
        size = float(s["r"]) * mm                     # outline units are the stud's radius
        pts = _samples(outline, size)
        top = stud_top(mesh, s, mm, pts)
        if top is None:
            continue
        frame = _stud_frame(s)
        d, x, y = frame
        base = np.asarray(s["c"], float) * mm
        under = base + pts[:, :1] * x + pts[:, 1:] * y + d * (top - depth / 2)
        if mesh.contains(under).mean() < SOLID_SHARE:
            continue
        tools += _cutters(outline, size, base, frame, top, depth)
        count += 1
    if not tools:
        return mesh, 0
    cut, ok = subtract(mesh, tools)
    return (cut, count) if ok else (mesh, 0)
