"""Building a set: every part at one scale and clearance, one colored 3MF each, plates, and a manifest."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Any

from cxscale.core import settings as settings_mod
from cxscale.core import tolerance
from cxscale.core.eta import BuildClock
from cxscale.core.paths import clear_folder
from cxscale.core.scale import check_scale, label, mm_per_ldu
from cxscale.core.settings import PLATE_GAP_RANGE, Settings
from cxscale.core.tolerance import Tolerance
from cxscale.library import paint
from cxscale.library.build import BuildPaused, PartBuilder, Progress, part_paint
from cxscale.library.geometry import load_mesh
from cxscale.library.ldraw import MAIN_COLOR, SEARCH_DIRS, Library
from cxscale.outputs import bambu, estimate, packing, printcost
from cxscale.outputs.threemf import MeshBlock, Plate, slot_of
from cxscale.sets import colors, minifigures, print_colors, stepplates
from cxscale.sets import instructions as instructions_mod
from cxscale.sets.buildinfo import (
    ALL_COLORS,
    ALL_FOLDER,
    BY_STEP,
    FIGURES,
    MINIFIGURE_FOLDER,
    MINIFIGURE_PLATES,
    OPEN_PART,
    PLATES_FOLDER,
    STEPS_FOLDER,
    WORK_FOLDER,
    BuiltPart,
    PlateInfo,
    PlatePart,
    SetBuild,
    _file_name,
    _folder_name,
    _plate_name,
    filament_slots,
    flat_cloth,
    in_any_color,
    mixed_clearances,
    out_folder,
    pattern_filament,
    split_shortcuts,
    step_sheet,
    steps_text,
)
from cxscale.sets.model import FIGURE_STEP, SetDef, SetPart
from cxscale.sets.pieces import (
    CLOTH,
    ORIENT,
    PIN,
    PLATES,
    _cut_all,
    _fits_bed_across,
    _hangs,
    _pack_ahead,
    _piece_name,
    _plate_lines,
    _prepare_all,
    _shares,
    _standing,
    _write_part,
    _write_pieces,
    thicken_cloth,
)

MIN_GAP_MM, MAX_GAP_MM = PLATE_GAP_RANGE


# settings that change nothing a build makes: what you have of each filament and what it costs (costs are worked out
# when they are shown), where programs are, your other printers, and the clearance for scales other than the build's
# (the one it uses is ``tol`` and ``joints``). Before, changing any of them (``filament_on_hand`` changes as you print)
# made the next build of every set start again.
NOT_BUILT_FROM = frozenset({"filament_on_hand", "spool_price", "spool_g", "currency", "rebrickable_api_key",
                            "bambu_studio_path", "blender_path", "ldraw_dir", "prebuild_min_free_gb", "printer",
                            "printers", "clearance_by_scale", "joint_clearance_by_scale", "phone_alert_url",
                            "phone_alert_minutes"})
SET_NOT_BUILT_FROM = frozenset({"placed", "placed_own", "notes", "tolerance", "tolerance_by_scale", "fits",
                                "fits_by_scale", "plain", "any_color"})


def _fingerprint_of(s: SetDef, scale: float, tol: Tolerance, joints: tolerance.Fits, gap: float, merge: bool,
                    plates: bool, settings: Settings, builder: PartBuilder, instructions: bool = True,
                    by_step: bool = False, step_files: bool = False, any_color: bool = False) -> dict[str, str]:
    """Everything a set's files are made from, each a short digest by name (``settings.<name>`` for each setting):
    the set itself, the scale and clearances, the settings, the LDraw library (its folder, and when a part was last
    added to it), and the versions of the steps that make parts. ``_why`` names the ones that changed."""
    from cxscale import __version__
    from cxscale.library.build import CUT, PIPELINE
    from cxscale.library.voxel import FINER_FROM, FINER_MOST, REMAKE, finer
    from cxscale.outputs.bambu import QUALITY

    lib = builder.library
    stamp = []          # a folder's time changes when a part is added to it or taken out
    root = lib.root if lib is not None else None
    for d in SEARCH_DIRS:
        try:
            stamp.append(root.joinpath(*d.split("/")).stat().st_mtime_ns if root is not None else None)
        except OSError:
            stamp.append(None)
    what: dict[str, Any] = {
        "set": s.model_dump(mode="json", exclude=set(SET_NOT_BUILT_FROM)), "scale": scale, "clearance": tol.value,
        "joints": dict(joints), "gap": gap, "merge": merge, "plates": plates,
        "instructions": instructions, "by_step": by_step, "step_files": step_files, "hires": builder.hires, "closed": builder.closed,
        "overrides": builder.overrides, "ldraw": [str(root), stamp], "versions": [__version__, CUT, PIPELINE, ORIENT, CLOTH, PLATES, minifigures.JOINTS_VERSION],
        "print": QUALITY}
    if s.plain:                 # (only then: a set with none keeps its last build's fingerprint)
        what["plain"] = sorted(s.plain)
    if any_color:              # (the same)
        what["any_color"] = True
    figures = [lab for lab in s.step_labels(figure_test(lib)) if lab.startswith(FIGURE_STEP)] if s.steps else []
    if figures:                 # its minifigure steps are named apart (only then, so other sets' builds still stand)
        what["step_names"] = figures
    if finer(scale) > 1:        # above 3x the parts' voxel is finer than it was (voxel.base_voxel): 3x and below keep theirs
        what["voxel"] = [FINER_FROM, FINER_MOST, REMAKE]
    for name, value in settings.model_dump(mode="json", exclude=set(NOT_BUILT_FROM)).items():
        what[f"settings.{name}"] = value
    for name, value in builder.settings.model_dump(mode="json", exclude=set(NOT_BUILT_FROM)).items():
        if builder.settings is not settings and value != what.get(f"settings.{name}"):
            what[f"parts.{name}"] = value       # (the part builder's own settings, when they differ)
    return {k: hashlib.sha256(json.dumps(v, sort_keys=True, default=str).encode()).hexdigest()[:12]
            for k, v in what.items()}


def _fingerprint(*args: Any, **kwargs: Any) -> str:
    """``_fingerprint_of`` in one digest: the same again needs no build."""
    parts = _fingerprint_of(*args, **kwargs)
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:20]


WHY = {"set": "the set's parts", "scale": "the scale", "clearance": "the clearance", "joints":
       "the joints' clearances", "gap": "the space between parts on a plate", "merge": "merging colors to fit the AMS",
       "plates": "plates on or off", "instructions": "instructions on or off", "by_step": "plates by building step",
       "step_files": "a file for each step",
       "hires": "the detail of the parts", "closed": "how parts are closed", "overrides": "the parts' own fixes",
       "ldraw": "the LDraw library", "versions": "CXscale was updated", "print": "the print settings",
       "voxel": "how big parts are made", "step_names": "the minifigure steps are named apart",
       "plain": "the parts printed plain", "any_color": "plates in any color or the set's own"}

SETTING_WHY = {"bed_mm": "the printer's bed size", "nozzle_mm": "the nozzle", "bambu_model": "the printer model",
               "ams_slots": "the AMS slots", "split_big": "cutting big parts to fit the bed",
               "cloth_min_mm": "the cape thickness", "bed_temp_c": "the bed temperature", "pin_grip_mm": "the pin hold",
               "pin_grip_by_scale": "the pin hold", "emblem_svg": "the stud emblem", "emblem_min_scale":
               "the stud emblem", "emblem_depth_mm": "the stud emblem", "max_triangles": "the parts' detail",
               "voxel_mm_per_scale": "the parts' detail", "remesh_adaptivity": "the parts' detail",
               "remesh_snap_voxels": "the parts' detail", "remesh_refine_mm_per_scale": "the parts' detail",
               "max_voxels_across": "the parts' detail", "draft": "draft quality", "plate_gap_mm":
               "the space between parts on a plate", "merge_prints": "merging colors to fit the AMS",
               "plates_by_step": "plates by building step", "step_files": "a file for each step"}


def _why(last: dict[str, str], now: dict[str, str]) -> list[str]:
    """What changed since the last build, in words: ``_fingerprint_of`` then and now."""
    if not last:
        return []
    changed = sorted(k for k in set(last) | set(now) if last.get(k) != now.get(k))
    said = []
    for k in changed:
        if k.startswith(("settings.", "parts.")):
            name = k.split(".", 1)[1]
            said.append(SETTING_WHY.get(name) or "the setting " + name.replace("_", " "))
        else:
            said.append(WHY.get(k, k))
    return list(dict.fromkeys(said))


def _last(out: Path) -> SetBuild | None:
    """The last build in ``out``, as its manifest says."""
    try:
        return SetBuild.model_validate_json((out / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _unchanged(out: Path, fingerprint: str, last: SetBuild | None = None) -> SetBuild | None:
    """The last build in ``out``, when it was made from the same things and its files are all still there."""
    last = last or _last(out)
    if last is None or last.fingerprint != fingerprint:
        return None
    files = [p.file_3mf for p in last.parts if p.file_3mf] + [pl.file for pl in last.plates] + last.minifigure_files
    files += [last.instructions] if last.instructions else []
    files += [p.pieces_file for p in last.parts if p.pieces_file]
    if not all((out / f).is_file() for f in files):
        return None
    return last


def figure_test(library: Library | None) -> Callable[[str], bool] | None:
    """Is a part id a minifigure's (by its LDraw name)? For ``SetDef.step_labels``; None with no library."""
    if library is None:
        return None
    return lambda pid: minifigures.is_minifigure_part(library.name(pid), pid)


def build_set(s: SetDef, scale: float, tol: Tolerance | None = None, builder: PartBuilder | None = None,
              settings: Settings | None = None, progress: Progress | None = None, plates: bool = True,
              gap_mm: float | None = None, merge_prints: bool | None = None, force: bool = False,
              instructions: bool = True, by_step: bool | None = None, step_files: bool | None = None,
              clock: BuildClock | None = None, stop: Callable[[], bool] | None = None,
              any_color: bool | None = None) -> SetBuild:
    """Build ``s`` at ``scale``. The clearance is ``tol``, else the set's choice for that scale, else the
    printer's (from a fit test), else the set's clearance for every scale. A part the set gives a number of its own
    (``SetDef.fits_for``) gets that, ``tol`` or not; unless ``tol`` is given, so does one the printer gave a number
    of its own at that scale (a fit test's, or Technic pins and axles chosen apart from the studs), whichever of
    those the rest has.

    ``plates`` also writes the ``plates`` folder: every piece of the set, in its real quantity, on plates of one
    color each (a file for each color, and one with them all), and ``plates.txt`` saying what is on which. Mini
    figure parts are on plates of their own, after the rest and in the minifigures folder's file, and a part too big
    for the bed has its pieces and pins side by side.
    ``gap_mm`` is the space kept between parts on a plate, over the settings' ``plate_gap_mm``.
    ``instructions`` also writes the ``instructions`` folder (a picture per building step and ``index.html``)
    when the set came from a model file with steps and the build made plates; False skips it.
    ``by_step`` (else the settings' ``plates_by_step``) packs the plates of a set with building steps in step
    order instead, in one file, ``plates/by_step.3mf`` (``stepplates``): the first plates hold the first steps.
    The steps are the model file's, else the booklet's (``SetDef.booklet``: read from the printed instructions).
    ``step_files`` (else the settings' ``step_files``) gives each step a file of its own instead, with as many
    plates as that step needs: ``plates/steps/step-001.3mf`` ..., and ``not_in_a_step.3mf`` for the spares.

    When nothing it is made from changed since the last build (``_fingerprint``) and its files are all there, that
    build is returned as it is, marked ``unchanged``; ``force`` builds it again anyway.

    ``clock`` (``core.eta.BuildClock``) follows the build, for how long it has left; it keeps the rates it measured
    for the next build when this one ends.

    ``stop``, when it says so, pauses the build at a safe point (``BuildPaused``): the parts it finished are kept, so
    building it again carries on from there.

    ``any_color`` (else the set's ``any_color``) prints every piece in one filament, whatever is loaded: the
    plates are packed by size alone, a part in several colors is one line, and prints are left off (a build to use
    up old spools). The building instructions keep the set's own colors, with the any-color plates' numbers.
    """
    scale = check_scale(scale)
    settings = settings or settings_mod.load()
    if tol is None:
        tol = s.tolerance_for(scale, settings.clearance_by_scale)
        joints = tolerance.joint_mix(tol, s.fits_for(scale, settings.joint_clearances(scale)))
    else:       # a clearance given for this build stands in for the printer's, but the set's own part numbers stay
        joints = tolerance.joint_mix(tol, s.fits_for(scale))
    gap = settings.plate_gap_mm if gap_mm is None else float(gap_mm)
    if not MIN_GAP_MM <= gap <= MAX_GAP_MM:
        raise ValueError(f"the space between parts is {MIN_GAP_MM:g} to {MAX_GAP_MM:g} mm, not {gap:g}")
    builder = builder or PartBuilder(settings)
    from cxscale.sets import stickers

    s, stuck = stickers.stick(s, builder.library)       # a model's stickers printed on the parts they're stuck to
    s = split_shortcuts(s, builder.library)
    s, cloth = flat_cloth(s, builder.library)
    mixed = s.any_color if any_color is None else any_color
    own_colors = s                 # the set as it is, for the fingerprint and the instructions' pictures
    if mixed:
        s = in_any_color(s)
    tpu = set(cloth.values())
    merge = settings.merge_prints if merge_prints is None else merge_prints
    out = out_folder(s.id, scale, tol, getattr(builder, "draft", False))
    started = time.perf_counter()
    step_list = s.step_pieces()
    figure = figure_test(builder.library)
    labels, stems = s.step_labels(figure), s.step_stems(figure)
    wants_files = settings.step_files if step_files is None else step_files
    # a file for each step is plates by step: turning it on is enough (as `build --step-files` is), unless by step
    # was turned off for this build on purpose
    step_mode = plates and bool(step_list) and (
        (settings.plates_by_step or wants_files) if by_step is None else by_step)
    per_step = step_mode and wants_files
    made_of = _fingerprint_of(own_colors, scale, tol, joints, gap, merge, plates, settings, builder, instructions,
                              step_mode, per_step, mixed)
    fingerprint = hashlib.sha256(json.dumps(made_of, sort_keys=True).encode()).hexdigest()[:20]
    before = _last(out)
    if not force and (last := _unchanged(out, fingerprint, before)):
        return last.model_copy(update={"unchanged": True, "built_again_for": [],
                                       "timings": {"total": round(time.perf_counter() - started, 2)}})
    again_for = ["your request"] if force else _why(before.fingerprint_of, made_of) if before else []
    if before and not force and not again_for:
        again_for = ["some of its files were missing" if before.fingerprint == fingerprint
                     else "it was built by an older CXscale"]
    n_parts, n_files = len(s.part_ids()), len(s.parts)
    n_units = len({(p.id, p.color) for p in s.parts})
    # the bar covers building the parts, getting each part and color's mesh ready, writing a file for each entry,
    # and the plates
    total = n_parts + n_units + n_files + 1
    if clock:
        clock.plan([pid for pid, _ in dict.fromkeys((p.id, p.color) for p in s.parts)], [p.id for p in s.parts])

    def building(done: int, _total: int, msg: str) -> None:
        if progress:
            progress(done, total, msg)

    def paused() -> None:
        if stop is not None and stop():
            raise BuildPaused("every part done")

    extra: dict[str, Any] = {"clock": clock} if clock else {}
    if stop is not None:
        extra["stop"] = stop
    results = {r.pid: r for r in builder.build(s.part_ids(), scale, tol, building, joints, **extra)}
    timings = dict(getattr(builder, "timings", {}))
    lap = time.perf_counter()
    paused()
    if progress:
        progress(n_parts, total, "Cutting room for the mini figure joints")
    results, joints_cut, joint_warnings = minifigures.cut_joints(results, builder, scale, tol, joints)
    timings["minifigure_joints"] = round(time.perf_counter() - lap, 2)
    lap = time.perf_counter()

    clear_folder(out)                # a build is the whole folder: no 3MF left from an older part list
    work = out / WORK_FOLDER          # the parts' meshes while the files are written (gone when they are)
    work.mkdir(exist_ok=True)
    thickened: dict[str, tuple[float, float]] = {}      # cloth made thicker: its id -> (from, to) mm
    for pid in sorted(tpu):
        r = results.get(pid)
        if r is None or r.status != "ok" or not r.file:
            continue
        mesh = load_mesh(r.file)
        thick = thicken_cloth(mesh, settings.cloth_min_mm)
        if thick is None:
            continue
        path = work / f"{pid}.cloth.stl"
        thick.export(path)
        thickened[pid] = (float(mesh.extents.min()), settings.cloth_min_mm)
        results[pid] = r.model_copy(update={"file": str(path), "dims_mm": [float(x) for x in thick.extents],
                                            "volume_mm3": float(thick.volume), "area_mm2": float(thick.area)})

    built: list[BuiltPart] = []
    warnings: list[str] = list(joint_warnings)
    warnings += [f"{x}: a sticker on no part the model places, so left out" for x in stuck.loose]
    if joints_cut and (note := minifigures.joint_note(tol, joints)):
        warnings.append(note)
    for was, flat in cloth.items():
        name = builder.library.name(flat) if builder.library is not None else flat
        warnings.append(f"{was}: cloth, so built flat as LDraw {flat} ({name}) to print in TPU on plates of its own"
                        if was != flat else
                        f"{flat} {name}: cloth, so printed in TPU on plates of its own")
    for pid, (was_mm, mm) in thickened.items():
        warnings.append(f"{pid} {results[pid].name or pid}: cloth {was_mm:.2f} mm thick, made {mm:g} mm so it prints "
                        "in enough layers of TPU not to tear (the cloth thickness setting; 0 leaves it as drawn)")
    if tpu and not bambu.has_tpu():
        warnings.append(f"Bambu Studio has no Generic TPU for the {bambu.printer_model()}: the cloth parts' TPU slot "
                        "has PLA settings, so choose a TPU for it before slicing")
    # the printed pattern of each part that has one, its colors merged down to what the AMS holds
    # (by part and color: one part in two colors has two own colors to keep)
    prints: dict[tuple[str, str], tuple[list[int], paint.Paint] | None] = {}
    for p in s.parts:
        if (p.id, p.color) in prints:
            continue
        r = results[p.id]
        found = part_paint(r)
        if found and p.id in s.plain:          # printed plain, as the set asks
            found = None
        if found and mixed:                    # one filament for everything: no print
            warnings.append("the printed parts are printed plain: the plates are in any color")
            found = None
        if found and p.id in tpu:              # cloth prints in one TPU color
            warnings.append(f"{p.id} {r.name or p.id}: printed in one color of TPU, so its print is left off")
            found = None
        if merge and found and r.file and len(found[0]) >= settings.ams_slots:
            fils = [pattern_filament(c, builder.library) for c in found[0]]
            kept, fitted, note = print_colors.reduce_part(
                colors.hex_of(p.color), found[0], [f.hex for f in fils], found[1],
                load_mesh(r.file).area_faces, settings.ams_slots, [f.name for f in fils])
            found = (kept, fitted)
            if note:
                warnings.append(f"{p.id} {r.name or p.id}: {note}")
        prints[p.id, p.color] = found
    slots = filament_slots(s, [pattern_filament(code, builder.library)
                               for found in prints.values() if found for code in found[0]], tpu)
    about = {"Scale": label(scale), "Clearance": f"{tolerance.describe(tol, joints)} ({tol.mm:g} mm per wall)",
             "SetId": s.id}
    room = settings.bed_mm[:2]      # what a plate holds
    open_plates: dict[str, Plate] = {}
    # plate file -> the number Plate.add gave a part -> its index in s.parts, and which piece (0: the whole part)
    numbers: dict[str, dict[int, tuple[int, int]]] = {}

    def plate_for(name: str, title: str) -> Plate:
        if name not in open_plates:
            path = out / (f"{MINIFIGURE_FOLDER}/{MINIFIGURE_PLATES}" if name == MINIFIGURE_FOLDER
                          else f"{PLATES_FOLDER}/{name}.3mf")
            path.parent.mkdir(parents=True, exist_ok=True)
            open_plates[name] = Plate(path, title, slots, about, gap_mm=gap, bed_mm=settings.bed_mm, background=True)
            numbers[name] = {}
        return open_plates[name]

    def put(name: str, title: str, block: MeshBlock, label_: str, slot: int, group: int, index: tuple[int, int],
            copies: int, own: dict[str, str], cluster: tuple[int, ...] | None = None, each: int = 1) -> None:
        plate = plate_for(name, title)
        numbers[name][plate.add(block, label_, slot, group, copies, own, cluster, each)] = index

    def painted_as(p: SetPart) -> dict | None:
        """A part's printed faces as this set's slots; a print in the part's own color is no print."""
        found = prints[p.id, p.color]
        if not found:
            return None
        slot = slot_of(slots, p.color)
        to_slot = [0] + [slot_of(slots, pattern_filament(code, builder.library).name) for code in found[0]]
        to_slot = [0 if t == slot else t for t in to_slot]
        return {face: to_slot[tree] if isinstance(tree, int) else [t if t < 0 else to_slot[t] for t in tree]
                for face, tree in found[1].items()}

    figures = {p.id for p in s.parts if minifigures.is_minifigure_part(results[p.id].name or p.id, p.id)}
    # a file with every color's plates too, when there is more than the one color's file (the mini figures' is another)
    several = len(slots) > 1 or 0 < len(figures) < len(s.part_ids())
    units = {(p.id, p.color): (results[p.id], painted_as(p)) for p in s.parts
             if results[p.id].status == "ok" and results[p.id].file}
    if clock:
        clock.stage("prepare")
    ready_n = 0

    def got_ready(key: tuple[str, str]) -> None:
        nonlocal ready_n
        ready_n += 1
        if clock:
            clock.advance(key[0])
        if progress:
            progress(n_parts + ready_n, total, f"Getting the parts ready for the plates: {ready_n} of {len(units)}")

    prepared = _prepare_all(units, builder, work, got_ready, scale)
    if clock:
        clock.stage("write")
    # the parts too big for the bed are cut into pieces side by side in the cut pool, before the files need them
    cutting = _cut_all(s, results, prepared, builder, settings, scale, room, joints.get("pin", tol.mm), gap)
    timings["prepare"] = round(time.perf_counter() - lap, 2)       # (part of "files")
    writing: dict[str, Future] = {}   # a part's own file -> its writing, in a thread (zlib lets go of the GIL)
    writers = ThreadPoolExecutor(min(8, os.cpu_count() or 1), thread_name_prefix="part-file")

    step_queue = _step_queue(s, builder.library, cloth, mixed) if step_mode else {}
    step_items: list[stepplates.Item] = []          # plates by step: what goes on them ...
    step_what: list[tuple[MeshBlock, str, int, dict[str, str]]] = []    # ... and its mesh, label, slot and settings
    fig_files: list[str] = []
    too_big: dict[int, int] = {}                    # part index -> copies that fit no plate
    per_copy: dict[int, int] = {}                   # part index -> pieces and pins on the plates for each copy (cut parts)
    unprintable: dict[int, int] = {}                # part index -> copies of a part that could not be built
    for i, p in enumerate(s.parts):
        paused()
        if progress:
            progress(n_parts + n_units + i, total, f"Writing the file for {p.id}")
        if clock and i:
            clock.advance(s.parts[i - 1].id)
        r = results[p.id]
        material = bambu.TPU if p.id in tpu else "PLA"
        bp = BuiltPart(id=p.id, name=r.name or p.id, color=p.color, qty=p.qty, status=r.status, material=material,
                       error=r.error, cached=r.cached, plain=p.id in s.plain)
        if r.status == "ok" and r.file:
            slot = slot_of(slots, p.color, material)
            ready = prepared[p.id, p.color]
            block, how, stance = ready.block, ready.how, ready.stance
            title = f"{p.id} {bp.name}" + (" (TPU)" if material == bambu.TPU else "")
            if len({slot, *block.painted}) > settings.ams_slots:
                warnings.append(f"{p.id} {bp.name}: its print needs {len({slot, *block.painted})} filaments and "
                                f"the AMS holds {settings.ams_slots}")
            fn = f"{_folder_name(p.color)}/{_file_name(r, p.color, p.qty, material)}"      # one folder per color
            (out / fn).parent.mkdir(exist_ok=True)
            size, supports, brim, fit, across = _standing(block, stance, scale, room, how)
            # a pin laid on its flat (``pins.flatten``) hangs only inside its hollow, a small round tunnel that bridges:
            # supports there could never be got out
            supports = supports and not r.lying
            is_fig = p.id in figures    # plates of its own, and its file again in the minifigures folder
            blocks: list[MeshBlock] = []
            cut, pin_block = None, None
            if (not fit or size[2] > settings.bed_mm[2] + 1e-6) and settings.split_big and not is_fig:
                cut, blocks, pin_block = cutting[p.id, p.color, bambu.BRIM_MM if brim else 0.0].result()
                # a cut through a ceiling leaves it held by one wall
                supports = supports or (cut is not None and any(_hangs(m) for m in cut.pieces))
            own = {**(bambu.support_settings() if supports else {}), **(bambu.brim_settings() if brim else {}),
                   **bambu.strength_settings(r.name or p.id, r.pins_shaped)}
            if fn not in writing:           # (two lines of the same part, color and count are one file)
                also = [out / ALL_FOLDER / Path(fn).name] + ([out / MINIFIGURE_FOLDER / Path(fn).name] if is_fig else [])
                writing[fn] = writers.submit(_write_part, out / fn, block, title, p.color,
                                             {"PartId": p.id, "Quantity": str(p.qty), **about}, slots, own, also,
                                             material)
            patterned = bool(block.painted)         # a printed part changes filament: plates of its own, with the prime tower
            if is_fig:
                fig_files.append(f"{MINIFIGURE_FOLDER}/{Path(fn).name}")
                if plates and fit:              # every mini figure piece, one color a plate
                    put(MINIFIGURE_FOLDER, f"{s.name}: mini figures", block, title, slot,
                        2 * (slot - 1) + int(patterned), (i, 0), p.qty, own)
            pieces: list[tuple[MeshBlock, str, int, int]] = [(block, title, p.qty, 0)]   # what goes on the plates
            if cut is not None:
                n = len(blocks)
                pieces = [(b, f"{title} piece {k} of {n}", p.qty, k) for k, b in enumerate(blocks, 1)]
                if pin_block is not None:
                    pieces.append((pin_block, f"{title} pin", p.qty * cut.pins, PIN))
                pieces_fn = f"{_folder_name(p.color)}/{Path(fn).stem}_pieces.3mf"
                if pieces_fn not in writing:
                    writing[pieces_fn] = writers.submit(_write_pieces, out / pieces_fn, pieces, slot, slots, about,
                                                        own, gap, settings.bed_mm, f"{title}: in pieces", p.qty)
                patterned = False                   # (a cut part's print is not kept: see the warning below)
                per_copy[i] = n + cut.pins
                bp = bp.model_copy(update={"pieces": n, "pins": cut.pins, "pin_mm": list(cut.pin_mm),
                                           "glued_cuts": cut.glued, "pieces_file": pieces_fn,
                                           "piece_shares": _shares(cut.pieces)})
                pins = (f", joined by {cut.pins} pin{'' if cut.pins == 1 else 's'} "
                        f"{cut.pin_mm[0]:g} mm wide and {cut.pin_mm[1]:g} mm long" if cut.pins else "")
                glue = f"; {cut.glued} cut{' has' if cut.glued == 1 else 's have'} no room for a pin, glue only" \
                    if cut.glued else ""
                warnings.append(f"{p.id} {bp.name}: too big for the bed, so it is cut into {n} pieces{pins}, "
                                f"glued together after printing{glue} ({pieces_fn})")
                if block.painted:
                    warnings.append(f"{p.id} {bp.name}: its print is not kept on the pieces")
            if plates:                      # every copy on a plate of its color, and again on the plates of every color
                if (fit or cut is not None) and step_mode:
                    steps_of = _take_steps(step_queue, (p.id, p.color), p.qty, len(step_list))
                    pad = float(own.get("brim_width", 0)) if own.get("brim_type", "no_brim") != "no_brim" else 0.0
                    for b, label_, copies, k in pieces:
                        each = copies // p.qty
                        for st, n in steps_of.items():
                            step_items.append(stepplates.Item(
                                key=(i, k), step=st, slot=slot, painted=bool(b.painted) or material != "PLA",
                                size=(b.hi[0] - b.lo[0] + 2 * pad, b.hi[1] - b.lo[1] + 2 * pad),
                                height=b.hi[2] - b.lo[2], copies=n * each,
                                outline=None if b.outline is None else packing.grown(b.outline, pad),
                                figure=is_fig, each=each if cut is not None else 0))
                            step_what.append((b, label_, slot, own))
                elif fit or cut is not None:
                    name = _plate_name(p.color, material, is_fig)
                    after = FIGURES if is_fig else 0
                    for b, label_, copies, k in pieces:
                        together, each = ((i,), copies // p.qty) if cut is not None else (None, 1)
                        if name != MINIFIGURE_FOLDER:       # (a mini figure part is in that file already)
                            put(name, f"{s.name}: {p.color}" + (" TPU" if material == bambu.TPU else ""), b, label_,
                                slot, after + int(patterned), (i, k), copies, own, together, each)
                        if several:
                            put(ALL_COLORS, s.name, b, label_, slot, after + 2 * (slot - 1) + int(patterned),
                                (i, k), copies, own, together, each)
                else:
                    too_big[i] = p.qty
                    if estimate.fits_bed(list(size), settings.bed_mm):     # (one bigger than the bed is said below)
                        warnings.append(f"{p.id} {bp.name}: {' x '.join(f'{d:g}' for d in size[:2])} mm fits the bed "
                                        f"but not inside the plates' margins, so it only has its own file")
            dims = [round(float(d), 2) for d in size]
            if ready.changes and block.painted and cut is None:
                color_of = {0: slots[slot - 1].hex, **{k: slots[k - 1].hex for k in block.painted}}
                spent = printcost.cost(ready.changes, color_of, bambu.nozzle_volume_mm3())
                bp = bp.model_copy(update={"print_changes": spent["changes"], "print_purge_g": spent["purge_g"],
                                           "print_hours": spent["hours"]})
            bp = bp.model_copy(update={
                "file_3mf": fn, "dims_mm": dims, "holes_cleared": r.holes_cleared, "orientation": how,
                "studs_eased": r.studs_eased, "tubes_eased": r.tubes_eased,
                "teeth_eased": r.teeth_eased, "sockets_eased": r.sockets_eased,
                "clips_eased": r.clips_eased, "walls_eased": r.walls_eased, "tubeholes_eased": r.tubeholes_eased, "bars_eased": r.bars_eased,
                "wheelpins_eased": r.wheelpins_eased,
                "barholes_eased": r.barholes_eased, "grips_eased": r.grips_eased, "watertight": r.watertight, "joints_cut": joints_cut.get(p.id, []),
                "fits_bed": estimate.fits_bed(dims, settings.bed_mm) or _fits_bed_across(block, size, settings),
                "supports": supports, "brim": brim, "support_mm2": round(stance.support_mm2, 1),
                "across_deg": across,
                "grams_each": round(estimate.filament_g(r.volume_mm3, settings, r.area_mm2), 1),
                "minutes_each": round(estimate.minutes(r.volume_mm3, settings, r.area_mm2, float(size[2])), 1)})
            if r.ldraw_id:
                bp = bp.model_copy(update={"ldraw_id": r.ldraw_id})
                warnings.append(f"{p.id}: LDraw has no part of that number, so LDraw {r.ldraw_id} was used "
                                f"({bp.name}); check it looks right")
            if not r.watertight:
                warnings.append(f"{p.id} {bp.name}: {OPEN_PART}")
            if bp.fits_bed is False and cut is None:
                warnings.append(f"{p.id} {bp.name}: {' x '.join(f'{d:g}' for d in dims)} mm does not fit the "
                                f"{' x '.join(f'{d:g}' for d in settings.bed_mm)} mm bed")
        else:
            unprintable[i] = p.qty
            warnings.append(f"{p.id}: {r.status}" + (f" ({r.error})" if r.error else ""))
        built.append(bp)
    timings["files"] = round(time.perf_counter() - lap, 2)
    lap = time.perf_counter()
    paused()
    if progress:
        progress(total - 1, total, "Writing the plates")
    if clock:
        clock.stage("plates")
    try:
        for w in writing.values():
            w.result()
    finally:
        writers.shutdown(wait=True, cancel_futures=True)
    timings["write"] = round(time.perf_counter() - lap, 2)        # what the part files still needed after that
    lap = time.perf_counter()
    step_of: dict[str, dict[int, int]] = {}         # plates by step: file -> the step of each entry in it
    sheets: list[str] = []                          # plates by step: their files, in building order
    if step_items:
        radius, rod, lid = bambu.by_object_limits()
        rules = stepplates.Rules(radius_mm=radius, rod_mm=rod, lid_mm=lid)
        groups = stepplates.plan(step_items, room, gap, settings.ams_slots, rules, per_step=per_step)
        if per_step:            # this build's files only: a step renamed or gone leaves no old file behind
            for old in (out / PLATES_FOLDER / STEPS_FOLDER).glob("*.3mf"):
                old.unlink(missing_ok=True)
        for g, group in enumerate(groups):
            name = step_sheet(group.steps[0], stems) if per_step else BY_STEP
            if name not in open_plates:
                sheets.append(name)
            title = (f"{s.name}: by building step" if not per_step else
                     f"{s.name}: {steps_text([labels[group.steps[0]]])}" if group.steps[0] < len(labels) else
                     f"{s.name}: pieces in no step")
            sheet = plate_for(name, title)
            if group.by_object:
                sheet.by_object.add(g)
                sheet.group_gaps[g] = rules.radius_mm
            for ii, copies in (stepplates.by_object_order(step_items, group, rules) if group.by_object
                               else group.items):
                it = step_items[ii]
                b, label_, slot_, own_ = step_what[ii]
                put(name, "", b, label_, slot_, g, it.key, copies, own_,
                    (it.key[0], it.step) if it.each else None, it.each or 1)
                step_of.setdefault(name, {})[len(numbers[name]) - 1] = it.step
    _pack_ahead(list(open_plates.values()), builder)
    layouts = {name: plate.close() for name, plate in open_plates.items()}
    # the file and its plate of each plate: a file of more plates than Bambu Studio opens is in several
    files = {name: [(f.relative_to(out).as_posix(), k) for f, k in plate.files]
             for name, plate in open_plates.items()}
    fig_files += list(dict.fromkeys(f for f, _ in files.get(MINIFIGURE_FOLDER, [])))
    shutil.rmtree(work, ignore_errors=True)
    by_object_plates = {name: {n + 1 for n, g in enumerate(open_plates[name].plate_groups)
                               if g in open_plates[name].by_object} for name in sheets}
    plate_list, built = _plate_list(s, built, layouts, numbers, too_big, plates, per_copy, step_of, by_object_plates,
                                    files, figures, sheets)
    real_steps = sum(not lab.startswith(FIGURE_STEP) for lab in labels)     # the pieces in no step: after the last
    plate_list = [pl.model_copy(update={"step_labels": [labels[n - 1] if n <= len(labels)
                                                        else str(real_steps + n - len(labels)) for n in pl.steps]})
                  if pl.steps else pl for pl in plate_list]
    masters = sheets or [ALL_COLORS if ALL_COLORS in files else next(iter(files), "")]
    plate_files = list(dict.fromkeys(f for m in masters for f, _ in files.get(m, [])))
    for m in s.missing:
        warnings.append(f"{m.id} {m.name}: not in LDraw, skipped" + (f" ({m.note})" if m.note else ""))
    if any(b.studs_eased or b.tubes_eased or b.teeth_eased for b in built):
        warnings += mixed_clearances(out, scale, tol)

    warnings = list(dict.fromkeys(warnings))      # one line per problem, not one per color
    ok = [b for b in built if b.status == "ok"]
    totals = {
        "parts": float(len(ok)),
        "pieces": float(sum(b.qty for b in ok)),
        "filament_g": round(sum(b.grams_each * b.qty for b in ok), 1),
        "hours": round(estimate.plate_minutes(sum(b.minutes_each * b.qty for b in ok),
                                              len(plate_list) if plates else 0, settings) / 60.0, 1),
    }
    accounting = {"pieces": sum(b.qty for b in built), "on_plates": sum(b.on_plates for b in built),
                  "too_big": sum(b.too_big for b in built), "not_printable": sum(unprintable.values()),
                  "cut_in_pieces": sum(b.on_plates for b in built if b.pieces),
                  "plates": len(plate_list), "missing_parts": len(s.missing)}
    summary = ""
    if plates:
        if accounting["on_plates"] + accounting["too_big"] + accounting["not_printable"] != accounting["pieces"]:
            raise RuntimeError(f"the plates do not add up to the set: {accounting}")
        summary = _closing_line(accounting)
        if plate_list or accounting["pieces"]:
            (out / PLATES_FOLDER).mkdir(exist_ok=True)
            (out / PLATES_FOLDER / "plates.txt").write_text(
                _plate_lines(plate_list, [b for b in built if b.too_big], [b for b in built if b.status != "ok"],
                             summary), encoding="utf-8")
    timings["plates"] = round(time.perf_counter() - lap, 2)
    page = None
    if instructions and plates and step_list and builder.library is not None:
        lap = time.perf_counter()
        if clock:
            clock.stage("instructions")         # (not timed ahead: the time left is not said while it runs)
        paused()
        if progress:
            progress(total, total, "Drawing the building instructions")
        files_of_step: dict[int, list[str]] = {}       # each step's own plate file(s), when it has them
        for pl in plate_list:
            for st in pl.steps if per_step else []:
                if pl.file not in files_of_step.setdefault(st - 1, []):
                    files_of_step[st - 1].append(pl.file)
        plates_of = _step_plates(s, built, builder.library, cloth, mixed)
        if mixed:       # the pictures in the set's own colors, each piece with its any-color plates
            plates_of = {(pid, color): plates_of.get((pid, colors.ANY), [])
                         for step in own_colors.step_pieces() for pid, color in step}
        if s.steps:
            page = instructions_mod.write(own_colors.steps, Library(builder.library.root, round_curves=False), out,
                                          s.name, plates_of, files_of_step=files_of_step, labels=labels, stems=stems)
        else:
            page = instructions_mod.write_booklet(own_colors, builder.library, out, plates_of, files_of_step)
        timings["instructions"] = round(time.perf_counter() - lap, 2)
    timings["total"] = round(time.perf_counter() - started, 2)
    report = SetBuild(
        draft=getattr(builder, "draft", False),
        set_id=s.id, set_name=s.name, scale=scale, scale_label=label(scale), clearance=tol.value,
        clearance_mm=tol.mm, joint_clearances=dict(joints), mm_per_ldu=mm_per_ldu(scale),
        out_dir=str(out), bed_mm=settings.bed_mm, flow_mm3_per_s=settings.flow_mm3_per_s, parts=built,
        missing=[m.model_dump() for m in s.missing],
        warnings=warnings, totals=totals, plate_gap_mm=gap, plates=plate_list, accounting=accounting,
        plate_summary=summary, instructions=page, plate_files=plate_files, minifigure_files=fig_files, timings=timings,
        fingerprint=fingerprint, fingerprint_of=made_of, built_again_for=again_for)
    (out / "manifest.json").write_text(json.dumps(report.model_dump(), indent=1), encoding="utf-8")
    if clock:
        clock.finish()
    return report


def _step_plates(s: SetDef, built: list[BuiltPart], library: Library, cloth: dict[str, str] | None = None,
                 any_color: bool = False) -> dict[tuple[str, str], list[int]]:
    """The plate numbers of each (part id, color) a step places. A shortcut the build split into separate parts
    (minifigure legs, say) gets the plates of those parts; a cloth part built flat (``cloth``) those of its flat one.
    ``any_color``: every piece is ``colors.ANY``, the colors a shortcut gives its parts too."""
    have: dict[tuple[str, str], set[int]] = {}
    for b in built:
        have.setdefault((b.id, b.color), set()).update(b.plate_numbers)
    out: dict[tuple[str, str], list[int]] = {}
    for step in s.step_pieces():
        for key in step:
            if key in out:
                continue
            pid_, color = key
            numbers = set(have.get(key, ())) | have.get(((cloth or {}).get(pid_, pid_), color), set())
            for pid, code in library.pieces(library.resolve_part(pid_) or pid_) or []:
                own = colors.normalize(code) if code != MAIN_COLOR and not any_color else color
                numbers |= have.get((pid, own if own != colors.UNKNOWN else color), set())
            out[key] = sorted(numbers)
    return out


def _step_queue(s: SetDef, library: Library | None, cloth: dict[str, str] | None = None,
                any_color: bool = False) -> dict[tuple[str, str], list[int]]:
    """(part id, color) -> the step (0 is the first) of each copy the model places, in building order. A shortcut
    the build split into separate parts (minifigure legs, say) gives its step to each of those parts, and a cloth
    part built flat (``cloth``: its id -> the flat one's) to its flat one."""
    out: dict[tuple[str, str], list[int]] = {}
    for n, step in enumerate(s.step_pieces()):
        for pid_, color in step:
            out.setdefault(((cloth or {}).get(pid_, pid_), color), []).append(n)
            found = library.pieces(library.resolve_part(pid_) or pid_) if library is not None else None
            for pid, code in found or []:
                own = colors.normalize(code) if code != MAIN_COLOR and not any_color else color
                out.setdefault((pid, own if own != colors.UNKNOWN else color), []).append(n)
    return out


def _take_steps(queue: dict[tuple[str, str], list[int]], key: tuple[str, str], qty: int, last: int) -> dict[int, int]:
    """Step -> copies, for ``qty`` copies of a part, taken from the front of its queue; copies no step places go
    after the last step."""
    mine = queue.get(key, [])
    took, queue[key] = mine[:qty], mine[qty:]
    out: dict[int, int] = {}
    for st in took + [last] * (qty - len(took)):
        out[st] = out.get(st, 0) + 1
    return out


def _closing_line(a: dict[str, int]) -> str:
    """"128 of 128 pieces on 9 plates; 2 too big for the bed (own files)"."""
    line = f"{a['on_plates']} of {a['pieces']} pieces on {a['plates']} plate{'' if a['plates'] == 1 else 's'}"
    if a.get("cut_in_pieces"):
        line += f" ({a['cut_in_pieces']} cut into pieces to fit the bed)"
    if a["too_big"]:
        line += f"; {a['too_big']} too big for the bed (own files)"
    if a["not_printable"]:
        line += f"; {a['not_printable']} not printable (see the warnings)"
    if a["missing_parts"]:
        line += f"; {a['missing_parts']} part{'' if a['missing_parts'] == 1 else 's'} missing from LDraw (not counted)"
    return line


def _plate_list(s: SetDef, built: list[BuiltPart], layouts: dict[str, list[list[int]]],
                numbers: dict[str, dict[int, tuple[int, int]]], too_big: dict[int, int], plates: bool,
                per_copy: dict[int, int] | None = None, step_of: dict[str, dict[int, int]] | None = None,
                by_object: dict[str, set[int]] | None = None, files: dict[str, list[tuple[str, int]]] | None = None,
                figures: set[str] | None = None, sheets: list[str] | None = None
                ) -> tuple[list[PlateInfo], list[BuiltPart]]:
    """The plates of the set: number, color, and the copies of each part on it, from the plate files' own layouts.

    The numbers are those of the file holding every color (or the one color's file); a color's own file
    has the same plates, numbered from its first. Every part's copies are counted and compared with its
    quantity: a build that lost or doubled a piece raises instead of looking complete. A part cut into pieces
    (``per_copy``: its pieces and pins for each copy) is counted by its pieces.

    Plates by step (``sheets``: their files in building order, ``BY_STEP`` or one per step) are numbered through
    those files: a plate can have several colors, ``step_of`` gives the building step (0 is the first) of each
    entry of each file, and ``by_object`` each file's plates (from 1) printed so.
    ``files`` gives each plate file's (file, plate in it) for each of its plates, when it is in several files.
    ``figures`` are the ids of mini figure parts, which are on plates of nothing else.
    """
    figures = figures or set()
    files = files or {}
    per_copy = per_copy or {}
    if not plates:
        return [], built
    stepped = bool(sheets)
    masters = list(sheets or []) or [ALL_COLORS if ALL_COLORS in layouts else next(iter(layouts), "")]
    step_of, by_object = step_of or {}, by_object or {}
    seen: dict[str, int] = {}
    info: list[PlateInfo] = []
    on = [0] * len(s.parts)
    where: list[list[int]] = [[] for _ in s.parts]
    order = [(m, k, entries) for m in masters for k, entries in enumerate(layouts.get(m, []), start=1)]
    for number, (master, in_file, entries) in enumerate(order, start=1):
        counts: dict[tuple[int, int], int] = {}
        for e in entries:
            counts[numbers[master][e]] = counts.get(numbers[master][e], 0) + 1
        tally: dict[str, int] = {}
        kinds: set[str] = set()                     # its material: a cloth part's plate is TPU, and its own
        for (i, _k), n in counts.items():
            tally[s.parts[i].color] = tally.get(s.parts[i].color, 0) + n
            kinds.add(built[i].material)
        color = max(tally, key=lambda c: (tally[c], c))
        if len(kinds) > 1:
            raise RuntimeError(f"plate {number} mixes PLA and TPU")
        material = kinds.pop() if kinds else "PLA"
        figs = {s.parts[i].id in figures for i, _k in counts}
        if len(figs) > 1:
            raise RuntimeError(f"plate {number} mixes mini figure parts with others")
        figure = True in figs
        if stepped:
            file, file_plate = files[master][in_file - 1] if master in files else \
                (f"{PLATES_FOLDER}/{master}.3mf", in_file)
        else:
            if len(tally) > 1:
                raise RuntimeError(f"plate {number} mixes colors")
            name = _plate_name(color, material, figure)
            seen[name] = seen.get(name, 0) + 1
            file, file_plate = files[name][seen[name] - 1] if name in files else (f"{PLATES_FOLDER}/{name}.3mf", seen[name])
            # the color's own file holds the same plate
            own = layouts[name][seen[name] - 1]
            mine: dict[tuple[int, int], int] = {}
            for e in own:
                mine[numbers[name][e]] = mine.get(numbers[name][e], 0) + 1
            if mine != counts:
                raise RuntimeError(f"{file} plate {file_plate} is not plate {number} of the whole set")
        mixed = len(tally) > 1
        for (i, _k), n in counts.items():
            on[i] += n
            if number not in where[i]:
                where[i].append(number)
        info.append(PlateInfo(number=number, color=color, file=file, file_plate=file_plate,
                              pieces=sum(counts.values()),
                              parts=[PlatePart(id=s.parts[i].id, name=built[i].name, copies=n,
                                               supports=built[i].supports, brim=built[i].brim,
                                               across_deg=built[i].across_deg,
                                               piece=_piece_name(k, built[i].pieces), material=built[i].material,
                                               color=s.parts[i].color if mixed else "")
                                     for (i, k), n in sorted(counts.items())],
                              colors=sorted(tally, key=lambda c: (-tally[c], c)) if mixed else [],
                              steps=sorted({step_of[master][e] + 1 for e in entries if e in step_of.get(master, {})}),
                              by_object=in_file in by_object.get(master, set()), material=material,
                              minifigure=figure))
    out = []
    for i, b in enumerate(built):
        each = per_copy.get(i, 1)
        if b.status == "ok" and on[i] + too_big.get(i, 0) * each != b.qty * each:
            raise RuntimeError(f"{b.id} {b.name}: {on[i]} on plates and {too_big.get(i, 0)} too big for the bed, "
                               f"but the set has {b.qty}" + (f" of {each} pieces and pins each" if each > 1 else ""))
        out.append(b.model_copy(update={"on_plates": on[i] // each, "too_big": too_big.get(i, 0),
                                        "plate_numbers": where[i]}))
    return info, out
