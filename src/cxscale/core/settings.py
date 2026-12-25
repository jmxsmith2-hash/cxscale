"""What you set once: where LDraw, Blender and Bambu Studio are, your printer's bed, the estimate rates."""

from __future__ import annotations

import glob
import json
import os
import re
import shutil
import sys
import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path, PureWindowsPath

from pydantic import BaseModel, Field, ValidationError, field_validator

from cxscale.core.paths import home
from cxscale.core.scale import SCALES, check_scale, label
from cxscale.core.tolerance import (
    GRIP_MM,
    GRIP_RANGE,
    OFF_BY_DEFAULT,
    TESTED_JOINTS,
    Fits,
    Tolerance,
    check_fit,
    check_grip,
    check_joint,
    upgraded,
)

LDRAW_GUESSES = [
    r"C:\Program Files\Studio 2.0\ldraw",
    r"C:\Program Files (x86)\Studio 2.0\ldraw",
    r"C:\LDraw",
    str(Path.home() / "LDraw"),
    "/Applications/Studio 2.0/ldraw",           # BrickLink Studio on a Mac
    str(Path.home() / "ldraw"),
    "/usr/share/ldraw",                         # Debian and Ubuntu's ldraw-parts, Fedora's ldraw-library
    "/usr/local/share/ldraw",
]
def blender_guesses(platform: str | None = None, env: Mapping[str, str] | None = None) -> list[str]:
    """Where Blender usually is, per system: file patterns (``*`` stands for a version) and ``PATH:name`` for a
    program found on the PATH. The newest version of a pattern wins (by number)."""
    platform = platform or sys.platform
    env = os.environ if env is None else env
    if platform.startswith("win"):
        bases = [env.get(k, "") for k in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)")] + [
            r"C:\Program Files", str(Path(env["LOCALAPPDATA"]) / "Programs") if env.get("LOCALAPPDATA") else ""]
        out = [str(PureWindowsPath(b) / "Blender Foundation" / "Blender *" / "blender.exe") for b in bases if b]
        return list(dict.fromkeys(out)) + ["PATH:blender.exe"]
    if platform == "darwin":
        return ["/Applications/Blender.app/Contents/MacOS/Blender",
                str(Path.home() / "Applications" / "Blender.app" / "Contents" / "MacOS" / "Blender"),
                "PATH:blender"]
    return ["PATH:blender", "/usr/bin/blender", "/usr/local/bin/blender", "/snap/bin/blender",
            "/var/lib/flatpak/exports/bin/org.blender.Blender",
            str(Path.home() / ".local/share/flatpak/exports/bin/org.blender.Blender"),
            "/opt/blender*/blender"]


BLENDER_GUESSES = blender_guesses()
BAMBU_GUESSES = [
    r"C:\Program Files\Bambu Studio\bambu-studio.exe",
    r"C:\Program Files (x86)\Bambu Studio\bambu-studio.exe",
    "/Applications/BambuStudio.app/Contents/MacOS/BambuStudio",
    "/usr/bin/bambu-studio",
    "/usr/local/bin/bambu-studio",
    "/var/lib/flatpak/exports/bin/com.bambulab.BambuStudio",                  # Flathub, for every user ...
    str(Path.home() / ".local/share/flatpak/exports/bin/com.bambulab.BambuStudio"),   # ... or just this one
]


PLATE_GAP_RANGE = (2.0, 30.0)     # mm between parts on a plate
CLOTH_RANGE = (0.0, 3.0)          # mm a cloth part (a cape) is made at least (0: as LDraw draws it)
BED_TEMP_RANGE = (0, 120)         # degrees C a bed can be set to (``bed_temp_c``)

# The time estimate, fitted to Bambu Studio slicing three parts at 1x, 2.5x and 5x for the P2S (0.20mm Standard,
# PLA), and a plate of four of each: about 9 mm3 a second, 0.19 min for each mm of a part's height, and 7.5 min
# for the printer's start before each plate. Version 1 was 6 mm3 a second and nothing else.
FLOW = 9.0
OLD_FLOW = 6.0
ESTIMATE_VERSION = 2


NOZZLES = (0.2, 0.4, 0.6, 0.8)    # the nozzle sizes Bambu Lab printers have presets for


def check_nozzle(v: float) -> float:
    """A nozzle size in mm, one of ``NOZZLES``, or ValueError."""
    for n in NOZZLES:
        if abs(float(v) - n) < 1e-6:
            return n
    raise ValueError(f"a nozzle is {', '.join(f'{n:g}' for n in NOZZLES)} mm, not {v:g}")


# What belongs to one printer and filament: switching printers swaps these, and nothing else.
PRINTER_FIELDS = ("bambu_model", "nozzle_mm", "bed_mm", "ams_slots", "filament_density_g_cm3", "flow_mm3_per_s", "spool_price", "spool_g",
                  "clearance_by_scale", "joint_clearance_by_scale", "pin_grip_by_scale")
TESTED = ("clearance_by_scale", "joint_clearance_by_scale", "pin_grip_by_scale")     # what a fit test fills in


def _check_scales(v: dict) -> dict:
    valid = {label(s) for s in SCALES}
    bad = [k for k in v if k not in valid]
    if bad:
        raise ValueError(f"not scales (1x to 10x in steps of 0.5, or 3.24x): {', '.join(bad)}")
    return v


def _check_joints(v: dict) -> dict[str, Fits]:
    """Each scale's parts with a clearance of their own, in mm; saved before as preset names, they are upgraded."""
    _check_scales(v)
    for each in v.values():
        for j in each:
            check_joint(j)
    return {k: upgraded(each) for k, each in v.items() if each}


def _check_grips(v: dict[str, float]) -> dict[str, float]:
    _check_scales(v)
    return {k: check_grip(g) for k, g in v.items()}


class Printer(BaseModel):
    """One printer with one filament: its bed, its AMS, and the clearance its fit tests chose at each scale."""
    bambu_model: str = ""
    nozzle_mm: float = 0.4
    bed_mm: tuple[float, float, float] = (256.0, 256.0, 256.0)
    ams_slots: int = Field(4, ge=1)
    filament_density_g_cm3: float = Field(1.24, gt=0)
    flow_mm3_per_s: float = Field(FLOW, gt=0)
    spool_price: float = Field(0.0, ge=0)
    spool_g: float = Field(1000.0, gt=0)
    clearance_by_scale: dict[str, Tolerance] = {}
    joint_clearance_by_scale: dict[str, Fits] = {}
    pin_grip_by_scale: dict[str, float] = {}     # how hard a pin's lip grips at each scale, from a fit test (mm)

    @field_validator("pin_grip_by_scale")
    @classmethod
    def _grips(cls, v: dict[str, float]) -> dict[str, float]:
        return _check_grips(v)

    @field_validator("clearance_by_scale")
    @classmethod
    def _scales(cls, v: dict[str, Tolerance]) -> dict[str, Tolerance]:
        return _check_scales(v)

    @field_validator("joint_clearance_by_scale", mode="before")
    @classmethod
    def _joints(cls, v: dict) -> dict[str, Fits]:
        return _check_joints(v)

    @field_validator("nozzle_mm")
    @classmethod
    def _nozzle(cls, v: float) -> float:
        return check_nozzle(v)


class Settings(BaseModel):
    ldraw_dir: str = ""        # empty: LDRAW_DIR, else the first folder in LDRAW_GUESSES that exists
    blender_path: str = ""     # empty: BLENDER, else the newest Blender in BLENDER_GUESSES
    bambu_studio_path: str = ""    # empty: BAMBU_STUDIO, else the first in BAMBU_GUESSES (the window opens plates in it)
    bambu_model: str = ""      # the Bambu Lab printer projects are written for ("A1 mini"); empty: the one the bed says, else the P2S
    nozzle_mm: float = 0.4     # its nozzle: projects get that nozzle's presets, and the estimate its speed
    bed_mm: tuple[float, float, float] = (256.0, 256.0, 256.0)
    plate_gap_mm: float = Field(6.0, ge=PLATE_GAP_RANGE[0], le=PLATE_GAP_RANGE[1])   # space kept between parts on a plate: smaller fits more, brims and supports need more
    cloth_min_mm: float = Field(0.8, ge=CLOTH_RANGE[0], le=CLOTH_RANGE[1])   # a cloth part (a cape, a skirt) thinner than this is made this thick (four 0.2 mm layers); 0: as drawn
    bed_temp_c: int | None = Field(None, ge=BED_TEMP_RANGE[0], le=BED_TEMP_RANGE[1])   # every plate type's bed temperature, first layer and the rest, for every filament; None: each filament preset's own (Generic PLA: 55 on textured PEI)
    ams_slots: int = Field(4, ge=1)   # filaments the printer can change between in one print
    merge_prints: bool = True  # a print with more colors than ams_slots has its closest merged to fit; off keeps every color (Bambu Studio asks for a spool swap)
    split_big: bool = True     # a part too big for the bed is also cut into pieces that fit, with pins to line them up (outputs/split.py)
    plates_by_step: bool = False   # a set with building steps gets its plates in step order (sets/stepplates.py)
    step_files: bool = False       # ... and each step a 3MF of its own, with as many plates as it needs (plates/steps/)
    voxel_mm_per_scale: float = Field(0.06, gt=0)  # remesh voxel = this x scale (0.12 mm at 2x)
    max_triangles: int = Field(20000, gt=0)       # a part with more is decimated down to this: more made every step after Blender slower
    remesh_adaptivity: float = Field(0.05, ge=0, lt=1)   # Blender keeps fewer faces where a part is flat (0: none)
    remesh_snap_voxels: float = Field(1.5, ge=0, le=4)   # after the remesh, corners move onto LDraw's surface when it is this many voxels away or less (0: off)
    draft: bool = False        # draft parts: curves less finely rounded, and not refined onto LDraw's surface after the remesh (faster, smaller files; the same clearance)
    remesh_refine_mm_per_scale: float = Field(0.001, ge=0)   # the solid is refined onto LDraw's surface to within this x scale (0.002 mm at 2x; 0: off)
    max_voxels_across: int = Field(700, ge=100)   # a part is never remeshed finer than this many voxels along its longest side
    filament_density_g_cm3: float = Field(1.24, gt=0)   # PLA
    infill_factor: float = Field(0.45, gt=0, le=1)      # printed share of a part's volume when its surface isn't known
    shell_mm: float = Field(0.9, ge=0, le=10)           # printed solid under a part's surface: 2 walls of 0.42 mm, and the top and bottom skins
    sparse_infill: float = Field(0.15, ge=0, le=1)      # the infill inside that shell (Bambu Studio's 0.20mm Standard: 15%)
    prebuild_min_free_gb: float = Field(20.0, ge=0)     # the library pre-build stops when the disk has less free than this
    flow_mm3_per_s: float = Field(FLOW, gt=0)           # average deposited volume per second, for the time estimate
    minutes_per_mm: float = Field(0.19, ge=0)           # ... and the time each mm of a part's height adds (layer changes, cooling)
    plate_start_minutes: float = Field(7.5, ge=0)       # ... and the printer's own start (heating, leveling) before each plate
    estimate_version: int = ESTIMATE_VERSION            # the time estimate these settings were saved under (see load)
    spool_price: float = Field(0.0, ge=0)                # what a spool of the filament costs (0: costs aren't shown)
    spool_g: float = Field(1000.0, gt=0)                 # ... and the filament on it, in grams
    filament_on_hand: dict[str, float] = {}              # color -> grams of it you have (a color not here isn't counted)
    currency: str = Field("$", max_length=4)             # put before a cost: "$", "€", "£", "kr " ...
    emblem_svg: str = ""                                 # an SVG engraved in every stud top; empty: plain studs
    emblem_min_scale: float = Field(1.0, ge=1)           # parts scaled this much or more get the emblem (1: every stud)
    emblem_depth_mm: float = Field(0.6, gt=0, le=2)      # how deep it is cut
    # the clearance this printer and filament fit best at each scale ("3.24x": "tight"), from a fit test; a set's
    # own choice for a scale comes first, then this, then the set's clearance for every scale
    clearance_by_scale: dict[str, Tolerance] = {}
    # ... and the parts of a brick with a clearance of their own there, in mm a wall ("3.24x": {"pin": 0.15}), from a
    # fit test or set by hand (core.tolerance.JOINTS); a set's own number for a part comes first
    joint_clearance_by_scale: dict[str, Fits] = {}
    # ... and how far a Technic pin's lip stands proud of its hole at each scale ("3.24x": 0.12), from a fit test;
    # a scale with none takes ``pin_grip_mm`` (library/pins.py)
    pin_grip_by_scale: dict[str, float] = {}
    pin_grip_mm: float = Field(GRIP_MM, ge=GRIP_RANGE[0], le=GRIP_RANGE[1])
    phone_alert_url: str = ""        # an ntfy topic's address: a long build that finishes or stops says so there (core/phone.py)
    phone_alert_minutes: float = Field(5.0, ge=0)        # ... a build that took at least this long
    rebrickable_api_key: str = ""    # fetches a set's parts list by number (rebrickable.com: Settings, API); or REBRICKABLE_API_KEY
    printer: str = ""                                    # the printer in use ("" until you name one)
    printers: dict[str, Printer] = {}                    # every named printer; the one in use is kept in step

    @field_validator("filament_on_hand")
    @classmethod
    def _on_hand(cls, v: dict[str, float]) -> dict[str, float]:
        # a color saved before colors were spelled the American way (light-bluish-grey) under today's name
        from cxscale.sets.colors import renamed
        return {renamed(k): g for k, g in v.items()}

    @field_validator("clearance_by_scale")
    @classmethod
    def _scales(cls, v: dict[str, Tolerance]) -> dict[str, Tolerance]:
        return _check_scales(v)

    @field_validator("joint_clearance_by_scale", mode="before")
    @classmethod
    def _joints(cls, v: dict) -> dict[str, Fits]:
        return _check_joints(v)

    @field_validator("nozzle_mm")
    @classmethod
    def _nozzle(cls, v: float) -> float:
        return check_nozzle(v)

    @field_validator("pin_grip_by_scale")
    @classmethod
    def _grips(cls, v: dict[str, float]) -> dict[str, float]:
        return _check_grips(v)

    def pin_grip(self, scale: float) -> float:
        """How far a Technic pin's lip stands proud of its hole at ``scale`` (mm): the fit test's, else ``pin_grip_mm``."""
        return self.pin_grip_by_scale.get(label(scale), self.pin_grip_mm)

    def joint_clearances(self, scale: float) -> Fits:
        """The parts the printer in use has a clearance of their own for at ``scale``, in mm."""
        return dict(self.joint_clearance_by_scale.get(label(scale), {}))

    def current_printer(self) -> Printer:
        return Printer(**{f: getattr(self, f) for f in PRINTER_FIELDS})


def _file() -> Path:
    return home() / "settings.json"


_SET_ASIDE: set[tuple[str, int]] = set()     # the bad settings files already kept and told of: where, and their text


def load() -> Settings:
    """The settings saved, or the defaults. A setting that can't be used (a number out of range, typed in by hand) is
    left out alone, not every other one with it: the next save would write the defaults over every printer and its
    fit-tested clearances. The file as it was is kept beside it first, as ``settings.bad.json``."""
    path = _file()
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return Settings()
    try:
        data = json.loads(text)
    except ValueError:
        _set_aside(path, text, "it isn't JSON")
        return Settings()
    if not isinstance(data, dict):
        _set_aside(path, text, "it isn't a set of settings")
        return Settings()
    data, dropped = _upgraded(data), []
    for _ in range(100):
        try:
            settings = Settings.model_validate(data)
        except ValidationError as e:
            data, gone = _without(data, [tuple(err["loc"]) for err in e.errors()])
            if not gone:
                break
            dropped += gone
            continue
        if dropped:
            _set_aside(path, text, "left out what CXscale can't use: " + ", ".join(dict.fromkeys(dropped)))
        return settings
    _set_aside(path, text, "CXscale can't use it")
    return Settings()


def _without(data: dict, locs: list[tuple]) -> tuple[dict, list[str]]:
    """``data`` less the setting at the end of each place pydantic found wrong (``printers.P1S.bed_mm``): the last
    name along it that is a key, so a list or a pair goes whole and back to its default."""
    data = json.loads(json.dumps(data))
    gone: list[str] = []
    for loc in locs:
        node: object = data
        last: tuple[dict, object] | None = None
        names: list[str] = []
        for part in loc:
            if not isinstance(node, dict) or part not in node:
                break
            last, names = (node, part), names + [str(part)]
            node = node[part]
        if last is not None and last[1] in last[0]:
            del last[0][last[1]]
            gone.append(".".join(names))
    return data, gone


def _set_aside(path: Path, text: str, why: str) -> None:
    """Keep the settings file as it was beside it, once, and say so: nothing in it is lost to a save after."""
    key = (str(path), hash(text))
    if key in _SET_ASIDE:
        return
    _SET_ASIDE.add(key)
    bad = path.with_name("settings.bad.json")
    try:
        if not bad.is_file() or bad.read_text(encoding="utf-8") != text:
            bad.write_text(text, encoding="utf-8")
        kept = f"; the file as it was is kept as {bad}"
    except OSError:
        kept = ""
    print(f"settings.json: {why}{kept}", file=sys.stderr)


def _upgraded(data: dict) -> dict:
    """Settings saved under the first time estimate keep its 6 mm3 a second wherever it was left as it came (every
    file stores it); that moves to the new rate. A rate you set yourself stays."""
    if data.get("estimate_version", 1) >= ESTIMATE_VERSION:
        return data
    data = dict(data, estimate_version=ESTIMATE_VERSION)
    if data.get("flow_mm3_per_s") == OLD_FLOW:
        data["flow_mm3_per_s"] = FLOW
    printers = data.get("printers")
    if isinstance(printers, dict):
        data["printers"] = {n: dict(p, flow_mm3_per_s=FLOW) if isinstance(p, dict) and p.get("flow_mm3_per_s") == OLD_FLOW
                            else p for n, p in printers.items()}
    return data


BED_RANGE = (20.0, 2000.0)      # mm each way: a bed outside this is a typing slip, not a printer


def check_bed(bed) -> tuple[float, float, float]:
    """A bed's width, depth and height in mm, or ValueError saying what's wrong."""
    w, d, h = (float(v) for v in bed)
    lo, hi = BED_RANGE
    if not all(lo <= v <= hi for v in (w, d, h)):
        raise ValueError(f"a bed is {lo:g} to {hi:g} mm each way, not {w:g} x {d:g} x {h:g}")
    return (w, d, h)


LOCK = threading.RLock()        # held while the settings are written, and by changing()


def save(settings: Settings) -> None:
    """Write the settings, checked first (settings that can't be read back would be the defaults: every printer
    lost) and whole or not at all."""
    if settings.printer:            # the printer in use always has what you last set
        settings.printers[settings.printer] = settings.current_printer()
    text = Settings.model_validate(settings.model_dump()).model_dump_json(indent=2)
    path = _file()
    tmp = path.with_name(f".{path.name}.{os.getpid()}-{threading.get_ident()}.tmp")   # one each: saves can overlap
    with LOCK:
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)


@contextmanager
def changing() -> Iterator[Settings]:
    """Load, change and save the settings as one step, so two jobs finishing together (the LDraw and Blender
    downloads) don't each save over what the other just set."""
    with LOCK:
        s = load()
        yield s
        save(s)


PRINTER_NAME = re.compile(r"^[^\x00-\x1f]{1,40}$")


def use_printer(name: str) -> Settings:
    """Switch to the printer ``name``; a new name starts as a copy of the printer in use (bed, AMS, rates),
    with no fit-tested clearances of its own, except the first name given: that one names the printer you
    have been using, so it keeps its fit tests."""
    name = name.strip()
    if not PRINTER_NAME.match(name):
        raise ValueError("a printer's name is 1 to 40 characters")
    s = load()
    if s.printer:
        s.printers[s.printer] = s.current_printer()
    chosen = s.printers.get(name) or s.current_printer().model_copy(
        update={f: {} for f in TESTED} if s.printer else {})
    for f in PRINTER_FIELDS:
        setattr(s, f, getattr(chosen, f))
    s.printer = name
    save(s)
    return s


def remove_printer(name: str) -> Settings:
    """Forget a printer. The one in use can't be removed: switch to another first."""
    name = name.strip()
    s = load()
    if name == s.printer:
        raise ValueError(f"{name!r} is the printer in use; switch to another first")
    if name not in s.printers:
        raise KeyError(name)
    del s.printers[name]
    save(s)
    return s


def ldraw_dir(settings: Settings | None = None) -> Path | None:
    """The LDraw library folder (the one holding ``parts`` and ``p``), or None."""
    s = settings or load()
    for cand in (s.ldraw_dir, os.environ.get("LDRAW_DIR", ""), *LDRAW_GUESSES):
        if cand and (Path(cand) / "parts").is_dir():
            return Path(cand)
    return None


def _by_number(path: str) -> list[tuple[int, int | str]]:
    """Sorts names so that the numbers in them count as numbers: Blender 4.10 comes after Blender 4.2."""
    return [(0, int(piece)) if piece.isdigit() else (1, piece) for piece in re.split(r"(\d+)", path)]


def blender_path(settings: Settings | None = None) -> Path | None:
    s = settings or load()
    for cand in (s.blender_path, os.environ.get("BLENDER", "")):
        if cand and Path(cand).is_file():
            return Path(cand)
    for pattern in BLENDER_GUESSES:
        if pattern.startswith("PATH:"):
            on_path = shutil.which(pattern[5:])
            if on_path:
                return Path(on_path)
            continue
        hits = sorted(glob.glob(pattern), key=_by_number)
        if hits:
            return Path(hits[-1])
    return None


def bambu_studio(settings: Settings | None = None) -> Path | None:
    """Bambu Studio's program, or None: the setting, else BAMBU_STUDIO, else where it installs itself."""
    s = settings or load()
    for cand in (s.bambu_studio_path, os.environ.get("BAMBU_STUDIO", ""), *BAMBU_GUESSES):
        if cand and Path(cand).is_file():
            return Path(cand)
    return None


def set_clearance(scale: float, tol: Tolerance | None, joint: str | None = None) -> Settings:
    """The printer in use fits ``tol`` best at ``scale`` (from a fit test); None forgets it.

    Without ``joint`` it is for every joint, and the numbers that the fit test's joints were given on their own are
    forgotten, but not that of a part the number for all doesn't touch (a bar). With ``joint`` it is for
    that joint alone; the fit test's ``studs`` goes to the tubes too, since its stud plate and tube cap share it.
    """
    if joint is not None:
        check_joint(joint)
        mm = None if tol is None else tol.mm
        s = set_fit([scale], joint, mm)
        return set_fit([scale], "tubes", mm) if joint == "studs" else s
    s = load()
    key = label(check_scale(scale))
    each = {j: v for j, v in s.joint_clearance_by_scale.get(key, {}).items()
            if j not in TESTED_JOINTS or j in OFF_BY_DEFAULT}
    if each:            # a part the number for all doesn't touch (a bar), given one of its own, keeps it
        s.joint_clearance_by_scale[key] = each
    else:
        s.joint_clearance_by_scale.pop(key, None)
    if tol is None:
        s.clearance_by_scale.pop(key, None)
    else:
        s.clearance_by_scale[key] = tol
    save(s)
    return s


TECHNIC = ("pin", "axle")   # the joints set_technic gives a clearance apart from the studs


def set_fit(scales: list[float], joint: str, mm: float | str | None) -> Settings:
    """Part ``joint`` of a brick gets ``mm`` a wall at each of ``scales`` on the printer in use (a number, or a
    preset's name); None: it takes what it gets without a number again there (``tolerance.default_mm``)."""
    check_joint(joint)
    value = None if mm is None else check_fit(mm)
    s = load()
    for scale in scales:
        key = label(check_scale(scale))
        each = s.joint_clearance_by_scale.setdefault(key, {})
        if value is None:
            each.pop(joint, None)
        else:
            each[joint] = value
        if not each:
            del s.joint_clearance_by_scale[key]
    save(s)
    return s


def set_technic(scales: list[float], tol: Tolerance | None) -> Settings:
    """Technic pins and axles get ``tol`` at each of ``scales`` on the printer in use, whatever the studs have;
    None: they take the studs' clearance again there."""
    for j in TECHNIC:
        s = set_fit(scales, j, None if tol is None else tol.mm)
    return s


def set_pin_grip(scales: list[float], grip: float | None, tested: bool = False) -> Settings:
    """Technic pins' lips stand ``grip`` mm proud of their holes. With ``tested`` it is what a fit test found for
    the printer in use at each of ``scales`` (None forgets it there); without, it is the grip for every scale
    (``scales`` is not looked at, and None puts the default back)."""
    s = load()
    if tested:
        for scale in scales:
            key = label(check_scale(scale))
            if grip is None:
                s.pin_grip_by_scale.pop(key, None)
            else:
                s.pin_grip_by_scale[key] = check_grip(grip)
    else:
        s.pin_grip_mm = GRIP_MM if grip is None else check_grip(grip)
    save(s)
    return s


def rebrickable_key(settings: Settings | None = None) -> str:
    """The Rebrickable API key: the setting, else REBRICKABLE_API_KEY, else ""."""
    s = settings or load()
    return s.rebrickable_api_key.strip() or os.environ.get("REBRICKABLE_API_KEY", "").strip()
