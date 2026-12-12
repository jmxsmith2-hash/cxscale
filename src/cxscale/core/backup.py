"""A backup of what you made and chose, in one .zip: your sets, the settings (printers, their fit-tested clearances,
spool prices), the printing tracker's progress, your emblem, your fit overrides, the mini figure maker's photos
and models, and the pre-build's choice. Not the builds or the part caches: they are made again from these.

Restoring puts each file back. The computer's own paths (the LDraw library, Blender, Bambu Studio) are kept as they are on the
computer restored to, and so is its Rebrickable key unless the backup carries one (``cxscale backup --with-key``).
"""

from __future__ import annotations

import io
import json
import time
import zipfile
from pathlib import Path, PurePosixPath

from pydantic import BaseModel

from cxscale import __version__
from cxscale.core.paths import home

MANIFEST = "cxscale-backup.json"
FILES = ("settings.json", "emblem.svg", "fit_overrides.json", "prebuild.json")      # single files in the folder
FOLDERS = ("sets", "progress", "minifigures")                                       # ... and whole folders
# settings that belong to the computer, not to you: never taken from a backup (one made by someone else must not
# choose a program this computer runs)
MACHINE = ("ldraw_dir", "blender_path", "bambu_studio_path")
MAX_BYTES = 500_000_000                     # a backup bigger than this when unpacked is not one of ours


class BackupError(ValueError):
    pass


class Restored(BaseModel):
    """What a restore put back (or would, with ``dry_run``)."""
    sets: list[str] = []
    progress: int = 0               # tracker files
    settings: bool = False
    other: list[str] = []           # the emblem, fit overrides, mini figure files, the pre-build's choice
    made_by: str = ""               # the CXscale that made the backup
    made_at: str = ""
    skipped: list[str] = []         # files in it that can't be read (a set's file damaged, say): left out, said


def _wanted(name: str) -> bool:
    p = PurePosixPath(name)
    # a backslash or a colon is a folder or a drive to Windows ("progress/..\\..\\x", "sets/C:\\x"): CXscale's own
    # backups never hold one, so a name with either is refused before it can reach outside the CXscale folder
    if p.is_absolute() or ".." in p.parts or not p.parts or name.endswith("/") or "\\" in name or ":" in name \
            or "\x00" in name:
        return False
    return name in FILES or (len(p.parts) > 1 and p.parts[0] in FOLDERS)


def make(with_key: bool = False) -> bytes:
    """The backup, as the bytes of a .zip."""
    root = home()
    buf = io.BytesIO()
    count = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name in FILES:
            path = root / name
            if not path.is_file():
                continue
            if name == "settings.json" and not with_key:
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                    data["rebrickable_api_key"] = ""
                    z.writestr(name, json.dumps(data, indent=2))
                    count += 1
                    continue
                except (OSError, ValueError):
                    pass
            z.write(path, name)
            count += 1
        for folder in FOLDERS:
            base = root / folder
            if not base.is_dir():
                continue
            for path in sorted(base.rglob("*")):
                if path.is_file() and not path.is_symlink():
                    z.write(path, path.relative_to(root).as_posix())
                    count += 1
        z.writestr(MANIFEST, json.dumps({"cxscale": __version__, "made_at": time.strftime("%Y-%m-%d %H:%M"),
                                         "files": count, "with_key": with_key}))
    return buf.getvalue()


def write(dest: Path, with_key: bool = False) -> Path:
    dest.write_bytes(make(with_key))
    return dest


def restore(data: bytes, dry_run: bool = False) -> Restored:
    """Put a backup's files back in the CXscale folder (with ``dry_run``, only say what would come back)."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise BackupError("that isn't a CXscale backup (not a .zip)") from None
    with z:
        names = z.namelist()
        if MANIFEST not in names:
            raise BackupError("that .zip isn't a CXscale backup (it has no cxscale-backup.json)")
        if sum(i.file_size for i in z.infolist()) > MAX_BYTES:
            raise BackupError("that backup is too big to be one of CXscale's")
        try:
            about = json.loads(z.read(MANIFEST))
        except ValueError:
            about = {}
        out = Restored(made_by=str(about.get("cxscale", "")), made_at=str(about.get("made_at", "")))
        root = home()
        # every file read and checked first, then all written: a backup that can't be put back changes nothing, and
        # a damaged set's file doesn't take the place of a good one of yours
        todo: list[tuple[tuple[str, ...], bytes]] = []
        for name in names:
            if not _wanted(name):
                continue
            try:
                body = z.read(name)
            except (zipfile.BadZipFile, OSError, EOFError, NotImplementedError, RuntimeError):
                out.skipped.append(name)
                continue
            parts = PurePosixPath(name).parts
            if name == "settings.json":
                body = _merge_settings(body, root / name)
                out.settings = True
            elif parts[0] == "sets":
                if not name.endswith(".json") or len(parts) != 2:
                    continue
                if not _a_set(body, PurePosixPath(name).stem):
                    out.skipped.append(name)
                    continue
                out.sets.append(PurePosixPath(name).stem)
            elif parts[0] == "progress":
                if name.endswith(".json") and not _json(body):
                    out.skipped.append(name)
                    continue
                out.progress += 1
            else:
                out.other.append(name)
            todo.append((parts, body))
        inside = root.resolve()
        for parts, _body in todo:              # (a second check, on what the computer makes of each path)
            if not root.joinpath(*parts).resolve().is_relative_to(inside):
                raise BackupError(f"that backup holds a file outside CXscale's folder ({'/'.join(parts)}): "
                                  "nothing was put back")
        if not dry_run:
            for parts, body in todo:
                path = root.joinpath(*parts)
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_name(f".{path.name}.restoring")
                tmp.write_bytes(body)
                tmp.replace(path)
        out.sets.sort()
        return out


def _json(body: bytes) -> bool:
    try:
        json.loads(body)
        return True
    except ValueError:
        return False


def _a_set(body: bytes, stem: str) -> bool:
    """Is this a set CXscale can read, kept under its own id?"""
    from cxscale.sets.model import SetDef

    try:
        return SetDef.model_validate_json(body).id == stem
    except ValueError:
        return False


def _merge_settings(body: bytes, current: Path) -> bytes:
    """The backup's settings, keeping this computer's paths, and its Rebrickable key when the backup has none. An
    emblem kept in the backup's CXscale folder is the one put back in this one."""
    from cxscale.core.settings import Settings

    try:
        new = json.loads(body)
        Settings.model_validate(new)            # (read as it is, it would be the defaults: every printer lost)
    except ValueError:
        raise BackupError("the backup's settings.json can't be read: nothing was put back") from None
    if not isinstance(new, dict):
        raise BackupError("the backup's settings.json can't be read: nothing was put back")
    try:
        here = json.loads(current.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        here = {}
    for key in MACHINE:
        new[key] = here.get(key, "")
    if not str(new.get("rebrickable_api_key", "")).strip():
        new["rebrickable_api_key"] = here.get("rebrickable_api_key", "")
    if str(new.get("emblem_svg", "")).replace("\\", "/").endswith("/emblem.svg"):
        new["emblem_svg"] = str(home() / "emblem.svg")
    elif new.get("emblem_svg"):                 # an emblem elsewhere on the other computer: this one's choice stays
        new["emblem_svg"] = here.get("emblem_svg", "")
    return json.dumps(new, indent=2).encode("utf-8")
