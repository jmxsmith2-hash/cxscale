"""Print clearance presets: how much a hole is widened on each wall, in millimeters.

Below zero the fit goes the other way, for a press fit: holes are narrowed and studs thickened. The presets run
as far each way, 0.3 mm: Jam, Wedge and Grip mirror Loose, Normal and Easy.
"""

from __future__ import annotations

from enum import StrEnum

from cxscale.core.scale import label


class Tolerance(StrEnum):
    JAM = "jam"
    WEDGE = "wedge"
    GRIP = "grip"
    FIRM = "firm"
    PRESS = "press"
    ZERO = "zero"
    SNUG = "snug"
    TIGHT = "tight"
    EASY = "easy"
    NORMAL = "normal"
    LOOSE = "loose"

    @property
    def mm(self) -> float:
        return PRESET_MM[self]


PRESET_MM: dict[Tolerance, float] = {
    Tolerance.JAM: -0.3, Tolerance.WEDGE: -0.2, Tolerance.GRIP: -0.15, Tolerance.FIRM: -0.1, Tolerance.PRESS: -0.05,
    Tolerance.ZERO: 0.0,
    Tolerance.SNUG: 0.05, Tolerance.TIGHT: 0.1, Tolerance.EASY: 0.15, Tolerance.NORMAL: 0.2, Tolerance.LOOSE: 0.3}
"""Tightest first: as far below zero as above it."""


def choices() -> str:
    """``jam -0.3, wedge -0.2, ... loose 0.3 mm``: every preset, for help and errors."""
    return ", ".join(f"{t.value} {mm:g}" for t, mm in PRESET_MM.items()) + " mm"


def parse(value: str | Tolerance) -> Tolerance:
    """A preset by its name (``normal``) or its millimeters (``0.2``); ValueError otherwise."""
    if isinstance(value, Tolerance):
        return value
    text = str(value).strip().lower()
    for tol, mm in PRESET_MM.items():
        if text == tol.value or text == f"{mm:g}":
            return tol
    raise ValueError(f"clearance must be one of {choices()}, not {value!r}")


def resolve(default: Tolerance, per_scale: dict[str, Tolerance], scale: float,
            printer: dict[str, Tolerance] | None = None) -> Tolerance:
    """The preset for one set at one scale: the set's own choice for that scale, else what the printer's fit
    test chose for it (``printer``), else the set's clearance for every scale."""
    key = label(scale)
    return per_scale.get(key) or (printer or {}).get(key) or default


def source(per_scale: dict[str, Tolerance], scale: float, printer: dict[str, Tolerance] | None = None) -> str:
    """Where :func:`resolve`'s answer comes from: ``set`` (its choice for this scale), ``printer`` (a fit test)
    or ``default``."""
    key = label(scale)
    return "set" if key in per_scale else "printer" if key in (printer or {}) else "default"


# -- how hard a Technic pin's lip grips ----------------------------------------------------------------------------

GRIP_MM = 0.12
"""How far a printed Technic pin's snap lip stands proud of the hole it goes in, in mm, at every scale (``library.pins``).
LDraw draws it 0.2 mm x scale proud, which a printed pin can't squeeze past."""
GRIP_RANGE = (0.0, 0.4)
GRIPS = {"light": 0.08, "normal": GRIP_MM, "strong": 0.18}
"""The grips the window offers; a fit test can find any number in ``GRIP_RANGE``."""


def check_grip(v: float) -> float:
    """A grip in mm within ``GRIP_RANGE``, rounded to 0.01 mm, or ValueError."""
    v = round(float(v), 2)
    if not GRIP_RANGE[0] <= v <= GRIP_RANGE[1]:
        raise ValueError(f"a pin hold is {GRIP_RANGE[0]:g} to {GRIP_RANGE[1]:g} mm, not {v:g}")
    return v


def grip_tag(grip: float) -> str:
    """What a folder of parts is named after for the grip: ``"-g0.12"``."""
    return f"-g{round(float(grip), 2):g}"


# -- a clearance for each joint ------------------------------------------------------------------------------

JOINTS = ("studs", "pin", "axle", "clip", "ball", "minifigure", "hips", "neck")
"""The joints the fit test makes, each of which can have a clearance of its own: studs (and the tubes and posts
they go in), pin holes, axle holes, clip bores, ball sockets, a minifigure's shoulders and wrists (``minifigure``), its
hip bar and the hips' posts (``hips``) and its neck (``neck``). Gear teeth keep the clearance for the rest. The hips
and neck take the ``minifigure`` number when they have none of their own (``sets.minifigures.joint_mm``)."""


def joint_mix(tol: Tolerance, joints: dict[str, Tolerance] | None) -> dict[str, Tolerance]:
    """The joints whose clearance differs from ``tol``, in :data:`JOINTS` order."""
    joints = joints or {}
    return {j: joints[j] for j in JOINTS if j in joints and joints[j] != tol}


def mix_tag(tol: Tolerance, joints: dict[str, Tolerance] | None) -> str:
    """What a folder of parts is named after besides ``tol``: ``""`` when every joint has ``tol``, else e.g.
    ``"-studs0.1-pin0.15"``."""
    return "".join(f"-{j}{t.mm:g}" for j, t in joint_mix(tol, joints).items())


def describe(tol: Tolerance, joints: dict[str, Tolerance] | None) -> str:
    """``"normal"``, or ``"normal (studs tight, pin easy)"``."""
    mix = joint_mix(tol, joints)
    return tol.value + (" (" + ", ".join(f"{j} {t.value}" for j, t in mix.items()) + ")" if mix else "")
