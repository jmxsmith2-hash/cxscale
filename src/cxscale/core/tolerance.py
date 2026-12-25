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


# -- a clearance for each part of a brick ------------------------------------------------------------------------

JOINTS = ("studs", "tubes", "tubehole", "walls", "pin", "axle", "teeth", "clip", "ball", "bar", "barhole", "grip",
          "wheelpin", "minifigure", "hips", "neck")
"""The parts of a brick that can each have a clearance of their own, in mm a wall (``FIT_RANGE``):

* ``studs``, ``tubes``, ``tubehole`` and ``walls``: the studs on top; the tubes and posts under a brick; the hole
  inside a tube (and an antistud), which a stud goes into when a brick sits half a stud off, under a round 1 x 1 or a
  jumper; and the brick's inside walls, which a stud also presses against. Each takes half of its number off its
  side, so a stud in a tube, or against a wall, has the gap of their two numbers' average.
* ``pin``, ``axle``, ``clip``, ``ball``, ``barhole`` and ``grip``: holes that widen by the whole number: Technic pin
  and axle holes, the bores of clips, ball sockets, the holes thin bars go into (a lightsaber's blade into its hilt)
  and a mini figure hand's grip (a hilt in the hand).
* ``teeth``: gear teeth, racks and worms; each flank takes half off, so two gears have their number of play.
* ``bar``: thin bars (a lightsaber, an antenna), made thinner by the whole number on each side.
* ``wheelpin``: the pins small wheels snap onto (a 2 x 2 plate with wheel pins, a car base), made thinner by the
  whole number on each side up to their snap lip, which stays as drawn so a wheel still snaps on, and then turns.
* ``minifigure``, ``hips``, ``neck``: a mini figure's shoulders and wrists, its hip bar and the hips' posts, its neck.

Most follow the clearance for the rest (``default_mm``); ``tubehole`` and ``walls`` follow the tubes, ``bar`` is as
LDraw draws it, and a mini figure's joints get at least ``MIN_FIGURE_MM``."""
TESTED_JOINTS = ("studs", "tubes", "tubehole", "walls", "pin", "axle", "teeth", "clip", "ball", "barhole", "grip", "minifigure",
                 "hips", "neck")
"""The joints the fit test makes (``outputs.fittest.KINDS``). Its ``studs`` row's stud plate and tube cap share one
number, which picking it gives both ``studs`` and ``tubes``; the ``tubes``, ``tubehole`` and ``walls`` rows then try
the tubes, a tube's hole and the inside walls alone, on a stud cut with the studs' number. Thin bars have no row: the holes they go in do. Wheel pins have none yet."""
JOINT_NAMES = {"studs": "Studs", "tubes": "Tubes under bricks", "tubehole": "Tube holes", "walls": "Inside walls", "pin": "Pin holes",
               "axle": "Axle holes", "teeth": "Gear teeth", "clip": "Clips", "ball": "Ball sockets",
               "bar": "Thin bars", "barhole": "Bar holes", "grip": "Hand grips", "wheelpin": "Wheel pins", "minifigure": "Shoulders and wrists",
               "hips": "Hips", "neck": "Neck"}
OFF_BY_DEFAULT = ("bar",)                 # as LDraw draws it until given a number
FOLLOWS = {"tubehole": "tubes", "walls": "tubes", "hips": "minifigure", "neck": "minifigure"}   # without a number, a part takes this one's
MIN_FIGURE_MM = 0.2      # a mini figure's joints, at least: at 4x the figure builder measured 0.18 mm of gap and no overlap
FIT_RANGE = (-0.3, 0.3)  # mm a wall a part can be given ...
FIT_STEP = 0.01          # ... in steps of this

Fits = dict[str, float]  # part -> its clearance in mm a wall


def check_fit(value: str | float | Tolerance) -> float:
    """A part's clearance in mm a wall: a preset (``tight`` or ``0.1``) or any number in ``FIT_RANGE``, rounded to
    ``FIT_STEP``; ValueError otherwise."""
    if isinstance(value, Tolerance):
        return value.mm
    text = str(value).strip().lower()
    preset = next((t for t in Tolerance if t.value == text), None)
    if preset is not None:
        return preset.mm
    try:
        mm = round(float(text.removesuffix("mm").strip()), 2)
    except ValueError:
        raise ValueError(f"a clearance is a number of mm from {FIT_RANGE[0]:g} to {FIT_RANGE[1]:g}, or one of "
                         f"{choices()}; not {value!r}") from None
    if not FIT_RANGE[0] <= mm <= FIT_RANGE[1]:
        raise ValueError(f"a clearance is {FIT_RANGE[0]:g} to {FIT_RANGE[1]:g} mm a wall, not {mm:g}")
    return mm + 0.0          # (no -0.0)


def check_joint(joint: str) -> str:
    if joint not in JOINTS:
        raise ValueError(f"a part of a brick is one of {', '.join(JOINTS)}, not {joint!r}")
    return joint


def upgraded(each: dict) -> Fits:
    """One scale's clearances, as saved now (mm) or before (preset names, when ``studs`` stood for the tubes too)."""
    old = any(isinstance(v, str) for v in each.values())
    out = {j: check_fit(v) for j, v in each.items()}
    if old and "studs" in out:
        out.setdefault("tubes", out["studs"])
    return out


def default_mm(joint: str, tol: Tolerance, joints: Fits | None = None) -> float:
    """What ``joint`` gets when it has no number of its own: as drawn (0) for ``OFF_BY_DEFAULT``; the number of the
    part it ``FOLLOWS`` (the tubes' for the inside walls, the shoulders' and wrists' for the hips and neck); ``tol`` but
    at least ``MIN_FIGURE_MM`` for those; else ``tol``."""
    if joint in OFF_BY_DEFAULT:
        return 0.0
    if joint in FOLLOWS:
        lead = FOLLOWS[joint]
        return (joints or {}).get(lead, default_mm(lead, tol))
    if joint == "minifigure":
        return max(tol.mm, MIN_FIGURE_MM)
    return tol.mm


def joint_mix(tol: Tolerance, joints: Fits | None) -> Fits:
    """The parts whose clearance differs from what they get without a number (``default_mm``), in :data:`JOINTS`
    order."""
    joints = joints or {}
    return {j: joints[j] for j in JOINTS if j in joints and abs(joints[j] - default_mm(j, tol, joints)) > 1e-9}


def merged(*layers: Fits | None) -> Fits:
    """Each part's number from the last layer that has one (the printer's, then the set's for every scale, then the
    set's for this scale: the set's own choice wins)."""
    out: Fits = {}
    for layer in layers:
        out.update(layer or {})
    return out


def mix_tag(tol: Tolerance, joints: Fits | None) -> str:
    """What a folder of parts is named after besides ``tol``: ``""`` when every part has what it gets by default, else
    e.g. ``"-studs0.1-pin0.15"``."""
    return "".join(f"-{j}{mm:g}" for j, mm in joint_mix(tol, joints).items())


def describe(tol: Tolerance, joints: Fits | None) -> str:
    """``"normal"``, or ``"normal (studs 0.1 mm, pin 0.15 mm)"``."""
    mix = joint_mix(tol, joints)
    return tol.value + (" (" + ", ".join(f"{j} {mm:g} mm" for j, mm in mix.items()) + ")" if mix else "")
