"""What Bambu Studio needs beside the mesh to open a 3MF with the right filaments.

Bambu Studio ignores the core-spec colour. It reads its own files, and only from a 3MF whose ``Application``
metadata says Bambu Studio wrote it:

- ``Metadata/model_settings.config`` gives each object its filament slot (``extruder``) and lists the plates.
- ``Metadata/project_settings.config`` holds the filament colours. It is the whole project, so it must also
  hold every printer, process and filament setting: with only the colours, Bambu Studio throws away the
  printer and process presets, and with only the preset names it replaces every filament after the first
  with a blank one. ``data/bambu_project.json`` is that full set, saved from Bambu Studio with one filament,
  and the filament is repeated here for each colour.
- A painted triangle carries ``paint_color``: the filament slot as a code (see ``paint_code``).

A slot can be TPU, for a cloth part (a cape, a skirt) printed flat and soft: it gets the printer's own Generic TPU
preset in place of its Generic PLA (``tpu`` in ``data/bambu_printers.json``), so Bambu Studio heats, slows and
retracts for TPU on that slot alone.

All of this was read from a project saved by Bambu Studio 2.9 and checked by opening the result in it.

The saved project is the P2S's. For another Bambu Lab printer (the printer's ``bambu_model``),
``data/bambu_printers.json`` holds what its system presets change (its name, bed, G-code, speeds and limits, and
its own generic PLA), read from Bambu Studio's profiles by ``scripts/bambu_printers.py``. A printer whose one
extruder takes a rack of hotends (the H3C: ``handle_hotend_as_extruder``) gets the rack written out as Bambu Studio
saves it (``_rack``), and its mixed-filament settings once rather than per filament (``ONCE``).

A printer with two nozzles (H2D, H2D Pro, X2D, H2C) has the same settings with two values for each extruder, and
values Bambu Studio fills in when it saves a project rather than takes from a preset; its entry there is from
projects Bambu Studio saved for the H2D and the H2C (whose right nozzle is a rack of six hotends). Its filaments all
start on the first nozzle with Bambu Studio's "Auto For Flush" filament map, which puts each where it purges least
when it slices, and each extruder gets the purge between every two colours (``flush_volumes_matrix``).
"""

from __future__ import annotations

import colorsys
import json
import math
from collections.abc import Mapping, Sequence
from functools import cache
from typing import Any
from xml.sax.saxutils import quoteattr

from cxscale.core import settings
from cxscale.core.paths import DATA

# Filament settings Bambu Studio writes once, however many filaments there are (an H3C project it saved with four
# filaments has one of each). The P2S project was saved with one filament, so it can't tell them apart.
ONCE = frozenset({"filament_is_mixed", "filament_mixed_gradient", "filament_mixed_gradient_curve",
                  "filament_mixed_gradient_per_part"})

NAMESPACE = "http://schemas.bambulab.com/package/2021"
PLATE_GAP = 0.2            # Bambu Studio leaves a fifth of a bed between plates
MIN_FLUSH_MM3 = 60.0
# Bambu Studio settings every project gets over its printer's own: Bambu Studio's defaults, made more exact.
QUALITY = {
    "precise_z_height": "1",     # each part's top at its own height, not the nearest layer's (a stud of 1.7 LDU is
                                 # 25.5 layers of 0.2 mm at 3x); no time added
    "precise_outer_wall": "1",   # the outer walls laid at the model's edge, not half an overlap outside it: parts
                                 # closer to their size, fits a little looser (a fit test says which clearance now)
}
BED_TEMP_KEYS = tuple(f"{plate}_plate_temp{layer}" for plate in ("cool", "eng", "hot", "supertack", "textured")
                      for layer in ("", "_initial_layer"))      # a filament's bed temperature on each plate type
BRIM_MM = 5.0              # the brim given to a part that needs one (Bambu Studio's own default width)


@cache
def _template() -> dict[str, Any]:
    return json.loads((DATA / "bambu_project.json").read_text(encoding="utf-8"))


@cache
def _printers() -> dict[str, Any]:
    return dict(json.loads((DATA / "bambu_printers.json").read_text(encoding="utf-8"))["printers"])


def models() -> dict[str, tuple[float, float, float]]:
    """The Bambu Lab printers CXscale writes projects for ("A1 mini", "X1 Carbon" ...), with each one's bed."""
    return {m: (p["bed_mm"][0], p["bed_mm"][1], p["bed_mm"][2]) for m, p in _printers().items()}


def model_for_bed(bed: Sequence[float]) -> str:
    """The one printer that has this bed, or "" when none or several do (a 256 mm bed is most of them)."""
    hits = [m for m, b in models().items() if all(abs(a - c) < 0.5 for a, c in zip(b, bed[:3], strict=False))]
    return hits[0] if len(hits) == 1 else ""


def printer_model(model: str | None = None) -> str:
    """The printer a project is written for: ``model``, else the printer in use's, else the one its bed says,
    else the P2S (the saved project's)."""
    if model is None:
        s = settings.load()
        model = s.bambu_model or model_for_bed(s.bed_mm)
    return model if model in _printers() else "P2S"


def nozzle_mm(nozzle: float | None = None) -> float:
    """The nozzle a project is written for: ``nozzle``, else the printer in use's."""
    return float(nozzle if nozzle is not None else settings.load().nozzle_mm)


def nozzles(model: str | None = None) -> list[float]:
    """The nozzle sizes the printer has presets for (0.4, and its others)."""
    p = _printers().get(printer_model(model), {})
    return sorted({0.4, *(float(n) for n in p.get("nozzles", {}))})


def _profile(model: str | None = None, nozzle: float | None = None) -> tuple[dict[str, Any], dict[str, Any], int]:
    """The project's printer and process settings, one filament's settings, and its values per filament. A nozzle
    other than 0.4 mm gets what that nozzle's presets change (``nozzles`` in data/bambu_printers.json); a printer
    with no presets for it keeps the 0.4 mm ones."""
    t = _template()
    p = _printers().get(printer_model(model), {})
    if p.get("changes"):
        base, filament, per = {**t["base"], **p["changes"]}, p["filament_settings"], int(p["variants_per_filament"])
    else:
        base, filament, per = t["base"], t["filament"], int(t["variants_per_filament"])
    other = p.get("nozzles", {}).get(f"{nozzle_mm(nozzle):g}")
    if other:
        base = {**base, **other["changes"]}
        filament = {**filament, **other["filament_changes"]}
        per = int(other["variants_per_filament"])
        if len(base["nozzle_diameter"]) > 1:       # a two-nozzle printer's hotends, as saved: each the new size
            base["extruder_nozzle_diameter"] = [base["nozzle_diameter"][0]] * len(base["extruder_nozzle_diameter"])
    return _rack({**base, **QUALITY}), filament, per


TPU = "TPU"


def has_tpu(model: str | None = None) -> bool:
    """Does Bambu Studio have a Generic TPU for this printer (``project_settings`` can make a slot TPU)?"""
    return bool(_printers().get(printer_model(model), {}).get("tpu"))


def _tpu(filament: dict[str, Any], model: str | None = None) -> dict[str, Any] | None:
    """One filament's settings as the printer's Generic TPU (``filament`` is its Generic PLA's, for the nozzle in
    use), or None when Bambu Studio has no Generic TPU for it. A value is as long as the PLA's, so the slot's
    values line up with the nozzle's variants."""
    tpu = _printers().get(printer_model(model), {}).get("tpu")
    if not tpu:
        return None
    out = dict(filament)
    for k, v in tpu["changes"].items():
        like = filament.get(k)
        if isinstance(v, list) and isinstance(like, list) and len(v) != len(like):
            v = like if k == "filament_extruder_variant" else (v[:1] * len(like) if v else like)
        out[k] = v
    return out


def _rack(base: dict[str, Any]) -> dict[str, Any]:
    """A printer with a rack of hotends on its one extruder (the H3C: ``handle_hotend_as_extruder``) gets every
    slot of the rack, as Bambu Studio fills them in when it saves a project for it: no preset has them, and with the
    one slot of a one-nozzle printer Bambu Studio would print every colour through one hotend, purging at each
    change. Each slot's kind is the printer's ``default_nozzle_volume_type`` (the H3C's eighth is for TPU), and a
    rack of more than one kind is "Hybrid"."""
    if str(base.get("handle_hotend_as_extruder", "0")) != "1":
        return base
    n = int((base.get("extruder_max_nozzle_count") or ["1"])[0])
    kinds = list(base.get("default_nozzle_volume_type") or [])[:n]
    kinds += [kinds[-1] if kinds else "Standard"] * (n - len(kinds))
    out = dict(base)
    out["extruder_nozzle_count"] = [str(n)]
    out["extruder_nozzle_slot"] = [str(i) for i in range(n)]
    out["extruder_nozzle_diameter"] = [str(base["nozzle_diameter"][0])] * n
    out["extruder_nozzle_volume_type"] = kinds
    out["nozzle_volume_type"] = ["Hybrid" if len(set(kinds)) > 1 else kinds[0]]
    counts = {k: kinds.count(k) for k in dict.fromkeys(kinds)}          # each kind once, in the rack's order
    out["extruder_nozzle_stats"] = [f"{kinds[0]}#{n}"]                  # "Standard#9": the older form, all as one
    out["extruder_nozzle_stats_new"] = ["|".join(f"{k}#{c}" for k, c in counts.items())]   # "Standard#8|TPU285#1"
    return out


def application() -> str:
    """The ``Application`` metadata value. Bambu Studio only reads its own files from a 3MF that carries it."""
    return f"BambuStudio-{_template()['base']['version']}"


def bed_mm() -> tuple[float, float]:
    """The width and depth of the bed of the printer in use, which is where plates are laid out."""
    return settings.load().bed_mm[:2]


def _bed_keys(bed: tuple[float, float, float], model: str | None = None) -> dict[str, Any]:
    """The project settings that describe the bed, for a bed of this width, depth and height in mm.

    The printer's area is the whole bed and it has no excluded corners; the nozzle camera's keep-out strip
    (``wrapping_exclude_area``) sits on the bed's back edge, so it moves with the depth.
    """
    w, d, h = bed
    base = _profile(model)[0]
    out: dict[str, Any] = {"printable_area": ["0x0", f"{w:g}x0", f"{w:g}x{d:g}", f"0x{d:g}"],
                           "printable_height": f"{h:g}"}
    shift = d - bed_mm_saved(model)[1]
    out["wrapping_exclude_area"] = [f"{x}x{float(y) + shift:g}"
                                    for x, y in (c.split("x") for c in base["wrapping_exclude_area"])]
    return out


def bed_mm_saved(model: str | None = None) -> tuple[float, float]:
    """The width and depth of the printer's own bed, as its preset gives it."""
    corners = [tuple(float(n) for n in c.split("x")) for c in _profile(model)[0]["printable_area"]]
    return max(c[0] for c in corners), max(c[1] for c in corners)


def paint_code(paint: int | Sequence[int]) -> str:
    """``paint_color`` for a triangle: a filament slot (1 is the first) for the whole of it, or a tree.

    The value is a string of hex digits read from the end. A digit whose low two bits are 0 is a piece left
    whole and its high two bits are the slot; slots from 3 up put 3 there and the rest in the digit before
    it. So slots 1, 2, 3, 4 are ``4``, ``8``, ``0C``, ``1C``, and 0 (the object's own filament) is ``0``.
    The digit ``3`` is a piece split in four, and its pieces come before it in the string: the one at the
    triangle's first corner first, then the second, the third, and the middle one.

    A tree is the list ``library.paint`` makes: -1 for a split followed by its four pieces, else a slot.
    """
    if isinstance(paint, int):
        if paint < 1:
            raise ValueError("a painted triangle needs a filament slot from 1 up")
        return _leaf(paint)
    done: list[str] = []
    for token in reversed(paint):          # back to front, so a split finds its four pieces already made
        if token >= 0:
            done.append(_leaf(token))
        else:
            if len(done) < 4:
                raise ValueError("a split in a paint tree needs four pieces")
            done.append(done.pop() + done.pop() + done.pop() + done.pop() + "3")
    if len(done) != 1:
        raise ValueError("a paint tree must be one triangle")
    return done[0]


def _leaf(slot: int) -> str:
    return f"{slot << 2:X}" if slot < 3 else f"{slot - 3:X}C"


def _rgb(hex_colour: str) -> tuple[int, int, int]:
    h = hex_colour.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def flush_mm3(src: str, dst: str, extra: float) -> int:
    """How much filament Bambu Studio purges when it changes from colour ``src`` to ``dst``.

    This is Bambu Studio's own estimate (it matches the table in a project it saved): going lighter costs
    far more than going darker, and ``extra`` is the nozzle's volume.
    """
    (r1, g1, b1), (r2, g2, b2) = _rgb(src), _rgb(dst)
    h1, s1, v1 = colorsys.rgb_to_hsv(r1 / 255, g1 / 255, b1 / 255)
    h2, s2, v2 = colorsys.rgb_to_hsv(r2 / 255, g2 / 255, b2 / 255)
    dx = math.cos(math.tau * h1) * s1 * v1 - math.cos(math.tau * h2) * s2 * v2
    dy = math.sin(math.tau * h1) * s1 * v1 - math.sin(math.tau * h2) * s2 * v2
    hue = min(1.2, math.hypot(dx, dy))
    lum1 = (0.3 * r1 + 0.59 * g1 + 0.11 * b1) / 255
    lum2 = (0.3 * r2 + 0.59 * g2 + 0.11 * b2) / 255
    if lum2 >= lum1:
        lum = (lum2 - lum1) ** 0.7 * 560.0
    else:
        lum = (lum1 - lum2) * 80.0
        hue = min(0.67 * v2 + 0.33 * v1, hue)
    a = 230.0 * hue
    vol = math.sqrt(a * a + lum * lum - 2 * a * lum * math.cos(math.radians(120)))
    return int(max(vol, MIN_FLUSH_MM3)) + int(extra)


def project_settings(colours: Sequence[str], plates: int = 1, tower: tuple[float, float] | None = None,
                     overrides: dict[str, Any] | None = None,
                     bed: tuple[float, float, float] | None = None, model: str | None = None,
                     nozzle: float | None = None, materials: Sequence[str] | None = None,
                     bed_temp: int | None = None) -> str:
    """``Metadata/project_settings.config`` for a project whose filaments have these colours, slot 1 first.

    ``bed_temp`` (C) is the bed's temperature for every filament on every plate type, first layer included; left
    out, it is the settings' ``bed_temp_c``, and when that is unset each filament preset's own.

    ``materials`` gives each slot its material: ``"TPU"`` is the printer's Generic TPU (when Bambu Studio has one
    for it), anything else (or left out) its Generic PLA.

    ``tower`` is where the prime tower stands on each of the ``plates`` (it only prints when a plate changes
    filament); left out, it stays where the saved project had it. ``bed`` is the printer's width, depth and
    height in mm; left out, the bed is the printer's own. ``model`` is the Bambu Lab printer (see
    :func:`printer_model`) and ``nozzle`` its nozzle in mm (see :func:`nozzle_mm`).
    """
    if not colours:
        raise ValueError("a project needs at least one filament")
    model = printer_model(model)
    base, filament, per_filament = _profile(model, nozzle)
    n = len(colours)
    out: dict[str, Any] = dict(base)
    if bed:
        out.update(_bed_keys(bed, model))
    tpu = _tpu(filament, model) if materials and TPU in materials else None
    each = [tpu if tpu is not None and materials and i < len(materials) and materials[i] == TPU else filament
            for i in range(n)]
    for key, one in filament.items():
        out[key] = list(one) if key in ONCE else [v for fil in each for v in fil[key]]
    cols = [f"#{c.lstrip('#').upper()}" for c in colours]
    extra = float(base["nozzle_volume"][0])
    temp = bed_temp if bed_temp is not None else settings.load().bed_temp_c
    if temp is not None:
        for key in BED_TEMP_KEYS:
            if key in out:
                out[key] = [str(int(temp))] * len(out[key])
    out["filament_colour"] = cols
    out["filament_multi_colour"] = cols
    out["filament_self_index"] = [str(i + 1) for i in range(n) for _ in range(per_filament)]
    extruders = len(base["nozzle_diameter"])            # each extruder its own (the same) n x n
    out["flush_volumes_matrix"] = [str(0 if a == b else flush_mm3(cols[a], cols[b], extra))
                                   for _ in range(extruders) for a in range(n) for b in range(n)]
    out["flush_volumes_vector"] = ["140"] * (2 * n)
    if tower:
        out["wipe_tower_x"] = [f"{tower[0]:g}"] * plates
        out["wipe_tower_y"] = [f"{tower[1]:g}"] * plates
    if overrides:
        out.update(overrides)
    return json.dumps(dict(sorted(out.items())), indent=4)


def support_settings() -> dict[str, str]:
    """An object's own settings that turn supports on for it alone (the project has them off). Bridges are
    left unsupported, as ``library.orient`` counts them: a brick's ceiling prints across its walls.

    Normal supports, not tree: they stand straight under what they hold, inside the part's footprint. Tree
    supports reach out sideways from the plate (into a brick's side holes from beside it, say), and with
    the plates' 6 mm between parts Bambu Studio stopped slicing a plate of set 8017 at 3.24x with "G-code
    conflicts"; the same plate sliced with normal supports."""
    return {"enable_support": "1", "support_type": "normal(auto)", "bridge_no_support": "1"}


STRONG_WALLS = 6          # walls round a Technic pin or axle, or a part with a pin on it (the project has 2)


def strength_settings(name: str, pin_ends: int) -> dict[str, str]:
    """An object's own settings that make a Technic pin or axle print solid: ``STRONG_WALLS`` walls and no hollow
    infill inside them, so it bends rather than snapping between the infill and its skin. A part with ``pin_ends`` of its own
    (a brick with a pin) gets the walls only: its pin is mostly walls then, and the brick needn't be solid."""
    # (imported here, not at the top: the command line reads models() for its help, and pins brings trimesh,
    # which takes a good part of a second to load)
    from cxscale.library import pins

    if pins.is_pin_or_axle(name):
        return {"wall_loops": str(STRONG_WALLS), "sparse_infill_density": "100%"}
    if pin_ends:
        return {"wall_loops": str(STRONG_WALLS)}
    return {}


def brim_settings(width_mm: float = BRIM_MM) -> dict[str, str]:
    """An object's own settings that give it a brim round its outside, ``width_mm`` wide."""
    return {"brim_type": "outer_only", "brim_width": f"{width_mm:g}"}


def model_settings(objects: Sequence[tuple[int, str, int] | tuple[int, str, int, Mapping[str, str] | None]],
                   plates: Sequence[Sequence[int | tuple[int, int]]],
                   plate_settings: Sequence[Mapping[str, str]] | None = None) -> str:
    """``Metadata/model_settings.config``: each object's ``(id, name, filament slot)``, and what is on each plate.

    An object can carry its own settings as a fourth item (Bambu Studio's keys, like those of
    ``support_settings``): they are written as the object's metadata beside its ``extruder``, which is how Bambu
    Studio saves a setting changed for one object, and they go over the project's for that object alone.

    A plate lists an object id (its first instance) or ``(object id, instance id)`` for every copy on it. Bambu
    Studio keeps several copies of one object as instances 0, 1, 2 ... of it, one ``<item>`` of the build each.
    ``plate_settings`` gives a plate settings of its own, as Bambu Studio saves them: ``{"print_sequence": "by
    object"}`` prints that plate one object at a time, in the order the objects are in the file.
    """
    parts = ['<?xml version="1.0" encoding="UTF-8"?>\n<config>\n']
    for obj in objects:
        oid, name, slot = obj[0], obj[1], obj[2]
        own = obj[3] if len(obj) > 3 else None
        extra = "".join(f'    <metadata key={quoteattr(str(k))} value={quoteattr(str(v))}/>\n'
                        for k, v in sorted((own or {}).items()) if k not in ("name", "extruder"))
        parts.append(
            f'  <object id="{oid}">\n'
            f'    <metadata key="name" value={quoteattr(name)}/>\n'
            f'    <metadata key="extruder" value="{slot}"/>\n'
            f'{extra}'
            f'    <part id="{oid}" subtype="normal_part">\n'
            f'      <metadata key="name" value={quoteattr(name)}/>\n'
            '      <metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>\n'
            '    </part>\n'
            '  </object>\n')
    for i, ids in enumerate(plates):
        parts.append(
            '  <plate>\n'
            f'    <metadata key="plater_id" value="{i + 1}"/>\n'
            '    <metadata key="plater_name" value=""/>\n'
            '    <metadata key="locked" value="false"/>\n')
        for k, v in sorted((plate_settings[i] if plate_settings and i < len(plate_settings) else {}).items()):
            parts.append(f'    <metadata key={quoteattr(str(k))} value={quoteattr(str(v))}/>\n')
        for each in ids:
            oid, instance = each if isinstance(each, tuple) else (each, 0)
            parts.append(
                '    <model_instance>\n'
                f'      <metadata key="object_id" value="{oid}"/>\n'
                f'      <metadata key="instance_id" value="{instance}"/>\n'
                '    </model_instance>\n')
        parts.append('  </plate>\n')
    parts.append('</config>\n')
    return "".join(parts)


def plate_origin(index: int, count: int, bed: tuple[float, float]) -> tuple[float, float]:
    """Where plate ``index`` (0 is the first) of ``count`` sits: Bambu Studio lays plates out in a square grid."""
    cols = math.ceil(math.sqrt(count))
    return (index % cols) * bed[0] * (1 + PLATE_GAP), -(index // cols) * bed[1] * (1 + PLATE_GAP)


def layer_mm(model: str | None = None) -> float:
    """The project's layer height, in mm."""
    return float(_profile(model)[0]["layer_height"])


def nozzle_volume_mm3(model: str | None = None) -> float:
    """What the nozzle holds, purged on top of the colour's own flush at every change (``flush_mm3``'s extra)."""
    return float(_profile(model)[0]["nozzle_volume"][0])


def by_object_limits(model: str | None = None) -> tuple[float, float, float]:
    """The printer's toolhead clearances for printing by object: radius, height to the rod, height to the lid."""
    base = _profile(model)[0]
    return (float(base["extruder_clearance_max_radius"]), float(base["extruder_clearance_height_to_rod"]),
            float(base["extruder_clearance_height_to_lid"]))
