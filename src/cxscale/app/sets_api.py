"""The window's sets: adding one (from a file, Rebrickable, the LDraw library or other sets), editing,
deleting and undeleting it, its parts, its model, its booklet's steps and its builds as listed. (Building them
is in server.py, which keeps the queue.)"""

from __future__ import annotations

import base64
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ValidationError
from starlette.background import BackgroundTask

from cxscale.app.common import _not_over, _report, _summary
from cxscale.core import settings as settings_mod
from cxscale.core.partid import valid_pid
from cxscale.core.paths import builds_dir
from cxscale.core.scale import check_scale
from cxscale.core.tolerance import parse
from cxscale.sets import catalog, history, importers, store

router = APIRouter()


class ClearanceBody(BaseModel):
    clearance: str
    scale: float | None = None


class PlainBody(BaseModel):
    part: str
    plain: bool = True


class AnyColorBody(BaseModel):
    on: bool = True


class ImportBody(BaseModel):
    filename: str
    text: str = ""
    data: str | None = None         # base64, for a Studio .io (a zip)
    id: str
    name: str
    replace: bool = False           # a set with this id is there already: take its place


class PlaceBody(BaseModel):
    filename: str
    text: str = ""
    data: str | None = None         # base64, for a Studio .io (a zip)


class StepListBody(BaseModel):
    text: str


class FindBody(BaseModel):
    number: str = ""                # the set's number; "" for the one in its id or name


class OfficialBody(BaseModel):
    number: str
    id: str | None = None           # the new set's id; None: the set number
    replace: bool = False


class FetchBody(BaseModel):
    number: str
    id: str | None = None
    key: str | None = None          # kept in settings.json for next time
    replace: bool = False           # a set with this id is there already: take its place


class NumberBody(BaseModel):
    number: str                     # as typed: 42115, 42115-1, or a link to the set's page


class RecolorBody(BaseModel):
    from_color: str
    to_color: str
    part: str | None = None


class SwapBody(BaseModel):
    old: str
    new: str


class CopyBody(BaseModel):
    id: str
    name: str = ""


class CombineBody(BaseModel):
    id: str
    sets: list[str]
    name: str = ""
    replace: bool = False       # take the place of a set with the same id (the window asks first)


class SetEditBody(BaseModel):
    name: str | None = None
    notes: str | None = None


@router.put("/api/sets/{set_id}/clearance")
def set_clearance(set_id: str, body: ClearanceBody) -> dict[str, Any]:
    try:
        tol = parse(body.clearance)
        s = store.set_tolerance(set_id, tol, None if body.scale is None else check_scale(body.scale))
    except store.UnknownSet:
        raise HTTPException(404, "no such set") from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    return _summary(s)


class SetFitBody(BaseModel):
    joint: str                        # a part of a brick (core.tolerance.JOINTS)
    mm: float | str | None = None     # mm a wall, or a preset's name; None: the printer's again
    scale: float | None = None        # None: for every scale without its own


@router.put("/api/sets/{set_id}/part-fit")
def set_part_fit(set_id: str, body: SetFitBody) -> dict[str, Any]:
    """One part of a brick's own clearance in a set, which comes before the printer's for that part."""
    try:
        s = store.set_fit(set_id, body.joint, body.mm, None if body.scale is None else check_scale(body.scale))
    except store.UnknownSet:
        raise HTTPException(404, "no such set") from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    return _summary(s)


@router.put("/api/sets/{set_id}/plain")
def set_plain(set_id: str, body: PlainBody) -> dict[str, Any]:
    """Print one of a set's parts plain (its printed pattern left off), or with its pattern again."""
    try:
        s = store.set_plain(set_id, body.part, body.plain)
    except store.UnknownSet:
        raise HTTPException(404, "no such set") from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    return {"set": s.id, "plain": s.plain}


@router.put("/api/sets/{set_id}/any-color")
def set_any_color(set_id: str, body: AnyColorBody) -> dict[str, Any]:
    """Print a set in any color (every piece on one filament, plates packed by size alone), or in its own colors."""
    try:
        s = store.set_any_color(set_id, body.on)
    except store.UnknownSet:
        raise HTTPException(404, "no such set") from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    return _summary(s)


@router.post("/api/sets/import")
def import_set(body: ImportBody) -> dict[str, Any]:
    report = importers.ImportReport()
    try:
        if body.filename.lower().endswith(".io"):
            raw = base64.b64decode((body.data or "").split(",")[-1], validate=True)
            s = importers.from_io(raw, body.id, body.name, report, fallback=Path(body.filename).stem)
        else:
            s = importers.from_text(body.text, body.id, body.name, body.filename, report)
    except (importers.ImportError_, ValidationError, ValueError) as e:
        raise HTTPException(400, str(e)) from None
    _not_over(s.id, body.replace)
    store.save(s)
    return {**_summary(s), "report": _report(report)}


class ExampleBody(BaseModel):
    replace: bool = False


@router.post("/api/sets/example")
def add_example_set(body: ExampleBody | None = None) -> dict[str, Any]:
    """The example set (a Porsche 911 Turbo with its building steps), shipped with CXscale: no key or file needed.
    Already there, it is left as it is (``added`` false) unless ``replace``."""
    from cxscale.sets import example

    try:
        s, report, added = example.add_example(replace=bool(body and body.replace))
    except (FileNotFoundError, importers.ImportError_, ValidationError, ValueError) as e:
        raise HTTPException(500, str(e)) from None
    return {**_summary(s), "report": _report(report), "added": added}


@router.post("/api/sets/fetch")
def fetch_set(body: FetchBody) -> dict[str, Any]:
    """A set's parts list from Rebrickable, by number."""
    st = settings_mod.load()
    new_key = (body.key or "").strip()
    key = new_key or settings_mod.rebrickable_key(st)
    if not key:
        raise HTTPException(400, "this needs a Rebrickable API key (free: rebrickable.com, Settings, API)")
    report = importers.ImportReport()
    try:
        s = importers.from_rebrickable(body.number, key, body.id or None, report)
    except (ValueError, ValidationError) as e:
        raise HTTPException(400, str(e)) from None
    if new_key:                     # kept only once it has worked (saved over the settings as they are now, not as
        with settings_mod.changing() as now:          # they were before the download)
            now.rebrickable_api_key = new_key
    _not_over(s.id, body.replace)
    store.save(s)
    return {**_summary(s), "report": _report(report)}


@router.post("/api/sets/number")
def add_by_number(body: NumberBody) -> dict[str, Any]:
    """The window's one box: the set of this number, ready to build. One of your sets already is left as it is
    (``added`` false); a new one needs no key (see ``catalog.find``)."""
    try:
        num = catalog.number(body.number)
    except importers.ImportError_ as e:
        raise HTTPException(400, str(e)) from None
    for known in dict.fromkeys((num, num.removesuffix("-1"))):
        try:
            return {**_summary(store.get(known)), "report": [], "added": False}
        except store.UnknownSet:
            pass
    report = importers.ImportReport()
    try:
        s = catalog.find(num, report=report)
    except catalog.NotListed as e:
        raise HTTPException(404, str(e)) from None
    except importers.ImportError_ as e:
        raise HTTPException(502, str(e)) from None
    except (ValueError, ValidationError) as e:
        raise HTTPException(400, str(e)) from None
    store.save(s)
    return {**_summary(s), "report": _report(report), "added": True}


@router.get("/api/catalog")
def catalog_progress() -> dict[str, Any]:
    """Where the download of the parts lists is, for the box to say (``{}`` when none is running)."""
    return catalog.progress()


@router.delete("/api/sets/{set_id}")
def delete_set(set_id: str) -> dict[str, bool]:
    return {"deleted": store.delete(set_id)}


@router.post("/api/sets/{set_id}/undelete")
def undelete_set(set_id: str) -> dict[str, Any]:
    """Undo a delete: the set comes back as it was."""
    try:
        return _summary(store.undelete(set_id))
    except store.UnknownSet:
        raise HTTPException(404, f"there's no deleted set {set_id} to bring back") from None
    except ValueError as e:
        raise HTTPException(409, str(e)) from None


@router.patch("/api/sets/{set_id}")
def edit_set(set_id: str, body: SetEditBody) -> dict[str, Any]:
    """A new name or notes for a set (a built-in set gets your own copy)."""
    try:
        s = store.rename(set_id, body.name, body.notes)
    except store.UnknownSet:
        raise HTTPException(404, "no such set") from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    return _summary(s)


@router.get("/api/sets/{set_id}/parts")
def set_parts(set_id: str) -> dict[str, Any]:
    """The set's parts list: each part, its color and count, and its name from LDraw when LDraw is there."""
    try:
        s = store.get(set_id)
    except store.UnknownSet:
        raise HTTPException(404, "no such set") from None
    ldraw, parts = store.parts_list(s)
    return {"ldraw": ldraw, "parts": parts}


@router.get("/api/sets/{set_id}/builds")
def set_builds(set_id: str) -> list[dict[str, Any]]:
    """The builds the set already has, the newest first, each with the space it takes on disk."""
    root = builds_dir() / set_id
    return [{**b.model_dump(), "bytes": history.size_on_disk(root / b.folder)}
            for b in history.past_builds(set_id)]


@router.get("/api/sets/{set_id}/builds/{folder}/zip")
def build_zip(set_id: str, folder: str) -> FileResponse:
    """One of the set's builds, its whole folder, as a .zip to save."""
    fd, name = tempfile.mkstemp(prefix="cxscale-", suffix=".zip")
    os.close(fd)                # left open, Windows can't delete the file after sending it (and each download leaks one)
    tmp = Path(name)
    try:
        history.zip_build(set_id, folder, tmp)
    except ValueError:
        tmp.unlink(missing_ok=True)
        raise HTTPException(404, "no such build") from None
    return FileResponse(tmp, media_type="application/zip", filename=f"{set_id}-{folder}.zip",
                        background=BackgroundTask(tmp.unlink, missing_ok=True))


@router.get("/api/sets/{set_id}/fit")
def set_fit(set_id: str, scale: float | None = None, width: float | None = None, depth: float | None = None,
            height: float | None = None) -> dict[str, Any]:
    """Before building: the parts too big for the bed at ``scale``, and the model's size. Or, given one size in cm
    (``width``, ``depth`` or ``height``), the scales nearest it (``scale_for``), and the fit at the closest."""
    from cxscale.sets import preview

    sizes = {k: v for k, v in (("width", width), ("depth", depth), ("height", height)) if v is not None}
    try:
        s = store.get(set_id)
        if len(sizes) + (scale is not None) != 1:
            raise ValueError("give a scale, or one size (width, depth or height in cm)")
        sized = None
        if sizes:
            (axis, cm), = sizes.items()
            at_1x = preview.preview(s, 1).model_mm
            if at_1x is None:
                raise ValueError("the set has no model to size: a size works for a set from a model file")
            sized = preview.scale_for(at_1x, axis, cm * 10)
        sc = sized.options[0].scale if sized is not None else check_scale(scale if scale is not None else float("nan"))
    except store.UnknownSet:
        raise HTTPException(404, "no such set") from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    return {**preview.preview(s, sc).model_dump(), **({"scale_for": sized.model_dump()} if sized else {})}


@router.get("/api/sets/{set_id}/model")
def set_model(set_id: str, scale: float, clearance: str | None = None, arrange: str = "packed") -> dict[str, Any]:
    """The set as a 3D model at ``scale``: each piece, its color now, and whether it is printed (from the
    tracker of the build at that scale, and ``clearance`` when given). ``arrange``: how pieces with no place in
    a model file go (packed into a block, or a tray of rows)."""
    from cxscale.sets import model3d

    try:
        s = store.get(set_id)
        sc = check_scale(scale)
        tol = parse(clearance) if clearance else None
    except store.UnknownSet:
        raise HTTPException(404, "no such set") from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    try:
        return model3d.scene(s, sc, tol, arrange).model_dump()
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


@router.post("/api/sets/{set_id}/placed")
def place_model(set_id: str, body: PlaceBody) -> dict[str, Any]:
    """A model file (.ldr, .mpd, .io) put with a set from a parts list: its pieces go where it puts them in the
    3D model."""
    try:
        raw = base64.b64decode((body.data or "").split(",")[-1], validate=True) if body.data else None
        steps = importers.model_steps(body.filename, body.text, raw)
    except (importers.ImportError_, ValueError) as e:
        raise HTTPException(400, str(e)) from None
    s, done = _edited(store.place, set_id, steps)
    return {**_summary(s), **done.model_dump()}


def _official(number: str) -> tuple[Any, str, str]:
    from cxscale.sets import omr

    try:
        return omr.fetch(number)
    except LookupError as e:
        raise HTTPException(404, str(e).strip("'\"")) from None
    except omr.OmrError as e:
        raise HTTPException(502, str(e)) from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


@router.post("/api/sets/{set_id}/placed/find")
def place_official(set_id: str, body: FindBody) -> dict[str, Any]:
    """The set's official model from the LDraw library, put with it (a parts list) for the 3D model."""
    from cxscale.sets import omr

    try:
        s = store.get(set_id)
    except store.UnknownSet:
        raise HTTPException(404, "no such set") from None
    number = body.number.strip() or omr.guess(s.id, s.name)
    if not number:
        raise HTTPException(400, "give the set's number, like 10019-1")
    found, name, text = _official(number)
    try:
        steps = importers.model_steps(name, text)
    except importers.ImportError_ as e:
        raise HTTPException(502, f"the LDraw library's model of {found.number} can't be read: {e}") from None
    s, done = _edited(store.place, set_id, steps)
    return {**_summary(s), **done.model_dump(), "found": found.model_dump()}


@router.get("/api/sets/{set_id}/booklet/review")
def booklet_review(set_id: str) -> FileResponse:
    page = store.booklet_dir(set_id) / "review.html"
    if not store.SET_ID.match(set_id) or not page.is_file():
        raise HTTPException(404, "the instructions haven't been read for this set")
    return FileResponse(page, headers={"Cache-Control": "no-store"})


@router.get("/api/sets/{set_id}/booklet/pictures/{name}")
def booklet_picture(set_id: str, name: str) -> FileResponse:
    if not store.SET_ID.match(set_id) or not re.fullmatch(r"piece-\d{3,5}\.png", name):
        raise HTTPException(404, "no such picture")
    f = store.booklet_dir(set_id) / "pictures" / name
    if not f.is_file():
        raise HTTPException(404, "no such picture")
    return FileResponse(f)


@router.get("/api/sets/{set_id}/booklet.csv")
def booklet_csv(set_id: str) -> Response:
    """The set's steps as a step list, to fix by hand and load again."""
    from cxscale.sets import booklet

    try:
        s = store.get(set_id)
    except store.UnknownSet:
        raise HTTPException(404, "no such set") from None
    return Response(booklet.to_csv(s), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{s.id}-steps.csv"'})


@router.put("/api/sets/{set_id}/booklet")
def put_booklet(set_id: str, body: StepListBody) -> dict[str, Any]:
    """A step list (CSV) as the set's building steps."""
    from cxscale.sets import booklet

    s, found = _edited(booklet.load_list, set_id, body.text)
    return {**_summary(s), "problems": found.lines()}


@router.delete("/api/sets/{set_id}/booklet")
def delete_booklet(set_id: str) -> dict[str, Any]:
    """Take the steps read from the instructions off the set."""
    s = _edited(store.set_booklet, set_id, [])
    return _summary(s)


@router.post("/api/sets/official")
def add_official(body: OfficialBody) -> dict[str, Any]:
    """A set from its official model in the LDraw library: its parts, colors and building steps."""
    found, name, text = _official(body.number)
    report = importers.ImportReport()
    try:
        s = importers.from_ldr(text, (body.id or "").strip() or found.number, found.name, report, fallback=name)
    except (importers.ImportError_, ValidationError, ValueError) as e:
        raise HTTPException(400, str(e)) from None
    _not_over(s.id, body.replace)
    store.save(s)
    return {**_summary(s), "report": _report(report), "found": found.model_dump()}


@router.delete("/api/sets/{set_id}/placed")
def unplace_model(set_id: str) -> dict[str, Any]:
    """Forget the model file put with a set."""
    return _summary(_edited(store.unplace, set_id))


def _edited(fn, set_id: str, *a: Any) -> Any:
    try:
        return fn(set_id, *a)
    except store.UnknownSet:
        raise HTTPException(404, "no such set") from None
    except (ValueError, ValidationError) as e:
        raise HTTPException(400, str(e)) from None


@router.post("/api/sets/{set_id}/undo")
def undo_set_edit(set_id: str) -> dict[str, Any]:
    """Take back the set's last recolor or swap."""
    try:
        return _summary(store.undo_edit(set_id))
    except store.UnknownSet:
        raise HTTPException(404, f"there's no recolor or swap of {set_id} to take back") from None


@router.post("/api/sets/{set_id}/recolor")
def recolor_set(set_id: str, body: RecolorBody) -> dict[str, Any]:
    """One color of the set in another (of one part, when given)."""
    s, n = _edited(store.recolor, set_id, body.from_color, body.to_color, body.part)
    return {**_summary(s), "changed": n}


@router.post("/api/sets/{set_id}/swap")
def swap_in_set(set_id: str, body: SwapBody) -> dict[str, Any]:
    """A part of the set replaced by another, in every color."""
    s, n = _edited(store.swap_part, set_id, body.old, body.new)
    return {**_summary(s), "changed": n}


@router.post("/api/sets/{set_id}/copy")
def copy_a_set(set_id: str, body: CopyBody) -> dict[str, Any]:
    """A copy of the set under another number."""
    return _summary(_edited(store.copy_set, set_id, body.id.strip(), body.name))


@router.get("/api/where/{part}")
def where_used(part: str) -> list[dict[str, Any]]:
    """The sets that use a part, and in which colors."""
    if not valid_pid(part):
        raise HTTPException(400, "not a part number")
    return store.where(part)


@router.post("/api/sets/combine")
def combine_sets(body: CombineBody) -> dict[str, Any]:
    """Several sets as one new set, so they print on shared plates."""
    if body.id.strip() not in body.sets:          # (that one is refused below, saying why)
        _not_over(body.id.strip(), body.replace)
    try:
        s = store.combine(body.id.strip(), body.sets, body.name)
    except store.UnknownSet as e:
        raise HTTPException(404, f"no set {e.args[0]!r}") from None
    except (ValueError, ValidationError) as e:
        raise HTTPException(400, str(e)) from None
    return _summary(s)


@router.get("/api/part-geometry/{part}")
def part_geometry(part: str) -> Response:
    """A part's shape as LDraw draws it, in CXscale's small binary form (see ``sets.model3d``)."""
    from cxscale.sets import model3d

    if not valid_pid(part):
        raise HTTPException(400, "not a part number")
    data = model3d.geometry(part)
    if data is None:
        raise HTTPException(404, "LDraw has no such part")
    return Response(data, media_type="application/octet-stream", headers={"Cache-Control": "max-age=3600"})


@router.get("/api/sets/{set_id}/builds/{folder}")
def set_build(set_id: str, folder: str) -> dict[str, Any]:
    """One of the set's builds, as the build itself returned it, to show again without building."""
    b = history.past_build(set_id, folder)
    if b is None:
        raise HTTPException(404, "no such build")
    return b.model_dump()
