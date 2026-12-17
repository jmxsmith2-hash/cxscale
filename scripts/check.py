"""Checks for changes to the part pipeline: that outputs stay the same, how close a solid is to LDraw's shape, what one
part costs Blender, and how long a set takes to build.

    python scripts/check.py compare HOME_A HOME_B
        Every build and cut part in two CXscale folders (``CXSCALE_HOME``), file by file: 3MFs member by member,
        manifests without their timings, numbers exactly. Build the same sets in two homes, one with the change and
        one without (``PYTHONPATH=<other checkout>/src``), then compare: a change meant to keep the outputs the same
        must show "0 differ".

    python scripts/check.py shape PART SOLID [--scale S]
        How far the solid (an STL, e.g. ``cache/v17/solids/PART.stl``) is from LDraw's surface of the part at scale
        S, in mm, at 30,000 points on the solid: the median, 95th and 99.5th percentile and worst, and the share of
        the surface more than 0.05, 0.1 and 0.2 mm off (about 0.1 mm is what a print shows). A solid made at another
        scale (its ``.meta.json`` says which) is sized to S first, so a 3x solid stretched to 6x can be compared with
        a 6x one.

    python scripts/check.py blender PART SCALE
        Stage one part as a build would and run Blender on it once: the voxel used, the most memory Blender took,
        how long it took, and whether it kept the coarser voxel (``.coarse``). For sizing ``fine_voxel``'s caps.

    python scripts/check.py time SET SCALE [--clearance C] [--force] [--log FILE]
        Build a set in this CXscale folder and say how long each step took; ``--log`` writes every progress
        message with its time, to see where a build waits.

LDraw and Blender come from CXscale's settings (or ``LDRAW_DIR`` and ``BLENDER``), as for a build.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import numpy as np


def compare(a: Path, b: Path) -> int:
    def members(p: Path) -> dict[str, str]:
        with zipfile.ZipFile(p) as z:
            return {i.filename: hashlib.sha256(z.read(i)).hexdigest() for i in z.infolist()}

    def manifest(p: Path) -> dict:
        d = json.loads(p.read_text(encoding="utf-8"))
        for k in ("timings", "out_dir"):
            d.pop(k, None)
        return d

    def note(p: Path, root: Path) -> object:
        d = json.loads(p.read_text(encoding="utf-8").replace(json.dumps(str(root))[1:-1], "HOME"))
        if isinstance(d, dict):
            d.pop("made", None)             # when it was made
        return d

    def same(x: Path, y: Path) -> bool:
        if x.suffix in (".3mf", ".zip"):
            return members(x) == members(y)
        if x.name == "manifest.json":
            return manifest(x) == manifest(y)
        if x.suffix == ".npz":
            with np.load(x) as u, np.load(y) as v:
                return sorted(u.files) == sorted(v.files) and all(
                    u[f].dtype == v[f].dtype and np.array_equal(u[f], v[f]) for f in u.files)
        if x.suffix == ".json":
            return note(x, a) == note(y, b)
        return x.read_bytes() == y.read_bytes()

    from cxscale.library.build import PIPELINE

    n = bad = 0
    for sub in ("builds", f"cache/v{PIPELINE}/parts"):
        fa = {p.relative_to(a): p for p in (a / sub).rglob("*") if p.is_file()}
        fb = {p.relative_to(b): p for p in (b / sub).rglob("*") if p.is_file()}
        for k in sorted(set(fa) | set(fb)):
            if k not in fa or k not in fb:
                if ".ldraw" in k.name or ".closed" in k.name or ".block." in k.name:
                    continue                # kept for speed, made by whichever build got there first
                print("only in", "A" if k in fa else "B", k)
                bad += 1
                continue
            n += 1
            if not same(fa[k], fb[k]):
                print("differs", k)
                bad += 1
    print(f"{n} files compared, {bad} differ")
    return 1 if bad else 0


def shape(pid: str, solid: Path, scale: float) -> int:
    import trimesh

    from cxscale.core import settings as settings_mod
    from cxscale.core.scale import mm_per_ldu
    from cxscale.library.geometry import weld
    from cxscale.library.ldraw import Library

    root = settings_mod.ldraw_dir()
    if root is None:
        sys.exit("LDraw not found: set it in CXscale or LDRAW_DIR")
    lib = Library(root)
    real = lib.resolve_part(pid)
    loaded = lib.load_part(real) if real else None
    if loaded is None:
        sys.exit(f"no such part in LDraw: {pid}")
    v, f = weld(loaded[0])
    ldraw = trimesh.Trimesh(v * mm_per_ldu(scale), f, process=False)
    made = trimesh.load(solid, process=False)
    meta = solid.with_suffix(".meta.json")
    if meta.is_file():
        made_at = float(json.loads(meta.read_text(encoding="utf-8")).get("scale") or scale)
        made.apply_scale(scale / made_at)
    points, _ = trimesh.sample.sample_surface(made, 30000, seed=2)
    d = trimesh.proximity.ProximityQuery(ldraw).on_surface(points)[1]
    print(json.dumps({"part": pid, "faces": len(made.faces),
                      "mm": {p: round(float(np.percentile(d, p)), 3) for p in (50, 95, 99.5)} | {"max": round(float(d.max()), 3)},
                      "share_off_%": {t: round(float((d > t).mean() * 100), 3) for t in (0.05, 0.1, 0.2)}}))
    return 0


def blender(pid: str, scale: float) -> int:
    from cxscale.core import settings as settings_mod
    from cxscale.library import remesh
    from cxscale.library.build import PartBuilder, write_remesh_options
    from cxscale.library.voxel import base_voxel

    exe = settings_mod.blender_path()
    if exe is None:
        sys.exit("Blender not found: set it in CXscale or BLENDER")
    b = PartBuilder()
    b.watertight_dir().mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cxscale-check-") as tmp:
        raw, out = Path(tmp, "raw"), Path(tmp, "out")
        raw.mkdir()
        out.mkdir()
        info = b._stage(pid, scale, raw)
        if info.get("status") != "staged":
            print(json.dumps({"part": pid, "status": info.get("status"), "note": "no Blender needed or no part"}))
            return 0
        write_remesh_options(raw, {pid: info}, b.settings, scale)
        voxel = base_voxel(b.settings, scale)
        started = time.perf_counter()
        try:
            remesh._remesh_one(exe, raw, out, voxel, b._max_tris(), timeout=3600)
            ok, error = True, None
        except remesh.RemeshError as e:
            ok, error = False, str(e)[-300:]
        try:
            import resource  # not on Windows: there the memory is not measured
            peak: float | None = round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1e6, 2)  # kB: GB
        except ImportError:
            peak = None
        print(json.dumps({"part": pid, "scale": scale, "voxel_mm": info.get("voxel") or voxel, "ok": ok,
                          "peak_gb": peak, "s": round(time.perf_counter() - started, 1),
                          "coarse_kept": (out / f"{pid}.coarse").is_file(), "error": error}))
    return 0 if ok else 1


def timed(set_id: str, scale: float, clearance: str | None, force: bool, log: Path | None) -> int:
    from cxscale.core.tolerance import parse
    from cxscale.sets import store
    from cxscale.sets.run import build_set

    started = time.perf_counter()
    rows: list[tuple[float, int, int, str]] = []

    def progress(done: int, total: int, msg: str) -> None:
        rows.append((round(time.perf_counter() - started, 2), done, total, msg))

    r = build_set(store.get(set_id), scale, parse(clearance) if clearance else None, progress=progress, force=force)
    print(json.dumps({"timings": r.timings, "wall_s": round(time.perf_counter() - started, 1),
                      "unchanged": r.unchanged}))
    if log:
        log.write_text(json.dumps(rows), encoding="utf-8")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="what", required=True)
    c = sub.add_parser("compare", help="two CXscale folders' builds and parts, file by file")
    c.add_argument("a", type=Path)
    c.add_argument("b", type=Path)
    s = sub.add_parser("shape", help="how far a solid is from LDraw's surface")
    s.add_argument("part")
    s.add_argument("solid", type=Path)
    s.add_argument("--scale", type=float, default=3.0)
    bl = sub.add_parser("blender", help="one part through Blender: voxel, memory, time")
    bl.add_argument("part")
    bl.add_argument("scale", type=float)
    t = sub.add_parser("time", help="build a set and time its steps")
    t.add_argument("set")
    t.add_argument("scale", type=float)
    t.add_argument("--clearance")
    t.add_argument("--force", action="store_true")
    t.add_argument("--log", type=Path)
    a = ap.parse_args(argv)
    if a.what == "compare":
        return compare(a.a, a.b)
    if a.what == "shape":
        return shape(a.part, a.solid, a.scale)
    if a.what == "blender":
        return blender(a.part, a.scale)
    return timed(a.set, a.scale, a.clearance, a.force, a.log)


if __name__ == "__main__":
    sys.exit(main())
