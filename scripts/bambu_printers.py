"""Write src/cxscale/data/bambu_printers.json: what each Bambu Lab printer changes in the saved P2S project.

``data/bambu_project.json`` is a project Bambu Studio saved for the P2S. Every printer and process setting in
it is the P2S's system preset (``0.20mm Standard @BBL P2S``, ``Generic PLA @BBL P2S``) as Bambu Studio writes
presets into a project. This reads the same presets for the other printers from Bambu Studio's own profile
folder and keeps, for each, the settings that differ from the P2S's (its name, bed, G-code, limits ...) and its
generic PLA, so a project made for that printer opens on it as one Bambu Studio saved there would.

A printer with two nozzles (H2D, H2D Pro, X2D, and the H2C with a rack of six hotends on its right) keeps two of
every extruder setting and a filament map, and Bambu Studio fills in more of them when it saves a project than its
presets say. So those come from projects Bambu Studio saved for an H2D and an H2C, each with two filaments
(``--two-nozzle``): the saved values as changes to the P2S's (the same settings, other values), the H2D Pro and X2D
with what their presets change from the H2D's.

Each printer also gets its other nozzle sizes (``nozzles``: 0.2, 0.6 and 0.8 mm, where Bambu Studio has them), each
as what that nozzle's presets change from the same printer's 0.4 mm ones, with its own process and Generic PLA.

Run, with Bambu Studio's source (or an installed Bambu Studio's resources folder):

    git clone --depth 1 --filter=blob:none --sparse https://github.com/bambulab/BambuStudio
    (cd BambuStudio && git sparse-checkout set resources/profiles/BBL)
    python scripts/bambu_printers.py BambuStudio/resources/profiles/BBL

``--nozzles-only`` keeps every printer's 0.4 mm entry as it is in the file and writes only the other nozzles: the
differences are taken within the one profile version given, so it may be older or newer than the file's.

``--tpu`` gives every printer in the file its Generic TPU (``tpu``: the preset's name and what it changes from the
printer's own Generic PLA), for the slot of a cloth part (a cape, a skirt) that prints in TPU:

    python scripts/bambu_printers.py "C:/Program Files/Bambu Studio/resources/profiles/BBL" --tpu

``--two-nozzle H2D.3mf H2C.3mf`` adds the two-nozzle printers from those saved projects and keeps the rest:

    python scripts/bambu_printers.py "C:/Program Files/Bambu Studio/resources/profiles/BBL" --two-nozzle H2D.3mf H2C.3mf
"""

from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path
from typing import Any

DATA = Path(__file__).resolve().parent.parent / "src" / "cxscale" / "data"
SAVED = "Bambu Lab P2S 0.4 nozzle"
NOT_SETTINGS = {"name", "type", "from", "instantiation", "inherits", "setting_id", "include", "description",
                "compatible_printers", "compatible_printers_condition", "compatible_prints",
                "compatible_prints_condition", "filament_id"}
# Bambu Studio's own default (src/libslic3r/PrintConfig.cpp) for a setting the P2S's preset gives and another
# printer's leaves out
BUILT_IN = {"farthest_point_timelapse": "0"}
# the saved project's P2S has a High Flow nozzle, which not every printer offers: the others get the standard one
STANDARD_NOZZLE = {"nozzle_volume_type": ["Standard"], "extruder_nozzle_volume_type": ["Standard"],
                   "extruder_nozzle_stats": ["Standard#1"], "extruder_nozzle_stats_new": ["Standard#1"]}
POINTS = ("best_object_pos", "default_wipe_tower_pos")       # "0.5x0.5" in a preset, "0.5,0.5" in a project
OTHER_NOZZLES = ("0.2", "0.6", "0.8")
# a filament setting Bambu Studio writes once however many filaments there are (as cxscale.outputs.bambu.ONCE)
ONCE = frozenset({"filament_is_mixed", "filament_mixed_gradient", "filament_mixed_gradient_curve",
                  "filament_mixed_gradient_per_part"})


class Presets:
    def __init__(self, root: Path):
        self.raw: dict[tuple[str, str], dict[str, Any]] = {}
        for kind in ("machine", "process", "filament"):
            for p in sorted((root / kind).rglob("*.json")):
                try:
                    d = json.loads(p.read_text(encoding="utf-8"))
                except ValueError:
                    continue
                if isinstance(d, dict) and d.get("name"):
                    self.raw[(kind, d["name"])] = d

    def names(self, kind: str) -> list[str]:
        return sorted(n for k, n in self.raw if k == kind)

    def get(self, kind: str, name: str) -> dict[str, Any]:
        """A preset with everything it inherits and includes, as Bambu Studio flattens it."""
        d = self.raw[(kind, name)]
        out = self.get(kind, d["inherits"]) if d.get("inherits") else {}
        inc = d.get("include")
        for t in (json.loads(inc) if isinstance(inc, str) else inc or []):
            out.update({k: v for k, v in self.raw[(kind, t)].items() if k not in NOT_SETTINGS})
        out.update(d)
        return out


def as_saved(key: str, value: Any, like: Any) -> Any:
    """A preset's value written the way Bambu Studio writes it into a project (``like`` is the P2S's there)."""
    if isinstance(like, list) and not isinstance(value, list):
        value = [value]
    if isinstance(like, str) and isinstance(value, list):
        value = ",".join(value)
    if key in POINTS and isinstance(value, str):
        value = value.replace("x", ",")
    if isinstance(like, str) and like.endswith("%") and isinstance(value, str) and not value.endswith("%"):
        value += "%"
    if isinstance(value, list):
        value = [v.replace("X", "x") if key == "extruder_offset" else v for v in value]
    return value


def same(a: Any, b: Any) -> bool:
    """Equal as Bambu Studio reads them: "1.0" is "1", "12.0" is "12"."""
    def norm(v: Any) -> Any:
        if isinstance(v, list):
            return [norm(x) for x in v]
        try:
            return float(str(v).rstrip("%"))
        except ValueError:
            return v
    return bool(norm(a) == norm(b))


def generic_pla(presets: Presets, machine: str) -> str:
    """The printer's own Generic PLA, as Bambu Studio offers it for that printer (not a 0.2 mm nozzle's)."""
    size = machine.rsplit(" ", 2)[-2] if machine.endswith(" nozzle") else "0.4"
    for name in presets.names("filament"):      # "Generic PLA @BBL P2S"; for a 0.2 nozzle "... 0.2 nozzle", or the
        own = name.startswith("Generic PLA @BBL ") and "nozzle" not in name       # older printers' "Generic PLA @0.2 nozzle"
        sized = name.startswith("Generic PLA @") and name.endswith(f"{size} nozzle")
        if name != "Generic PLA" and not own and not sized:
            continue
        d = presets.get("filament", name)
        if d.get("instantiation") == "true" and machine in (d.get("compatible_printers") or []):
            return name
    raise LookupError(f"no Generic PLA for {machine}")


def generic_tpu(presets: Presets, machine: str) -> str | None:
    """The printer's own Generic TPU (the soft one that feeds from the spool holder, not "for AMS"), or None when
    Bambu Studio has none for it."""
    for name in presets.names("filament"):
        if name != "Generic TPU" and not name.startswith("Generic TPU @"):
            continue
        d = presets.get("filament", name)
        if d.get("instantiation") == "true" and machine in (d.get("compatible_printers") or []):
            return name
    return None


def tpu_changes(presets: Presets, machine: str, pla: dict[str, Any], per_variant: int) -> dict[str, Any] | None:
    """The printer's Generic TPU as what it changes in its Generic PLA's settings (``pla``, as the project keeps
    them, ``per_variant`` values for each per-variant setting), or None when it has no Generic TPU."""
    name = generic_tpu(presets, machine)
    if name is None:
        return None
    tpu = presets.get("filament", name)
    fil = filament_settings(tpu, {"filament": pla}, per_variant)
    fil["filament_settings_id"] = [name]
    fil["filament_ids"] = [tpu.get("filament_id", "GFU99")]
    for k, v in fil.items():                # a list as long as the PLA's: the slot's values line up with its variants
        like = pla.get(k)
        if isinstance(v, list) and isinstance(like, list) and len(v) != len(like):
            fil[k] = like if k == "filament_extruder_variant" else (v[:1] * len(like) if v else like)
    return {"filament": name, "changes": {k: v for k, v in sorted(fil.items()) if not same(v, pla.get(k))}}


def filament_settings(pla: dict[str, Any], saved: dict[str, Any], per_variant: int) -> dict[str, Any]:
    """One filament's settings as the project keeps them: a value for each extruder variant it has."""
    variants = len(pla.get("filament_extruder_variant") or ["Direct Drive Standard"])
    out = {}
    for k, like in saved["filament"].items():
        if k in pla:
            out[k] = as_saved(k, pla[k], like)
        elif len(like) == per_variant:          # not in the preset: the saved value, once for each variant
            out[k] = like[:1] * variants
        else:
            out[k] = like
    return out


def main(root: Path, nozzles_only: bool = False, two_nozzle: list[Path] | None = None, tpu: bool = False) -> None:
    saved = json.loads((DATA / "bambu_project.json").read_text(encoding="utf-8"))
    base, filament = saved["base"], saved["filament"]
    presets = Presets(root)
    version = json.loads((root.parent / "BBL.json").read_text(encoding="utf-8")).get("version", "")

    if tpu:
        path = DATA / "bambu_printers.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        for p in data["printers"].values():
            pla = p["filament_settings"] or filament           # the P2S's is the saved project's own
            per = int(p["variants_per_filament"])
            found = tpu_changes(presets, p["machine"], pla, per) if ("machine", p["machine"]) in presets.raw else None
            if found:
                p["tpu"] = found
            else:
                p.pop("tpu", None)
        data["tpu_from"] = f"profiles {version}"
        path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print("TPU:", {m: p.get("tpu", {}).get("filament") for m, p in data["printers"].items()})
        return

    def flat(machine: str) -> tuple[dict[str, Any], dict[str, Any], str, str]:
        m = presets.get("machine", machine)
        process = m["default_print_profile"]
        pla = generic_pla(presets, machine)
        both = {**presets.get("process", process), **m}
        return both, presets.get("filament", pla), process, pla

    def nozzles(machine: str, fil_saved: dict[str, Any] | None = None) -> dict[str, Any]:
        """The printer's other nozzle sizes, each as what its presets (``changes``) and its Generic PLA
        (``filament_changes``) change from the 0.4 mm ones. ``fil_saved``: a two-nozzle printer's saved filament,
        whose nozzle kinds are its own (not ``STANDARD_NOZZLE``)."""
        own = {"filament": fil_saved} if fil_saved else saved
        two = fil_saved is not None
        four_both, four_pla, _, four_pla_name = flat(machine)
        four = {k: as_saved(k, v, base[k]) for k, v in four_both.items() if k in base and k not in NOT_SETTINGS}
        four_fil = filament_settings(four_pla, own, saved["variants_per_filament"])
        four_fil["filament_settings_id"] = [four_pla_name]
        out = {}
        for size in OTHER_NOZZLES:
            other = machine.replace(" 0.4 nozzle", f" {size} nozzle")
            if ("machine", other) not in presets.raw or presets.get("machine", other).get("instantiation") != "true":
                continue
            both, pla, process, pla_name = flat(other)
            changes = {k: as_saved(k, v, base[k]) for k, v in both.items()
                       if k in base and k not in NOT_SETTINGS and not same(as_saved(k, v, base[k]), four.get(k))}
            changes.update({**({} if two else STANDARD_NOZZLE), "printer_settings_id": other,
                            "print_settings_id": process, "print_compatible_printers": [other]})
            fil = filament_settings(pla, own, saved["variants_per_filament"])
            fil["filament_settings_id"] = [pla_name]
            out[size] = {"machine": other, "process": process, "filament": pla_name,
                         "variants_per_filament": len(pla.get("filament_extruder_variant") or ["Direct Drive Standard"]),
                         "changes": dict(sorted(changes.items())),
                         "filament_changes": {k: v for k, v in sorted(fil.items()) if not same(v, four_fil.get(k))}}
        return out

    if two_nozzle:
        path = DATA / "bambu_printers.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        refs = {}
        for f in two_nozzle:
            proj = json.loads(zipfile.ZipFile(f).read("Metadata/project_settings.config"))
            refs[proj["printer_settings_id"]] = proj
        for machine in presets.names("machine"):
            if not machine.startswith("Bambu Lab ") or not machine.endswith(" 0.4 nozzle"):
                continue
            m = presets.get("machine", machine)
            if m.get("instantiation") != "true" or len(m.get("nozzle_diameter", [])) != 2:
                continue
            racks = m.get("extruder_max_nozzle_count")
            ref_name = next(r for r in refs if presets.get("machine", r).get("extruder_max_nozzle_count") == racks)
            ref = refs[ref_name]
            n = len(ref["filament_colour"])
            ref_base = {k: ref[k] for k in base}
            ref_fil = {k: (ref[k] if k in ONCE else ref[k][:len(ref[k]) // n]) for k in filament}
            if machine != ref_name:             # its presets' differences from the saved printer's
                mine, theirs = flat(machine)[0], flat(ref_name)[0]
                for k in base:
                    if k in mine and k not in NOT_SETTINGS and not same(as_saved(k, mine[k], base[k]),
                                                                          as_saved(k, theirs.get(k), base[k])):
                        ref_base[k] = as_saved(k, mine[k], base[k])
            _, pla, process, pla_name = flat(machine)
            ref_base.update({"printer_settings_id": machine, "print_settings_id": process,
                             "print_compatible_printers": [machine]})
            fil = filament_settings(pla, {"filament": ref_fil}, saved["variants_per_filament"])
            fil["filament_settings_id"] = [pla_name]
            changes = {k: v for k, v in ref_base.items() if not same(v, base[k])}
            model = m["printer_model"].removeprefix("Bambu Lab ")
            data["printers"][model] = {
                "machine": machine, "process": process, "filament": pla_name, "bed_mm": _bed(m),
                "variants_per_filament": len(fil["filament_extruder_variant"]), "saved_from": ref_name,
                "changes": dict(sorted(changes.items())), "filament_settings": fil,
                "nozzles": nozzles(machine, ref_fil)}
        data["printers"] = dict(sorted(data["printers"].items()))
        data["two_nozzle_from"] = (f"projects Bambu Studio 02.09.01.70 saved for {', '.join(sorted(refs))} "
                                   f"(2026-11-28), and profiles {version}")
        path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print("two nozzles:", sorted(m for m, p in data["printers"].items() if p.get("saved_from")))
        return

    if nozzles_only:
        path = DATA / "bambu_printers.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        for p in data["printers"].values():
            p["nozzles"] = nozzles(p["machine"]) if ("machine", p["machine"]) in presets.raw else {}
        data["nozzles_from"] = f"profiles {version}"
        path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print("nozzles:", {m: sorted(p["nozzles"]) for m, p in data["printers"].items()})
        return

    p2s = flat(SAVED)[0]
    printers: dict[str, Any] = {}
    for machine in presets.names("machine"):
        if not machine.startswith("Bambu Lab ") or not machine.endswith(" 0.4 nozzle"):
            continue
        m = presets.get("machine", machine)
        if m.get("instantiation") != "true" or len(m.get("nozzle_diameter", [])) != 1:
            continue                    # a template, or a printer with two nozzles
        both, pla, process, pla_name = flat(machine)
        both = {**{k: v for k, v in BUILT_IN.items() if k in p2s}, **both}
        lost = [k for k in p2s if k not in both and k in base and k not in NOT_SETTINGS]
        if lost:
            raise SystemExit(f"{machine}: the P2S's preset sets {lost} and this one doesn't: add their default "
                             "to BUILT_IN")
        changes = {k: as_saved(k, v, base[k]) for k, v in both.items()
                   if k in base and k not in NOT_SETTINGS and not same(as_saved(k, v, base[k]), base[k])}
        changes.update({**STANDARD_NOZZLE, "printer_settings_id": machine, "print_settings_id": process,
                        "print_compatible_printers": [machine]})
        fil = filament_settings(pla, saved, saved["variants_per_filament"])
        fil["filament_settings_id"] = [pla_name]
        variants = pla.get("filament_extruder_variant") or ["Direct Drive Standard"]
        model = m["printer_model"].removeprefix("Bambu Lab ")
        printers[model] = {"machine": machine, "process": process, "filament": pla_name,
                           "bed_mm": _bed(m), "variants_per_filament": len(variants),
                           "changes": dict(sorted(changes.items())), "filament_settings": fil,
                           "nozzles": nozzles(machine)}
    for k in ("printer_settings_id", "print_settings_id"):
        if printers["P2S"]["changes"].pop(k) != base[k]:
            raise SystemExit("the saved project isn't the P2S's presets")
    printers["P2S"]["changes"].pop("print_compatible_printers")
    off = sorted(printers["P2S"]["changes"]) + sorted(k for k, v in printers["P2S"]["filament_settings"].items()
                                                      if not same(v, filament[k]))
    if off:                     # a newer or older Bambu Studio than the one that saved the project: keep the saved
        print("note: the saved P2S project differs from these presets in", off, file=sys.stderr)
    printers["P2S"]["changes"] = {}
    printers["P2S"]["filament_settings"] = {}
    out = {"about": f"Bambu Studio's system presets (profiles {version}) for each one-nozzle Bambu Lab printer, as "
                    "changes to data/bambu_project.json (the P2S). Made by scripts/bambu_printers.py.",
           "printers": dict(sorted(printers.items()))}
    (DATA / "bambu_printers.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(printers)} printers: {', '.join(sorted(printers))}")


def _bed(m: dict[str, Any]) -> list[float]:
    corners = [tuple(float(n) for n in c.strip().split("x")) for c in m["printable_area"]]
    return [max(c[0] for c in corners) - min(c[0] for c in corners),
            max(c[1] for c in corners) - min(c[1] for c in corners), float(m["printable_height"])]


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a not in ("--nozzles-only", "--tpu")]
    two: list[Path] = []
    if "--two-nozzle" in args:
        i = args.index("--two-nozzle")
        two, args = [Path(a) for a in args[i + 1:]], args[:i]
    if len(args) != 1 or ("--two-nozzle" in sys.argv and not two):
        raise SystemExit(__doc__)
    main(Path(args[0]), nozzles_only="--nozzles-only" in sys.argv, two_nozzle=two or None, tpu="--tpu" in sys.argv)
