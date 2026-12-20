"""A fit test: the coupon's joints at several clearances side by side, numbered, to find the one that fits.

Every joint that decides whether a set goes together is printed once per clearance, with its number (1, 2, 3
...) cut into its front side: a block with a pin hole, a block with an axle hole, a 2x2 plate of studs with a
2x2 brick top that has a tube (the two halves share the clearance, so try plate 3 on cap 3), a C-clip, a ball
socket and a minifigure's joints (sockets cut around its arm pin, its hip bar and its neck post, the way a set's minifigure
joints are cut). Asked for, the parts with a number of their own too: tube caps, a tube's hole, a brick's inside
walls (a 1 x 1 wall cup), two gears on a board, a hollow stud's bar hole and a hand's grip, each tried on what is cut with the number
in use now for its other side (``PARTNERS_TAKE``). The pin and axle holes lie on their side in a slice of a beam, as a brick's do when it prints, and are
cut as a set's are; the pin is a real Technic pin end shaped as a set's are. A pin hold row has pins whose lips stand
proud of their hole by more and more: pick the one that holds best (``Settings.pin_grip_by_scale``). The pin, the axle, the bar, the ball, the minifigure pin, the hip bar and the neck post are printed
once, at their real size, and tried in every numbered piece. Pick the number where they all fit best and CXscale keeps it for the printer in use at that
scale (``Settings.clearance_by_scale``), so every later build uses it unless a set says otherwise; or pick a
number for each joint (``Settings.joint_clearance_by_scale``), and each is cut with its own.

Everything is laid out on as many plates as it needs in ``fit_test.3mf``; ``fit_test.txt`` says which number
is which clearance.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import cast

import numpy as np
import shapely
import trimesh
from pydantic import AliasChoices, BaseModel, Field

from cxscale.core import settings as settings_mod
from cxscale.core.paths import builds_dir, clear_folder
from cxscale.core.scale import check_scale, label, mm_per_ldu
from cxscale.core.settings import Settings
from cxscale.core.tolerance import PRESET_MM, TESTED_JOINTS, Fits, Tolerance, check_grip, default_mm
from cxscale.library import emblem, fits, lettering, overhang, pins
from cxscale.library.voxel import base_voxel
from cxscale.outputs import bambu, coupon, estimate
from cxscale.outputs.threemf import Filament, Plate, mesh_block

FOLDER = "fit-test"
PLATES_FILE = "fit_test.3mf"
GUIDE_FILE = "fit_test.txt"
# five steps around the usual choice: snug 0.05 to loose 0.3 mm a wall
LADDER: tuple[Tolerance, ...] = (Tolerance.SNUG, Tolerance.TIGHT, Tolerance.EASY, Tolerance.NORMAL, Tolerance.LOOSE)
COLOR = ("light-gray", "#9BA19D")


class FitPiece(BaseModel):
    joint: str
    number: int | None = None       # None: a partner at its real size, tried in every numbered piece
    labeled: bool = Field(False, validation_alias=AliasChoices("labeled", "labelled"))     # (a fit test made before: labelled)


class FitTest(BaseModel):
    scale: float
    scale_label: str
    printer: str
    clearances: list[str]            # number 1 is clearances[0]
    clearances_mm: list[float]
    joints: list[str]
    partner_mm: dict[str, float] = {}   # what the partners that need one were cut with (``_in_use``): studs, bar, pin
    holds_mm: list[float] = []      # the pin hold row's number 1 is holds_mm[0] (none when it isn't on the test)
    hold_pin_mm: float | None = None    # ... and the pin clearance its hole was cut with
    out_dir: str
    file_3mf: str
    pieces: list[FitPiece]
    filament_g: float
    hours: float
    warnings: list[str]


def out_folder(scale: float) -> Path:
    return builds_dir() / FOLDER / label(scale)


def ladder(clearances: list[Tolerance] | None = None) -> list[Tolerance]:
    """The clearances to try, loosest last; 2 to all of the presets."""
    picked = list(dict.fromkeys(clearances or LADDER))
    if not 2 <= len(picked) <= len(PRESET_MM):
        raise ValueError(f"a fit test tries 2 to {len(PRESET_MM)} different clearances")
    return sorted(picked, key=lambda t: t.mm)


THIN = 2.0          # LDU: plate and roof thickness (0.8 mm at 1x)
BEAM = 20.0         # LDU: a one-hole slice of a beam, a cube this size (a beam is 20 thick)
RECESS = (8.0, 2.0)                 # LDU: the counterbore at each end of a beam's pin hole (``peghole``): radius, depth
SOCKET_R = 10.5     # LDU: the ball socket's outside
# LDU, from LDraw's ``connect.dat``: a pin end's tip, its lip (radius, long), shaft, hollow, slot (half wide, how
# far in from the tip it ends) and collar (radius, long)
TIP, LIP, SHAFT, HOLLOW, SLOT, COLLAR = 20.0, (6.3, 2.0), 5.8, 3.8, (1.0, 8.5), (8.0, 2.0)
HANDLE = (10.0, 9.0)                # LDU: the block a test pin stands out of: half across (past the collar, so its front is flat), long
CONNECT = {"kind": "pin", "prim": "connect", "c": [0.0, 0.0, 0.0], "a": [0.0, 1.0, 0.0], "x": [1.0, 0.0, 0.0],
           "z": [0.0, 0.0, -1.0], "rs": 1.0, "n": 1.0}      # that pin end, in its own frame (tip at y -20)
UP = np.array([0.0, 0.0, 1.0])


def _along_x(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    mesh.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [0, 1, 0]))
    return mesh


def _beam_hole(kind: str, mm: float, tol: float, edge: float, up: np.ndarray = UP) -> trimesh.Trimesh:
    """A one-hole slice of a beam, its hole lying on its side as a brick's or a beam's does when it prints: the hole
    as LDraw draws it (a pin hole with its counterbore at each end), then cut the way a set's are: widened by ``tol``,
    its mouths beveled, a pin hole given a pointed top and an axle hole notched corners (``fits.cut_clearance``)."""
    h = BEAM
    block = coupon._box(h, h, 0, h, mm)
    cuts = [_along_x(fits.CUTTERS[kind](mm, 0.0, (h + 2) * mm))]
    if kind == "round":
        r, deep = RECESS
        for side in (-1, 1):
            c = _along_x(trimesh.creation.cylinder(radius=r * mm, height=(deep + 1) * mm, sections=fits.sections_for(r * mm)))
            c.apply_translation([side * (h / 2 - deep + (deep + 1) / 2) * mm, 0, 0])
            cuts.append(c)
    for c in cuts:
        c.apply_translation([0, 0, h / 2 * mm])
    block = trimesh.boolean.difference([block, *cuts], engine="manifold")
    specs = [{"kind": kind, "c": [side * h / 2, 0.0, h / 2], "a": [-side, 0.0, 0.0], "x": [0.0, 1.0, 0.0],
              "z": [0.0, 0.0, -side]} for side in (-1.0, 1.0)]
    return fits.cut_clearance(block, f"fit-test-{kind}", specs, mm, tol, coupon.NO_OVERRIDES, edge_mm=edge, up=up)[0]


def _test_pin(mm: float, pin_tol: float, grip: float, lie: bool = True) -> trimesh.Trimesh:
    """A Technic pin end as LDraw draws it (``connect``: lip, slot, hollow and collar) standing out of a small
    block, shaped the way a set's pins are (``pins.shape``: its lip ``grip`` mm proud of a pin hole cut with
    ``pin_tol``) and laid down on a flat as they are (``pins.lie_down``), pointing along -x: its number goes on the
    block's end (``END``). Without ``lie``: shaped only, in the pin end's own frame (``CONNECT``)."""
    # (the collar runs on 1 LDU into the block, which starts where the collar ends: a real pin's other half)
    pts = [(HOLLOW, -1.0), (COLLAR[0], -1.0), (COLLAR[0], COLLAR[1]), (SHAFT, COLLAR[1]), (SHAFT, TIP - LIP[1]),
           (LIP[0], TIP - LIP[1]), (LIP[0], TIP), (HOLLOW, TIP), (HOLLOW, -1.0)]
    end = trimesh.creation.revolve(np.array(pts) * mm, sections=fits.sections_for(COLLAR[0] * mm))
    end.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0]))     # tip at y -20
    w, long = HANDLE
    handle = trimesh.creation.box(extents=[2 * w * mm, long * mm, 2 * w * mm])
    handle.apply_translation([0, long / 2 * mm, 0])
    slot = trimesh.creation.box(extents=[2 * (COLLAR[0] + 1) * mm, (SLOT[1] + 1) * mm, 2 * SLOT[0] * mm])
    slot.apply_translation([0, -(TIP - SLOT[1] / 2 + 0.5) * mm, 0])
    pin = trimesh.boolean.difference([coupon._union(end, handle), slot], engine="manifold")
    pin, _ = pins.shape(pin, [CONNECT], mm, pin_tol, grip)
    if not lie:
        return pin
    down = np.asarray(CONNECT["x"], float)          # the slot open to the plate, as a set's loose pins lie
    pin, _ = pins.flatten(pin, [CONNECT], down, mm)
    turn = np.eye(4)
    turn[:3, :3] = pins.lying_rotation(down, [CONNECT])
    pin.apply_transform(turn)
    return pin


def _stud_plate(mm: float, tol: float, edge: float, svg: str, depth: float) -> trimesh.Trimesh:
    """A thin 2x2 plate with its four studs, studs up, the stud clearance cut (and the emblem when set)."""
    spots = [(sx * 10.0, sy * 10.0) for sx in (-1, 1) for sy in (-1, 1)]
    plate = coupon._union(coupon._box(40, 40, -THIN, 0, mm), *[coupon._cyl(6, -1, 4, mm, x, y) for x, y in spots])
    specs = [coupon._spec("stud", x, y, 0.0, True, 6.0, 4.0) for x, y in spots]
    plate = fits.cut_clearance(plate, "fit-test-studs", specs, mm, tol, coupon.NO_OVERRIDES, edge_mm=edge)[0]
    if svg:
        plate = emblem.engrave_studs(plate, specs, mm, emblem.load_outline(svg), depth)[0]
    return plate


def _tube_cap(mm: float, tol: float, edge: float) -> trimesh.Trimesh:
    """A short 2x2 brick top: a thin roof, walls and the tube, open side up, the tube clearance cut."""
    top = THIN + 6.0        # studs are 4 LDU tall: the walls go a little past them
    shell = trimesh.boolean.difference([coupon._box(40, 40, 0, top, mm), coupon._box(32, 32, THIN, top + 1, mm)],
                                       engine="manifold")
    tube = trimesh.boolean.difference([coupon._cyl(8, THIN - 1, top, mm), coupon._cyl(6, THIN, top + 1, mm)],
                                      engine="manifold")
    specs = [coupon._spec("tube", 0.0, 0.0, THIN, True, 8.0, top - THIN)]
    return fits.cut_clearance(coupon._union(shell, tube), "fit-test-tube", specs, mm, tol, coupon.NO_OVERRIDES,
                              edge_mm=edge)[0]


def _socket(mm: float, tol: float, edge: float) -> trimesh.Trimesh:
    """A ball socket in a short round post with a flat front, opening up."""
    r = 8 * mm
    post = coupon._union(coupon._cyl(SOCKET_R, -10.5, 9, mm),
                         coupon._box(2 * SOCKET_R, SOCKET_R, -10.5, 9, mm).apply_translation(
                             [0, -SOCKET_R / 2 * mm, 0]))
    cavity = trimesh.creation.icosphere(subdivisions=5, radius=r)
    socket = trimesh.boolean.difference([post, cavity, coupon._cyl(4.4, 0, 24, mm)], engine="manifold")
    spec = {"kind": "socket", "c": [0.0, 0.0, 0.0], "a": [0, 1.0, 0], "x": [1.0, 0, 0], "z": [0, 0, 1.0]}
    return fits.cut_clearance(socket, "fit-test-socket", [spec], mm, tol, coupon.NO_OVERRIDES, edge_mm=edge)[0]


# LDU, from LDraw: (the radius of what goes in, the block it goes into, how deep). The arm's pin and the hand's
# post (3818, 3820), the hip bar the legs turn on (3815's ``4-4cylc``), the torso's neck post that the head sits on
# (973's ``4-4cyli``, 12 tall)
MINIFIGURE_PLUGS = {"minifigure": (2.5, (16.0, 16.0, 12.0), 9.0),
                 "hips": (3.0, (16.0, 16.0, 12.0), 9.0),
                 "neck": (6.0, (22.0, 22.0, 13.0), 10.0)}
MINIFIGURE_PIN_R, MINIFIGURE_BLOCK, MINIFIGURE_DEPTH = MINIFIGURE_PLUGS["minifigure"]


def _pin(mm: float, below: float, above: float, kind: str = "minifigure") -> trimesh.Trimesh:
    return coupon._cyl(MINIFIGURE_PLUGS[kind][0], below, above, mm)


def _minifigure_socket(mm: float, tol: float, kind: str = "minifigure") -> trimesh.Trimesh:
    """A block with the room for a minifigure's pin, hip bar or neck post (``kind``) cut into its top, as a set's
    minifigure joints are cut (``minifigure.figure.make_room``: the plug grown by the clearance taken out). At zero or
    below the hole is just the plug's size plus the clearance."""
    from cxscale.minifigure.figure import make_room

    r, (w, d, h), depth = MINIFIGURE_PLUGS[kind]
    block = coupon._box(w, d, 0, h, mm)
    pin = _pin(mm, h - depth, h + 4, kind)
    if tol > 0:
        cut, ok = make_room(block, pin, tol)
        if ok:
            return cut
    hole = trimesh.creation.cylinder(radius=r * mm + tol, height=(depth + 4) * mm, sections=64)
    hole.apply_translation([0, 0, (h - depth / 2 + 2) * mm])
    return trimesh.boolean.difference([block, hole], engine="manifold")


def _minifigure_pin(mm: float, kind: str = "minifigure") -> trimesh.Trimesh:
    """The pin, bar or post at its real size on a small foot, to try in every number."""
    r, _, depth = MINIFIGURE_PLUGS[kind]
    foot = 2 * r + 5
    return coupon._union(coupon._box(foot, foot, 0, 3, mm), _pin(mm, 2, 3 + depth + 2, kind))


# The parts with a number of their own that the first rows don't try apart: each numbered piece carries the
# number, and what is tried in it is cut with the number builds use now for its other side (``_in_use``), so the
# number picked is the one that fits in a set.

def _wall_cup(mm: float, tol: float, edge: float) -> trimesh.Trimesh:
    """A 1 x 1 brick's underside, open side up: a roof and walls a stud touches all round, only the walls cut
    (``walls``: ``library.walls``). Built as LDraw draws a brick (y down, open side +y), then stood up."""
    top = THIN + 6.0
    outer = trimesh.creation.box(extents=[20 * mm, top * mm, 20 * mm])
    outer.apply_translation([0, top / 2 * mm, 0])
    inner = trimesh.creation.box(extents=[12 * mm, (top - THIN + 1) * mm, 12 * mm])
    inner.apply_translation([0, (THIN + (top - THIN + 1) / 2) * mm, 0])
    cup = trimesh.boolean.difference([outer, inner], engine="manifold")
    cup = fits.cut_clearance(cup, "fit-test-walls", [], mm, tol, coupon.NO_OVERRIDES, edge_mm=edge,
                             joint_mm={"walls": tol})[0]
    cup.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0]))     # open side up
    return cup


def _tube_hole(mm: float, tol: float, edge: float) -> trimesh.Trimesh:
    """A brick's tube on a thin square, open side up, only the hole inside it cut (``tubehole``): a 1 x 1 stud goes
    into it, as one does under a round 1 x 1 or half a stud off."""
    top = THIN + 6.0
    tube = trimesh.boolean.difference([coupon._cyl(8, THIN - 1, top, mm), coupon._cyl(6, THIN, top + 1, mm)],
                                      engine="manifold")
    specs = [coupon._spec("tube", 0.0, 0.0, THIN, True, 8.0, top - THIN)]
    return fits.cut_clearance(coupon._union(coupon._box(20, 20, 0, THIN, mm), tube), "fit-test-tubehole", specs, mm,
                              0.0, coupon.NO_OVERRIDES, edge_mm=edge, joint_mm={"tubes": 0.0, "tubehole": tol})[0]


def _one_stud(mm: float, tol: float, edge: float) -> trimesh.Trimesh:
    """A 1 x 1 plate's stud on a thin square, the stud cut with ``tol``."""
    plate = coupon._union(coupon._box(20, 20, -THIN, 0, mm), coupon._cyl(6, -1, 4, mm))
    spec = coupon._spec("stud", 0.0, 0.0, 0.0, True, 6.0, 4.0)
    return fits.cut_clearance(plate, "fit-test-stud", [spec], mm, tol, coupon.NO_OVERRIDES, edge_mm=edge)[0]


# LDU: an 8 tooth gear of module 2.5 (a Technic 8 tooth's pitch), its teeth a little short so two mesh at one stud
# apart without touching at their real size; how thick it is and the hole it turns on its post by
GEAR_TEETH, GEAR_PITCH_R, GEAR_ADD, GEAR_DED, GEAR_ANGLE = 8, 10.0, 1.8, 3.125, np.radians(20)
GEAR_THICK, GEAR_HOLE = 8.0, 4.0
GEAR_KNOB = (12.0, 6.0)     # LDU: a square knob on top to turn it by and carry its number (across, tall)


@lru_cache(maxsize=1)
def _gear_outline() -> shapely.Polygon:
    """The gear's outline (LDU): involute flanks from the base circle out, straight in to the root below it."""
    n, rb = GEAR_TEETH, GEAR_PITCH_R * np.cos(GEAR_ANGLE)
    tip, root = GEAR_PITCH_R + GEAR_ADD, GEAR_PITCH_R - GEAR_DED

    def inv(a: float) -> float:
        return float(np.tan(a) - a)

    def half(r: float) -> float:        # half a tooth's angle at radius r
        return np.pi / (2 * n) + inv(GEAR_ANGLE) - inv(float(np.arccos(rb / max(r, rb))))

    flank = np.linspace(rb, tip, 12)
    pts: list[tuple[float, float]] = []
    for k in range(n):
        th = 2 * np.pi * k / n
        pts.append((root, th - half(rb)))
        pts += [(r, th - half(r)) for r in flank]
        pts += [(tip, a) for a in np.linspace(th - half(tip), th + half(tip), 5)[1:-1]]
        pts += [(r, th + half(r)) for r in flank[::-1]]
        pts.append((root, th + half(rb)))
        pts += [(root, a) for a in np.linspace(th + half(rb), 2 * np.pi * (k + 1) / n - half(rb), 6)[1:-1]]
    return shapely.Polygon([(r * np.cos(a), r * np.sin(a)) for r, a in pts])


def _gear(mm: float, tol: float, edge: float) -> trimesh.Trimesh:
    """The 8 tooth gear lying flat, its teeth cut with ``tol`` (half off each flank: ``gears.ease_teeth``)."""
    shape = shapely.affinity.scale(_gear_outline(), mm, mm, origin=(0, 0))
    shape = shape.difference(shapely.Point(0, 0).buffer(GEAR_HOLE * mm, quad_segs=32))
    gear = trimesh.creation.extrude_polygon(shape, GEAR_THICK * mm)
    root = GEAR_PITCH_R - GEAR_DED
    specs = [{"kind": "tooth", "c": [root * np.cos(a), root * np.sin(a), 0.0], "a": [np.cos(a), np.sin(a), 0.0]}
             for a in 2 * np.pi * np.arange(GEAR_TEETH) / GEAR_TEETH]
    gear = fits.cut_clearance(gear, "fit-test-gear", specs, mm, tol, coupon.NO_OVERRIDES, edge_mm=edge)[0]
    side, tall = GEAR_KNOB
    knob = trimesh.boolean.difference([coupon._box(side, side, GEAR_THICK - 0.5, GEAR_THICK + tall, mm),
                                       coupon._cyl(GEAR_HOLE, GEAR_THICK - 1, GEAR_THICK + tall + 1, mm)],
                                      engine="manifold")
    return coupon._union(gear, knob)


def _gear_board(mm: float, edge: float, own: Fits) -> trimesh.Trimesh:
    """Two posts one stud apart for two gears to turn on, each the pin holes' clearance thinner than a gear's hole."""
    free = max(own.get("pin", 0.2), 0.1)
    posts = [coupon._cyl(GEAR_HOLE - free / mm, -1, GEAR_THICK + GEAR_KNOB[1] + 1, mm, x) for x in (-10.0, 10.0)]
    return coupon._union(coupon._box(44, 24, -4, 0, mm), *posts)


def _bar_hole(mm: float, tol: float, edge: float) -> trimesh.Trimesh:
    """A block with a hollow stud's bar bore 10 deep from its top, cut as a set's are (followed and widened)."""
    block = trimesh.boolean.difference([coupon._box(16, 16, 0, 12, mm), coupon._cyl(4, 2, 13, mm)], engine="manifold")
    spec = {"kind": "barhole", "c": [0.0, 0.0, 10.0], "a": [0.0, 0.0, -1.0], "x": [1.0, 0, 0], "z": [0, 1.0, 0],
            "r": 4.0, "len": 4.0}
    return fits.cut_clearance(block, "fit-test-barhole", [spec], mm, tol, coupon.NO_OVERRIDES, edge_mm=edge)[0]


def _grip(mm: float, tol: float, edge: float) -> trimesh.Trimesh:
    """A hand's grip: a bore of a bar's size along x, a slit up narrower than the bar, widened as a hand's is."""
    body = coupon._box(12, 16, -8, 6, mm)
    bore = trimesh.creation.cylinder(radius=4 * mm, height=14 * mm, sections=fits.sections_for(4 * mm))
    bore.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [0, 1, 0]))
    grip = trimesh.boolean.difference([body, bore, coupon._box(14, 5, 0, 7, mm)], engine="manifold")
    overrides = dict(coupon.NO_OVERRIDES, grips={"fit-test-grip": [{"center": [0.0, 0.0, 0.0], "a": [1.0, 0, 0],
                                                                      "r": 4.0, "len": 12.0}]})
    return fits.cut_clearance(grip, "fit-test-grip", [], mm, tol, overrides, edge_mm=edge)[0]


def _thin_bar(mm: float, own: Fits) -> trimesh.Trimesh:
    """A bar 24 long standing up, thinned by the bar's own number (``bar``; as drawn when it has none)."""
    r = 4 * mm - own.get("bar", 0.0)
    bar = trimesh.creation.cylinder(radius=r, height=24 * mm, sections=fits.sections_for(r))
    bar.apply_translation([0, 0, 12 * mm])
    return bar


Socket = Callable[[float, float, float, str, float], trimesh.Trimesh]     # (mm, clearance, edge, svg, depth)
Partner = Callable[[float, float, Fits], trimesh.Trimesh]                  # (mm, edge, the numbers in use now)
# each joint: its numbered pieces (which carry the clearance) and the piece tried in them, at its real size
KINDS: dict[str, tuple[tuple[tuple[str, Socket], ...], tuple[str, Partner] | None]] = {
    "studs": ((("stud plate", lambda mm, t, e, svg, d: _stud_plate(mm, t, e, svg, d)),
               ("tube cap", lambda mm, t, e, svg, d: _tube_cap(mm, t, e))), None),
    "tubes": ((("tube cap", lambda mm, t, e, svg, d: _tube_cap(mm, t, e)),),
              ("stud plate for the tube caps", lambda mm, e, f: _stud_plate(mm, f["studs"], e, "", 0.0))),
    "tubehole": ((("tube hole", lambda mm, t, e, svg, d: _tube_hole(mm, t, e)),),
                 ("1 x 1 stud for the tube holes", lambda mm, e, f: _one_stud(mm, f["studs"], e))),
    "walls": ((("wall cup", lambda mm, t, e, svg, d: _wall_cup(mm, t, e)),),
              ("1 x 1 stud", lambda mm, e, f: _one_stud(mm, f["studs"], e))),
    "pin": ((("pin hole", lambda mm, t, e, svg, d: _beam_hole("round", mm, t, e)),),
            ("pin", lambda mm, e, f: _test_pin(mm, 0.0, 0.0))),
    "axle": ((("axle hole", lambda mm, t, e, svg, d: _beam_hole("axle", mm, t, e)),),
             ("axle", lambda mm, e, f: coupon._shaft("axle", mm))),
    "teeth": ((("gear", lambda mm, t, e, svg, d: _gear(mm, t, e)), ("gear", lambda mm, t, e, svg, d: _gear(mm, t, e))),
              ("gear board", lambda mm, e, f: _gear_board(mm, e, f))),
    "clip": ((("clip", lambda mm, t, e, svg, d: coupon._clip_and_bar(mm, t, e)[0]),),
             ("bar", lambda mm, e, f: coupon._clip_and_bar(mm, 0.0, e)[1])),
    "ball": ((("ball socket", lambda mm, t, e, svg, d: _socket(mm, t, e)),),
             ("ball", lambda mm, e, f: coupon._ball_and_socket(mm, 0.0, e)[1])),
    "barhole": ((("bar hole", lambda mm, t, e, svg, d: _bar_hole(mm, t, e)),),
                ("blade", lambda mm, e, f: _thin_bar(mm, f))),
    "grip": ((("hand grip", lambda mm, t, e, svg, d: _grip(mm, t, e)),),
             ("hilt", lambda mm, e, f: _thin_bar(mm, f))),
    "minifigure": ((("minifigure socket", lambda mm, t, e, svg, d: _minifigure_socket(mm, t)),),
                ("minifigure pin", lambda mm, e, f: _minifigure_pin(mm))),
    "hips": ((("hip socket", lambda mm, t, e, svg, d: _minifigure_socket(mm, t, "hips")),),
             ("hip bar", lambda mm, e, f: _minifigure_pin(mm, "hips"))),
    "neck": ((("neck socket", lambda mm, t, e, svg, d: _minifigure_socket(mm, t, "neck")),),
             ("neck post", lambda mm, e, f: _minifigure_pin(mm, "neck"))),
}
assert tuple(KINDS) == TESTED_JOINTS       # each joint the fit test makes can be given its own clearance

# The pin hold: how far a pin's lip stands proud of its hole (``Settings.pin_grip``). Its numbers are pins, each
# with its own hold, tried in one pin hole cut with the printer's pin clearance.
HOLD = "hold"
HOLD_LADDER = (0.05, 0.08, 0.12, 0.16, 0.2)      # mm
ROWS = (*KINDS, HOLD)
DEFAULT_ROWS = ("studs", "pin", "axle", "clip", "ball", "minifigure", "hips", "neck", HOLD)   # the rest when asked for
PARTNERS_TAKE = {"tubes": "studs", "tubehole": "studs", "walls": "studs", "barhole": "bar", "grip": "bar", "teeth": "pin"}
"""The rows whose partner is cut with the number in use now for another part (``_in_use``), and which."""


def _in_use(st: Settings, scale: float) -> Fits:
    """The numbers builds at ``scale`` use now on the printer in use for the parts the partners are cut with."""
    own = st.joint_clearances(scale)
    tol = st.clearance_by_scale.get(label(scale)) or Tolerance.NORMAL
    return {j: own.get(j, default_mm(j, tol, own)) for j in sorted(set(PARTNERS_TAKE.values()))}


def _pin_clearance(st: Settings, scale: float) -> float:
    """The pin holes' clearance (mm) the printer in use has at ``scale``: its fit test's, else Normal."""
    key = label(scale)
    own = st.joint_clearances(scale).get("pin")
    return own if own is not None else (st.clearance_by_scale.get(key) or Tolerance.NORMAL).mm


def _hold_row(pin_tol: float) -> tuple[tuple[tuple[str, Socket], ...], tuple[str, Partner]]:
    """The hold row as KINDS has a joint: its numbered pins (the hold in place of a clearance) and their hole."""
    return ((("pin hold", lambda mm, g, e, svg, d: _test_pin(mm, pin_tol, g)),),
            ("pin hold hole", lambda mm, e, f: _beam_hole("round", mm, pin_tol, e)))


def joints(chosen: list[str] | None = None) -> list[str]:
    """The joints to test, in the order of ROWS (``DEFAULT_ROWS`` when none are chosen)."""
    picked = set(chosen or DEFAULT_ROWS)
    bad = sorted(picked - set(ROWS))
    if bad:
        raise ValueError(f"not a joint: {', '.join(bad)} ({', '.join(ROWS)})")
    return [k for k in ROWS if k in picked]


@lru_cache(maxsize=1)
def _pieces_1x() -> dict[str, tuple[list[tuple[float, float]], tuple[float, float] | None]]:
    """(mm³, mm²) at 1x of each joint's numbered pieces (one number) and of its partner: a piece's volume grows
    as scale³ and its surface as scale²."""
    mm = mm_per_ldu(1.0)
    out = {}
    rows: dict[str, tuple[tuple[tuple[str, Socket], ...], tuple[str, Partner] | None]] = {**KINDS, HOLD: _hold_row(0.2)}
    for kind, (sockets, partner) in rows.items():
        made = [fn(mm, 0.12 if kind == HOLD else 0.2, 0.06, "", 0.6) for _, fn in sockets]
        plug = partner[1](mm, 0.06, {"studs": 0.2, "bar": 0.0, "pin": 0.2}) if partner else None
        out[kind] = ([(float(m.volume), float(m.area)) for m in made],
                     (float(plug.volume), float(plug.area)) if plug is not None else None)
    return out


def plan(scale: float, clearances: list[Tolerance] | None = None, chosen: list[str] | None = None,
         settings: Settings | None = None) -> dict[str, float]:
    """What a fit test would take, without making it: pieces, grams and hours."""
    scale, steps, kinds = check_scale(scale), ladder(clearances), joints(chosen)
    st = settings or settings_mod.load()
    pieces_1x = _pieces_1x()
    each: list[tuple[float, float]] = []
    for k in kinds:
        sockets, plug = pieces_1x[k]
        each += sockets * (len(HOLD_LADDER) if k == HOLD else len(steps)) + ([plug] if plug else [])
    grams = sum(estimate.filament_g(v * scale ** 3, st, a * scale ** 2) for v, a in each)
    minutes = sum(estimate.minutes(v * scale ** 3, st, a * scale ** 2) for v, a in each)
    pieces = len(each)
    return {"pieces": float(pieces), "filament_g": round(grams, 1), "hours": round(minutes / 60.0, 1)}


BOTTOM_UP = trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0])   # the bed side to the front (-y)
UNDERSIDE = ("stud plate", "tube cap", "tube hole", "wall cup")      # too thin at the front for a number: it goes on the bed side
KNOB = ("gear",)            # round: the number goes on the front of the knob on its top
BACK_FRONT = trimesh.transformations.rotation_matrix(-np.pi / 2, [0, 0, 1])     # the +x end to the front (-y)
END = ("pin hold",)         # a pin standing out of a block along x: the number goes on the block's end


def _number(mesh: trimesh.Trimesh, joint: str, n: int) -> tuple[trimesh.Trimesh, bool]:
    """Cut ``n`` into the front of the piece, into its underside (read from below) when that is too thin, or into
    the end of a test pin's block, or the front of a gear's knob."""
    if joint in KNOB:
        top = mesh.bounds[1][2] - GEAR_KNOB[1] * (mesh.extents[2] / (GEAR_THICK + GEAR_KNOB[1]))
        slab = trimesh.creation.box(bounds=[mesh.bounds[0] - 1, [*(mesh.bounds[1][:2] + 1), mesh.bounds[1][2] + 1]])
        slab.apply_translation([0, 0, top - slab.bounds[0][2]])
        knob, ok = lettering.engrave_front(_without_slivers(trimesh.boolean.intersection([mesh, slab],
                                                                                         engine="manifold")), str(n))
        body = trimesh.boolean.difference([mesh, slab], engine="manifold")
        return (coupon._union(body, knob), True) if ok else (mesh, False)
    if joint not in UNDERSIDE and joint not in END:
        return lettering.engrave_front(mesh, str(n))
    turn = BACK_FRONT if joint in END else BOTTOM_UP
    turned = mesh.copy()
    turned.apply_transform(turn)
    turned, ok = lettering.engrave_front(turned, str(n))
    turned.apply_transform(np.linalg.inv(turn))
    return _on_bed(turned), ok


def _without_slivers(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """``mesh`` less the bodies with no volume that older trimesh and manifold3d leave where a cut runs along a
    face (the gear's knob, cut off at its foot, came back in six pieces, five of them empty)."""
    parts = mesh.split(only_watertight=False)
    keep = [part for part in parts if abs(part.volume) > 1e-6]
    if len(keep) == len(parts):
        return mesh
    return cast(trimesh.Trimesh, trimesh.util.concatenate(keep))


def _on_bed(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    m = mesh.copy()
    m.apply_translation(-m.bounds[0])
    return m


def _own_settings(mesh: trimesh.Trimesh) -> dict[str, str] | None:
    """Supports for a piece of which something would print in mid-air (``overhang.hanging``): at big scales the
    ceiling over an arm of a sideways axle hole juts out too far to print on nothing."""
    h = overhang.hanging(mesh)
    return bambu.support_settings() if h is not None and h.needs_support else None


def make(scale: float, clearances: list[Tolerance] | None = None, settings: Settings | None = None,
         chosen: list[str] | None = None) -> FitTest:
    """Write the fit test at ``scale`` to ``builds/fit-test/<scale>/`` and say what is in it. ``chosen`` is
    the joints to test (see KINDS; all of them by default): at big scales each one is a lot of filament."""
    scale = check_scale(scale)
    steps, kinds = ladder(clearances), joints(chosen)
    st = settings or settings_mod.load()
    mm = mm_per_ldu(scale)
    edge = base_voxel(st, scale)
    svg = st.emblem_svg if emblem.applies(scale, st.emblem_svg, st.emblem_min_scale) else ""
    out = out_folder(scale)
    clear_folder(out)
    pieces: list[FitPiece] = []
    meshes: list[tuple[trimesh.Trimesh, str]] = []
    warnings: list[str] = []
    pin_tol = _pin_clearance(st, scale)
    in_use = _in_use(st, scale)
    for kind in kinds:
        sockets, partner = _hold_row(pin_tol) if kind == HOLD else KINDS[kind]
        ladder_of = ([(f"{g:g} mm hold", g) for g in HOLD_LADDER] if kind == HOLD
                     else [(f"{tol.value}, {tol.mm:g} mm", tol.mm) for tol in steps])
        for n, (what, v) in enumerate(ladder_of, start=1):
            for joint, fn in sockets:
                mesh, labeled = _number(_on_bed(fn(mm, v, edge, svg, st.emblem_depth_mm)), joint, n)
                if not labeled:
                    warnings.append(f"{joint} {n}: its number could not be cut into it; tell it by its name in "
                                    "Bambu Studio's object list")
                pieces.append(FitPiece(joint=joint, number=n, labeled=labeled))
                meshes.append((mesh, f"{n} {joint} ({what})"))
        if partner:
            pieces.append(FitPiece(joint=partner[0]))
            meshes.append((_on_bed(partner[1](mm, edge, in_use)), partner[0] + (
                f", cut with your {PARTNERS_TAKE[kind]} number" if kind in PARTNERS_TAKE else ", real size")))
    grams = sum(estimate.filament_g(float(m.volume), st, float(m.area)) for m, _ in meshes)
    minutes = sum(estimate.minutes(float(m.volume), st, float(m.area), float(m.extents[2])) for m, _ in meshes)
    path = out / PLATES_FILE
    about = {"Scale": label(scale), "Clearances": ", ".join(f"{n} {t.value} {t.mm:g} mm"
                                                           for n, t in enumerate(steps, start=1))}
    with Plate(path, f"Fit test {label(scale)}", [Filament(*COLOR)], about) as plate:
        for mesh, title in sorted(meshes, key=lambda mt: -float(mt[0].extents[0] * mt[0].extents[1])):
            plate.add(mesh_block(mesh), title, 1, settings=_own_settings(mesh))
    report = FitTest(scale=scale, scale_label=label(scale), printer=st.printer,
                     clearances=[t.value for t in steps], clearances_mm=[t.mm for t in steps], joints=kinds, out_dir=str(out),
                     partner_mm={PARTNERS_TAKE[k]: in_use[PARTNERS_TAKE[k]] for k in kinds if k in PARTNERS_TAKE},
                     holds_mm=list(HOLD_LADDER) if HOLD in kinds else [], hold_pin_mm=pin_tol if HOLD in kinds else None,
                     file_3mf=str(path), pieces=pieces,
                     filament_g=round(grams, 1), hours=round(minutes / 60.0, 1), warnings=warnings)
    (out / GUIDE_FILE).write_text(guide(report), encoding="utf-8")
    (out / "manifest.json").write_text(json.dumps(report.model_dump(), indent=1), encoding="utf-8")
    return report


CHECKS = {"studs": "stud plate N clicks into tube cap N and holds",
          "tubes": "tube cap N clicks onto the stud plate for the tube caps and holds",
          "tubehole": "the 1 x 1 stud for the tube holes goes into tube hole N and holds",
          "walls": "the 1 x 1 stud clicks into wall cup N and holds",
          "teeth": "the two gear Ns on the gear board turn each other without catching, with little play",
          "barhole": "the blade goes into bar hole N by hand and holds",
          "grip": "the hilt snaps into hand grip N and turns",
          "pin": "the pin goes in to its collar by hand and turns in the pin hole",
          "axle": "the axle slides into the axle hole without wobble", "clip": "the bar snaps into the clip",
          "ball": "the ball snaps into its socket and turns",
          "minifigure": "the mini figure pin goes into its socket, turns and stays where it is put",
          "hips": "the hip bar goes into its socket and turns stiffly, as a leg should on the hips",
          "neck": "the neck post goes into its socket and turns, as a head should on the torso"}
HOLD_CHECK = ("Pin hold: push each numbered pin into the pin hold hole and pull it out 5 times, then bend it by hand.",
              "Pick the number that clicks in, won't fall out and didn't crack (the strongest of those).")


def guide(r: FitTest) -> str:
    partners = [KINDS[k][1][0] for k in r.joints if k in KINDS and KINDS[k][1]]   # type: ignore[index]
    tested = [k for k in r.joints if k in KINDS]
    lines = [f"Fit test at {r.scale_label}" + (f" for {r.printer}" if r.printer else ""), "",
             "Each joint is printed once per number; the number is cut into its front (under the stud plate",
             "and the tube cap)."]
    if partners:
        lines.append(f"The {', '.join(partners)} {'is' if len(partners) == 1 else 'are'} printed once: "
                     "try it in every number.")
    took = {"studs": "the stud plate for the tube caps and the 1 x 1 studs", "bar": "the blade and the hilt",
            "pin": "the gear board's posts (that much thinner than a gear's hole, to turn on)"}
    for part, mm in r.partner_mm.items():
        lines.append(f"Cut with your {part} number now ({mm:g} mm): {took[part]}. Pick that first: what is tried here "
                     "is measured from it.")
    if tested:
        lines += [""] + [f"  {n}  {c:<7} {mm:g} mm a wall" for n, (c, mm)
                         in enumerate(zip(r.clearances, r.clearances_mm, strict=True), start=1)]
        lines += ["", "Pick the lowest number where:"] + [f"  - {CHECKS[k]}" for k in tested]
        lines += ["", f"Then: cxscale fit-test --scale {r.scale:g} --pick N   (or press its number in the window).",
                  "Every build at this scale then uses it, unless a set has its own choice there.",
                  "When the joints fit best at different numbers, pick one for each:",
                  f"      cxscale fit-test --scale {r.scale:g} --pick N --joint pin",
                  "Each of those joints is then cut with its own number, and everything else with the one for all."]
    if r.holds_mm:
        lines += ["", f"The pin hold pins are numbered too; their hole has the pin clearance builds use now "
                      f"({r.hold_pin_mm:g} mm):"]
        lines += [f"  {n}  {g:g} mm proud of the hole" for n, g in enumerate(r.holds_mm, start=1)]
        lines += ["", *HOLD_CHECK, f"Then: cxscale fit-test --scale {r.scale:g} --pick N --joint {HOLD}",
                  "Pick the pin clearance first: the hold is measured from the hole as cut."]
    lines += ["", f"About {r.filament_g:g} g and {r.hours:g} h."]
    return "\n".join(lines) + "\n"


def last(scale: float) -> FitTest | None:
    """The fit test last made at ``scale``, or None."""
    try:
        return FitTest.model_validate_json((out_folder(scale) / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def pick_hold(scale: float, number: int) -> float:
    """Keep pin number ``number`` of the last fit test's pin hold row at ``scale`` as the printer's pin hold there
    (``Settings.pin_grip_by_scale``). Returns the hold, mm."""
    scale = check_scale(scale)
    r = last(scale)
    if r is None:
        raise LookupError(f"no fit test at {label(scale)} yet: make one first")
    if not r.holds_mm:
        raise ValueError(f"the fit test at {label(scale)} has no pin hold row: it tested {', '.join(r.joints)}")
    if not 1 <= number <= len(r.holds_mm):
        raise ValueError(f"the pin hold row at {label(scale)} has numbers 1 to {len(r.holds_mm)}")
    _same_printer(r)
    grip = check_grip(r.holds_mm[number - 1])
    settings_mod.set_pin_grip([scale], grip, tested=True)
    return grip


def _same_printer(r: FitTest) -> None:
    now = settings_mod.load().printer
    if r.printer != now:
        raise ValueError(f"the fit test at {r.scale_label} was made for {r.printer or 'the unnamed printer'}, and "
                         f"{now or 'the unnamed printer'} is in use: switch back to it first (or make one for this printer)")


def pick(scale: float, number: int, joint: str | None = None) -> Tolerance:
    """Keep number ``number`` of the last fit test at ``scale`` as the printer's clearance there: for every joint,
    or with ``joint`` for that one alone (it must be on the fit test)."""
    scale = check_scale(scale)
    r = last(scale)
    if r is None:
        raise LookupError(f"no fit test at {label(scale)} yet: make one first")
    if not 1 <= number <= len(r.clearances):
        raise ValueError(f"the fit test at {label(scale)} has numbers 1 to {len(r.clearances)}")
    if joint == HOLD:
        raise ValueError("the pin hold row is picked with pick_hold")
    if joint is not None and joint not in r.joints:
        raise ValueError(f"the fit test at {label(scale)} has no {joint} joint: it tested {', '.join(r.joints)}")
    _same_printer(r)
    tol = Tolerance(r.clearances[number - 1])
    settings_mod.set_clearance(scale, tol, joint)
    return tol

