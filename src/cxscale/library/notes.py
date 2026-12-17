"""What is kept beside each part's solid in the cache (``PartBuilder.watertight_dir``):

- ``<part>.meta.json`` (``META``), its note (``SolidNote``): the LDraw part it is, how it was made, the scale it was
  made at, and for one remeshed in Blender the voxel used;
- ``<part>.meta.next.json`` (``NEXT``), while a solid is being made again for a bigger scale: the new note, which
  becomes ``META`` once Blender has made the new solid, so that if Blender fails the old solid and note still serve;
- ``<part>.closed`` (``CLOSED``), for a solid Blender left open that was found closed after all: the solid's
  ``stamp`` then, so it isn't looked at again on every cut.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

from cxscale.library.geometry import EXACT

META = ".meta.json"
NEXT = ".meta.next.json"
CLOSED = ".closed"


class VoxelNote(BaseModel):
    """The voxel a part was remeshed with in Blender, and what it was worked out from (``voxel.fine_voxel``):
    ``PartBuilder.fine_enough`` asks it whether the solid serves a bigger scale."""

    model_config = ConfigDict(extra="allow")

    mm: float
    longest_mm: float = 0.0
    area_mm2: float = 0.0
    geared: bool = False
    fine_mm: float | None = None    # the finer voxel tried first, when Blender kept the old one (``mm``) for the part


class SolidNote(BaseModel):
    """A solid's note (``META``). A note without ``voxel`` is from before the voxel was noted, when it was
    ``voxel_mm_per_scale`` x scale up to 700 across at every scale."""

    model_config = ConfigDict(extra="allow")

    ldraw_id: str | None = None     # the LDraw part built for it (another for a part known by another name)
    solid: str = ""                 # exact | decimated | voxel; "": no note
    scale: float | None = None      # the scale it was made at
    mended: bool = False            # Blender left it open and ``solids.mend_solid`` closed it
    voxel: VoxelNote | None = None
    finer_tried: float = 0.0        # made again for this scale it came out no closer to LDraw, so the old one stays
    winding_tried: bool = False     # listed under ``winding`` and tried so (``PartBuilder._drop_old_winding``)
    plain: str | None = None        # a printed part sharing its plain part's solid (``PartBuilder._adopt_plain``)
    made: int = 0                   # the revision of Blender's step it was made with (``build.REMESHED``); 0: before
    unsnapped: bool = False         # Blender fell back to a way without the snap (the snap left it cracked)

    @classmethod
    def read(cls, wt: Path, pid: str, name: str = META) -> SolidNote:
        """The note beside ``pid``'s solid in ``wt``; an empty one when there is none or it can't be read."""
        try:
            raw = json.loads((wt / f"{pid}{name}").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        if not isinstance(raw, dict):
            return cls()
        try:
            return cls.model_validate(raw)
        except ValidationError:
            raw.pop("voxel", None)         # a voxel noted some other way: as if it had none
            try:
                return cls.model_validate(raw)
            except ValidationError:
                return cls()

    def as_dict(self) -> dict:
        """What is written: only what is known, in the order it always was."""
        out: dict = {}
        if self.ldraw_id is not None:
            out["ldraw_id"] = self.ldraw_id
        if self.solid:
            out["solid"] = self.solid
        if self.scale is not None:
            out["scale"] = self.scale
        if self.mended:
            out["mended"] = True
        if self.voxel is not None:
            out["voxel"] = self.voxel.model_dump(exclude_none=True)
        if self.finer_tried:
            out["finer_tried"] = self.finer_tried
        if self.winding_tried:
            out["winding_tried"] = True
        if self.plain is not None:
            out["plain"] = self.plain
        if self.made:
            out["made"] = self.made
        if self.unsnapped:
            out["unsnapped"] = True
        out.update(self.model_extra or {})
        return out

    def write(self, wt: Path, pid: str, name: str = META) -> None:
        """Written beside and put in place when whole: a build cut off while writing leaves no half note (one that
        can't be read would leave the solid's scale unknown)."""
        path = wt / f"{pid}{name}"
        part = path.with_name(path.name + ".part")
        try:
            part.write_text(json.dumps(self.as_dict()), encoding="utf-8")
            os.replace(part, path)
        finally:
            part.unlink(missing_ok=True)


def stamp(wt: Path, pid: str) -> str | None:
    """The solid's file as it is now (size and time), to tell when it changes."""
    try:
        st = (wt / f"{pid}.stl").stat()
    except OSError:
        return None
    exact = (wt / f"{pid}.stl").with_suffix(EXACT)
    ex = exact.stat() if exact.is_file() else None
    return f"{st.st_size}:{st.st_mtime_ns}" + (f"/{ex.st_size}:{ex.st_mtime_ns}" if ex else "")


def seen_closed(wt: Path, pid: str) -> bool:
    """Was this very solid (``stamp``) already found closed by ``mend_solid``, so the mend would do nothing?"""
    try:
        noted = (wt / f"{pid}{CLOSED}").read_text(encoding="utf-8")
    except OSError:
        return False
    return noted == stamp(wt, pid)


def note_closed(wt: Path, pid: str) -> None:
    now = stamp(wt, pid)
    if now is not None:
        try:
            (wt / f"{pid}{CLOSED}").write_text(now, encoding="utf-8")
        except OSError:
            pass
