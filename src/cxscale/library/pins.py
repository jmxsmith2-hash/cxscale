"""Technic pins that go in when printed: the lip, ribs and collar sized for a printer, not scaled up.

LDraw draws a pin end (``connect.dat``, ``confric*.dat`` ...) with a shaft as wide as the hole (radius 6 LDU), a snap
lip at its tip 6.5 LDU in radius, friction ribs about 6.27, and a collar of radius 8 that sits in the hole's recess
(``peghole.dat``: radius 8, 2 deep), all exactly. Scaled, the lip stands 0.2 mm x scale proud of the hole: 0.65 mm a
side at 3.24x, which a pin of LEGO's size takes up by bending its thin prongs, and a printed one, 3.24 times as thick,
can't. A clearance only widens the bore, so no clearance fixed it.

So each pin end is cut to an envelope turned around its axis (``shape``):

- the lip stands ``grip`` mm proud of the hole as it is cut (the bore's own clearance included), at every scale, and
  never more than LDraw draws it; its tip side is a 45 degree lead-in, its back a 75 degree step that hooks behind the far
  end of the hole's square-edged bore, so pulling it out takes several times what pushing it in did;
- friction ribs and stop rings stand half the grip proud;
- the tip's edge is chamfered;
- the collar is made smaller by the pin clearance (at least ``COLLAR_GAP_MM``) and that much shorter at its front, so
  it drops into the recess, with its front edge chamfered;
- the corner where the shaft meets the collar gets a small fillet, where a pin snaps when it is bent, no wider than
  the hole as cut so the collar still seats.

Nothing that carries load gets thinner: the shaft, its wall and its slot are left as LDraw draws them (the envelope is
never inside radius 6), so a pin is as strong as before and goes in because there is less to squeeze. The fillet adds
material. The hole's mouths stay square (``fits.ease_holes``): they are what the lip hooks behind.

A loose pin (or an axle pin) prints lying down, so its layers run along it and it bends rather than snapping
between them (``lie_down``). Lying on its collar, its shaft would hang over the plate on supports, whose scars make
it rough and fat just where it has to slide in; so it lies on a flat instead, a tenth of the shaft's radius deep, that
the collar and the lip are cut down to as well (``flatten``). The lip and ribs still grip all around but there.
"""

from __future__ import annotations

import math
import re
from typing import NamedTuple, cast

import numpy as np
import trimesh

from cxscale.core.tolerance import GRIP_MM as GRIP_MM
from cxscale.library.geometry import boolean, sections_for
from cxscale.library.interference import union

SHAFT_LDU = 6.0            # a pin's shaft, and the hole it goes in
LIP_LDU = 6.5              # the snap lip LDraw draws at a pin's tip
COLLAR_LDU = 8.0           # a pin's collar, and the recess at a hole's end
LIP_LONG_LDU = 2.0         # how far the lip runs back from the tip
RIB_SHARE = 0.5            # ribs and stop rings stand this share of the grip proud of the hole
COLLAR_GAP_MM = 0.1        # a collar is at least this much smaller than its recess, all around and at its front
LEAD_MAX_MM = 0.4          # the tip's chamfer and a hole mouth's: half a LDU, and never more than this
FILLET_SHARE = 0.6         # the fillet at the collar, as a share of the tip's chamfer (and never wider than the hole)
BACK_SLOPE = math.tan(math.radians(75.0))   # the lip's back: this much in for each mm along (steep: it holds)
REACH_MM = 0.3             # the envelope cuts this far outside the lip, a rib or the collar (air only)
EPS_MM = 0.01              # how far short of a face the cut stops, so faces never meet exactly
FLAT_SHARE = 0.1           # a loose pin lies on a flat this share of its shaft's radius deep


class End(NamedTuple):
    """Where things are along a pin primitive's own Y (LDU). The pin runs from ``start`` to ``base`` along +Y."""
    start: float                            # the tip (or where a middle piece starts)
    base: float                             # where the pin meets the part, or the next piece
    lip: bool = True                        # has a snap lip at ``start``
    collar: tuple[float, float] | None = None   # the collar's Y range
    ring: bool = False                      # only a stop ring or rib (a narrow band, no shaft of its own)


_WITH_COLLAR = End(-20.0, 0.0, True, (-2.0, 0.0))
_NO_COLLAR = End(-20.0, 0.0, True, None)
PIN_ENDS: dict[str, End] = {
    # tip at -20, collar from -2 to 0
    **{n: _WITH_COLLAR for n in ("connect", "connect5", "connect6", "connect7", "connect8",
                                 "confric", "confric4", "confric5", "confric10", "confric11")},
    # tip at -20, no collar: the shaft runs into the part's face at 0
    **{n: _NO_COLLAR for n in ("connect2", "connect10", "confric2", "confric6", "confric12")},
    "connect3": End(-10.0, 0.0, True, (-2.0, 0.0)),        # half pins
    "connect4": End(-10.0, 0.0, True, None),
    "confric3": End(-40.0, 0.0, True, (-2.0, 0.0)),        # a 2.0 long end
    # the end of a long pin built in halves: its lip at 0, the shaft running on along +Y
    **{n: End(0.0, 7.0) for n in ("connectcollar1", "connectcollar2", "connectcollar5")},
    **{n: End(0.0, 10.0) for n in ("connectcollar3", "connectcollar4")},
    # the middle of a long friction pin: ribs, and a collar, but no tip
    "confric8": End(-20.0, 0.0, False, (-2.0, 0.0)),
    "confric9": End(-20.0, 0.0, False, (-2.0, 0.0)),
    # stop rings around a long pin's middle
    "connectring": End(-2.0, 2.0, False, None, True),
    "confricrib4": End(-2.0, 2.0, False, None, True),
}


def lead_mm(mm: float) -> float:
    """The chamfer at a pin's tip and at a hole's mouth: half a LDU, at most ``LEAD_MAX_MM``."""
    return min(LEAD_MAX_MM, 0.5 * mm)


class Profile(NamedTuple):
    """A pin end's envelope, in mm: (radius, distance from ``start`` along the pin) points of what may stay, and
    how far out the cut goes there. Turned around the axis, the space between them is cut away."""
    inner: list[tuple[float, float]]
    outer: list[tuple[float, float]]
    fillet: list[tuple[float, float]] | None


def profile(end: End, mm: float, rs: float, n: float, pin_tol: float, grip: float) -> Profile:
    """The envelope of one pin end. ``mm`` is a LDU in mm, ``rs`` and ``n`` the primitive's own scale across and
    along, ``pin_tol`` the pin holes' clearance (mm, below 0 for a press fit) and ``grip`` how far the lip stands proud
    of the hole as cut."""
    shaft, lip_ld, collar = SHAFT_LDU * mm * rs, LIP_LDU * mm * rs, COLLAR_LDU * mm * rs
    hole = shaft + pin_tol
    lip = min(max(hole + grip, shaft), lip_ld)
    body = max(hole + RIB_SHARE * grip, shaft) + EPS_MM      # (never on the shaft's own surface)
    lip = max(lip, body)
    lead = lead_mm(mm)
    long = (end.base - end.start) * n * mm
    stop = long - EPS_MM
    inner: list[tuple[float, float]] = []
    if end.lip:
        tip = shaft - lead
        ramp = lip - tip                                    # 45 degrees: as far along as it rises
        lip_end = LIP_LONG_LDU * n * mm
        back = min((lip - body) / BACK_SLOPE, max(lip_end - ramp, 0.0))
        inner += [(tip - EPS_MM, -EPS_MM), (lip, ramp), (lip, max(lip_end - back, ramp)), (body, lip_end)]
    else:
        inner.append((body, -EPS_MM))
    fillet = None
    if end.collar is not None:
        c0 = (end.collar[0] - end.start) * n * mm
        gap = max(pin_tol, COLLAR_GAP_MM)
        small = collar - gap
        front = c0 + gap
        chamfer = min(lead, small - body - 0.05)
        # in front of the shortened collar nothing may stand wider than the bore, or it would rest on the recess's floor
        bore = max(shaft + EPS_MM, min(body, hole - 2 * EPS_MM))
        inner += [(body, c0 - 0.05), (bore, c0 - 0.05), (bore, front), (small - chamfer, front),
                  (small, front + chamfer), (small, stop)]
        # the fillet stays inside the hole as cut, so it needs no bevel at the hole's mouth: that edge is what the
        # lip of a pin from the other side hooks behind, and is kept square
        f = min(FILLET_SHARE * lead, max(pin_tol, 0.0))
        if f >= 0.03 and (end.lip or end.start < end.collar[0]):
            fillet = [(shaft - 0.05, front - f), (shaft - 0.05, front + 0.05), (shaft + f, front + 0.05)]
        out_r = collar + REACH_MM
        outer = [(lip_ld + REACH_MM, -EPS_MM), (lip_ld + REACH_MM, c0), (out_r, c0), (out_r, stop)]
    else:
        inner.append((body, stop))
        outer = [(lip_ld + REACH_MM, -EPS_MM), (lip_ld + REACH_MM, stop)]
    return Profile(inner, outer, fillet)


def _ring_solid(inner: list[tuple[float, float]], outer: list[tuple[float, float]]) -> trimesh.Trimesh:
    """The solid between two profiles (``inner`` and ``outer`` each run from the start to the stop), turned around Z."""
    pts = [*inner, *reversed(outer)]
    pts.append(pts[0])
    line = np.array(pts, dtype=float)
    # counterclockwise in (radius, z), so the faces look outward
    area = 0.5 * float(np.sum(line[:-1, 0] * line[1:, 1] - line[1:, 0] * line[:-1, 1]))
    if area < 0:
        line = line[::-1]
    r = float(line[:, 0].max())
    return trimesh.creation.revolve(line, sections=sections_for(r))


def _placed(solid: trimesh.Trimesh, tip: np.ndarray, along: np.ndarray, x: np.ndarray) -> trimesh.Trimesh:
    m = np.eye(4)
    z = along / np.linalg.norm(along)
    xx = x - z * float(x @ z)
    xx /= max(float(np.linalg.norm(xx)), 1e-12)
    m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = xx, np.cross(z, xx), z, tip
    solid.apply_transform(m)
    return solid


def ends(stored: list[dict]) -> list[dict]:
    """The pin ends among a part's stored fits (``geometry.hole_axes`` gives them as kind ``pin``)."""
    return [s for s in stored if s.get("kind") == "pin" and s.get("prim") in PIN_ENDS]


def tools(spec: dict, mm: float, pin_tol: float, grip: float) -> tuple[trimesh.Trimesh, trimesh.Trimesh | None]:
    """The cut (what lies outside the envelope) and the fillet (to add) for one pin end, placed on the part."""
    end = PIN_ENDS[spec["prim"]]
    rs, n = float(spec.get("rs", 1.0)), float(spec.get("n", 1.0))
    p = profile(end, mm, rs, n, pin_tol, grip)
    a = np.asarray(spec["a"], float)
    tip = np.asarray(spec["c"], float) * mm + a * end.start * n * mm
    x = np.asarray(spec["x"], float)
    cut = _placed(_ring_solid(p.inner, p.outer), tip, a, x)
    fillet = None
    if p.fillet is not None:
        tri = [*p.fillet, p.fillet[0]]
        line = np.array(tri, dtype=float)
        area = 0.5 * float(np.sum(line[:-1, 0] * line[1:, 1] - line[1:, 0] * line[:-1, 1]))
        if area < 0:
            line = line[::-1]
        fillet = _placed(trimesh.creation.revolve(line, sections=sections_for(float(line[:, 0].max()))), tip, a, x)
    return cut, fillet


DEBRIS_MM3 = 0.001         # a body this small left by a cut is a speck of the boolean, not part of the part


def _bodies(mesh: trimesh.Trimesh) -> list[trimesh.Trimesh]:
    """The part's bodies, without the specks a boolean leaves where a cut grazes the surface."""
    return [b for b in mesh.split(only_watertight=False) if abs(float(b.volume)) > DEBRIS_MM3]


def _kept(out: trimesh.Trimesh, bodies: int) -> trimesh.Trimesh | None:
    """``out`` without specks when it still has ``bodies`` bodies and is closed, else None."""
    if not out.is_watertight:
        return None
    parts = out.split(only_watertight=False)
    real = [b for b in parts if abs(float(b.volume)) > DEBRIS_MM3]
    if len(real) != bodies:
        return None
    if len(real) == len(parts):
        return out
    cleaned = cast(trimesh.Trimesh, trimesh.util.concatenate(real))
    return cleaned if cleaned.is_watertight else None


def shape(mesh: trimesh.Trimesh, stored: list[dict], mm: float, pin_tol: float, grip: float
          ) -> tuple[trimesh.Trimesh, int]:
    """Every pin end of the part cut to its envelope and filleted. Returns (mesh, pin ends shaped); a pin end
    whose cut fails or would break the part in two is left as it was."""
    done = 0
    if not mesh.is_watertight:
        return mesh, 0
    bodies = len(_bodies(mesh))
    for spec in ends(stored):
        cut, fillet = tools(spec, mm, pin_tol, grip)
        try:
            out = _kept(boolean("difference", [mesh, cut]), bodies)
        except Exception:  # noqa: BLE001 - the boolean engine raises plain exceptions; leave this end as drawn
            continue
        if out is None:
            continue
        if fillet is not None:
            joined, ok = union(out, [fillet])
            filled = _kept(joined, bodies) if ok else None
            if filled is not None:
                out = filled
        mesh = out
        done += 1
    return mesh, done


# -- loose pins print lying down, on a flat -----------------------------------------------------------------------------

BAR = re.compile(r"^Technic (Pin|Axle)\b(?!.*\b(Joiner|Connector|Hole|Bush)\b)", re.IGNORECASE)
LYING_KINDS = ("pin", "axle", "round")      # a part with any other fit (a stud, a tube) isn't laid on a flat


def is_pin_or_axle(name: str) -> bool:
    """Is a part a loose Technic pin or axle (by its LDraw name), which carries the load of a joint on its own?
    An axle joiner, a connector or a bush has a hole in it and is not."""
    return bool(BAR.search(name.strip("~=_ ")))


def lie_down(name: str, stored: list[dict], mesh: trimesh.Trimesh | None = None, mm: float = 1.0
             ) -> np.ndarray | None:
    """Which way is down (a unit vector in the part's own frame) for a loose pin or axle pin to lie on its flat, across
    its axis. A pin lies with its slots open to the plate, so its prongs lie side by side and each stands on the plate
    (with a slot flat, what is above it hangs over it: the whole top half of a pin slotted along its length). An axle
    pin lies with its cross turned 45 degrees, so no arm of the cross hangs out flat (its pin's slot is then at 45
    degrees too, which prints). Which way a primitive's slot runs isn't the same in all of them (``connect``'s is thin
    along its z, ``confric``'s along its x), so with ``mesh`` (the part, a LDU ``mm`` long) the slot is looked for near each tip
    (``_slot_across``) and the way along it taken. A slot elsewhere (2780's runs through its middle, across its end
    slots) then lies flat, held at both ends: a bridge, which prints, where a prong lying on a slot is held at one end
    only. Where the tips show no slot to go by, the way with the least looking down off the plate (``_facing_down``)
    is taken; without ``mesh``, across the first pin end's x.
    None for any other part, a pin with a stud or the like on it, or one whose ends don't all lie on one line."""
    if not is_pin_or_axle(name) or any(s.get("kind") not in LYING_KINDS for s in stored):
        return None
    es = ends(stored)
    if not es:
        return None
    a0 = np.asarray(es[0]["a"], float)
    c0 = np.asarray(es[0]["c"], float)
    for e in [*es[1:], *(s for s in stored if s.get("kind") == "axle")]:
        a, c = np.asarray(e["a"], float), np.asarray(e["c"], float)
        off = (c - c0) - a0 * float((c - c0) @ a0)
        if abs(abs(float(a @ a0)) - 1.0) > 1e-3 or float(np.linalg.norm(off)) > 0.5:
            return None
    axles = [s for s in stored if s.get("kind") == "axle" and "x" in s and "z" in s]
    if axles:       # between the arms of the cross: its two diagonals
        x, z = (np.asarray(axles[0][k], float) for k in ("x", "z"))
        ways = [(x + z) / np.sqrt(2.0), (x - z) / np.sqrt(2.0)]
    else:           # across the pin, in either plane its slots might lie in
        ways = [np.asarray(es[0]["x"], float), np.asarray(es[0]["z"], float)]
    ways = [_plus_y(w - a0 * float(w @ a0)) for w in ways]
    if mesh is not None and len(ways) > 1:
        gaps = [g for g in (_slot_across(mesh, e, mm) for e in es) if g is not None]
        if gaps:            # the prongs side by side: down along the slot, across the gap as little as can be
            across = [sum(abs(float(w @ g)) for g in gaps) for w in ways]
            if abs(across[0] - across[1]) > 0.2 * len(gaps):
                return ways[int(np.argmin(across))]
        hangs = [_facing_down(mesh, lying_rotation(w, stored)) for w in ways]
        return ways[int(np.argmin(np.round(hangs, 1)))]
    return ways[0]


SLOT_LOOK = 3.0     # LDU in from a pin's tip where its slot is looked for (a slot runs 8.5 in)


def _slot_across(mesh: trimesh.Trimesh, spec: dict, mm: float) -> np.ndarray | None:
    """The way across a pin end's slot (a unit vector, its axis left out), from where its two prongs' middles are a
    little in from the tip; None when the mesh there isn't two prongs. ``spec`` is the end, ``mm`` a LDU in the
    mesh's millimeters."""
    end = PIN_ENDS[spec["prim"]]
    a = np.asarray(spec["a"], float)
    n = float(spec.get("n", 1.0))
    at = np.asarray(spec["c"], float) * mm + a * (end.start + SLOT_LOOK) * n * mm
    sec = mesh.section(plane_origin=at, plane_normal=a)
    if sec is None:
        return None
    planar, to_3d = sec.to_2D()
    prongs = [p for p in planar.polygons_full if p.area > 0.05 * sum(q.area for q in planar.polygons_full)]
    if len(prongs) != 2:
        return None
    mids = [to_3d @ np.array([*p.centroid.coords[0], 0.0, 1.0]) for p in prongs]
    gap = (mids[0] - mids[1])[:3]
    gap = gap - a * float(gap @ a)
    size = float(np.linalg.norm(gap))
    return gap / size if size > 1e-6 else None


HANG_COS = math.cos(math.radians(60.0))     # a face looking down more steeply than this hangs (or bridges)


def _facing_down(mesh: trimesh.Trimesh, rotation: np.ndarray) -> float:
    """How much of ``mesh`` (mm squared) looks down, more than 30 degrees below level, off the plate, standing as
    ``rotation`` stands it: a slot's ceiling counts, though the slicer would bridge it (the floor under a pin's slot
    is the plate itself when the slot is open to it)."""
    normals = np.asarray(mesh.face_normals) @ np.asarray(rotation).T
    heights = np.asarray(mesh.triangles_center) @ np.asarray(rotation)[2]
    low = float((np.asarray(mesh.vertices) @ np.asarray(rotation)[2]).min())
    hanging = (-normals[:, 2] > HANG_COS) & (heights > low + 0.5)
    return float(np.asarray(mesh.area_faces)[hanging].sum())


def _plus_y(down: np.ndarray) -> np.ndarray:
    """``down`` made a unit vector, turned to the way most like LDraw's down (+y), then +z, then +x."""
    down = down / np.linalg.norm(down)
    key = tuple(round(float(down[k]), 6) for k in (1, 2, 0))
    return down if key >= (0.0, 0.0, 0.0) else -down


def lying_rotation(down: np.ndarray, stored: list[dict]) -> np.ndarray:
    """The rotation (rows: the plate's x, y and up, in the part's frame, as ``orient.Orientation`` has it) that lays
    the part with ``down`` down and its axis along the plate's x."""
    down = np.asarray(down, float)
    up = -down / np.linalg.norm(down)
    a = np.asarray(ends(stored)[0]["a"], float)
    a = a - up * float(a @ up)
    a = a / np.linalg.norm(a)
    return np.vstack([a, np.cross(up, a), up])


def flatten(mesh: trimesh.Trimesh, stored: list[dict], down: np.ndarray, mm: float) -> tuple[trimesh.Trimesh, bool]:
    """Cut the flat a loose pin lies on: everything further ``down`` than a tenth of the shaft's radius inside its
    lowest line goes, the collar's and the lip's bottoms with it. Returns (mesh, whether it was cut)."""
    es = ends(stored)
    if not es or not mesh.is_watertight:
        return mesh, False
    down = np.asarray(down, float)
    depth = max(float(np.asarray(e["c"], float) @ down) * mm + SHAFT_LDU * mm * float(e.get("rs", 1.0)) * (1 - FLAT_SHARE)
                for e in es)
    big = float(np.linalg.norm(mesh.extents)) * 4 + 10.0
    box = trimesh.creation.box(extents=[big, big, big])
    m = trimesh.geometry.align_vectors([0.0, 0.0, 1.0], down)
    m[:3, 3] = down * (depth + big / 2)
    box.apply_transform(m)
    bodies = len(_bodies(mesh))
    try:
        out = _kept(boolean("difference", [mesh, box]), bodies)
    except Exception:  # noqa: BLE001 - the boolean engine raises plain exceptions; leave it round
        return mesh, False
    return (mesh, False) if out is None else (out, True)
