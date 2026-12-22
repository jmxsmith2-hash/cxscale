"""The LDraw library: part files -> triangle soup (in LDU) plus the hole primitives they use.

Line types 1 (sub-file), 3 (triangle) and 4 (quad) are read; edges are ignored. The shape is all the
build needs. Color is read separately (``load_painted``), for the parts that carry a printed pattern.
"""

from __future__ import annotations

import functools
import hashlib
import json
import logging
import os
import re
import threading
from collections import Counter
from pathlib import Path
from typing import NamedTuple

import numpy as np

from cxscale.library import rounding
from cxscale.library.geometry import ARC_FRACTION, FILLETED_TUBES
from cxscale.library.pins import PIN_ENDS

log = logging.getLogger(__name__)

# Primitive names that mark a hole. Nominal sizes: a pin hole has radius 6 LDU; an axle hole is
# that disc intersected with a plus of half-width 2 LDU.
HOLE_PRIMS = {
    "peghole": "round", "npeghol": "round", "beamhole": "round", "beamhol": "round",
    "connhole": "round", "axlehol": "axle", "axlehole": "axle", "axleho1": "axle",
    # the same axle hole with a reduced, semi-reduced, two-toothed or rounded rim (axl2hole, axl3hol8, axl5ho10 ...):
    # the same cross in the same frame; 158 parts draw their axle holes only with these
    "axl2hol": "axle", "axl2ho1": "axle", "axl3hol": "axle", "axl3ho1": "axle", "axl4hol": "axle",
    "axl5hol": "axle", "axl5ho1": "axle",
}
# Primitives that are a stud on top ("stud"), a tube underneath ("tube") or the solid post under 1 x N bricks
# and plates ("post"), matched by exact name. Every one listed has the same body, read from its own file: 4 LDU
# long from the origin along -Y (a part stretches it with its matrix), with an outer radius of 6 (a stud: solid,
# open, with a logo, or the kind on round 2 x 2 parts), 8 (a tube, whole or split) or 4 (a post).
# A tube with fillets (stud4f*, "ftube") is a tube with a flat web out to the wall at each fillet: the part
# stores which way each web goes (``geometry.FILLETED_TUBES``) and the clearance leaves that sector alone.
# A sloped tube (stud4s, "stube"; stud4s2, "stube2") is a tube whose far end is slanted to meet the underside of a
# slope: the clearance is cut along that slant and stops at it (``interference.trim_to_slant``).
# Large studs: the open stud (stud7, stud7a) is a "dstud" (radius 12), the closed one (stud20) a "dstud11" (12, and 11 long) and
# the tube under a large brick (stud8, stud8a) a "dtube" (radius 16). The half tubes (1-16stud4 ... 3-4stud4, "htube") are
# stud4 tubes of which only an arc is there; the clearance is cut along that arc only.
# An antistud (stud4o, stud4od, stud4oda: a stud's room with no tube round it, under a round 1 x 1 brick or tile) is
# an "antistud": the bore a stud of the brick below goes into, 6 round and 4 long like a stud.
# Left out on purpose: the cross (stud12) and snap tube (stud18a);
# the other large shapes (the hollow studs stud11, stud27, stud27a and stud28, the baby and train connectors), the sliced
# tubes (stud2s, stud2s2) and the square one (stud23); other stud sizes.
STUD_PRIMS = ("stud", "studa", "stud2", "stud2a", "stud6", "stud6a", "stud9", "stud10", "stud13", "stud15",
              "stud17", "stud17a", "stud26", "studel", "studp01",
              "stud-logo", "stud-logo2", "stud-logo3", "stud-logo4", "stud-logo5",
              "stud2-logo", "stud2-logo2", "stud2-logo3", "stud2-logo4", "stud2-logo5")
TUBE_PRIMS = ("stud4", "stud4a", "stud4h", "stud16", "stud16a", "stud21a", "stud22a")
ANTISTUD_PRIMS = ("stud4o", "stud4od", "stud4oda")
POST_PRIMS = ("stud3", "stud3a")     # (and through them the stug3-1xN groups)
FTUBE_PRIMS = tuple(FILLETED_TUBES)
SURFACE_PRIMS = ({f"{n}.dat": "stud" for n in STUD_PRIMS} | {f"{n}.dat": "tube" for n in TUBE_PRIMS}
                 | {f"{n}.dat": "post" for n in POST_PRIMS}
                 | {f"{n}.dat": "ftube" for n in FTUBE_PRIMS} | {"stud4s.dat": "stube", "stud4s2.dat": "stube2"}
                 | {"stud7.dat": "dstud", "stud7a.dat": "dstud", "stud20.dat": "dstud11",
                    "stud8.dat": "dtube", "stud8a.dat": "dtube"}
                 | {f"{n}.dat": "htube" for n in ARC_FRACTION}
                 | {f"{n}.dat": "antistud" for n in ANTISTUD_PRIMS})
# One tooth primitive per tooth of a gear, placed at the tooth's root with +Y pointing out from the axle.
TOOTH_PRIMS = {f"{n}.dat": "tooth" for n in (
    "tooth8", "tooth8a", "tooth16", "tooth24", "tooth24a", "tooth24b", "tooth24c", "tooth24d", "tooth40",
    "toothb12", "toothb14", "toothb20")}
# One tooth of a gear rack: a trapezoid 5 LDU high standing on the origin along +Y, 3 LDU either side at its
# root and 1 at its tip, 20 wide. A rack places one per tooth.
RACK_PRIMS = {"toothr.dat": "rack"}
# The ball sockets that LDraw builds from a named primitive, with the cavity centered on its origin. (The balls
# themselves, joint8ball.dat, are left alone: only the socket side takes the clearance.)
SOCKET_PRIMS = {"joint8socket1.dat": "socket", "joint8socket2.dat": "socket"}
CLIP = re.compile(r"clip\d+\.dat")          # the clip primitives; each holds a bar in a bore of radius 4 LDU
BORE = re.compile(r"\d+-\d+cyl[io]\.dat")  # a (partial) cylinder primitive: the bore is one of these in a clip
WHEEL_PIN = "wpin.dat"       # a small wheel's pin (in wpin2.dat and the like): its shaft and snap lip, along -Y from its base
BORE_RADIUS, BORE_LENGTH = 4.0, 8.0          # a bar is 4 LDU in radius; a clip is 8 LDU wide
# A whole round cylinder (open, inside or closed): a hollow stud's bar bore (stud2, stud2a ...: 4 round and 4 deep, a
# bar's size, so a lightsaber's blade goes in its hilt's) or, drawn by a part itself, a thin bar (a blade, an antenna)
WHOLE_CYLINDER = re.compile(r"4-4cyl[ioc]\.dat")
BAR_LEAST_LDU = 4.0       # a bar is at least this long
CLOTH = "Sheet Fabric"          # LDraw's category of a cloth part (a cape, a skirt, a sail) ...
WORN_CLOTH = ("Minifig Neckwear", "Minifig Hipwear", "Minifig Accessory")     # ... or of one a figure wears, named "Cloth"
CLOTH_WORD = re.compile(r"\bcloth\b", re.IGNORECASE)         # (not "Loincloth": a printed plastic hip)
FORMED = re.compile(r"^(.+?)c\d\d$")     # a cloth part as it hangs: the flat one's number and "c01", "c02" ...
OBSOLETED_BY = re.compile(r"obsoleted by\s+([0-9a-z_.-]+?)(?:\.dat)?\s*$", re.IGNORECASE)
STUCK_ID = re.compile(r"-st[0-9a-f]{8}$")     # a part with a model's stickers on it (sets.stickers): 3001-st1a2b3c4d


def stuck_dir() -> Path:
    """Where CXscale keeps the parts it writes with a model's stickers on them."""
    from cxscale.core.paths import cache_dir

    return cache_dir() / "stuck"


SEARCH_DIRS = ("parts", "p", "parts/s", "p/48", "p/8", "UnOfficial/parts", "UnOfficial/p", "UnOfficial/parts/s")
MAX_DEPTH = 24
MAX_REPEATS = 8     # a shortcut with more of one piece than this is segments of one thing, not separate parts
MAIN_COLOR = 16     # "the color this part is given": every polygon of a plain part
PRIMITIVE_DIRS = ("p", "48", "8")    # folders of primitives (circles and the like); the rest is drawn by hand
HAND_OPEN_GROWTH = 0.01   # rounding hand-drawn curves may open the part's seams by at most this much more ...
HAND_VOLUME_CHANGE = 0.05  # ... and change its volume by less than this, or the curves are kept as drawn

Hole = tuple[str, np.ndarray]   # (kind, 4x4 transform of the primitive)


class _Prim(NamedTuple):
    """A primitive with polygons of its own (no sub-files) as a part placed it: where its triangles and cut edges
    are in the part's lists, its polygons as LDraw draws them (in its own frame, with their colors as the file
    writes them), where it is placed and the color it was given. A print draws its eyes and the like with these,
    flat on the facets of the head's circle."""
    tris: tuple[int, int]
    arcs: tuple[int, int]
    local: tuple[list[np.ndarray], list[str]]
    xf: np.ndarray
    color: int

    def polys(self) -> list[np.ndarray]:
        return [_xform(self.xf, poly) for poly in self.local[0]]

    def codes(self) -> list[int]:
        return [_color(c, self.color) for c in self.local[1]]

PATTERN_SUFFIX = re.compile(r"[pd][a-z]{0,2}\d+[a-z0-9]*$")   # a printed or stickered variant: 3626bpb0001, 3069bd01
LETTERS_END = re.compile(r"(?<=\d)[a-z]+$")        # a version letter after the number


def part_candidates(pid: str) -> list[str]:
    """The ids to try for a part, best first. Parts lists (Rebrickable, BrickLink) and LDraw number some parts
    differently: a printed variant (``3626bpb0001``) or a version letter (``43722b``) is often just the
    LDraw part without it (``3626b``, ``43722``). LDraw's own printed part is used when it has one; the plain
    part is what is left when it doesn't."""
    p = pid.lower()
    out = [p]
    for step in (PATTERN_SUFFIX.sub("", p), LETTERS_END.sub("", p), LETTERS_END.sub("", PATTERN_SUFFIX.sub("", p))):
        if step and step not in out:
            out.append(step)
    return out


def _is_bar(ref: str, m: np.ndarray) -> bool:
    """A whole round cylinder placed with a bar's radius and at least ``BAR_LEAST_LDU`` long (round, not an ellipse)."""
    base = ref.replace("\\", "/").rsplit("/", 1)[-1].lower()
    if not WHOLE_CYLINDER.fullmatch(base):
        return False
    rx, rz, h = (float(np.linalg.norm(m[:3, i])) for i in (0, 2, 1))
    return abs(rx - BORE_RADIUS) < 0.1 and abs(rz - BORE_RADIUS) < 0.1 and h >= BAR_LEAST_LDU


def hole_kind(ref: str) -> str | None:
    """``round`` or ``axle`` when a sub-file name is a hole primitive; the longest prefix wins."""
    base = ref.replace("\\", "/").rsplit("/", 1)[-1].lower()
    base = base[:-4] if base.endswith(".dat") else base
    best: tuple[str, str] | None = None
    for prefix, kind in HOLE_PRIMS.items():
        if base.startswith(prefix) and (best is None or len(prefix) > len(best[0])):
            best = (prefix, kind)
    return best[1] if best else None


def fit_kind(ref: str) -> str | None:
    """What a sub-file is for the clearance: a ``round``/``axle`` hole, ``stud``, ``tube``, gear ``tooth``,
    ``rack`` tooth, ball ``socket``, ``clip``, Technic ``pin`` end (``pins.PIN_ENDS``) or ``wheelpin``; else None."""
    base = ref.replace("\\", "/").rsplit("/", 1)[-1].lower()
    if CLIP.fullmatch(base):
        return "clip"
    if base[:-4] in PIN_ENDS:
        return "pin"
    if base == WHEEL_PIN:
        return "wheelpin"
    return (hole_kind(ref) or SURFACE_PRIMS.get(base) or TOOTH_PRIMS.get(base) or RACK_PRIMS.get(base)
            or SOCKET_PRIMS.get(base))


class Library:
    """One LDraw folder (the one holding ``parts`` and ``p``).

    With ``hires``, every primitive a part uses is taken from LDraw's high resolution folder (``p/48``) when it
    is there: a circle of 48 sides instead of 16. At 1x the two look the same; scaled up, the 16 sided one shows
    as flats (a minifigure head at 6x is a 16 sided prism with flats 12 mm wide).

    With ``round_curves`` (the default) the circle primitives are also split until they sit within
    ``rounding.SAG_LDU`` of a true circle where the part puts them, however big (``rounding``): studs, tubes and
    round bricks come out round, not as prisms.
    """

    def __init__(self, root: Path | str, hires: bool = False, round_curves: bool = True,
                 sag_ldu: float | None = None):
        self.root = Path(root)
        self.hires = hires
        self.sag_ldu = sag_ldu          # how close to round curves are cut; None: ``rounding.SAG_LDU`` (draft: coarser)
        self.round_curves = round_curves
        self._round: dict[Path, tuple[str, float, int] | None] = {}
        self._refined: dict[tuple[Path, float, float, float], tuple[np.ndarray, list[str], list[np.ndarray]]] = {}
        self._arcs: list[np.ndarray] | None = None     # while a part loads: every rounded edge, as placed
        self._hand: list[np.ndarray] | None = None     # while a part loads: the polygons drawn by hand, as placed
        self._hand_codes: list[int] = []                # ... and their color codes (``load_painted``)
        self._surfaces: dict[tuple, rounding.Surface] | None = None   # ... and its cylinders and tori, whole
        self._prims: list[_Prim] = []                   # ... and its primitives (see ``_Prim``)
        self._own: dict[Path, tuple[list[np.ndarray], list[str]]] = {}   # a primitive's polygons and colors
        self._wrapped: dict[str, bool] = {}             # part -> were its prints laid on their surfaces
        self._touch: set[str] = set()                   # ... the parts with prints on a round surface
        self._sag: dict[str, float] = {}                # ... and how close to round each was cut (``load_part``)
        self._laid: dict[str, dict[bytes, list[np.ndarray] | None]] = {}   # ... and how, for ``load_painted``
        self._seams = True                              # while a part loads: fill the seams (``_closed``)
        self._resolved: dict[str, Path | None] = {}
        self._bores: dict[object, np.ndarray | None] = {}      # a clip's bore by its file; a stud's bar bore by ("bar", file)
        self._colors: dict[int, tuple[str, str]] | None = None
        self._stickers: dict[Path, bool] = {}
        self._read: set[Path] | None = None             # while ``cut_facts`` loads a part: every file it reads

    def resolve(self, ref: str) -> Path | None:
        ref = ref.replace("\\", "/").strip().lower()
        if ref not in self._resolved:
            hit = None
            for d in SEARCH_DIRS:
                cand = self.root.joinpath(*d.split("/"), *ref.split("/"))
                if cand.is_file():
                    hit = cand
                    break
            if hit is None and "/" not in ref and STUCK_ID.search(ref[:-4] if ref.endswith(".dat") else ref):
                cand = stuck_dir() / ref           # a part CXscale wrote: one with a model's stickers on it
                hit = cand if cand.is_file() else None
            self._resolved[ref] = hit
        return self._resolved[ref]

    def forget(self, pid: str) -> None:
        """Look for a part's file again next time (CXscale has just written it)."""
        self._resolved.pop(pid.lower() + ".dat", None)

    def is_sticker(self, pid: str) -> bool:
        """Is this part a sticker on its own (its description starts "Sticker")?"""
        p = self.part_path(pid)
        return p is not None and self._is_sticker(p)

    def shape_of(self, pid: str) -> str:
        """The part whose shape this one has: for a part with a model's stickers on it (``sets.stickers``), the
        part they are stuck to (a sticker is painted on, not built); else the part itself."""
        m = STUCK_ID.search(pid)
        return pid[:m.start()] if m and self.resolve(pid + ".dat") is not None else pid

    def resolve_sub(self, ref: str) -> Path | None:
        """A sub-file a part refers to: the high resolution primitive when the library is ``hires`` and has one."""
        if self.hires:
            plain = ref.replace("\\", "/").strip().lower()
            if "/" not in plain:
                hit = self.resolve("48/" + plain)
                if hit is not None:
                    return hit
        return self.resolve(ref)

    def resolve_part(self, pid: str) -> str | None:
        """The LDraw id to use for ``pid``: itself if LDraw has it, else the nearest id without the suffix."""
        return next((c for c in part_candidates(pid) if self.resolve(c + ".dat")), None)

    def part_path(self, pid: str) -> Path | None:
        return self.resolve(pid + ".dat")

    def name(self, pid: str, _hops: int = 0) -> str:
        """The part's description (the first line of its file), or the id. An old number LDraw has moved
        ("~Moved to 3023b") has the new part's name: a parts list shouldn't say "Moved to 3023b" for a plate."""
        p = self.part_path(pid)
        if p is None:
            return pid
        try:
            with open(p, encoding="latin-1") as f:
                first = f.readline().strip()
                if first.upper().startswith("0 FILE "):     # Studio's unofficial parts: the name is on the next line
                    first = f.readline().strip()
        except OSError:
            return pid
        text = first[1:].strip() if first.startswith("0") else ""
        moved = re.match(r"~Moved to\s+(\S+)", text)
        if moved and _hops < 4:
            to = moved.group(1).removesuffix(".dat").replace("\\", "/").split("/")[-1]
            if to.lower() != pid.lower() and self.part_path(to) is not None:
                return self.name(to, _hops + 1)
        return text.lstrip("~=_ ").strip() or pid

    def _header(self, pid: str) -> list[str]:
        """The ``0`` lines at the top of a part's file (its name, category, keywords and history)."""
        p = self.part_path(pid)
        out: list[str] = []
        if p is None:
            return out
        try:
            with open(p, encoding="latin-1") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("0"):
                        break
                    out.append(line)
        except OSError:
            pass
        return out

    def category(self, pid: str) -> str:
        """The part's ``!CATEGORY`` ("Sheet Fabric", "Minifig Neckwear" ...), or "" when it gives none."""
        for line in self._header(pid):
            if line.upper().startswith("0 !CATEGORY "):
                return line[len("0 !CATEGORY "):].strip()
        return ""

    def is_cloth(self, pid: str) -> bool:
        """Is this part cloth: LDraw's "Sheet Fabric", or a cape or wrap a figure wears ("Minifig Cape Cloth
        Scalloped" is filed under "Minifig Neckwear")?"""
        cat = self.category(pid)
        return cat == CLOTH or (cat in WORN_CLOTH and bool(CLOTH_WORD.search(self.name(pid))))

    def flat_cloth(self, pid: str) -> str | None:
        """The flat part to print for a cloth part, or None when ``pid`` isn't cloth.

        LDraw draws a cloth part (category "Sheet Fabric") flat, as it comes, and again as it hangs on a figure:
        "Minifig Cape Cloth (Formed)" is 50231c01, the flat cape 50231. A formed one is printed as its flat sheet
        (soft TPU drapes it); an obsolete one (522, the old formed cape) as the flat sheet of the part LDraw replaced
        it with."""
        pid = self.resolve_part(pid) or pid
        for _ in range(3):                  # an obsolete part to its replacement, and that to its flat sheet
            if self.part_path(pid) is None:
                return None
            m = FORMED.match(pid)
            if m and "(formed" in self.name(pid).lower() and self.part_path(m.group(1)) is not None                     and self.is_cloth(m.group(1)):
                return m.group(1)
            if self.is_cloth(pid):
                return pid
            newer = next((n.group(1).lower() for line in self._header(pid)
                          if line.upper().startswith("0 !HISTORY") and (n := OBSOLETED_BY.search(line))), None)
            if newer is None or newer == pid:
                return None
            pid = newer
        return None

    def cut_facts(self, pid: str, folder: Path) -> tuple[list[Hole] | None, tuple[np.ndarray, np.ndarray] | None]:
        """What the clearance step reads from LDraw for a part: its hole primitives (``load_part``'s, or None when
        that is None) and its print (``load_painted``). Loading the whole part again for them costs a sixth of the
        cut, so they are kept in ``folder``, with every file they were read from (its size and time), the
        library's folders (a file added there could be found first), how this library cuts curves, and the code
        that reads them: when any of those changes, the part is read again."""
        key = self._facts_key()
        stem = folder / pid
        try:
            kept = json.loads(stem.with_suffix(".ldraw.json").read_text(encoding="utf-8"))
            if kept.get("key") == key and all(_stamp(Path(f)) == st for f, st in kept["files"].items()):
                holes = None if kept["holes"] is None else [
                    (str(k), np.array(m, dtype=np.float64).reshape(4, 4)) for k, m in kept["holes"]]
                painted = None
                if kept["painted"]:
                    with np.load(stem.with_suffix(".ldraw.npz")) as z:
                        painted = (np.array(z["tris"]), np.array(z["codes"]))
                return holes, painted
        except (OSError, ValueError, KeyError, TypeError):
            pass
        self._read = set()
        try:
            loaded = self.load_part(pid)
            painted = self.load_painted(pid)
            read = self._read
        finally:
            self._read = None
        holes = None if loaded is None else loaded[1]
        files = {str(f): _stamp(f) for f in sorted(read)}
        if any(st is None for st in files.values()):
            return holes, painted
        try:
            folder.mkdir(parents=True, exist_ok=True)
            tmp = stem.with_suffix(f".{os.getpid()}.tmp")
            if painted is not None:
                with open(tmp, "wb") as f:
                    np.savez(f, tris=painted[0], codes=painted[1])
                tmp.replace(stem.with_suffix(".ldraw.npz"))
            text = json.dumps({"key": key, "files": files, "painted": painted is not None,
                               "holes": None if holes is None else [[k, m.ravel().tolist()] for k, m in holes]})
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(stem.with_suffix(".ldraw.json"))
        except OSError:
            pass
        return holes, painted

    def drawing_triangles(self, pid: str, folder: Path, most: int) -> np.ndarray | None:
        """``load_part``'s triangles (N,3,3) for a picture, at most ``most`` of them, the largest; None when the part
        isn't in the library. Kept in ``folder`` as ``cut_facts`` keeps its facts, checked the same way (every file
        read, the library's folders, how curves are cut, the code), so a set's instructions are drawn again without
        reading its parts again: that took most of the time on a repeat build."""
        key = [*self._facts_key(), most]
        stem = folder / pid
        try:
            kept = json.loads(stem.with_suffix(".draw.json").read_text(encoding="utf-8"))
            if kept.get("key") == key and kept.get("pid") == pid and \
                    all(_stamp(Path(f)) == st for f, st in kept["files"].items()):
                return None if kept["none"] else np.load(stem.with_suffix(".draw.npy"))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
        self._read = set()
        try:
            found = self.load_part(self.resolve_part(pid) or pid)
            read = self._read
        finally:
            self._read = None
        tris = None
        if found is not None and len(found[0]):
            tris = np.asarray(found[0], dtype=np.float64).reshape(-1, 3, 3)
            if len(tris) > most:
                areas = np.linalg.norm(np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]), axis=1)
                tris = tris[np.argsort(-areas)[:most]]
        files = {str(f): _stamp(f) for f in sorted(read)}
        if read and all(st is not None for st in files.values()):
            try:
                folder.mkdir(parents=True, exist_ok=True)
                tmp = stem.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
                if tris is not None:
                    with open(tmp, "wb") as f:
                        np.save(f, tris)
                    tmp.replace(stem.with_suffix(".draw.npy"))
                tmp.write_text(json.dumps({"key": key, "pid": pid, "files": files, "none": tris is None}), encoding="utf-8")
                tmp.replace(stem.with_suffix(".draw.json"))
            except OSError:
                pass
        return tris

    def _facts_key(self) -> list:
        dirs = [self.root.joinpath(*d.split("/")) for d in SEARCH_DIRS] + [stuck_dir()]
        return [_code_stamp(), str(self.root), self.hires, self.round_curves, self.sag_ldu,
                [_stamp(d) for d in dirs]]

    def load_part(self, pid: str, seams: bool = True) -> tuple[np.ndarray, list[Hole]] | None:
        """(triangles (N,3,3) in LDU, hole primitives), or None when the part is not in the library: see
        ``_load_part_sagged``, with curves cut to this library's ``sag_ldu`` when it has one."""
        if self.sag_ldu is None:
            return self._load_part_sagged(pid, seams)
        with rounding.sag_of(self.sag_ldu):
            return self._load_part_sagged(pid, seams)

    def _load_part_sagged(self, pid: str, seams: bool = True) -> tuple[np.ndarray, list[Hole]] | None:
        """(triangles (N,3,3) in LDU, hole primitives) or None when the part is not in the library.

        Curves are cut to within ``rounding.SAG_LDU`` of round. A part with prints on a round surface that won't lay
        on it that finely (``rounding.wrap`` leaves seams when the surface is cut much finer than the print is
        drawn) is cut again to each of ``rounding.WRAP_SAG_LDU`` in turn, and the first that lays it is kept: a
        printed head is then round to 0.01 LDU rather than left a 16 sided prism where it is printed.

        Without ``seams``, the slivers that close the gaps between rounded and straight edges for the voxel remesh
        (``rounding.seams``) are left out: they lie over the faces beside them, which stops an otherwise closed part
        from skipping the remesh. The part is then cut as finely as the last load with them cut it, and what that
        load found out about its prints is kept."""
        if not seams:
            wrapped, sag, laid, touch = (dict(self._wrapped), dict(self._sag), dict(self._laid), set(self._touch))
            self._seams = False
            try:
                with rounding.sag_of(self._sag.get(pid, rounding.sag())):
                    return self._load_part(pid)
            finally:
                self._seams = True
                self._wrapped, self._sag, self._laid, self._touch = wrapped, sag, laid, touch
        first = self._load_part(pid)
        self._sag[pid] = rounding.sag()
        if first is None or self._wrapped.get(pid) or pid not in self._touch:
            return first
        for ldu in rounding.WRAP_SAG_LDU:
            with rounding.sag_of(ldu):
                again = self._load_part(pid)
            if self._wrapped.get(pid):
                self._sag[pid] = ldu
                return again
        self._wrapped[pid] = False
        return first

    def _load_part(self, pid: str) -> tuple[np.ndarray, list[Hole]] | None:
        p = self.part_path(pid)
        if p is None:
            return None
        tris: list[np.ndarray] = []
        holes: list[Hole] = []
        self._arcs = []
        self._hand = [] if self.round_curves else None
        self._surfaces = {} if self.round_curves else None
        self._prims = []
        try:
            self._load(p, np.eye(4), tris, 0, set(), holes)
            arcs, hand, surfaces, prims = self._arcs, self._hand or [], list((self._surfaces or {}).values()), self._prims
        finally:
            self._arcs = self._hand = self._surfaces = None
            self._prims = []
        plain = [t for poly in hand for t in rounding.as_triangles(poly)]
        if not tris and not plain:
            return None
        out = _closed(np.array(tris + plain, dtype=np.float64).reshape(-1, 3, 3), arcs, self._seams)
        self._wrapped[pid] = False
        if hand and surfaces:
            out, tris, arcs, hand = self._wrap(pid, out, tris, arcs, hand, surfaces, prims)
        if hand:
            out = self._hand_curves(pid, out, tris, arcs, hand, self._seams)
        return out, holes

    def _wrap(self, pid: str, plain: np.ndarray, tris: list[np.ndarray], arcs: list[np.ndarray],
              hand: list[np.ndarray], surfaces: list[rounding.Surface], prims: list[_Prim]
              ) -> tuple[np.ndarray, list[np.ndarray], list[np.ndarray], list[np.ndarray]]:
        """The part with the polygons drawn on the facets of its cylinders and tori (the print on a minifigure head,
        and primitives drawn flat on them, its eyes) laid on the true surface (``rounding.wrap``), when that keeps
        it as closed as it was and its volume within ``HAND_VOLUME_CHANGE`` (``_as_closed``); else ``plain``.
        Returns the part, the triangles that are done with (``tris`` and the wrapped polygons), the arcs, and the
        polygons still as drawn."""
        if not rounding.touches(hand, surfaces):
            return plain, tris, arcs, hand
        self._touch.add(pid)
        flat_tris, flat_arcs, lifted, _ = _lift(prims, surfaces, tris, arcs)
        polys = hand + lifted
        laid, cut = rounding.wrap(polys, surfaces, np.array(flat_tris, dtype=np.float64).reshape(-1, 3, 3))
        if all(w is None for w in laid):
            return plain, tris, arcs, hand
        done = flat_tris + [t for w in laid if w is not None for t in w]
        rest = [poly for poly, w in zip(polys, laid, strict=True) if w is None]
        drawn = [t for poly in rest for t in rounding.as_triangles(poly)]
        wrapped = _closed(np.array(done + drawn, dtype=np.float64).reshape(-1, 3, 3), flat_arcs + cut, self._seams)
        if not _as_closed(pid, "prints laid on their surfaces", plain, wrapped):
            return plain, tris, arcs, hand
        self._wrapped[pid] = True
        self._laid[pid] = {poly.tobytes(): w for poly, w in zip(polys, laid, strict=True)}
        return wrapped, done, flat_arcs + cut, rest

    @staticmethod
    def _hand_curves(pid: str, plain: np.ndarray, tris: list[np.ndarray], arcs: list[np.ndarray],
                     hand: list[np.ndarray], seams: bool = True) -> np.ndarray:
        """The part with the circles drawn by hand cut round too (``rounding.hand_curves``), when that keeps it
        as closed as it was (open seams grow by at most ``HAND_OPEN_GROWTH``) and its volume within
        ``HAND_VOLUME_CHANGE``; else ``plain``, the part with them as drawn."""
        found = rounding.hand_curves(hand, np.array(tris, dtype=np.float64).reshape(-1, 3, 3))
        if found is None:
            return plain
        rounded = _closed(np.array(tris + found[0], dtype=np.float64).reshape(-1, 3, 3), arcs + found[1], seams)
        return rounded if _as_closed(pid, "hand-drawn curves", plain, rounded) else plain

    def pieces(self, pid: str, depth: int = 0) -> list[tuple[str, int]] | None:
        """The separate parts an LDraw shortcut is made of, as (part id, color code; 16 is the shortcut's own
        color), or None for a part that is one piece.

        A shortcut (``!LDRAW_ORG Shortcut``) is an assembly drawn as one file: ``73200b-f1`` "Minifigure Hips and Legs"
        is the hips and both legs, ``3815c01`` the same in an older form. Built whole they print as one lump, so a
        set builds the pieces instead. An old number that just points at one (``970c00``, moved to ``3815c01``) is
        followed. A shortcut with a sticker in it stays whole: the sticker is painted on the part it is stuck to. So
        does one drawn from more than ``MAX_REPEATS`` of the same piece: a cable of 310 ``ls10`` segments, a chain.
        """
        p = self.part_path(pid)
        if p is None or depth > 4:
            return None
        try:
            lines = p.read_text(encoding="latin-1").splitlines()
        except OSError:
            return None
        head = [ln.strip() for ln in lines if ln.strip().startswith("0")][:8]
        moved = bool(head) and head[0][1:].strip().startswith("~Moved to")
        shortcut = any(h.split()[1:2] == ["!LDRAW_ORG"] and "shortcut" in h.lower() for h in head if len(h.split()) > 2)
        if not (moved or shortcut):
            return None
        refs: list[tuple[str, int]] = []
        for raw in lines:
            t = raw.split()
            if len(t) < 15 or t[0] != "1":
                continue
            ref = " ".join(t[14:]).replace("\\", "/")
            sub_path = self.resolve(ref)
            if sub_path is None or sub_path.parent.name.lower() != "parts" or self._is_sticker(sub_path):
                return None          # a primitive, a subfile or a sticker: not a set of separate parts
            try:
                code = int(t[1])
            except ValueError:
                return None
            refs.append((sub_path.stem, code))
        if not refs:
            return None
        out: list[tuple[str, int]] = []
        for ref_id, code in refs:
            inner = self.pieces(ref_id, depth + 1)
            if inner is None:
                out.append((ref_id, code))
            else:
                out += [(i, code if c == MAIN_COLOR else c) for i, c in inner]
        if moved and len(out) == 1:
            return None              # an old number for one part: built as it is
        if max(Counter(i for i, _ in out).values()) > MAX_REPEATS:
            return None              # drawn from many short segments (a cable, a chain): one piece in real life
        return out

    def color(self, code: int) -> tuple[str, str] | None:
        """(name, ``#RRGGBB``) of a color code in the library's own color table, ``LDConfig.ldr``."""
        if self._colors is None:
            self._colors = {}
            try:
                lines = (self.root / "LDConfig.ldr").read_text(encoding="latin-1").splitlines()
            except OSError:
                lines = []
            for raw in lines:
                t = raw.split()
                if len(t) >= 7 and t[:2] == ["0", "!COLOUR"] and "CODE" in t and "VALUE" in t:
                    try:
                        self._colors[int(t[t.index("CODE") + 1])] = (t[2], t[t.index("VALUE") + 1].upper())
                    except (ValueError, IndexError):
                        continue
        return self._colors.get(code)

    def load_painted(self, pid: str) -> tuple[np.ndarray, np.ndarray] | None:
        if self.sag_ldu is None:
            return self._load_painted_sagged(pid)
        with rounding.sag_of(self.sag_ldu):
            return self._load_painted_sagged(pid)

    def _load_painted_sagged(self, pid: str) -> tuple[np.ndarray, np.ndarray] | None:
        """The polygons that have a color of their own: (triangles (N,3,3) in LDU, the LDraw color code of each).

        That is a printed pattern, or a piece that is always one color whatever color the part is. None when
        every polygon takes the part's color.
        """
        p = self.part_path(pid)
        if p is None:
            return None
        wrap = self.round_curves and self._prints_wrapped(pid)
        with rounding.sag_of(self._sag.get(pid, rounding.sag())):      # the print is cut as its surface was
            return self._load_painted(p, pid, wrap)

    def _load_painted(self, p: Path, pid: str, wrap: bool) -> tuple[np.ndarray, np.ndarray] | None:
        tris: list[np.ndarray] = []
        codes: list[int] = []
        self._hand, self._hand_codes = ([], []) if wrap else (None, [])
        self._surfaces = {} if wrap else None
        self._prims = []
        try:
            self._load(p, np.eye(4), tris, 0, set(), [], MAIN_COLOR, codes)
            hand, hand_codes, surfaces = self._hand or [], self._hand_codes, list((self._surfaces or {}).values())
            prims = self._prims
        finally:
            self._hand, self._hand_codes, self._surfaces = None, [], None
            self._prims = []
        if hand:
            # the print laid on the true surface just as ``load_part`` lays the part's shape
            tris, _, lifted, (codes, lifted_codes) = _lift(prims, surfaces, tris, [], codes)
            hand, hand_codes = hand + lifted, hand_codes + lifted_codes
            known = self._laid.pop(pid, {})
            if all(poly.tobytes() in known for poly in hand):
                laid = [known[poly.tobytes()] for poly in hand]
            else:
                laid, _ = rounding.wrap(hand, surfaces, np.array(tris, dtype=np.float64).reshape(-1, 3, 3))
            for poly, w, code in zip(hand, laid, hand_codes, strict=True):
                pieces = rounding.as_triangles(poly) if w is None else w
                tris += pieces
                codes += [code] * len(pieces)
        own = np.array(codes, dtype=np.int64) != MAIN_COLOR
        if not own.any():
            return None
        return np.array(tris, dtype=np.float64).reshape(-1, 3, 3)[own], np.array(codes, dtype=np.int64)[own]

    def _prints_wrapped(self, pid: str) -> bool:
        """Did ``load_part`` lay this part's prints on their surfaces (``_wrap``)?"""
        if pid not in self._wrapped:
            self.load_part(pid)
        return self._wrapped.get(pid, False)

    def _is_sticker(self, path: Path) -> bool:
        """Is this file a sticker on its own (a thin slab carrying a print), as a stickered part refers to?"""
        if self._read is not None:
            self._read.add(path)
        if path not in self._stickers:
            try:
                with open(path, encoding="latin-1") as f:
                    first = f.readline()
            except OSError:
                first = ""
            self._stickers[path] = first[1:].strip().lower().startswith("sticker") if first.startswith("0") else False
        return self._stickers[path]

    def _clip_bore(self, path: Path) -> np.ndarray | None:
        """The placement, inside a clip primitive, of the cylinder that is its bar bore (radius 4, 8 long)."""
        if self._read is not None:
            self._read.add(path)
        if path not in self._bores:
            found = None
            try:
                lines = path.read_text(encoding="latin-1").splitlines()
            except OSError:
                lines = []
            for raw in lines:
                t = raw.split()
                if len(t) >= 15 and t[0] == "1" and BORE.fullmatch(" ".join(t[14:]).lower()):
                    s = _placement(t)
                    if (abs(np.linalg.norm(s[:3, 0]) - BORE_RADIUS) < 0.1
                            and abs(np.linalg.norm(s[:3, 1]) - BORE_LENGTH) < 0.1):
                        found = s
                        break
            self._bores[path] = found
        return self._bores[path]

    def _bar_bore(self, path: Path) -> np.ndarray | None:
        """The placement, inside a stud primitive, of the whole cylinder of a bar's radius that is its bore (a
        hollow stud's); None for a solid stud."""
        if self._read is not None:
            self._read.add(path)
        key = ("bar", path)
        if key not in self._bores:
            found = None
            try:
                lines = path.read_text(encoding="latin-1").splitlines()
            except OSError:
                lines = []
            for raw in lines:
                t = raw.split()
                if len(t) >= 15 and t[0] == "1" and WHOLE_CYLINDER.fullmatch(" ".join(t[14:]).lower()):
                    s = _placement(t)
                    if (abs(np.linalg.norm(s[:3, 0]) - BORE_RADIUS) < 0.1 and abs(np.linalg.norm(s[:3, 2]) - BORE_RADIUS) < 0.1
                            and np.linalg.norm(s[:3, 1]) > 0.5):
                        found = s
                        break
            self._bores[key] = found
        return self._bores[key]

    def _round_info(self, path: Path, lines: list[str]) -> tuple[str, float, int] | None:
        """(how to round it, its largest radius in its own frame, segments in its full circle) for a circle
        primitive; None for any other file."""
        if path not in self._round:
            how = rounding.kind(path.name) if path.parent.name.lower() in PRIMITIVE_DIRS else None
            info = None
            if how:
                radius = 0.0
                for raw in lines:
                    t = raw.split()
                    n = {"3": 3, "4": 4}.get(t[0]) if t else None
                    if n and len(t) >= 2 + 3 * n:
                        v = np.array([float(x) for x in t[2:2 + 3 * n]]).reshape(n, 3)
                        radius = max(radius, float(np.hypot(v[:, 0], v[:, 2]).max()))
                sides = {"48": 48, "8": 8}.get(path.parent.name.lower(), 16)
                info = (how, radius, sides) if radius > 0 else None
            self._round[path] = info
        return self._round[path]

    def _own_polys(self, path: Path, lines: list[str]) -> tuple[list[np.ndarray], list[str]]:
        """A primitive's polygons in its own frame with their colors, when it has no sub-files; else none."""
        if path not in self._own:
            polys: list[np.ndarray] = []
            cols: list[str] = []
            for raw in lines:
                t = raw.split()
                if t[:1] == ["1"]:
                    polys, cols = [], []
                    break
                n = {"3": 3, "4": 4}.get(t[0]) if t else None
                if n and len(t) >= 2 + 3 * n:
                    polys.append(np.array([float(x) for x in t[2:2 + 3 * n]]).reshape(n, 3))
                    cols.append(t[1])
            self._own[path] = (polys, cols)
        return self._own[path]

    def _refine(self, path: Path, lines: list[str], how: str, scale: float, sides: int, tube: float
                ) -> tuple[np.ndarray, list[str], list[np.ndarray]]:
        """A circle primitive's polygons split to follow the true curve at ``scale`` (and ``tube``, for a torus: see
        ``rounding.refine``), in its own frame, with each triangle's color as the file writes it, and the edges
        that were cut."""
        key = (path, scale, tube, rounding.sag())
        if key not in self._refined:
            out: list[np.ndarray] = []
            cols: list[str] = []
            arcs: list[np.ndarray] = []
            for raw in lines:
                t = raw.split()
                n = {"3": 3, "4": 4}.get(t[0]) if t else None
                if not n or len(t) < 2 + 3 * n:
                    continue
                poly = np.array([float(x) for x in t[2:2 + 3 * n]]).reshape(n, 3)
                pieces = rounding.refine(poly, how, scale, sides, arcs, tube)
                out += pieces
                cols += [t[1]] * len(pieces)
            self._refined[key] = (np.array(out, dtype=np.float64).reshape(-1, 3, 3), cols, arcs)
        return self._refined[key]

    def _load(self, path: Path, xf: np.ndarray, tris: list[np.ndarray], depth: int,
              seen: set, holes: list[Hole], color: int = MAIN_COLOR, codes: list[int] | None = None) -> None:
        """Add ``path``'s triangles, placed by ``xf``. With ``codes``, also each triangle's color code:
        ``color`` is what the file was given, and a polygon or sub-file in the main color takes it."""
        if depth > MAX_DEPTH:
            return
        if self._read is not None:
            self._read.add(path)
        try:
            lines = path.read_text(encoding="latin-1").splitlines()
        except OSError:
            return
        info = self._round_info(path, lines) if self.round_curves else None
        prim: _Prim | None = None
        if self._surfaces is not None and path.parent.name.lower() in PRIMITIVE_DIRS:
            surface = rounding.Surface.of(path.name, xf, {"48": 48, "8": 8}.get(path.parent.name.lower(), 16))
            if surface is not None:
                self._surfaces.setdefault(surface.key, surface)
            elif (drawn := self._own_polys(path, lines))[0]:
                prim = _Prim((len(tris), 0), (len(self._arcs or []), 0), drawn, xf, color)
        if info is not None:
            how, radius, sides = info
            # how much the part enlarges the circle: the larger of the two scales across it (an ellipse)
            scale = round(max(float(np.linalg.norm(xf[:3, 0])), float(np.linalg.norm(xf[:3, 2]))), 4)
            # a torus's tube also runs along Y: the largest of the three scales
            tube = round(max(scale, float(np.linalg.norm(xf[:3, 1]))), 4) if how == "torus" else scale
            if rounding.splits(radius * max(scale, tube), sides) > 1:
                local, cols, arcs = self._refine(path, lines, how, scale, sides, tube)
                tris.extend(local @ xf[:3, :3].T + xf[:3, 3])
                if self._arcs is not None:
                    self._arcs += [a @ xf[:3, :3].T + xf[:3, 3] for a in arcs]
                if codes is not None:
                    codes += [_color(c, color) for c in cols]
                lines = [ln for ln in lines if not ln.split()[:1] or ln.split()[0] not in ("3", "4")]
        # polygons drawn in a part or subpart (never a primitive's) wait for ``load_part`` to find their curves
        hand = self._hand if path.parent.name.lower() not in PRIMITIVE_DIRS else None
        for raw in lines:
            t = raw.split()
            if not t or t[0] == "0":
                continue
            try:
                code = int(t[0])
            except ValueError:
                continue
            own = _color(t[1], color) if codes is not None and len(t) > 1 else color
            if code == 1 and len(t) >= 15:
                v = [float(x) for x in t[2:14]]
                sub = np.array([[v[3], v[4], v[5], v[0]], [v[6], v[7], v[8], v[1]],
                                [v[9], v[10], v[11], v[2]], [0.0, 0.0, 0.0, 1.0]])
                ref = " ".join(t[14:])
                m = xf @ sub
                kind = fit_kind(ref)
                if kind in ("ftube", "htube", "pin"):     # which primitive it is says where its webs go, how far its arc runs, or where a pin's lip and collar are
                    kind = kind + ":" + ref.replace("\\", "/").rsplit("/", 1)[-1].lower()[:-4]
                p = self.resolve_sub(ref)
                if kind == "clip":
                    bore = self._clip_bore(p) if p else None
                    if bore is not None:                   # the clip's bar bore, placed where the clip is
                        holes.append(("clip", m @ bore))
                elif kind:
                    holes.append((kind, m.copy()))
                    if kind == "stud" and p and (bore := self._bar_bore(p)) is not None:
                        holes.append(("barhole", m @ bore))    # a hollow stud: a bar goes in it
                elif path.parent.name.lower() not in PRIMITIVE_DIRS and _is_bar(ref, m):
                    holes.append(("bar", m.copy()))          # a part's own round cylinder of a bar's size
                if p and codes is None and self._is_sticker(p):
                    continue        # a sticker on a part adds its colors (load_painted), not its paper-thin slab
                if p:
                    key = (p, tuple(np.round(m.ravel(), 4)))
                    if key in seen:
                        continue
                    seen.add(key)
                    self._load(p, m, tris, depth + 1, seen, holes, own, codes)
            elif code == 3 and len(t) >= 11:
                tri = _xform(xf, np.array([float(x) for x in t[2:11]]).reshape(3, 3))
                if hand is not None:
                    hand.append(tri)
                    self._hand_codes.append(own)
                else:
                    tris.append(tri)
                    if codes is not None:
                        codes.append(own)
            elif code == 4 and len(t) >= 14:
                q = _xform(xf, np.array([float(x) for x in t[2:14]]).reshape(4, 3))
                if hand is not None:
                    hand.append(q)
                    self._hand_codes.append(own)
                else:
                    tris.append(q[[0, 1, 2]])
                    tris.append(q[[0, 2, 3]])
                    if codes is not None:
                        codes += [own, own]
        if prim is not None:
            self._prims.append(prim._replace(tris=(prim.tris[0], len(tris)),
                                             arcs=(prim.arcs[0], len(self._arcs or []))))


def _stamp(path: Path) -> list[int] | None:
    """A file's or folder's size and time, to tell when it changes; None when it isn't there."""
    try:
        st = path.stat()
    except OSError:
        return None
    return [st.st_size, st.st_mtime_ns]


@functools.cache
def _code_stamp() -> str:
    """The code that reads a part (this file, the curves' and the geometry's), so a new version of it reads every part again."""
    from cxscale.library import geometry as geometry_mod
    from cxscale.library import rounding as rounding_mod

    h = hashlib.sha256()
    for mod in (__file__, rounding_mod.__file__, geometry_mod.__file__):
        h.update(Path(mod).read_bytes())
    return h.hexdigest()[:16]


def _closed(tris: np.ndarray, arcs: list[np.ndarray], seams: bool = True) -> np.ndarray:
    """The part's triangles with the points cut on one circle joined and (with ``seams``) slivers where a rounded
    edge meets a face drawn with LDraw's straight sides (``rounding.join``, ``rounding.seams``)."""
    out, arcs = rounding.join(tris, arcs)
    if not seams:
        return out
    gaps = rounding.seams(out, arcs)
    return np.concatenate([out, gaps]) if len(gaps) else out


def _lift(prims: list[_Prim], surfaces: list[rounding.Surface], tris: list[np.ndarray], arcs: list[np.ndarray],
          codes: list[int] | None = None
          ) -> tuple[list[np.ndarray], list[np.ndarray], list[np.ndarray], tuple[list[int], list[int]]]:
    """The primitives drawn wholly on the facets of ``surfaces`` taken out of the part's triangles and cut edges
    (and color ``codes``, when given), to be wrapped as drawn by hand: (the triangles left, the arcs left, the
    primitives' polygons, (the codes left, the polygons' codes))."""
    none: tuple[list[np.ndarray], list[np.ndarray], list[np.ndarray], tuple[list[int], list[int]]] = (
        tris, arcs, [], (codes or [], []))
    if not prims or not surfaces:
        return none
    # most primitives are nowhere near a facet: one polygon each tells
    firsts = rounding.on_surfaces([_xform(p.xf, p.local[0][0]) for p in prims], surfaces)
    near = [p for p, ok in zip(prims, firsts, strict=True) if ok]
    if not near:
        return none
    placed = [p.polys() for p in near]
    ok = rounding.on_surfaces([poly for polys in placed for poly in polys], surfaces)
    lift, lifted, at = [], [], 0
    for p, polys in zip(near, placed, strict=True):
        if all(ok[at:at + len(polys)]):
            lift.append(p)
            lifted += polys
        at += len(polys)
    if not lift:
        return none
    drop_t = np.zeros(len(tris), dtype=bool)
    drop_a = np.zeros(len(arcs), dtype=bool)
    for p in lift:
        drop_t[p.tris[0]:p.tris[1]] = True
        drop_a[p.arcs[0]:p.arcs[1]] = True
    keep_codes = [c for c, d in zip(codes, drop_t, strict=True) if not d] if codes is not None else []
    return ([t for t, d in zip(tris, drop_t, strict=True) if not d], [a for a, d in zip(arcs, drop_a, strict=True) if not d],
            lifted, (keep_codes, [c for p in lift for c in p.codes()]))


def _as_closed(pid: str, what: str, plain: np.ndarray, changed: np.ndarray) -> bool:
    """Is ``changed`` as closed as ``plain`` (open seams grown by at most ``HAND_OPEN_GROWTH``), with its volume
    within ``HAND_VOLUME_CHANGE`` of it? When not, the log says why."""
    before, after = rounding.open_length(plain), rounding.open_length(changed)
    if after > before * (1 + HAND_OPEN_GROWTH) + 1e-3:
        log.debug("%s: %s left as drawn: open seams %.2f -> %.2f LDU", pid, what, before, after)
        return False
    v0, v1 = rounding.signed_volume(plain), rounding.signed_volume(changed)
    if abs(v1 - v0) >= HAND_VOLUME_CHANGE * abs(v0):
        log.debug("%s: %s left as drawn: volume %.1f -> %.1f LDU^3", pid, what, v0, v1)
        return False
    return True


def _color(text: str, inherited: int) -> int:
    """A line's color code. The main color (16) means "what this file was given"; ``0x2RRGGBB`` is a color
    given directly."""
    try:
        code = int(text, 0)
    except ValueError:
        return inherited
    return inherited if code == MAIN_COLOR else code


def _placement(t: list[str]) -> np.ndarray:
    """The 4x4 matrix of a type 1 line."""
    v = [float(x) for x in t[2:14]]
    return np.array([[v[3], v[4], v[5], v[0]], [v[6], v[7], v[8], v[1]], [v[9], v[10], v[11], v[2]],
                     [0.0, 0.0, 0.0, 1.0]])


def _xform(m: np.ndarray, v: np.ndarray) -> np.ndarray:
    return (m[:3, :3] @ v.T).T + m[:3, 3]
