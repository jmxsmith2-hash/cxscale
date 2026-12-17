"""The standard minifigure: its parts, where each sits in the assembled figure, where its prints go, and its joints.

Every number here is in LDU, in LDraw's frame (x to the figure's left, y down, front toward -z), with the torso
at the origin. The head, hips and legs sit where LDraw's own assemblies put them (``3815c01``: legs 12 below the
hips). The arms are placed exactly on the torso's shoulder sockets (``973``'s two ``4-4cylo`` primitives: a ring
2 LDU deep, whose outer face is where the arm starts); the hands exactly on the arms' wrist bores, turned as in
LDraw's ``973c01``. Placing them from the sockets, not from that file, matters at scale: its right hand is a
third of an LDU off the wrist's axis, which is most of a millimeter at 6x.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

# slot -> the LDraw part used unless you name another (a printed one like 973p01 works too)
PARTS: dict[str, str] = {
    "head": "3626c", "torso": "973", "arm_left": "3819", "arm_right": "3818",
    "hand_left": "3820", "hand_right": "3820", "hips": "3815", "leg_left": "3817", "leg_right": "3816",
}
SLOT_NAMES = {"head": "Head", "torso": "Torso", "arm_left": "Left arm", "arm_right": "Right arm",
              "hand_left": "Left hand", "hand_right": "Right hand", "hips": "Hips", "leg_left": "Left leg",
              "leg_right": "Right leg"}
DEFAULT_COLORS = {"head": "yellow", "torso": "red", "arm_left": "red", "arm_right": "red", "hand_left": "yellow",
                  "hand_right": "yellow", "hips": "blue", "leg_left": "blue", "leg_right": "blue"}

# the torso's shoulder socket (973.dat): center of the ring and its outward axis, on the figure's left (+x)
SOCKET = np.array([13.558, 9.221, 0.0])
SOCKET_AXIS = np.array([0.9854312205091027, -0.17007442384421062, 0.0])
SOCKET_DEPTH = 2.0
# where the hand's origin is in the left arm's frame (on the wrist bore's axis), and the hand's turn there
# (from 973c01's left hand, whose post is on the bore's axis to 4 decimals)
HAND_IN_ARM = np.array([5.0, 19.0, -10.0])
_ARM_L_973C01 = np.array([[0.985328, 0.170671, 0], [-0.170671, 0.985328, 0], [0, 0, 1]])
_HAND_L_973C01 = np.array([[0.991482, 0.04898, -0.120682], [-0.119745, 0.707266, -0.696732],
                           [0.051229, 0.705249, 0.707107]])
MIRROR = np.diag([-1.0, 1.0, 1.0])


def _orthonormal(r: np.ndarray) -> np.ndarray:
    u, _, vt = np.linalg.svd(r)
    return u @ vt


def _m(rot: np.ndarray, t: np.ndarray) -> np.ndarray:
    m = np.eye(4)
    m[:3, :3] = rot
    m[:3, 3] = t
    return m


def _rz(c: float, s: float) -> np.ndarray:
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


STANDARD_HEAD_BOTTOM = 24.0     # the standard head's neck is 24 LDU below its origin (the top, under the stud)


def placements(head_bottom: float = STANDARD_HEAD_BOTTOM) -> dict[str, np.ndarray]:
    """Each slot's 4x4 placement in the figure, in LDU (LDraw part frame -> figure frame).

    ``head_bottom`` is how far below its own origin the head's neck ends. LDraw draws the standard head from its
    top, but molded heads (C-3PO's 30480 and the like) from the neck, so 0 for those. The neck's bottom sits on
    the torso's shoulders (y 0)."""
    origin = SOCKET + SOCKET_DEPTH * SOCKET_AXIS
    c, s = SOCKET_AXIS[0], -SOCKET_AXIS[1]        # the arm's pin (+x in 3818) points into the torso
    arm_right = _m(_rz(c, s), origin * [-1, 1, 1])
    arm_left = _m(_rz(c, -s), origin)
    hand_rot = _orthonormal(_ARM_L_973C01.T @ _HAND_L_973C01)
    hand_l = _m(hand_rot, HAND_IN_ARM)
    hand_r = _m(MIRROR @ hand_rot @ MIRROR, HAND_IN_ARM * [-1, 1, 1])
    t = lambda x, y, z: _m(np.eye(3), np.array([x, y, z], dtype=float))       # noqa: E731
    return {"head": t(0, -head_bottom, 0), "torso": np.eye(4), "arm_left": arm_left, "arm_right": arm_right,
            "hand_left": arm_left @ hand_l, "hand_right": arm_right @ hand_r,
            "hips": t(0, 32, 0), "leg_left": t(0, 44, 0), "leg_right": t(0, 44, 0)}


# (part that is cut, part it must clear): the cut part gets room for the other, ``clearance`` all around
JOINTS: tuple[tuple[str, str], ...] = (
    ("head", "torso"),           # the neck post in the head's bore
    ("torso", "arm_left"), ("torso", "arm_right"),       # the shoulder pins
    ("arm_left", "hand_left"), ("arm_right", "hand_right"),   # the wrist posts
    ("torso", "hips"),           # the hips' two posts inside the torso
    ("leg_left", "hips"), ("leg_right", "hips"),         # the hip bar in the legs, and the legs' tops in the hips
)


@dataclass(frozen=True)
class Region:
    """A printed area, and how a photo of it maps on.

    ``parts`` are the slots it covers, each with its offset (LDU) into the region's frame. A point is seen at
    ``(x, y)`` of that frame from the front, ``(-x, y)`` from behind (``mirror``). A side of the part is seen
    across its depth instead: ``across`` is which axis of the frame runs left to right as you look at it (0 for x,
    2 for z; ``mirror`` turns it round). ``quad`` is where the four corners you click are, in those coordinates:
    top left, top right, bottom right, bottom left as you look at it. Only faces turned toward you (``facing``,
    within ``min_facing``) and not hidden behind another face are painted.
    """
    key: str
    title: str
    parts: tuple[tuple[str, tuple[float, float, float]], ...]
    facing: tuple[float, float, float]
    mirror: bool
    quad: tuple[tuple[float, float], ...]
    min_facing: float
    how: str            # what to click
    across: int = 0     # the frame's axis that runs left to right in the photo (0: x, 2: z)


_HEAD_QUAD = ((-13.0, 0.0), (13.0, 0.0), (13.0, 21.0), (-13.0, 21.0))
_TORSO_QUAD = ((-12.0, 0.0), (12.0, 0.0), (19.0, 32.0), (-19.0, 32.0))
_LEGS_QUAD = ((-18.0, 0.0), (18.0, 0.0), (19.5, 40.0), (-19.5, 40.0))
_HEAD_HOW = ("the corners of the box around the head, stud and neck left out: the top of the head's dome "
             "at its sides, and the bottom of its sides where it curves in to the neck")
SPECIAL_HEAD_HOW = ("the corners of the box around the whole head as you see it: its widest points at the top, "
                    "then the same width down where it meets the torso")
# The sides. Seen from the figure's left (+x) its front (-z) is on your left and its back on your right, so what
# runs left to right is z; from the figure's right (-x) the front is on your right, so z is turned around. Measured
# on 973 (the torso's side slopes 10 degrees out, 20 LDU deep from the front to the back, y 0 at the shoulders to
# 32 at the bottom edge) and on 3818/3819 (the arm's outer side, in the arm's own frame: from the back of the upper
# arm at z 6 to the forearm's most forward point at z -13, from y -4 at the shoulder to 22 at the wrist).
_TORSO_SIDE_QUAD = ((-10.0, 0.0), (10.0, 0.0), (10.0, 32.0), (-10.0, 32.0))
_ARM_LEFT_QUAD = ((-13.0, -4.0), (6.0, -4.0), (6.0, 22.0), (-13.0, 22.0))
_ARM_RIGHT_QUAD = ((-6.0, -4.0), (13.0, -4.0), (13.0, 22.0), (-6.0, 22.0))
_TORSO_LEFT_HOW = ("the corners of the torso's left side (the figure's left, seen square on, front to your left): "
                   "the two top corners are where the shoulder slopes down from the neck, at the front and at the "
                   "back, then the two bottom corners straight below them")
_TORSO_RIGHT_HOW = ("the corners of the torso's right side (the figure's right, seen square on, front to your "
                    "right): the two top corners are where the shoulder slopes down from the neck, at the back and "
                    "at the front, then the two bottom corners straight below them")
_ARM_LEFT_HOW = ("the box around the left arm's outer side, seen square on from the figure's left with the hand "
                 "down and the front to your left: the top corners are the top of the shoulder, at the back of the "
                 "upper arm and at the front of the forearm's reach, then the same two edges at the bottom, where "
                 "the hand fits (the forearm leans forward, so the box is wider than the shoulder)")
_ARM_RIGHT_HOW = ("the box around the right arm's outer side, seen square on from the figure's right with the hand "
                  "down and the front to your right: the top corners are the top of the shoulder, at the back of "
                  "the upper arm and at the front of the forearm's reach, then the same two edges at the bottom, "
                  "where the hand fits (the forearm leans forward, so the box is wider than the shoulder)")
_TORSO_HOW = "the torso's four corners: the two shoulder tops by the neck, then the two bottom corners"
_LEGS_HOW = ("the top corners of the hips (just under the torso), then the outer bottom corners of the feet")

REGIONS: dict[str, Region] = {r.key: r for r in (
    Region("head_front", "Face", (("head", (0, 0, 0)),), (0, 0, -1), False, _HEAD_QUAD, 0.2, _HEAD_HOW),
    Region("head_back", "Back of head", (("head", (0, 0, 0)),), (0, 0, 1), True, _HEAD_QUAD, 0.2, _HEAD_HOW),
    Region("torso_front", "Torso front", (("torso", (0, 0, 0)),), (0, 0, -1), False, _TORSO_QUAD, 0.5, _TORSO_HOW),
    Region("torso_back", "Torso back", (("torso", (0, 0, 0)),), (0, 0, 1), True, _TORSO_QUAD, 0.5, _TORSO_HOW),
    Region("legs_front", "Hips and legs", (("hips", (0, 0, 0)), ("leg_left", (0, 12, 0)), ("leg_right", (0, 12, 0))),
           (0, 0, -1), False, _LEGS_QUAD, 0.5, _LEGS_HOW),
    Region("torso_left", "Torso, left side", (("torso", (0, 0, 0)),), (1, 0, 0), False, _TORSO_SIDE_QUAD, 0.5,
           _TORSO_LEFT_HOW, 2),
    Region("torso_right", "Torso, right side", (("torso", (0, 0, 0)),), (-1, 0, 0), True, _TORSO_SIDE_QUAD, 0.5,
           _TORSO_RIGHT_HOW, 2),
    Region("arm_left", "Left arm", (("arm_left", (0, 0, 0)),), (1, 0, 0), False, _ARM_LEFT_QUAD, 0.5,
           _ARM_LEFT_HOW, 2),
    Region("arm_right", "Right arm", (("arm_right", (0, 0, 0)),), (-1, 0, 0), True, _ARM_RIGHT_QUAD, 0.5,
           _ARM_RIGHT_HOW, 2),
)}


def head_quad(lo: Sequence[float], hi: Sequence[float], standard: bool) -> tuple[tuple[float, float], ...]:
    """Where the four clicked corners of a head photo are, in the head's own LDU: the standard head's box (stud
    and neck left out) or, for a molded head, the box around the whole head (``lo``/``hi``: its bounds)."""
    if standard:
        return _HEAD_QUAD
    x0, y0, x1, y1 = float(lo[0]), float(lo[1]), float(hi[0]), float(hi[1])
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
