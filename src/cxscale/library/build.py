"""The part library: any LDraw part at any scale and clearance, built on demand and cached.

    LDraw .dat -> triangle soup (+ hole primitives) -> millimeters at the scale     [raw]
    -> a part LDraw already closes: its shells joined as they are (``closed_solid``)  [cache/solids]
       a part listed under ``winding``: filled by winding number (``winding``), then  [cache/solids]
       remeshed in Blender from that and snapped onto LDraw's surface
       any other part: Blender voxel remesh, a watertight solid                      [cache/solids]
       (debris and slits Blender leaves are mended in Python: ``mend_solid``)
    -> clearance (holes widened, studs and tubes eased), bbox corner to the origin   [cache/parts]
    -> above the emblem's minimum scale, your emblem engraved in each stud top       [cache/parts/...-e<hash>]
    -> a printed pattern's colors looked up for every face (``paint``)             [cache/parts, .paint.json]

The watertight step depends on the part only: the remesh voxel is a fixed share of an LDU (0.06 mm a scale step),
and the big-part voxel, the snap and the triangle cap all follow the part's size, so a part's solid is the same
shape at every scale. Each is made once, at whatever scale it is first needed, and scaled to any other (its meta
file says the scale it was made at). Changing the clearance or the scale re-cuts without running Blender again.
``PIPELINE`` goes in the cache path: bump it when the geometry changes and every cached part is rebuilt.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import numpy as np
import trimesh
from pydantic import BaseModel

from cxscale.core import memory
from cxscale.core import settings as settings_mod
from cxscale.core.eta import BuildClock, solid_mb
from cxscale.core.partid import PID, valid_pid  # noqa: F401  (still imported from here)
from cxscale.core.paths import DATA, cache_dir, home
from cxscale.core.scale import check_scale, label, mm_per_ldu
from cxscale.core.settings import Settings
from cxscale.core.tolerance import Tolerance, grip_tag, joint_mix, mix_tag
from cxscale.library import cutpool, emblem, fits, orient, paint, pins, remesh, smooth, variants, winding
from cxscale.library import voxel as voxel_rules
from cxscale.library.geometry import EXACT, fix_winding, hole_axes, load_mesh, save_exact, stl_longest, weld
from cxscale.library.ldraw import Library, part_candidates
from cxscale.library.notes import META, NEXT, SolidNote, VoxelNote, note_closed, seen_closed
from cxscale.library.solids import exact_solid, for_paint, is_closed_solid, mend_solid
from cxscale.library.voxel import (
    base_voxel,
    fine_voxel,
    finer,
    part_voxel,
    voxel_overrides,
)

CUT = 29          # the finished parts: bump it when the clearance step changes (29: a hole is narrowed only where it has a wall, not with a whole ring across what opens into it, and an axle hole's mouths are beveled along the cross, not round; 28: a small wheel's pin thinned by a number of its own up to its snap lip; 27: a plate's inside walls eased from its own underside when a clip hangs below it, and each place once; 26: a Technic beam's upright pin holes no longer cut lopsided at their mouths by the inside walls' easing; 25: a jumper's inside walls eased where the studs below go, half a pitch from its own stud; 24: the hole inside every tube widened, by a number of its own; 23: the inside walls take the tubes' number unless given their own; 22: the bore of a tube a stud goes into, under a round 1 x 1 or a jumper's middle, widened by the tubes' share; 21: a clearance of their own for the studs apart from the tubes, for gear teeth, the inside walls, thin bars, the holes bars go in and a hand's grip (the last two cut by default), and studs and tubes no longer counted as uncut when the union after them comes back smaller by rounding alone; 20: Technic pins get a printable lip, a smaller collar and a fillet, holes beveled mouths, a pointed top when printed on their side and notched axle corners; 19: the arms and hands made afresh; 18: minifigure arms and hands without flats; 16: axle holes drawn with a reduced, semi-reduced, two-toothed or rounded rim (axl2hole, axl3hol8 ...) are cut; 15: ball seats for 41668, 39370, 30396, 47325 and 47326, a cached solid Blender left open is mended again when cut, and tubes the remesh lost are put back (``fits.restore_tubes``); 14: cutters within 0.001 mm of round; 13: large studs and tubes, half tubes, the ball seat of 32475; 12: sloped tubes (stud4s, stud4s2) are eased along their slant; 11: the steering rack 2790a, whose teeth are rings; 10: the webs of filleted tubes are left alone; 9: the post under 1 x N bricks and plates; 8: no-area slivers kept in closed solids; 7: kept exactly beside the STL; 6: racks, worms and the 12 tooth bevel; gear flanks move whole, the part's corner is kept, a big part's own voxel is used, 3: printed patterns, 2: sizes made exact, press fits); solids are kept
PIPELINE = 17    # 17: a flat rim round several others of its piece gets a face with those holes (``cap_flat_holes``); 16: a tube open against a curved ceiling gets a strip from rim to rim (``cap_curved_rings``), and a flip that would make a side some face already has is not made; 15: a flat patch holding a sliver the flips can't take away is triangulated afresh (``_refilled``), and a closed part decimated in Blender is refined back onto its own surface; 14: a flat hole whose rim runs clockwise around its plane is capped (it was left open when not convex); 13: a tube open against a folded ceiling (under a slope) gets a ring flat on each side of the fold (``cap_folded_rings``); 12: holes whose rim is not flat filled with the least surface over them, when that is one or two flat pieces (``cap_bent_holes``); 11: faces drawn over each other in one plane resolved (``overlaps``), and a part tried without the seam slivers when it is not closed with them; 10: cracks between primitives stitched (``stitch_cracks``) and holes that touch at a corner told apart, so 47 more of 404 parts are exact, and Blender on one thread, so a part comes out the same each time; 9: a tube open against a ceiling gets a ring (``cap_flat_holes``), so bricks with tubes are exact; 8: solids refined onto LDraw's surface to 0.002 mm at 2x (bl_remesh ``crease`` and ``refine``), and curves rounded to 0.002 LDU; 7: printed faces on a round surface are wrapped onto it, so a printed head is as round as a plain one; 6: a part LDraw already closes skips the voxel remesh (``closed_solid``), and rounded tori and hand-drawn curves (library/rounding.py); 5: true round curves and the remesh snapped onto LDraw's surface (4: the stored fits include sockets and clips, 3: gear teeth, 2: studs and tubes)
REMESHED = 2    # Blender's step, noted on each solid it makes (``SolidNote.made``) without making the cache again: 2: a big part left cracked or unsnapped is made again at twice the voxels across (``remesh.retry_voxel``); 1: big parts keep the snap and the refine (2026-12-06). ``PartBuilder.stale`` finds the big solids made before it
STAND = ".stand.json"   # beside a cut part that was stood to be cut (``_stand``): how it stands, as the plates use it
DRAFT_SAG_LDU = 0.02   # a draft part's curves sit within this of round (``rounding.SAG_LDU`` before pipeline 8)
WINDING_VOXELS = 2     # a winding solid's lattice step, in remesh voxels: one gave 47325 4.9 M faces (two: 1.2 M, 3 s)
HD_TRIANGLES = 4       # a hires part keeps up to this many times ``max_triangles``
PAINT_SLACK_MM = 0.1   # a pattern is looked for this far from the surface, on top of two voxels of remesh error

log = logging.getLogger(__name__)

Progress = Callable[[int, int, str], None]
Remesher = Callable[[Path, Path, float, int], None]
Joints = dict[str, float] | None      # some parts with a clearance of their own, in mm a wall (core.tolerance.JOINTS)


class BuildPaused(Exception):
    """A build stopped at a safe point because it was asked to (``stop``): what it finished is kept in the cache, and
    building it again carries on from there."""


class PartResult(BaseModel):
    pid: str
    name: str = ""
    status: str = "ok"            # ok | missing | failed
    ldraw_id: str | None = None   # the LDraw part used, when it isn't the id asked for (43722b -> 43722)
    file: str | None = None       # the STL in the cache
    dims_mm: list[float] | None = None
    corner_mm: list[float] | None = None   # where the part's low corner was in LDraw's frame (mm) before it moved to the origin
    tris: int = 0
    volume_mm3: float = 0.0
    area_mm2: float = 0.0         # its surface, for the filament estimate (0: built before it was kept)
    holes_cleared: int = 0
    studs_eased: int = 0
    tubes_eased: int = 0
    teeth_eased: int = 0
    sockets_eased: int = 0
    clips_eased: int = 0
    barholes_eased: int = 0     # holes a bar goes in (a hollow stud's), widened
    grips_eased: int = 0        # a hand's grip, widened
    bars_eased: int = 0         # thin bars made thinner (or thicker)
    wheelpins_eased: int = 0    # small wheels' pins made thinner up to their snap lip
    walls_eased: int = 0        # places under a brick where a stud's walls were moved back
    tubeholes_eased: int = 0    # the holes inside tubes (and antistuds) a stud goes into, widened
    studs_engraved: int = 0       # studs given your emblem (core/settings.py ``emblem_svg``)
    pins_shaped: int = 0          # Technic pin ends given a printable lip, collar and fillet (``library.pins``)
    mouths_eased: int = 0         # hole mouths beveled (``fits.ease_holes``) ...
    roofs: int = 0                # ... round holes on their side given a pointed top
    reliefs: int = 0              # ... and axle holes their corners notched
    lying: bool = False           # a loose pin or axle pin laid on its side, on a flat cut along it
    pin_grip_mm: float | None = None   # how far its pins' lips stand proud of a hole (None: it has no pins)
    watertight: bool = False
    tubes_restored: int = 0       # tubes the remesh lost, or drawn short of the ceiling, that the cut put back or joined (``fits.restore_tubes``)
    solid: str = ""               # how the watertight solid was made: exact (LDraw's own, closed), decimated, winding or voxel
    solid_scale: float | None = None   # the scale that solid was made at (``_cached`` asks it above 3x)
    paint_colors: list[int] = []  # the LDraw color codes of its printed pattern, when it has one
    cached: bool = False
    error: str | None = None


def part_paint(result: PartResult) -> tuple[list[int], paint.Paint] | None:
    """A finished part's printed pattern: the LDraw color codes, and for each painted face (by its number in
    the STL) the place in that list, from 1, of its color, or its tree. None when the part has no pattern."""
    if not result.paint_colors or not result.file:
        return None
    try:
        stored = json.loads(Path(result.file).with_suffix(".paint.json").read_text(encoding="utf-8"))
        return [int(c) for c in stored["colors"]], {int(i): t for i, t in stored["faces"].items()}
    except (OSError, ValueError, KeyError):
        return None


def winding_overrides() -> dict[str, dict]:
    """The parts whose solid is made by winding number (``winding``) rather than by Blender's remesh: ``winding``
    in fit_overrides.json, the built-in one and yours. {ldraw id: {"why": ...}}"""
    merged: dict[str, dict] = {}
    for path in (DATA / "fit_overrides.json", home() / "fit_overrides.json"):
        try:
            merged.update(json.loads(Path(path).read_text(encoding="utf-8")).get("winding", {}))
        except (OSError, ValueError, AttributeError):
            continue
    return merged


def _blender_remesher(settings: Settings) -> Remesher:
    def run(src: Path, dst: Path, voxel_mm: float, max_tris: int, workers: int | None = None) -> None:
        exe = settings_mod.blender_path(settings)
        if exe is None:
            raise remesh.RemeshError("Blender was not found: set it in settings.json or the BLENDER variable")
        remesh.remesh_folder(exe, src, dst, voxel_mm, max_tris, workers=workers)
    run.per_group = True        # type: ignore[attr-defined]  # a group of a stream is one Blender's (``_stream``)
    return run


def _size(path: Path | None) -> int:
    """A file's size, 0 when there is none: how big a part is, to start the slowest first."""
    try:
        return path.stat().st_size if path is not None else 0
    except OSError:
        return 0


def write_remesh_options(folder: Path, staged: dict[str, dict], settings: Settings, scale: float = 2.0) -> None:
    """``voxels.json`` and ``remesh.json`` for Blender, for the parts ``staged`` (``PartBuilder._stage``) in ``folder``:
    a part's own voxel, the gears, racks and worms remeshed without adaptivity, and the closed parts it only has to
    decimate (``exact/``), and the parts to remesh from their winding solid there (``winding``)."""
    voxels = {f"{pid}.stl": info["voxel"] for pid, info in staged.items() if info["voxel"] is not None}
    (folder / "voxels.json").write_text(json.dumps(voxels), encoding="utf-8")
    coarse = {f"{pid}.stl": info["coarse"] for pid, info in staged.items() if info.get("coarse")}
    if coarse:          # above 3x: the voxel each part used to get, which Blender falls back to (bl_remesh.py)
        (folder / "coarse.json").write_text(json.dumps(coarse), encoding="utf-8")
    retry = {f"{pid}.stl": info["retry"] for pid, info in staged.items() if info.get("retry")}
    if retry:           # big parts: the finer voxel to make one again at when it comes out cracked or unsnapped
        (folder / "finer.json").write_text(json.dumps(retry), encoding="utf-8")
    options: dict = {"adaptivity": settings.remesh_adaptivity,
                     "exact": [f"{pid}.stl" for pid, info in staged.items() if info["geared"]],
                     "snap": settings.remesh_snap_voxels}
    if settings.remesh_refine_mm_per_scale > 0 and not settings.draft:
        options["refine"] = settings.remesh_refine_mm_per_scale * scale
    decimate = [f"{pid}.stl" for pid, info in staged.items() if info["decimate"]]
    if decimate:
        options["decimate"] = decimate
    wound = [f"{pid}.stl" for pid, info in staged.items() if info.get("winding")]
    if wound:
        options["winding"] = wound
    (folder / "remesh.json").write_text(json.dumps(options), encoding="utf-8")


@contextmanager
def _whole(path: Path) -> Iterator[Path]:
    """A file beside ``path`` to write, put in its place when done: a build cut off while writing it (the pre-build,
    when a set's build is asked for) leaves no half file, which would count as a part's solid from then on."""
    part = path.with_name(path.name + ".part")
    try:
        yield part
        os.replace(part, path)
    finally:
        part.unlink(missing_ok=True)


# what follows a part's id in the names of its files: .stl, .meta.json, .smooth2.npz, .block.z ...
_OWN_FILE = re.compile(r"^(\.[a-z]+[0-9]?){1,3}$")


class PartBuilder:
    def __init__(self, settings: Settings | None = None, library: Library | None = None,
                 remesher: Remesher | None = None, overrides: dict | None = None, hires: bool = False,
                 closed: bool = True):
        """With ``hires`` parts are built from LDraw's 48 sided primitives and kept with up to ``HD_TRIANGLES`` times
        the usual triangles, in a cache of their own (the minifigure builder uses it: curves stay round when scaled up).
        With ``closed`` off every part is voxel-remeshed, even one LDraw already closes (``closed_solid``)."""
        self.settings = settings or settings_mod.load()
        self.hires = hires
        self.draft = self.settings.draft and not hires     # the settings' draft parts (a hires build is never one)
        sag = DRAFT_SAG_LDU if self.draft else None
        if library is None:
            root = settings_mod.ldraw_dir(self.settings)
            library = Library(root, hires=hires, sag_ldu=sag) if root else None
        elif getattr(library, "hires", False) != hires or getattr(library, "sag_ldu", None) != sag:
            library = Library(library.root, hires=hires, sag_ldu=sag)
        self.library = library
        self._flat_library: Library | None = None
        self.remesher = remesher or _blender_remesher(self.settings)
        self.overrides = overrides or fits.load_overrides()
        if "voxels" not in self.overrides:       # fits.load_overrides keeps only the keys the fits use
            self.overrides = {**self.overrides, "voxels": voxel_overrides()}
        if "winding" not in self.overrides:
            self.overrides = {**self.overrides, "winding": winding_overrides()}
        self.closed = closed
        self.timings: dict[str, float] = {}     # seconds the last build took making solids and cutting parts
        self._drop_old_winding()

    def _drop_old_winding(self) -> None:
        """A part listed under ``winding`` whose cached solid was made another way (before it was listed) is
        dropped, with its finished parts, so the next build makes it again. One it was tried for is kept, even
        when it failed (its meta says ``"winding_tried"``)."""
        wt = self.watertight_dir()
        for pid in self.overrides.get("winding", {}):
            note = SolidNote.read(wt, pid)
            if not (wt / f"{pid}.stl").is_file() or note.solid == "winding" or note.winding_tried:
                continue
            try:
                for f in [wt / f"{pid}.stl", wt / f"{pid}{EXACT}", wt / f"{pid}.meta.json",
                          *wt.parent.glob(f"parts/*/*/{pid}.*")]:
                    f.unlink(missing_ok=True)
            except OSError as e:
                log.warning("%s: its old solid could not be dropped (%s)", pid, e)

    # -- cache paths -------------------------------------------------------------------------------
    def watertight_dir(self) -> Path:
        """Every part's solid, for every scale (``solid_scale`` says the scale each was made at)."""
        return cache_dir() / f"v{PIPELINE}" / ("solids-hd" if self.hires else "solids-draft" if self.draft else "solids")

    def _old_solids(self) -> list[tuple[float, Path]]:
        """Where solids were kept one folder a scale (before they were shared by every scale): (scale, folder)."""
        root = cache_dir() / f"v{PIPELINE}" / ("watertight-hd" if self.hires else "watertight")
        out = []
        for d in sorted(root.glob("*x")) if root.is_dir() else []:
            try:
                out.append((check_scale(float(d.name[:-1])), d))
            except ValueError:
                continue
        return out

    def _adopt_old(self, pid: str) -> bool:
        """A part's solid from the old per-scale folders, moved to the shared one with the scale it was made at."""
        if self.draft:              # the old folders hold full-precision solids only
            return False
        wt = self.watertight_dir()
        for sc, d in self._old_solids():
            if (d / f"{pid}.stl").is_file():
                wt.mkdir(parents=True, exist_ok=True)
                for suffix in (".stl", EXACT, ".holes.json"):
                    if (d / f"{pid}{suffix}").is_file():
                        shutil.copyfile(d / f"{pid}{suffix}", wt / f"{pid}{suffix}")
                note = SolidNote.read(d, pid)
                note.scale = sc
                note.write(wt, pid)
                return True
        return False

    def _adopt_shape(self, pid: str) -> bool:
        """A part with the shape of another (one with a model's stickers on it: the part they're stuck to) takes that
        part's solid when it has one, rather than being remeshed again; split for its paint like any printed part."""
        if self.library is None:
            return False
        shape = self.library.shape_of(pid)
        wt = self.watertight_dir()
        if shape == pid or not (wt / f"{shape}.stl").is_file():
            return False
        for f in wt.glob(f"{shape}.*"):
            shutil.copyfile(f, wt / (pid + f.name[len(shape):]))
        real = self.library.resolve_part(pid) or pid           # its own LDraw file: the stickers are painted from it
        note = SolidNote.read(wt, pid)
        note.ldraw_id = real
        note.write(wt, pid)
        if self.library.load_painted(real) is not None:        # split fine for the paint, as one made so would be
            solid = load_mesh(wt / f"{pid}.stl")
            fine = for_paint(solid, self._max_tris())
            if fine is not solid:
                save_exact(fine, wt / f"{pid}.stl")
                fine.export(wt / f"{pid}.stl")
        return True

    def _adopt_plain(self, pid: str) -> bool:
        """A printed part with its plain part's shape (``variants.same_shape``) takes that part's solid when it has
        one, split for its own paint. Only the pre-build asks for this, and only for a part that would go to Blender:
        one LDraw closes keeps its own solid, whose faces end where the pattern's colors do (the print is a little
        sharper so: 0.1% of it off at 3.24x, not 1%; a remeshed one has lost those edges)."""
        plain = variants.plain_id(pid)
        if plain is None or self.library is None:
            return False
        wt = self.watertight_dir()
        note = SolidNote.read(wt, plain)
        if not (wt / f"{plain}.stl").is_file() or not note.scale:
            return False
        real = self.library.resolve_part(pid)
        own = self.library.load_part(real) if real else None
        its = self.library.load_part(plain)
        if real is None or real == plain or own is None or its is None or not variants.same_shape(own, its):
            return False
        # the solid is put there last: a part has one only when the rest of it is there
        self._store_fits(pid, own[1])
        note.ldraw_id, note.plain = real, plain
        note.write(wt, pid)
        (wt / f"{pid}{EXACT}").unlink(missing_ok=True)
        solid = load_mesh(wt / f"{plain}.stl")
        fine = for_paint(solid, self._max_tris()) if self.library.load_painted(real) is not None else solid
        if fine is not solid:
            save_exact(fine, wt / f"{pid}.stl")
        elif (wt / f"{plain}{EXACT}").is_file():
            shutil.copyfile(wt / f"{plain}{EXACT}", wt / f"{pid}{EXACT}")
        with _whole(wt / f"{pid}.stl") as part:
            if fine is not solid:
                fine.export(part, file_type="stl")
            else:
                shutil.copyfile(wt / f"{plain}.stl", part)
        return True

    @staticmethod
    def _write_json(path: Path, what: dict | list) -> None:
        with _whole(path) as part:
            part.write_text(json.dumps(what), encoding="utf-8")

    def fine_enough(self, pid: str, scale: float, note: SolidNote | None = None) -> bool:
        """Does the part's solid serve ``scale`` about as well as one made there? One that is LDraw's own surface
        (exact, or decimated only) always does. One remeshed in Blender at a smaller scale is stretched, voxel and
        all, and is made again when that voxel would be more than ``REMAKE`` times the one used at ``scale``: above
        3x the voxel stays finer than it was (``finer``), so a part first built at 3x is made again at 4x and up.
        A part with a voxel of its own (``_voxel``) is never made again, nor one held back by its surface
        (``fine_voxel``) that would come out no finer. ``note``: the part's note, when already read."""
        if note is None:
            note = SolidNote.read(self.watertight_dir(), pid)
        if note.solid != "voxel":
            return True
        real = note.ldraw_id or pid
        if self._own_voxel(real):
            return True         # its own voxel, in LDU: made again, it would be the same shape
        if scale <= note.finer_tried * voxel_rules.REMAKE:
            return True         # made again for about this scale, it came out no closer to LDraw (``_finer_wins``)
        k = scale / (note.scale or scale)
        vox = note.voxel
        if vox is not None:     # the part's own voxel, and its size then
            would = self._voxel(real, vox.longest_mm * k, scale, vox.area_mm2 * k * k, vox.geared)
            # (one Blender made at the old voxel after all, ``fine_mm`` being worse, counts as made at the finer)
            return (vox.fine_mm if vox.fine_mm is not None else vox.mm) * k <= voxel_rules.REMAKE * would + 1e-9
        # a note from before: the usual voxel then, against the usual one now
        return self.settings.voxel_mm_per_scale * scale <= voxel_rules.REMAKE * base_voxel(self.settings, scale) + 1e-9

    def solid_scale(self, pid: str) -> float | None:
        """The scale a part's solid was made at (None: there is none yet)."""
        wt = self.watertight_dir()
        if not (wt / f"{pid}.stl").is_file():
            return None
        return SolidNote.read(wt, pid).scale or 1.0

    def forget(self, pid: str) -> int:
        """Drop a part's solid, its notes and its finished parts at every scale and clearance, so that the next
        build makes it again from LDraw (``cxscale part ID --again``). Returns how many files went."""
        wt = self.watertight_dir()
        gone = 0
        for f in [*wt.glob(f"{pid}.*"), *wt.parent.glob(f"parts/*/*/{pid}.*")]:
            if not _OWN_FILE.match(f.name[len(pid):]):
                continue        # another part's, whose id is this one, a dot and more (3001 and 3001.1)
            try:
                f.unlink()
                gone += 1
            except FileNotFoundError:
                pass
        return gone

    def stale(self, progress: Callable[[int, int], None] | None = None) -> list[tuple[str, float]]:
        """The big parts whose solid Blender made before its step was last improved (``REMESHED``): (part, the
        scale it was made at), biggest first. Made again (``forget``, then a build) they come out closer to
        LDraw's surface. A part is big when its longest side took it past ``max_voxels_across`` voxels, so it
        was remeshed with a coarser voxel than the usual; a note from before voxels were noted gives no size, and
        the solid's own box is read then."""
        wt = self.watertight_dir()
        notes = sorted(wt.glob(f"*{META}"))
        out: list[tuple[float, str, float]] = []
        for i, f in enumerate(notes):
            if progress is not None and i % 500 == 0:
                progress(i, len(notes))
            pid = f.name[: -len(META)]
            note = SolidNote.read(wt, pid)
            if note.solid not in ("voxel", "winding") or note.made >= REMESHED or note.plain is not None:
                continue
            scale = note.scale or 1.0
            usual = base_voxel(self.settings, scale)
            if note.voxel is not None:
                longest, vox = note.voxel.longest_mm, note.voxel.mm
            else:               # from before voxels were noted: the usual voxel then, up to max_voxels_across
                noted = (note.model_extra or {}).get("longest_mm")
                if isinstance(noted, (int, float)):
                    longest = float(noted)
                else:
                    try:        # read from the solid once (slow: it is the whole file), and noted for next time
                        longest = stl_longest(wt / f"{pid}.stl")
                    except (OSError, ValueError):
                        continue
                    if note.model_extra is not None:        # (an extra field: SolidNote allows them)
                        note.model_extra["longest_mm"] = round(longest, 3)
                    note.write(wt, pid)
                usual = self.settings.voxel_mm_per_scale * scale
                vox = part_voxel(longest, usual, self.settings.max_voxels_across)
            if vox > 1.01 * usual:
                out.append((longest / scale, pid, scale))
        if progress is not None:
            progress(len(notes), len(notes))
        return [(pid, scale) for _, pid, scale in sorted(out, reverse=True)]

    def _emblem(self, scale: float) -> str:
        """The emblem SVG a part at this scale is engraved with, or ``""`` for plain studs."""
        s = self.settings
        return s.emblem_svg if emblem.applies(scale, s.emblem_svg, s.emblem_min_scale) else ""

    def part_dir(self, scale: float, tol: Tolerance, joints: Joints = None) -> Path:
        """Where finished parts are kept: by scale, clearance and the joints that have a clearance of their own."""
        name = (f"{tol.mm:g}mm{mix_tag(tol, joints)}-c{CUT}{grip_tag(self.settings.pin_grip(scale))}"
                + ("-hd" if self.hires else "-draft" if self.draft else ""))
        svg = self._emblem(scale)
        if svg:    # each emblem (and depth) has its own folder, so a new one rebuilds and the plain parts are kept
            name += f"-e{emblem.fingerprint(svg)}-{self.settings.emblem_depth_mm:g}"
        return cache_dir() / f"v{PIPELINE}" / "parts" / label(scale) / name

    # -- public ------------------------------------------------------------------------------------
    def build(self, pids: list[str], scale: float, tol: Tolerance, progress: Progress | None = None,
              joints: Joints = None, clock: BuildClock | None = None,
              stop: Callable[[], bool] | None = None) -> list[PartResult]:
        """One result per id, in order. Parts already in the cache are returned as they are. ``joints`` gives some
        joints a clearance of their own (``{"pin": 0.15}``, mm a wall, core.tolerance.JOINTS); the rest get ``tol``.
        ``clock`` (``core.eta``) is told the solids there are, those made, and the parts cut, for the time left.
        When ``stop`` says so, nothing new is started, what is under way is finished and kept, and ``BuildPaused``
        is raised."""
        scale = check_scale(scale)
        started = time.perf_counter()
        results: dict[str, PartResult] = {}
        todo: list[str] = []
        for pid in dict.fromkeys(pids):
            if not valid_pid(pid):
                results[pid] = PartResult(pid=pid, status="failed", error="not a valid part id")
                continue
            hit = self._cached(pid, scale, tol, joints)
            if hit:
                results[pid] = hit
                if clock:
                    clock.cached(pid, solid_mb(hit.file))
            else:
                todo.append(pid)
        total = len(results) + len(todo)
        done = len(results)
        if progress:
            progress(done, total, "cache checked")

        n = cutpool.workers(len(todo))
        if n == 1:
            wt = self.watertight_dir()
            if clock:       # (a solid made for a smaller scale may be made again finer: ``fine_enough``)
                ready = {p: solid_mb(wt / f"{p}.stl") for p in todo
                         if (wt / f"{p}.stl").is_file() and self.fine_enough(p, scale)}
                clock.solids(ready, len(todo) - len(ready),
                             again=sum(1 for p in todo if p not in ready and (wt / f"{p}.stl").is_file()))
            self._ensure_watertight(todo, scale, results)
            if clock:
                clock.solids({p: solid_mb(wt / f"{p}.stl") for p in todo if p not in results}, 0)
            solids = time.perf_counter()
            for pid in todo:
                if stop is not None and stop():
                    break
                if pid in results:       # missing or failed while staging
                    continue
                results[pid] = self._cut(pid, scale, tol, joints)
                done += 1
                if clock:
                    clock.cut(pid)
                if progress:
                    progress(done, total, pid)
        else:
            solids = self._stream(todo, scale, tol, joints, results, n, progress, done, total, clock=clock, stop=stop)
        self.timings = {"solids": round(solids - started, 2), "cut": round(time.perf_counter() - solids, 2)}
        if stop is not None and stop():
            raise BuildPaused(f"{sum(p in results for p in todo)} of {len(todo)} new parts done")
        return [results[p] for p in dict.fromkeys(pids)]

    def _stream(self, todo: list[str], scale: float, tol: Tolerance, joints: Joints, results: dict[str, PartResult],
                n: int, progress: Progress | None, done: int, total: int, cut: bool = True,
                clock: BuildClock | None = None, stop: Callable[[], bool] | None = None) -> float:
        """Make and cut ``todo`` as a stream, on ``n`` worker processes (``cutpool``) and a few Blenders at once:

        - a part whose solid is cached is cut at once;
        - the rest are staged in the workers (``_stage``), biggest LDraw file first; one LDraw closes is cut at once;
        - the staged parts go to Blender, biggest first, as each Blender comes free, in groups that shrink to one
          part as the work runs out (``feed``), so one slow part holds up only its own group and no Blender waits
          on another's queue;
        - as each group comes back, its parts are finished (``_finish``) and cut in the workers.

        Without ``cut`` only the solids are made (``make_solids``). Returns when the last solid was made, for the
        timings. If a worker dies, what is left is done here, one part after another.

        When ``stop`` says so, the work not yet started is dropped (to be done next time) and nothing new is started;
        what is under way, Blender's included, is finished and kept."""
        from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
        from concurrent.futures.process import BrokenProcessPool

        wt = self.watertight_dir()
        wt.mkdir(parents=True, exist_ok=True)
        ready = [p for p in todo if (self.has_solid(p) or self._adopt_old(p)) and self.fine_enough(p, scale)]
        need = [p for p in todo if p not in ready]
        if clock:
            clock.solids({p: solid_mb(wt / f"{p}.stl") for p in ready}, len(need),
                         again=sum(1 for p in need if self.has_solid(p)))
        solids_at = time.perf_counter()
        if need and self.library is None:
            for p in need:
                results[p] = PartResult(pid=p, status="failed", error="LDraw library not found")
                if clock:
                    clock.no_solid(p)
            need = []
        ready.sort(key=lambda p: _size(wt / f"{p}.stl"), reverse=True)          # the slowest first
        assert self.library is not None or not need
        need.sort(key=lambda p: _size(self.library.part_path(p) if self.library else None), reverse=True)
        voxel_mm = base_voxel(self.settings, scale)
        max_tris = self._max_tris()
        blenders = remesh.workers_for(len(need))
        per_group = {"workers": 1} if getattr(self.remesher, "per_group", False) else {}
        kind: dict = {}            # future -> ("cut" | "stage" | "blender" | "finish", what)
        group_dir: dict = {}       # a Blender's future -> the folder of its parts
        staged: list[tuple[str, dict]] = []
        free = memory.available_gb()
        room = None if free is None else max(0.0, free - remesh.RESERVE_GB)   # for Blenders (None: not known)
        stages_left = len(need)
        groups = 0
        stopping = False

        with tempfile.TemporaryDirectory(prefix="cxscale-") as tmp, ThreadPoolExecutor(max(1, blenders)) as bl, \
                cutpool.held():
            raw, out = Path(tmp, "raw"), Path(tmp, "out")
            raw.mkdir()
            out.mkdir()
            try:
                executor = cutpool.pool(self, n)

                def to_cut(pid: str) -> None:
                    if cut:
                        kind[cutpool.submit(executor, pid, scale, tol, joints)] = ("cut", pid)
                    else:
                        results[pid] = PartResult(pid=pid, status="ok")

                def blend(batch: list[tuple[str, dict]]) -> None:
                    nonlocal groups
                    d = raw / f"_group{groups}"
                    groups += 1
                    d.mkdir()
                    for pid, _ in batch:
                        (raw / f"{pid}.stl").replace(d / f"{pid}.stl")
                        for sub in ("flat", "exact"):
                            extra = raw / sub / f"{pid}.stl"
                            if extra.is_file():
                                (d / sub).mkdir(exist_ok=True)
                                extra.replace(d / sub / f"{pid}.stl")
                    write_remesh_options(d, dict(batch), self.settings, scale)
                    fut = bl.submit(self.remesher, d, out, voxel_mm, max_tris, **per_group)
                    kind[fut], group_dir[fut] = ("blender", batch), d

                def gb(batch: list[tuple[str, dict]]) -> float:
                    """The most memory a group's Blender takes: its parts are remeshed one after another."""
                    return max(max(remesh.peak_gb(info.get("area", 0.0), info["voxel"] or voxel_mm, info["geared"]),
                                   remesh.peak_gb(info.get("area", 0.0), info["retry"], True) if info.get("retry")
                                   else 0.0)
                               for _, info in batch)

                def feed() -> None:
                    """Each free Blender gets the biggest staged parts, as many as ``remesh.group_size`` says for the
                    parts not yet in Blender: groups shrink to one part at a time as the work runs out, so no
                    Blender is left with a queue of parts while the others have none. Another Blender starts only
                    while the memory the running ones may take (``remesh.peak_gb``) leaves room for its parts, else
                    a smaller part that fits goes first; one always runs. A part to be tried alone (``"alone"``,
                    after its group's Blender failed) goes in a group of its own."""
                    nonlocal staged
                    while not stopping and staged:
                        running = [b for k, b in kind.values() if k == "blender"]
                        if len(running) >= blenders:
                            return
                        staged.sort(key=lambda item: item[1].get("size", 0), reverse=True)
                        n = remesh.group_size(len(staged) + stages_left, blenders)
                        batch = [staged[0]] if staged[0][1].get("alone") else \
                            [x for x in staged[:n] if not x[1].get("alone")]
                        if room is not None and running:
                            in_use = sum(gb(b) for b in running)
                            if in_use + gb(batch) > room:
                                fits = [x for x in staged if in_use + gb([x]) <= room]
                                if not fits:
                                    return          # wait for a Blender to finish
                                batch = fits[:1]
                        blend(batch)
                        taken = {pid for pid, _ in batch}
                        staged = [x for x in staged if x[0] not in taken]

                for pid in ready:
                    to_cut(pid)
                for pid in need:
                    kind[cutpool.stage(executor, pid, scale, raw)] = ("stage", pid)
                while kind:
                    if stop is not None and not stopping and stop():
                        stopping = True         # drop what hasn't started; what has, finishes and is kept
                        staged = []
                        # (never a part's finish: Blender has made it, and its solid is kept for the next build)
                        for fut in [f for f, (what, _) in kind.items() if what != "finish" and f.cancel()]:
                            kind.pop(fut)
                        if not kind:
                            break
                    finished, _ = wait(list(kind), return_when=FIRST_COMPLETED, timeout=1.0 if stop is not None else None)
                    for fut in finished:
                        what, item = kind.pop(fut)
                        if what == "stage":
                            stages_left -= 1
                            try:
                                info = fut.result()
                            except BrokenProcessPool:
                                raise
                            except Exception as e:  # noqa: BLE001 - one part's trouble is that part's failure
                                results[item] = PartResult(pid=item, status="failed", error=f"{type(e).__name__}: {e}")
                                info = {"status": "failed"}
                            if info["status"] == "missing":
                                results[item] = PartResult(pid=item, status="missing", error=info["error"])
                            elif info["status"] == "exact":
                                if clock:
                                    clock.solid_made(item, solid_mb(wt / f"{item}.stl"))
                                if not stopping:
                                    to_cut(item)
                            elif info["status"] == "staged" and not stopping:
                                staged.append((item, info))
                            if clock and info["status"] not in ("exact", "staged"):
                                clock.no_solid(item)
                            feed()
                            if stages_left == 0 and not any(k == "blender" for k, _ in kind.values()):
                                solids_at = time.perf_counter()      # every part LDraw closes: no Blender
                        elif what == "blender":
                            d = group_dir.pop(fut)
                            try:
                                fut.result()
                                error = None
                            except remesh.RemeshError as e:
                                error = str(e)
                            if error is not None and len(item) > 1 and not stopping:
                                # one part may have brought its Blender down (or used up the memory): rather than
                                # fail them all, each part of the group goes again in a Blender of its own
                                for pid, info in item:
                                    (d / f"{pid}.stl").replace(raw / f"{pid}.stl")
                                    for sub in ("flat", "exact"):
                                        if (d / sub / f"{pid}.stl").is_file():
                                            (raw / sub).mkdir(exist_ok=True)
                                            (d / sub / f"{pid}.stl").replace(raw / sub / f"{pid}.stl")
                                    staged.append((pid, {**info, "alone": True}))
                                feed()
                                continue
                            for pid, info in item:
                                if error is not None and self._old_serves(pid):
                                    if clock:
                                        clock.solid_made(pid, solid_mb(wt / f"{pid}.stl"))
                                    to_cut(pid)
                                    continue
                                if error is not None:
                                    results[pid] = PartResult(pid=pid, name=self._name(pid), status="failed",
                                                              error=error)
                                    if clock:
                                        clock.no_solid(pid)
                                    continue
                                if clock:       # (Blender's mesh: about the solid's size, mended or not)
                                    made = solid_mb(out / f"{pid}.stl")
                                    if made:
                                        clock.solid_made(pid, made)
                                    else:
                                        clock.no_solid(pid)
                                kind[cutpool.finish(executor, pid, out, info["voxel"] or voxel_mm, scale, tol,
                                                    joints, cut)] = ("finish", pid)
                            feed()
                            if stages_left == 0 and not any(k == "blender" for k, _ in kind.values()):
                                solids_at = time.perf_counter()
                        else:
                            try:
                                r = fut.result()
                            except BrokenProcessPool:
                                raise
                            except Exception as e:  # noqa: BLE001 - one part's trouble is that part's failure
                                r = PartResult(pid=item, status="failed", error=f"{type(e).__name__}: {e}")
                            results[item] = r if r is not None else PartResult(pid=item, status="ok")
                            if clock:
                                clock.cut(item)
                            done += 1
                            if progress:
                                progress(done, total, item)
            except (BrokenProcessPool, RuntimeError, OSError):     # a worker died, or none would start
                cutpool.close()
                for fut in kind:
                    fut.cancel()
                if stopping:            # paused: the rest waits for the next build
                    return solids_at
                left = [p for p in todo if p not in results]
                self._ensure_watertight(left, scale, results)
                if clock:
                    clock.solids({p: solid_mb(wt / f"{p}.stl") for p in left if p not in results}, 0)
                solids_at = time.perf_counter()
                for pid in left:
                    if pid in results:
                        continue
                    results[pid] = self._cut(pid, scale, tol, joints) if cut else PartResult(pid=pid, status="ok")
                    done += 1
                    if progress:
                        progress(done, total, pid)
        return solids_at

    def make_solids(self, pids: list[str], scale: float = 2.0, share: bool = False) -> list[PartResult]:
        """Only the solids, not the parts: what a later build at any scale and clearance starts from. Each id
        is ``ok`` once it has one (made now or before), else ``missing`` or ``failed``. With ``share`` a printed
        part takes its plain part's solid where it can (``_adopt_plain``)."""
        scale = check_scale(scale)
        results: dict[str, PartResult] = {}
        todo = []
        for pid in dict.fromkeys(pids):
            if not valid_pid(pid):
                results[pid] = PartResult(pid=pid, status="failed", error="not a valid part id")
            elif not (self.has_solid(pid) and self.fine_enough(pid, scale)):
                todo.append(pid)
        n = 1 if share else cutpool.workers(len(todo))
        if n == 1:
            self._ensure_watertight(todo, scale, results, share)
        else:
            self._stream(todo, scale, Tolerance.NORMAL, None, results, n, None, 0, len(todo), cut=False)
        return [results.get(p) or PartResult(pid=p, status="ok") for p in dict.fromkeys(pids)]

    def is_cached(self, pid: str, scale: float, tol: Tolerance, joints: Joints = None) -> bool:
        """Is the finished part (this scale and clearance) in the cache?"""
        d = self.part_dir(scale, tol, joints)
        return (d / f"{pid}.json").is_file() and (d / f"{pid}.stl").is_file()

    def stored_fits(self, pid: str, scale: float | None = None) -> list[dict]:
        """The fits LDraw's primitives gave for a part (kind, center and axis in LDU, in LDraw's frame), once it is staged."""
        try:
            return list(json.loads((self.watertight_dir() / f"{pid}.holes.json").read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return []

    def _store_fits(self, pid: str, found: list) -> None:
        specs = [{k: (x.tolist() if isinstance(x, np.ndarray) else x) for k, x in h.items()} for h in hole_axes(found)]
        self._write_json(self.watertight_dir() / f"{pid}.holes.json", specs)

    def has_solid(self, pid: str, scale: float | None = None) -> bool:
        """Is the watertight solid (shared by every scale and clearance) in the cache? One whose meta file can't be
        read is not (the power went off while it was written): the scale it was made at is not known, so a part cut
        from it would be the wrong size."""
        wt = self.watertight_dir()
        if not (wt / f"{pid}.stl").is_file():
            return False
        return not (wt / f"{pid}{META}").is_file() or bool(SolidNote.read(wt, pid).as_dict())

    # -- stages ------------------------------------------------------------------------------------
    def _cached(self, pid: str, scale: float, tol: Tolerance, joints: Joints = None) -> PartResult | None:
        meta = self.part_dir(scale, tol, joints) / f"{pid}.json"
        stl = self.part_dir(scale, tol, joints) / f"{pid}.stl"
        if meta.is_file() and stl.is_file():
            try:
                r = PartResult.model_validate_json(meta.read_text(encoding="utf-8"))
            except ValueError:
                return None
            if finer(scale) > 1 and not self._cut_from_current(pid, scale, r):
                return None
            if r.area_mm2 <= 0 and r.status == "ok":      # built before the surface was kept: measure it once
                try:
                    r.area_mm2 = round(float(load_mesh(stl).area), 1)
                    meta.write_text(r.model_dump_json(), encoding="utf-8")
                except (OSError, ValueError):
                    pass
            # the name as LDraw has it now (one line of a file), not as it was when the part was cut: a part moved
            # to a new number since, or named before names followed a move, isn't "Moved to 3023b" for good
            name = self._name(pid) if self.library is not None else r.name
            return r.model_copy(update={"cached": True, "file": str(stl), "name": name})
        return None

    def _cut_from_current(self, pid: str, scale: float, r: PartResult) -> bool:
        """Above 3x, was this cut part cut from the part's solid as it is now, and is that solid fine enough here?
        A voxel solid may have been made again for a bigger scale since (``fine_enough``), or may be about to be."""
        note = SolidNote.read(self.watertight_dir(), pid)
        if note.solid != "voxel":
            return True
        return self.fine_enough(pid, scale) and r.solid_scale == note.scale

    def _ensure_watertight(self, pids: list[str], scale: float, results: dict[str, PartResult],
                           share: bool = False) -> None:
        """Make the watertight solid of each part that has none yet: a part LDraw already closes is joined as it is
        (``closed_solid``), the rest are staged and remeshed in one Blender run.

        A closed part with more faces than ``max_triangles`` goes to Blender too, to be decimated only (``exact/``
        beside the staged part); if the decimate opens it, Blender remeshes it the usual way. The meta file says
        how each solid was made: ``"solid"`` is ``exact``, ``decimated`` or ``voxel``, and ``"mended": true`` when
        Blender's output was left open and ``mend_solid`` closed it."""
        wt = self.watertight_dir()
        wt.mkdir(parents=True, exist_ok=True)
        need = [p for p in pids if not (self.has_solid(p) or self._adopt_old(p) or self._adopt_shape(p))
                or not self.fine_enough(p, scale)]
        if not need:
            return
        if self.library is None:
            for p in need:
                results[p] = PartResult(pid=p, status="failed", error="LDraw library not found")
            return
        max_tris = self._max_tris()
        voxel_mm = base_voxel(self.settings, scale)
        with tempfile.TemporaryDirectory(prefix="cxscale-") as tmp:
            raw, out = Path(tmp, "raw"), Path(tmp, "out")
            raw.mkdir()
            staged: dict[str, dict] = {}
            for pid in need:
                info = self._stage(pid, scale, raw, share)
                if info["status"] == "missing":
                    results[pid] = PartResult(pid=pid, status="missing", error=info["error"])
                elif info["status"] == "staged":
                    staged[pid] = info
            if not staged:
                return
            write_remesh_options(raw, staged, self.settings, scale)
            try:
                self.remesher(raw, out, voxel_mm, max_tris)
            except remesh.RemeshError as e:
                for pid in staged:
                    if not self._old_serves(pid):
                        results[pid] = PartResult(pid=pid, name=self._name(pid), status="failed", error=str(e))
                return
            for pid, info in staged.items():
                try:
                    failed = self._finish(pid, out, info["voxel"] or voxel_mm, scale)
                except (ValueError, OSError) as e:      # what Blender wrote can't be read: this part fails, not all
                    failed = PartResult(pid=pid, name=self._name(pid), status="failed", error=f"{type(e).__name__}: {e}")
                if failed is not None:
                    results[pid] = failed

    def _max_tris(self) -> int:
        return self.settings.max_triangles * (HD_TRIANGLES if self.hires else 1)

    def _stage(self, pid: str, scale: float, raw: Path, share: bool = False) -> dict:
        """The first step of a part's solid: loaded from LDraw and kept as it is when LDraw closes it, else written
        to ``raw`` for Blender (with ``exact/`` and ``flat/`` beside it when it has them). Returns what happened:
        ``{"status": "missing", "error"}``, ``{"status": "exact"}``, or ``{"status": "staged", "voxel"`` (its own
        voxel, or None for the usual one)``, "geared", "decimate", "size"}``. A worker process can run it. With
        ``share``, a part that would go to Blender takes its plain part's solid if it can (``"exact"`` then too)."""
        assert self.library is not None
        wt = self.watertight_dir()
        mm = mm_per_ldu(scale)
        max_tris = self._max_tris()
        real = self.library.resolve_part(pid)
        loaded = self.library.load_part(real) if real else None
        if real is None or loaded is None:
            return {"status": "missing", "error": f"not in the LDraw library (tried {', '.join(part_candidates(pid))})"}
        tris, holes = loaded
        v, f = weld(tris)
        mesh_mm = trimesh.Trimesh(v * mm, f, process=False)
        self._store_fits(pid, holes)
        solid = exact_solid(mesh_mm, mm) if self.closed else None
        if solid is None and self.closed:
            # the slivers that close the seams for the remesh can lie over the faces beside them: try without
            plain = self.library.load_part(real, seams=False)
            if plain is not None:
                pv, pf = weld(plain[0])
                solid = exact_solid(trimesh.Trimesh(pv * mm, pf, process=False), mm, check=True)
        if solid is not None and self.library.load_painted(real) is not None:
            solid = for_paint(solid, max_tris)
        if solid is not None and len(solid.faces) <= max_tris:
            self._keep(pid, real, solid, wt, "exact", scale)
            return {"status": "exact"}
        if share and self._adopt_plain(pid):
            return {"status": "exact"}
        geared = self._geared(real, holes)
        longest, area = float(mesh_mm.extents.max()), float(mesh_mm.area)
        voxel = self._voxel(real, longest, scale, area, geared)
        was = part_voxel(longest, self.settings.voxel_mm_per_scale * scale, self.settings.max_voxels_across)
        coarse = was if voxel < was * 0.999 and not self._own_voxel(real) else None
        listed = solid is None and real in self.overrides.get("winding", {})
        wound = self._winding(real, mesh_mm, mm, voxel) if listed else None
        # a part made again for a bigger scale (``fine_enough``) keeps its old note, and solid, until Blender has
        # made the new one (``_finish``): if Blender fails, the old solid still serves, as it did
        again = (wt / f"{pid}.stl").is_file()
        if not again:
            (wt / f"{pid}{NEXT}").unlink(missing_ok=True)
        SolidNote(ldraw_id=real, solid="voxel", scale=scale,
                  voxel=VoxelNote(mm=voxel, longest_mm=round(longest, 3), area_mm2=round(area, 1), geared=geared),
                  winding_tried=listed or SolidNote.read(wt, pid).winding_tried,
                  ).write(wt, pid, NEXT if again else META)
        mesh_mm.export(raw / f"{pid}.stl")
        closed = solid if solid is not None else wound
        if closed is not None:
            (raw / "exact").mkdir(exist_ok=True)
            closed.export(raw / "exact" / f"{pid}.stl")
        self._stage_flat(pid, real, len(tris), mm, raw)
        info = {"status": "staged", "voxel": None if voxel == base_voxel(self.settings, scale) else voxel,
                "geared": geared, "decimate": solid is not None, "winding": wound is not None, "size": len(f),
                "area": round(area, 1)}
        if coarse is not None:
            info["coarse"] = coarse
        elif closed is None and not self.draft and self.settings.remesh_snap_voxels > 0:
            retry = remesh.retry_voxel(voxel, base_voxel(self.settings, scale), area)
            if retry is not None:
                info["retry"] = retry
        return info

    def _winding(self, real: str, mesh_mm: trimesh.Trimesh, mm: float, voxel: float) -> trimesh.Trimesh | None:
        """LDraw part ``real``'s solid by winding number (``winding``): its loaded surface ``mesh_mm`` with each face
        turned the way LDraw's BFC says, filled on a lattice of ``WINDING_VOXELS`` remesh voxels. None (Blender then
        remeshes it as usual) when LDraw doesn't say which way its faces point, or nothing closed comes out."""
        assert self.library is not None
        try:
            ref = winding.oriented(self.library, real)
        except winding.Unoriented as e:
            log.warning("%s: no winding solid: %s", real, e)
            return None
        if ref is None or not len(ref):
            return None
        solid = winding.winding_solid(winding.turned_like(mesh_mm, ref * mm), WINDING_VOXELS * voxel)
        if solid is None or not solid.is_watertight:
            log.warning("%s: the winding solid didn't come out closed: remeshed as usual", real)
            return None
        return solid

    def _finish(self, pid: str, out: Path, voxel: float, scale: float) -> PartResult | None:
        """The last step of a part's solid, from what Blender left in ``out``: mended if Blender left it open, and
        moved into the cache. Returns a failed result, or None when the solid is there. A worker process can run it."""
        wt = self.watertight_dir()
        made = out / f"{pid}.stl"
        if not made.is_file():
            if self._old_serves(pid):
                return None
            return PartResult(pid=pid, name=self._name(pid), status="failed",
                              error="Blender produced no mesh for this part")
        real = self._ldraw_id(pid, wt)
        nxt = wt / f"{pid}{NEXT}"
        if nxt.is_file() and finer(scale) > 1 and not self._finer_wins(pid, real, made, scale):
            old = SolidNote.read(wt, pid)       # the old solid is closer to LDraw's: it stays, and serves this scale
            old.finer_tried = scale
            old.write(wt, pid)
            nxt.unlink(missing_ok=True)
            return None
        note = SolidNote.read(wt, pid, NEXT if nxt.is_file() else META)
        if (out / f"{pid}.coarse").is_file() and note.voxel is not None:
            # Blender kept the part at its old voxel: the finer one left it cracked, or astray (bl_remesh.py)
            vox = note.voxel
            vox.fine_mm, vox.mm = vox.mm, self._coarse_voxel(vox, scale)
            voxel = vox.mm
            SolidNote(ldraw_id=real, solid="voxel", scale=scale, voxel=vox, winding_tried=note.winding_tried
                      ).write(wt, pid, NEXT if nxt.is_file() else META)
        finer_note = out / f"{pid}.finer"
        if finer_note.is_file() and note.voxel is not None:
            # Blender made the big part again at a finer voxel, and kept that: at its own it came out cracked or
            # without the snap (bl_remesh.py, ``remesh.retry_voxel``)
            try:
                note.voxel.mm = voxel = float(finer_note.read_text(encoding="utf-8"))
            except ValueError:
                pass
            else:
                SolidNote(ldraw_id=real, solid="voxel", scale=scale, voxel=note.voxel,
                          winding_tried=note.winding_tried).write(wt, pid, NEXT if nxt.is_file() else META)
        if (out / f"{pid}.winding").is_file():       # Blender's note: the winding solid, decimated and snapped
            SolidNote(ldraw_id=real, solid="winding", scale=scale, winding_tried=True).write(wt, pid)
            nxt.unlink(missing_ok=True)
        elif (out / f"{pid}.decimated").is_file():   # Blender's note: the closed solid, decimated only
            SolidNote(ldraw_id=real, solid="decimated", scale=scale, winding_tried=note.winding_tried).write(wt, pid)
            nxt.unlink(missing_ok=True)
        wt.joinpath(f"{pid}{EXACT}").unlink(missing_ok=True)
        unsnapped = (out / f"{pid}.unsnapped").is_file()
        mended = mend_solid(load_mesh(made), voxel)
        if mended is not None:       # Blender left it open: closed here, as ``mend_solid`` says
            self._keep(pid, real, mended, wt, "voxel", scale, mended=True, voxel=note.voxel)
            nxt.unlink(missing_ok=True)
        else:
            with _whole(wt / f"{pid}.stl") as part:
                shutil.move(str(made), part)
            if nxt.is_file():           # made again: the new solid's note replaces the old one
                nxt.replace(wt / f"{pid}{META}")
        done = SolidNote.read(wt, pid)
        done.made, done.unsnapped = REMESHED, unsnapped
        done.write(wt, pid)
        return None

    def _finer_wins(self, pid: str, real: str, made: Path, scale: float) -> bool:
        """Is the solid Blender just made again for ``scale`` at least as close to LDraw's surface as the old one,
        stretched? Each is sampled (5,000 points, the same each time) and the share more than ``VISIBLE_MM`` off
        LDraw's surface is compared. At 6x one in ten came out a little worse made again: Blender's welds and
        cleanups are in mm, not relative to the part, so a part made at 6x is not quite one made at 3x and stretched."""
        wt = self.watertight_dir()
        loaded = self.library.load_part(real) if self.library is not None else None
        made_at = self.solid_scale(pid)
        if loaded is None or made_at is None:
            return True
        v, f = weld(loaded[0])
        near = trimesh.proximity.ProximityQuery(trimesh.Trimesh(v * mm_per_ldu(scale), f, process=False))

        def astray(mesh: trimesh.Trimesh) -> float:
            points, _ = trimesh.sample.sample_surface(mesh, 5000, seed=1)
            return float((near.on_surface(points)[1] > voxel_rules.VISIBLE_MM).mean())

        old = load_mesh(wt / f"{pid}.stl")
        old.apply_scale(scale / made_at)
        return astray(load_mesh(made)) <= astray(old)

    def _old_serves(self, pid: str) -> bool:
        """Blender failed to make a part again for a bigger scale (``fine_enough``): its old solid, and note, are
        still there and serve, stretched, as they did before. False for a part that had none."""
        wt = self.watertight_dir()
        nxt = wt / f"{pid}{NEXT}"
        if not (nxt.is_file() and (wt / f"{pid}.stl").is_file()):
            return False
        nxt.unlink(missing_ok=True)
        return True

    def _made_voxel(self, pid: str, real: str, mesh: trimesh.Trimesh, made_at: float) -> float:
        """The voxel a part's solid was made with: from its note, else worked out again (a note from before)."""
        vox = SolidNote.read(self.watertight_dir(), pid).voxel
        if finer(made_at) > 1 and vox is not None:      # (3x and below: as it always was)
            return vox.mm
        return self._voxel(real, float(mesh.extents.max()), made_at)

    def _coarse_voxel(self, vox: VoxelNote, scale: float) -> float:
        """The voxel a part used to get at ``scale`` (``voxel_mm_per_scale`` x scale, 700 across), from its note."""
        return part_voxel(vox.longest_mm, self.settings.voxel_mm_per_scale * scale, self.settings.max_voxels_across)

    def _own_voxel(self, real: str) -> bool:
        """Has the part a voxel of its own, in LDU (fit_overrides.json ``voxels``)?"""
        own = self.overrides.get("voxels", {}).get(real)
        return isinstance(own, dict) and float(own.get("voxel_ldu", 0)) > 0

    def _voxel(self, real: str, longest_mm: float, scale: float, area_mm2: float = 0.0, geared: bool = False) -> float:
        """The remesh voxel for LDraw part ``real`` at this scale: its own from fit_overrides.json ``voxels``
        (in LDU, so it scales with the part), else ``fine_voxel``."""
        if self._own_voxel(real):
            return float(self.overrides["voxels"][real]["voxel_ldu"]) * mm_per_ldu(scale)
        return fine_voxel(self.settings, scale, longest_mm, area_mm2, geared)

    def _keep(self, pid: str, real: str, solid: trimesh.Trimesh, wt: Path, how: str, scale: float,
              mended: bool = False, voxel: VoxelNote | None = None) -> None:
        """Store a solid made or finished in Python, with its note: the STL, and the mesh exactly beside it
        (``save_exact``), which is the copy the clearance step loads (an STL's 32-bit corners can lose a sliver of a
        closed solid)."""
        SolidNote(ldraw_id=real, solid=how, scale=scale, mended=mended, voxel=voxel,
                  winding_tried=SolidNote.read(wt, pid).winding_tried).write(wt, pid)
        save_exact(solid, wt / f"{pid}.stl")
        with _whole(wt / f"{pid}.stl") as part:
            solid.export(part, file_type="stl")

    def _stage_flat(self, pid: str, real: str, n_round: int, mm: float, raw: Path) -> None:
        """Beside a part whose curves were rounded, its straight-sided shape (``raw/flat``): Blender falls back
        to it for the odd big part that the rounding leaves with a crack (see ``bl_remesh.tries``)."""
        if self.library is None or not getattr(self.library, "round_curves", False):
            return
        if self._flat_library is None:
            self._flat_library = Library(self.library.root, hires=self.hires, round_curves=False)
        flat = self._flat_library.load_part(real)
        if flat is None or len(flat[0]) == n_round:
            return
        v, f = weld(flat[0])
        (raw / "flat").mkdir(exist_ok=True)
        trimesh.Trimesh(v * mm, f, process=False).export(raw / "flat" / f"{pid}.stl")

    def _geared(self, real: str, holes: list) -> bool:
        """Does the part have gear teeth, a rack or a worm? Their flanks are thinned by a tenth of a millimeter and
        checked to 0.05 mm, which an adaptive remesh misses at 10x (curved flanks get flattened), so they skip it."""
        if any(kind in ("tooth", "rack") for kind, _ in holes):
            return True
        return real in self.overrides.get("gears", {}) or real in self.overrides.get("worms", {})

    def _facts_dir(self) -> Path:
        """Where what the clearance step reads from LDraw is kept (``Library.cut_facts``)."""
        return self.watertight_dir().parent / ("ldraw-hd" if self.hires else "ldraw-draft" if self.draft else "ldraw")

    @staticmethod
    def _ldraw_id(pid: str, wt: Path) -> str:
        """The LDraw part that was built for ``pid`` (recorded when it was staged)."""
        return SolidNote.read(wt, pid).ldraw_id or pid

    def _name(self, pid: str) -> str:
        if self.library is None:
            return pid
        return self.library.name(self.library.resolve_part(pid) or pid)

    def _paint(self, real: str, mesh: trimesh.Trimesh, corner: np.ndarray, scale: float, path: Path,
               printed: Any = False) -> list[int]:
        """Look up the printed pattern of LDraw part ``real`` on its finished mesh and store it at ``path``.

        ``corner`` is where the mesh's low corner was before it was moved to the origin. Returns the LDraw
        color codes the pattern uses; none, and no file, for a part without one. ``printed`` is the pattern when
        it has been read already (``load_painted``'s answer, None included).
        """
        path.unlink(missing_ok=True)
        own = printed if printed is not False else self.library.load_painted(real) if self.library else None
        if own is None:
            return []
        tris, codes = own
        colors = sorted(set(codes.tolist()))
        voxel = self._voxel(real, float(mesh.extents.max()), scale)
        faces = paint.paint_faces(mesh.vertices, mesh.faces, tris * mm_per_ldu(scale) - corner,
                                  np.searchsorted(colors, codes) + 1, tol_mm=2 * voxel + PAINT_SLACK_MM)
        used = sorted(paint.colors_used(faces))
        if not used:
            return []
        path.write_text(json.dumps({"colors": colors, "faces": {str(i): t for i, t in faces.items()}}),
                        encoding="utf-8")
        return [colors[i - 1] for i in used]

    def _smoothed(self, pid: str, mesh: trimesh.Trimesh, scale: float) -> trimesh.Trimesh:
        """The solid of an arm or a hand with its flats curved (``library.smooth``), kept beside the solid for the next
        scale and clearance; as it is when that can't be done."""
        solid = self.watertight_dir() / f"{pid}.stl"
        kept = solid.with_name(f"{pid}.smooth{smooth.VERSION}{EXACT}")
        try:
            if kept.stat().st_mtime >= solid.stat().st_mtime:
                with np.load(kept) as stored:
                    if not len(stored["f"]):                # (tried, and it can't be done)
                        return mesh
                    return trimesh.Trimesh(stored["v"] * mm_per_ldu(scale), stored["f"], process=False)
        except (OSError, ValueError, KeyError):
            pass
        made = smooth.smoothed(mesh, mm_per_ldu(scale))
        try:
            np.savez_compressed(kept, v=np.zeros((0, 3)) if made is None else np.asarray(made.vertices) / mm_per_ldu(scale),
                                f=np.zeros((0, 3), dtype=np.int32) if made is None else np.asarray(made.faces, dtype=np.int32))
        except OSError:
            pass
        return mesh if made is None else made

    def _stand(self, mesh: trimesh.Trimesh, stored: list[dict], stud_dirs: np.ndarray | None, scale: float
               ) -> orient.Orientation | None:
        """How the part will stand on the plate (``orient.choose``, as the plates choose it), when it has a round hole
        that would lie on its side standing one of the ways it can; None for any other part (its holes all stand
        up whichever way it stands, or it has none). Chosen from the solid before the cut, which the cut barely
        changes."""
        holes = [np.asarray(h["a"], float) for h in stored if h["kind"] == "round"]
        if not holes or not mesh.is_watertight:
            return None
        try:
            return orient.choose(mesh, stud_dirs if stud_dirs is not None else (orient.LDRAW_UP,),
                                 [h for h in stored if h["kind"] in orient.FIT_WEIGHT], mm_per_ldu(scale))
        except Exception:  # noqa: BLE001 - a part that can't be stood is cut without pointed tops
            log.warning("could not work out how part stands; its holes keep round tops", exc_info=True)
            return None

    def _cut(self, pid: str, scale: float, tol: Tolerance, joints: Joints = None) -> PartResult:
        wt = self.watertight_dir()
        real = self._ldraw_id(pid, wt)
        name = self.library.name(real) if self.library else real
        mesh = load_mesh(wt / f"{pid}.stl")
        made_at = self.solid_scale(pid) or scale
        note = SolidNote.read(wt, pid)
        if note.solid == "voxel" and not seen_closed(wt, pid):
            # Blender left it open and the mend of its day couldn't close it: the mend may now (None when it is
            # closed already), and the mended solid is kept, so it is done once. A solid found closed is noted
            # (``notes.seen_closed``), so it isn't looked at again on every cut.
            if is_closed_solid(mesh):
                note_closed(wt, pid)
            elif (mended := mend_solid(mesh, self._made_voxel(pid, real, mesh, made_at))) is not None:
                self._keep(pid, real, mended, wt, "voxel", made_at, mended=True, voxel=note.voxel)
                mesh = mended
        if made_at != scale:            # the one solid serves every scale: it was made at another
            mesh.apply_scale(scale / made_at)
        # merge at 1e-3 mm: a float32 STL holds no more, and merging tighter leaves coincident
        # vertices apart (it then looks non-manifold)
        mesh.merge_vertices(digits_vertex=3)
        was_closed, whole = mesh.is_watertight, mesh.copy()
        mesh.update_faces(mesh.nondegenerate_faces())
        mesh.remove_unreferenced_vertices()
        mesh.fill_holes()
        if was_closed and not mesh.is_watertight:
            # a sliver with three corners in a line (Blender leaves some: 3819 at 2x and 4x) can hold an edge of a
            # closed solid, and dropping it opens a slit: then the slivers stay
            mesh = whole
        fix_winding(mesh)               # trimesh.repair.fix_normals, with the quicker fix_winding
        trimesh.repair.fix_inversion(mesh)
        if smooth.wanted(name):
            mesh = self._smoothed(pid, mesh, scale)
        # the fits are read from LDraw again, not taken from when the solid was made: a solid outlives the
        # list of primitives that are understood. What is read is kept until LDraw or that code changes
        # (``Library.cut_facts``), with the part's print
        holes, printed = self.library.cut_facts(real, self._facts_dir()) if self.library else (None, None)
        stud_dirs = None                # where its studs point, for the orientation (``orient.stud_axes_of``)
        if holes is not None:
            self._store_fits(pid, holes)
            if self.library is not None and (self.library.resolve_part(real) or real) == real:
                stud_dirs = orient.stud_axes(holes)
        stored = self.stored_fits(pid)
        # how it will stand on the plate, when it has a round hole that could print on its side: that hole gets a
        # pointed top (``fits.ease_holes``), and the plates stand it this way (``STAND``)
        # a loose pin lies on its side instead, on a flat cut along it: its layers run the length of it (a pin
        # standing up snaps between them), and it needs nothing under it
        lying = pins.lie_down(name, stored, mesh, mm_per_ldu(scale))
        stand = (orient.Orientation(pins.lying_rotation(lying, stored), "lying down", 0.0) if lying is not None
                 else self._stand(mesh, stored, stud_dirs, scale))
        # the voxel this part was remeshed at (a big part's is coarser): how far the solid can be from LDraw's shape
        voxel = self._voxel(real, float(mesh.extents.max()), scale)
        mesh, restored = fits.restore_tubes(mesh, stored, mm_per_ldu(scale))
        grip = self.settings.pin_grip(scale)
        mesh, done = fits.cut_clearance(mesh, real, stored, mm_per_ldu(scale), tol.mm, self.overrides, edge_mm=voxel,
                                        joint_mm=joint_mix(tol, joints), grip=grip,
                                        up=None if stand is None else stand.rotation[2])
        flat = False
        if lying is not None:
            mesh, flat = pins.flatten(mesh, stored, lying, mm_per_ldu(scale))
        engraved = 0
        svg = self._emblem(scale)
        if svg and mesh.is_watertight:
            studs = fits.validated_surfaces([s for s in stored if s["kind"] == "stud"], mesh, mm_per_ldu(scale))
            mesh, engraved = emblem.engrave_studs(mesh, studs, mm_per_ldu(scale), emblem.load_outline(svg),
                                                  self.settings.emblem_depth_mm)
        corner = mesh.bounds[0].copy()
        mesh.apply_translation(-corner)
        out_dir = self.part_dir(scale, tol, joints)
        out_dir.mkdir(parents=True, exist_ok=True)
        stl = out_dir / f"{pid}.stl"
        mesh.export(stl)
        save_exact(mesh, stl)
        stl.with_suffix(".studs.json").unlink(missing_ok=True)
        stl.with_suffix(".fits.json").unlink(missing_ok=True)
        stl.with_suffix(STAND).unlink(missing_ok=True)
        # how it stands goes beside it for the plates: they then needn't choose again. A part with a print is left to
        # them (they choose seeing where its print is), unless its holes' pointed tops need it to stand this way
        if stand is not None and (done["roofs"] or lying is not None or not printed):
            self._write_json(stl.with_suffix(STAND), {"rotation": np.asarray(stand.rotation).tolist(), "label": stand.label})
        if stud_dirs is not None:
            self._write_json(stl.with_suffix(".fits.json"), [{k: h[k] for k in ("kind", "c", "a")} for h in stored])
            stl.with_suffix(".studs.json").write_text(json.dumps(stud_dirs.tolist()), encoding="utf-8")
        painted = self._paint(real, mesh, corner, scale, stl.with_suffix(".paint.json"), printed)
        dims = [round(float(v), 2) for v in mesh.bounds[1] - mesh.bounds[0]]
        result = PartResult(pid=pid, name=name, ldraw_id=real if real != pid else None, file=str(stl), dims_mm=dims,
                            corner_mm=[round(float(c), 4) for c in corner], tris=int(len(mesh.faces)),
                            volume_mm3=round(float(mesh.volume), 1), area_mm2=round(float(mesh.area), 1),
                            holes_cleared=done["holes"],
                            studs_eased=done["studs"], tubes_eased=done["tubes"], teeth_eased=done["teeth"],
                            sockets_eased=done["sockets"], clips_eased=done["clips"], studs_engraved=engraved,
                            barholes_eased=done["barholes"], grips_eased=done["grips"], bars_eased=done["bars"],
                            wheelpins_eased=done["wheelpins"],
                            walls_eased=done["walls"], tubeholes_eased=done["tubeholes"],
                            pins_shaped=done["pins"], mouths_eased=done["mouths"], roofs=done["roofs"],
                            reliefs=done["reliefs"], lying=flat, pin_grip_mm=grip if done["pins"] else None,
                            tubes_restored=restored,
                            watertight=bool(mesh.is_watertight), solid=SolidNote.read(wt, pid).solid,
                            solid_scale=made_at,
                            paint_colors=painted)
        (out_dir / f"{pid}.json").write_text(result.model_dump_json(), encoding="utf-8")
        return result
