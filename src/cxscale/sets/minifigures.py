"""Minifigures in a set: room cut for every joint, so the arms go into the torso and the hips and legs onto it.

A set lists a minifigure's parts one by one (the torso, the hips and legs, split from LDraw's shortcut, the arms,
the hands, the head). Built on their own, a shoulder pin and its socket are the same size: at zero clearance, or
any clearance a print can't close, they don't go together. Here each part is found by its LDraw name, placed where
it sits in a figure (``minifigure.body.placements``) and the parts that go into it are taken out of it, grown by the
joint clearance, as the minifigure builder does (``minifigure.figure.make_room``).

The joint clearance is the set's, but never less than ``MIN_JOINT_MM``: a set at zero or press keeps those for its
studs, while a joint still has to turn and come apart. A fit test's number for the ``minifigure`` joint comes first,
whatever it is: that was printed and tried. The cut parts are kept in the cache beside the plain ones.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from pathlib import Path

import numpy as np
import trimesh

from cxscale.core.scale import mm_per_ldu
from cxscale.core.tolerance import MIN_FIGURE_MM, Fits, Tolerance, default_mm
from cxscale.library import cutpool
from cxscale.library.build import PartBuilder, PartResult
from cxscale.library.geometry import load_mesh, save_exact

Plug = tuple[str, str, np.ndarray, float]    # a part that goes into a socket: its id, file, place there, and clearance

MIN_JOINT_MM = MIN_FIGURE_MM          # 0.2 mm: at 4x the minifigure builder measured 0.18 mm of gap and no overlap
JOINTS_VERSION = 5                     # bump when the cut changes: it is in the cached file's name (5: hands that click into the arms; 4: arm pins that snap in; 3: cut with fewer faces; 2: faces that only touch are left alone)

# LDraw and Rebrickable name these parts with their own word for a mini figure, short or long, sometimes with a comma
# after it; ``slots_of`` reads either as "minifigure"
LDRAW_WORD = re.compile(r"\bminifig(?:ure)?\b,?")

# the start of the name for each slot (lower case, as ``slots_of`` reads it), most specific first
NAMES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("minifigure torso", ("torso",)),
    ("minifigure hips and legs", ()),                  # a shortcut left whole: nothing to place
    ("minifigure hips", ("hips",)),
    ("minifigure leg left", ("leg_left",)),
    ("minifigure leg right", ("leg_right",)),
    ("minifigure arm left", ("arm_left",)),
    ("minifigure arm right", ("arm_right",)),
    ("minifigure hand", ("hand_left", "hand_right")),
    ("minifigure head", ("head",)),
)


# the standard part numbers, for a file whose name line is no help (3626cps2's is "FILE 3626cps2.dat")
NUMBERS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("973", ("torso",)), ("3815", ("hips",)), ("3816", ("leg_right",)), ("3817", ("leg_left",)),
    ("3818", ("arm_right",)), ("3819", ("arm_left",)), ("3820", ("hand_left", "hand_right")), ("3626", ("head",)),
)


def slots_of(name: str, pid: str = "") -> tuple[str, ...]:
    """The figure slots a part fills (a hand fills both), by its LDraw name, else its number; or none."""
    low = " ".join(LDRAW_WORD.sub("minifigure", name.lower()).split())
    hit = next((slots for start, slots in NAMES if low.startswith(start)), None)
    if hit is not None:
        return hit
    if low.startswith("minifigure") or not low or low.startswith("file "):
        stem = pid.lower()
        return next((slots for num, slots in NUMBERS if stem.startswith(num) and not stem[len(num):][:1].isdigit()), ())
    return ()


def is_minifigure_part(name: str, pid: str = "") -> bool:
    """A part of a minifigure or for one: the body (``slots_of``), anything LDraw names with its word for a figure (hair,
    helmets, capes, a lightsaber hilt), and a lightsaber blade, which LDraw files as a bar."""
    low = name.lower().lstrip("~_ ")
    return bool(slots_of(name, pid)) or LDRAW_WORD.match(low) is not None or "lightsaber" in low


# the fit test's joint (``core.tolerance.JOINTS``) for each pair in ``minifigure.body.JOINTS``; the rest are "minifigure"
JOINT_OF = {("head", "torso"): "neck", ("torso", "hips"): "hips", ("leg_left", "hips"): "hips",
            ("leg_right", "hips"): "hips"}


def joint_mm(tol: Tolerance, joints: Fits | None = None, which: str = "minifigure") -> float:
    """The clearance for a minifigure joint, in mm: its own number for ``which`` ("minifigure", "hips" or "neck"),
    else the one for "minifigure" (the hips and neck had no number of their own before), else the set's, at least
    ``MIN_JOINT_MM`` (``tolerance.default_mm``)."""
    joints = joints or {}
    return joints.get(which, default_mm(which, tol, joints))


def cut_joints(results: dict[str, PartResult], builder: PartBuilder, scale: float, tol: Tolerance,
               joints: Fits | None = None
               ) -> tuple[dict[str, PartResult], dict[str, list[str]], list[str]]:
    """Room for every minifigure joint among ``results`` (part id -> built part).

    Returns (the results, with each socket part's file now its cut copy; for each cut part, the parts it was cut
    for; warnings). Parts that are not minifigure parts, or have nothing to fit, are returned as they were.
    """
    from cxscale.minifigure import body
    from cxscale.minifigure.figure import head_shape

    lib = builder.library
    by_slot: dict[str, list[str]] = {}
    for pid, r in results.items():
        if r.status != "ok" or not r.file:
            continue
        for slot in slots_of(r.name, r.ldraw_id or pid):
            by_slot.setdefault(slot, []).append(pid)
    pairs = [(sock, plug, sp, pp) for sock, plug in body.JOINTS
             for sp in by_slot.get(sock, []) for pp in by_slot.get(plug, [])]
    if not pairs:
        return results, {}, []

    mm = mm_per_ldu(scale)
    folder = builder.part_dir(scale, tol, joints) / "joints"
    results = dict(results)
    if by_slot.get("torso"):                # the arms first: the torso's room is cut for their pins as they print
        for slot in ("arm_left", "arm_right"):
            for pid in by_slot.get(slot, []):
                results[pid] = _snap_pin(results[pid], slot == "arm_left", folder, builder, scale,
                                         joint_mm(tol, joints))
    unsnapped = dict(results)       # each part before it was snapped, for a hand whose arm cannot take its barb
    if by_slot.get("arm_left") or by_slot.get("arm_right"):    # and the hands: the arms' bores get a groove for them
        for pid in dict.fromkeys(by_slot.get("hand_left", []) + by_slot.get("hand_right", [])):
            results[pid] = _snap_post(results[pid], folder, builder, scale, joint_mm(tol, joints))
    heads = by_slot.get("head", [])
    place_for = {h: body.placements(head_shape(lib, results[h].ldraw_id or h)[0]) for h in heads}
    plain = body.placements()

    def to_figure(slot: str, pid: str) -> np.ndarray:
        m = (place_for.get(pid, plain) if slot == "head" else plain)[slot].copy()
        m[:3, 3] *= mm
        return m @ trimesh.transformations.translation_matrix(results[pid].corner_mm or [0, 0, 0])

    plugs_of: dict[str, list[tuple[str, str, str]]] = {}
    for sock, plug, sp, pp in pairs:
        plugs_of.setdefault(sp, []).append((sock, plug, pp))

    out = dict(results)
    cut_for: dict[str, list[str]] = {}
    warnings: list[str] = []
    cuts: dict[str, tuple[Path, list[Plug]]] = {}       # socket part -> the file for it, and what is cut for
    for sp, plugs in plugs_of.items():
        gaps = {(s, p): joint_mm(tol, joints, JOINT_OF.get((s, p), "minifigure")) for s, p, _ in plugs}
        key = f"v{JOINTS_VERSION}-" + "+".join(sorted(f"{s}:{p}:{pp}:{gaps[s, p]:g}" for s, p, pp in plugs))
        dst = folder / f"{sp}-{hashlib.sha256(key.encode()).hexdigest()[:10]}.stl"
        cuts[sp] = dst, [(pp, str(results[pp].file), np.linalg.inv(to_figure(sock, sp)) @ to_figure(plug, pp),
                          gaps[sock, plug]) for sock, plug, pp in plugs]
    made = _cut_all(cuts, results, builder, scale)
    for sp, (dst, _) in cuts.items():
        r, done = results[sp], made[sp]
        if not done:
            warnings.append(f"{sp} {r.name}: no room could be cut for "
                            f"{', '.join(dict.fromkeys(pp for _, _, pp in plugs_of[sp]))}, so it is as LDraw draws it")
            continue
        mesh = load_mesh(dst)
        out[sp] = r.model_copy(update={"file": str(dst), "volume_mm3": round(float(mesh.volume), 1),
                                       "area_mm2": round(float(mesh.area), 1),
                                       "watertight": bool(mesh.is_watertight), "tris": int(len(mesh.faces))})
        cut_for[sp] = list(dict.fromkeys(done))
    for hand in _barbs_without_a_groove(pairs, results, unsnapped, cut_for):
        out[hand] = unsnapped[hand]
        warnings.append(f"{hand} {results[hand].name}: an arm's room could not be cut for it, so it is left without "
                        "the post that clicks in (it would be too wide to go in)")
    return out, cut_for, warnings


ARM_HAND = {("arm_left", "hand_left"), ("arm_right", "hand_right")}


def _barbs_without_a_groove(pairs: list[tuple[str, str, str, str]], results: dict[str, PartResult],
                            unsnapped: dict[str, PartResult], cut_for: dict[str, list[str]]) -> list[str]:
    """The hands given a barb (their file is no longer the one they were built with) that an arm they go into was
    not cut for: that arm's bore is plain, and the barb is wider than it."""
    snapped = {pp for _, _, _, pp in pairs if results[pp].file != unsnapped[pp].file}
    return [hand for hand in sorted(snapped)
            if any(pp == hand and hand not in cut_for.get(sp, []) for s, p, sp, pp in pairs if (s, p) in ARM_HAND)]


def _snap_pin(r: PartResult, left: bool, folder: Path, builder: PartBuilder, scale: float, gap: float) -> PartResult:
    """An arm with the pin a printed torso takes (``minifigure.knob``), kept in the cache; another kind of arm as it is."""
    from cxscale.minifigure import knob

    key = f"v{JOINTS_VERSION}-knob-{gap:g}-{'left' if left else 'right'}"
    return _snapped(r, key, folder, builder, scale, ["torso"],
                    lambda mesh, corner: knob.printable(mesh, corner, mm_per_ldu(scale), gap, left))


def _snap_post(r: PartResult, folder: Path, builder: PartBuilder, scale: float, gap: float) -> PartResult:
    """A hand with the post that clicks into a printed arm (``minifigure.wrist``), kept in the cache; another kind of
    hand, or one too small for it, as it is."""
    from cxscale.minifigure import wrist

    key = f"v{JOINTS_VERSION}-wrist-{gap:g}"
    return _snapped(r, key, folder, builder, scale, ["arm"],
                    lambda mesh, corner: wrist.printable(mesh, corner, mm_per_ldu(scale), gap))


def _snapped(r: PartResult, key: str, folder: Path, builder: PartBuilder, scale: float, done: list[str],
             make: Callable[[trimesh.Trimesh, np.ndarray], trimesh.Trimesh | None]) -> PartResult:
    """``r`` as ``make`` remakes it (None: as it is), kept in the cache under ``key``."""
    dst = folder / f"{r.pid}-{hashlib.sha256(key.encode()).hexdigest()[:10]}.stl"
    corner = np.asarray(r.corner_mm or [0, 0, 0], float)
    if not dst.with_suffix(".json").is_file() or not dst.is_file():
        made = make(load_mesh(str(r.file)), corner)
        if made is None:
            return r
        _keep(made, dst, r.ldraw_id or r.pid, corner, scale, builder, done)
    mesh = load_mesh(dst)
    return r.model_copy(update={"file": str(dst), "volume_mm3": round(float(mesh.volume), 1),
                                "area_mm2": round(float(mesh.area), 1), "tris": int(len(mesh.faces))})


def _keep(mesh: trimesh.Trimesh, dst: Path, real: str, corner: np.ndarray, scale: float, builder: PartBuilder,
          done: list[str]) -> None:
    """A part as cut, kept at ``dst`` with its print and what it was cut for (written last: it says all is there)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    mesh.export(dst)
    save_exact(mesh, dst)
    builder._paint(real, mesh, corner, scale, dst.with_suffix(".paint.json"))
    dst.with_suffix(".json").write_text(json.dumps(done), encoding="utf-8")


def _cut_all(cuts: dict[str, tuple[Path, list[Plug]]], results: dict[str, PartResult], builder: PartBuilder,
             scale: float) -> dict[str, list[str]]:
    """``_cut_one`` for each socket part that isn't kept from before, side by side in the cut pool (each takes
    seconds: one after another they were most of a build's time). Which parts each was cut for."""
    made: dict[str, list[str]] = {}
    for sp, (dst, _) in cuts.items():
        kept = dst.with_suffix(".json")
        if dst.is_file() and kept.is_file():
            made[sp] = list(json.loads(kept.read_text(encoding="utf-8")))
    todo = sorted((sp for sp in cuts if sp not in made), key=lambda sp: results[sp].tris * len(cuts[sp][1]), reverse=True)
    args = {sp: (sp, results[sp], cuts[sp][0], cuts[sp][1], scale) for sp in todo}
    # as many workers as the build itself had: a pool of another size would be started again
    n = cutpool.workers(len(results)) if len(todo) > 1 else 1
    if n > 1:
        try:
            executor = cutpool.pool(builder, n)
            futures = {sp: cutpool.build_call(executor, _cut_one, *args[sp]) for sp in todo}
            for sp, fut in futures.items():
                try:
                    made[sp] = fut.result()
                except RuntimeError:             # a worker died (BrokenProcessPool): what's left is done here
                    cutpool.close()
        except (RuntimeError, OSError):          # no worker would start
            cutpool.close()
    for sp in todo:
        if sp not in made:
            made[sp] = _cut_one(*args[sp], builder)
    return made


def _cut_one(sp: str, r: PartResult, dst: Path, plugs: list[Plug], scale: float, builder: PartBuilder) -> list[str]:
    """Room for each plug cut in socket part ``sp`` and written to ``dst``. The plugs it could be cut for; nothing is
    written when there are none."""
    from cxscale.minifigure.figure import make_room

    mesh = load_mesh(str(r.file)).copy()
    done = []
    for pp, file, place, gap in plugs:
        moved = load_mesh(file).copy()
        moved.apply_transform(place)
        cut, ok = make_room(mesh, moved, gap)
        if ok:
            mesh = cut
            done.append(pp)
    if done:
        _keep(mesh, dst, r.ldraw_id or sp, np.asarray(r.corner_mm or [0, 0, 0], float), scale, builder, done)
    return done


def joint_note(tol: Tolerance, joints: Fits | None = None) -> str | None:
    """A line for the report when the joints get more clearance than the set."""
    if tol.mm >= MIN_JOINT_MM or "minifigure" in (joints or {}):
        return None
    return (f"mini figure joints get {MIN_JOINT_MM:g} mm of clearance, not the set's {tol.value} ({tol.mm:g} mm), "
            "so arms, hips and legs go together and turn")

