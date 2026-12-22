"""What a set's build is: the report it keeps (its parts, plates and pieces too big for the bed), where it goes, the
names of its folders and files, its filament slots, and the set as it is built (shortcuts split, cloth laid flat)."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, field_validator

from cxscale.core import settings as settings_mod
from cxscale.core.paths import builds_dir
from cxscale.core.scale import label
from cxscale.core.tolerance import Tolerance, check_fit
from cxscale.library.build import PartResult
from cxscale.library.ldraw import MAIN_COLOR, Library
from cxscale.outputs import bambu
from cxscale.outputs.threemf import Filament
from cxscale.sets import colors
from cxscale.sets.model import FIGURE_STEP, SetDef

OPEN_PART = ("the solid came out with holes in its surface, so it got no clearance (holes, studs and joints are "
             "the original size and may not fit); check it in your slicer")


class PlatePart(BaseModel):
    id: str
    name: str
    copies: int
    supports: bool = False          # its own Bambu Studio settings turn supports on for it
    brim: bool = False              # ... and a brim around it
    across_deg: float | None = None     # lies across the plate at this angle (it fits no other way)
    piece: str = ""                 # one piece of a part too big for the bed ("piece 2 of 3", "pin"), else ""
    color: str = ""                 # its color when the plate has several (plates by step), else "": the plate's
    material: str = "PLA"           # "TPU": a cloth part, printed flat in TPU

    @field_validator("color")
    @classmethod
    def _color(cls, v: str) -> str:
        return colors.renamed(v)          # a build made before colors were spelled the American way


class PlateInfo(BaseModel):
    """One plate: its number in the set (plates are numbered through the whole set), its one color, the file and
    the plate of that file that holds it, and the copies of each part on it."""
    number: int
    color: str                      # its color; with several (plates by step), the one most of its pieces are
    file: str
    file_plate: int
    pieces: int
    parts: list[PlatePart]
    colors: list[str] = []          # every color on it, when it has more than one
    steps: list[int] = []           # plates by step: the building steps (1 is the first) its pieces are for
    step_labels: list[str] = []     # ... and what those steps are called ("Minifigure 1", "7": SetDef.step_labels)
    by_object: bool = False         # printed one piece at a time (Bambu Studio's "by object"): one change a piece
    material: str = "PLA"           # "TPU": the cloth parts' plates, each its own (its slot is the printer's TPU)
    minifigure: bool = False        # it has mini figure parts, and nothing else

    @field_validator("color")
    @classmethod
    def _color(cls, v: str) -> str:
        return colors.renamed(v)

    @field_validator("colors")
    @classmethod
    def _colors(cls, v: list[str]) -> list[str]:
        return [colors.renamed(c) for c in v]

    @property
    def all_colors(self) -> list[str]:
        return self.colors or [self.color]


class BuiltPart(BaseModel):
    id: str
    name: str
    color: str
    qty: int
    status: str
    material: str = "PLA"           # "TPU" for a cloth part (a cape, a skirt), built flat: ``flat_cloth``
    file_3mf: str | None = None
    dims_mm: list[float] | None = None
    holes_cleared: int = 0
    studs_eased: int = 0
    tubes_eased: int = 0
    teeth_eased: int = 0
    sockets_eased: int = 0
    clips_eased: int = 0
    walls_eased: int = 0
    tubeholes_eased: int = 0
    bars_eased: int = 0
    wheelpins_eased: int = 0
    barholes_eased: int = 0
    grips_eased: int = 0
    joints_cut: list[str] = []      # a minifigure part: the parts room was cut for (sets/minifigures.py)
    watertight: bool = False
    cached: bool = False
    fits_bed: bool | None = None
    ldraw_id: str | None = None
    grams_each: float = 0.0
    minutes_each: float = 0.0
    orientation: str = ""          # how it stands on the plate: studs up, on its back, upside down, on its side ...
    supports: bool = False          # printed with supports (library.orient.needs_support), in every file it is in
    brim: bool = False              # printed with a brim (library.orient.needs_brim)
    support_mm2: float = 0.0        # what the slicer would support, standing this way
    across_deg: float | None = None     # too long for a plate straight: it lies across at this angle
    on_plates: int = 0              # copies on the plates
    too_big: int = 0                # copies too big for a plate: their own file only
    pieces: int = 0                 # too big for the bed, so each copy is cut into this many pieces (outputs/split.py)
    pins: int = 0                   # ... joined by this many pins each
    pin_mm: list[float] = []        # the pin's width and length
    glued_cuts: int = 0             # cuts with no room for a pin: glued only
    piece_shares: list[float] = []  # how much of the part each piece is, piece 1 (the biggest) first
    pieces_file: str | None = None  # the pieces and pins, ready to print, from the build's folder
    plate_numbers: list[int] = []
    # a part with a print, on each plate it is on (its copies share them): the filament changes, the grams purged
    # and the hours they take (``printcost``, worked out before slicing: rough)
    print_changes: int = 0
    print_purge_g: float = 0.0
    print_hours: float = 0.0
    plain: bool = False             # printed plain, in its own color, as the set asks (``SetDef.plain``)
    error: str | None = None


class SetBuild(BaseModel):
    set_id: str
    set_name: str
    scale: float
    scale_label: str
    clearance: str
    clearance_mm: float
    joint_clearances: dict[str, float] = {}  # the parts cut with a clearance of their own, mm a wall (core.tolerance.JOINTS)
    mm_per_ldu: float
    out_dir: str
    draft: bool = False                     # draft parts (``Settings.draft``): less exact curves, quicker
    bed_mm: tuple[float, float, float]
    flow_mm3_per_s: float = 0.0             # the rate its print times were worked out at (0: a build from before)
    parts: list[BuiltPart]
    missing: list[dict]
    warnings: list[str]
    totals: dict[str, float]
    plate_gap_mm: float = 6.0
    plates: list[PlateInfo] = []
    accounting: dict[str, int] = {}     # pieces, on_plates, too_big, not_printable, plates, missing_parts
    plate_summary: str = ""
    instructions: str | None = None     # the building instructions' page, from the build's folder (a set imported from a model, with plates)
    plate_files: list[str] = []         # the file(s) holding every plate, in order: one for each 36 plates (Bambu Studio's most)
    minifigure_files: list[str] = []     # what the minifigures folder holds, from the build's folder: each part, and the plates
    timings: dict[str, float] = {}    # seconds each stage took: solids, cut, minifigure_joints, files, plates, total
    fingerprint: str = ""             # what it was built from (``_fingerprint``): the same again needs no build
    fingerprint_of: dict[str, str] = {}   # ... piece by piece (``_fingerprint_of``), to say what changed next time
    unchanged: bool = False           # nothing changed since the last build, so its files were kept as they were
    built_again_for: list[str] = []   # what changed since the last build of the same set, scale and clearance (``_why``)

    @field_validator("joint_clearances", mode="before")
    @classmethod
    def _joints(cls, v: dict) -> dict[str, float]:
        """A build made before kept each joint's preset name (``"easy"``)."""
        return {j: check_fit(c) for j, c in v.items()}


def out_folder(set_id: str, scale: float, tol: Tolerance, draft: bool | None = None) -> Path:
    """Where a build of the set at this scale and clearance goes; a draft build (``draft``, else the settings'
    ``draft``) has its own folder, so it never stands in for the full one."""
    if draft is None:
        draft = settings_mod.load().draft
    return builds_dir() / set_id / (f"{label(scale)}-{tol.value}" + ("-draft" if draft else ""))


ALL_FOLDER = "all_parts"        # every part again, in one folder, beside the color folders
PLATES_FOLDER = "plates"        # one file per color with all its parts in it, and one with every color
MINIFIGURE_FOLDER = "minifigures"     # the minifigure parts again (body, hair, accessories), and minifigures.3mf with them all
MINIFIGURE_PLATES = "minifigures.3mf"
ALL_COLORS = "all_colors"
BY_STEP = "by_step"            # plates by building step: the one plate file, in building order
STEPS_FOLDER = "steps"         # plates by building step, a file for each step: plates/steps/step-001.3mf ...
NOT_IN_A_STEP = "not_in_a_step"     # ... and the pieces no step adds (spares), after the last


def step_sheet(step: int, stems: list[str]) -> str:
    """The plate file (under ``plates``, no ".3mf") of a step (0 is the first) when each step has its own file:
    ``stems`` are the steps' names (``SetDef.step_stems``), the pieces in no step after the last."""
    return f"{STEPS_FOLDER}/" + (NOT_IN_A_STEP if step >= len(stems) else stems[step])


def steps_text(labels: list[str]) -> str:
    """Some steps by name: "Minifigure 1, steps 1-3", "step 7"."""
    figs = [lab for lab in labels if lab.startswith(FIGURE_STEP)]
    rest = [lab for lab in labels if not lab.startswith(FIGURE_STEP)]
    said = f"step {rest[0]}" if len(rest) == 1 else f"steps {rest[0]}-{rest[-1]}" if rest else ""
    return ", ".join([*figs, *([said] if said else [])])


WORK_FOLDER = ".work"           # the parts' meshes while a build writes its files (a build left half done leaves it)


def _folder_name(color: str) -> str:
    return "".join(ch.lower() if ch.isalnum() else "_" for ch in color).strip("_") or "unknown"


FIGURES = 1 << 20       # added to the group of a mini figure part's plates: after all the others, and apart from them


def _plate_name(color: str, material: str = "PLA", figure: bool = False) -> str:
    """The plate file of a color: "black", and "black_tpu" for the cloth parts in black (TPU, plates of their own).
    The mini figure parts' plates are in the minifigures folder's file instead (but for cloth)."""
    if figure and material != bambu.TPU:
        return MINIFIGURE_FOLDER
    return _folder_name(color) + ("_tpu" if material == bambu.TPU else "")


def _file_name(r: PartResult, color: str, qty: int, material: str = "PLA") -> str:
    stem = "".join(ch.lower() if ch.isalnum() else "_" for ch in r.name or r.pid)
    stem = "_".join(p for p in stem.split("_") if p)[:48]
    return f"{r.pid}_{stem}_{color}{'_tpu' if material == bambu.TPU else ''}_x{qty}.3mf"


def pattern_filament(code: int, library: Library | None = None) -> Filament:
    """The filament for an LDraw color code that a printed pattern uses."""
    known = colors.of_code(code) or (library.color(code) if library else None)
    if known is None:
        return Filament(colors.UNKNOWN, colors.hex_of(colors.UNKNOWN))
    name = colors.slug(known[0])
    return Filament(name, colors.HEX.get(name, known[1]))


def mixed_clearances(out: Path, scale: float, tol: Tolerance) -> list[str]:
    """One warning when this set is also built with other clearances at this scale; none when it is not.

    A stud and its tube, and two meshing teeth, each give half of their own build's clearance. Parts from two
    builds therefore meet with the average of the two, which is neither build's number, so it is said out loud.
    """
    others = []
    for other in sorted(out.parent.glob(f"{label(scale)}-*/manifest.json")):
        if other.parent == out:
            continue
        try:
            manifest = json.loads(other.read_text(encoding="utf-8"))
            others.append((float(manifest["clearance_mm"]), str(manifest["clearance"])))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    if not others:
        return []
    gaps = ", ".join(f"{name} {(mm + tol.mm) / 2:g} mm" for mm, name in sorted(others))
    return [f"this set is also built at {label(scale)} with other clearances: a stud, tube or gear tooth from one of "
            f"those builds meets one from this build ({tol.value}, {tol.mm:g} mm) with the average of the two ({gaps})"]


def filament_slots(s: SetDef, patterns: list[Filament] | None = None, tpu: set[str] | None = None) -> list[Filament]:
    """The set's colors as filament slots: the color with the most pieces is slot 1.

    Every file of a build uses this one list, so a color is the same slot in all of them. The colors that
    only printed patterns use (``patterns``) come after the parts' colors, by name. The parts in ``tpu`` (cloth)
    have TPU slots of their own, one for each of their colors, last.
    """
    pieces: dict[str, int] = {}
    cloth: dict[str, int] = {}
    for p in s.parts:
        into = cloth if tpu and p.id in tpu else pieces
        into[p.color] = into.get(p.color, 0) + p.qty
    slots = [Filament(c, colors.hex_of(c)) for c in sorted(pieces, key=lambda c: (-pieces[c], c))]
    extra = {f.name: f for f in patterns or [] if f.name not in pieces}
    soft = [Filament(c, colors.hex_of(c), bambu.TPU) for c in sorted(cloth, key=lambda c: (-cloth[c], c))]
    return slots + [extra[name] for name in sorted(extra)] + soft


def split_shortcuts(s: SetDef, library: Library | None) -> SetDef:
    """``s`` with every LDraw shortcut (an assembly in one file, like minifigure hips and legs) replaced by its
    separate parts, each in the set's color unless the shortcut gives it its own, so they print as separate pieces."""
    if library is None:
        return s
    parts = []
    changed = False
    for p in s.parts:
        pieces = library.pieces(library.resolve_part(p.id) or p.id)
        if not pieces:
            parts.append(p)
            continue
        changed = True
        for pid, code in pieces:
            own = colors.normalize(code) if code != MAIN_COLOR else p.color
            parts.append(p.model_copy(update={"id": pid, "color": own if own != colors.UNKNOWN else p.color}))
    return s.model_validate(s.model_dump() | {"parts": [x.model_dump() for x in parts]}) if changed else s


def in_any_color(s: SetDef) -> SetDef:
    """``s`` with every piece in ``colors.ANY``: in its parts list, its building steps, the pieces placed for its
    3D model and its booklet's steps. A part in several colors is then one line, packed by size alone."""
    data = s.model_dump()
    data["parts"] = [{**p, "color": colors.ANY} for p in data["parts"]]
    for key in ("steps", "placed"):
        data[key] = [{**st, "pieces": [{**pc, "color": colors.ANY} for pc in st["pieces"]]} for st in data[key]]
    data["booklet"] = [{**st, "parts": [{**p, "color": colors.ANY} for p in st["parts"]]} for st in data["booklet"]]
    return SetDef.model_validate(data)


def flat_cloth(s: SetDef, library: Library | None) -> tuple[SetDef, dict[str, str]]:
    """``s`` with each cloth part (a cape, a skirt, a sail: ``Library.flat_cloth``) as its flat sheet, and each
    cloth part's id in ``s`` -> the id it is built as (itself when it is flat already).

    Cloth prints flat in TPU: soft, it drapes like the real one, where the formed cape LDraw draws around a figure
    would print as a stiff shell (and 522, the old cape, is one)."""
    if library is None:
        return s, {}
    cloth = {pid: flat for pid in dict.fromkeys(p.id for p in s.parts) if (flat := library.flat_cloth(pid))}
    if all(k == v for k, v in cloth.items()):
        return s, cloth
    parts = [p.model_copy(update={"id": cloth.get(p.id, p.id)}) for p in s.parts]
    return s.model_validate(s.model_dump() | {"parts": [x.model_dump() for x in parts]}), cloth
