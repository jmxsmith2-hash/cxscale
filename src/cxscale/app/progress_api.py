"""Tracking a build's printing: plates checked off, failed pieces, the reprint file and sharing between printers."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from cxscale.core.scale import check_scale
from cxscale.core.tolerance import Tolerance, parse
from cxscale.sets import progress, store


class BuildRef(BaseModel):
    set: str
    scale: float
    clearance: str


class TickBody(BuildRef):
    number: int
    done: bool = True


class ShareBody(BuildRef):
    printers: list[str] | None = None     # printers kept in the settings ...
    count: int | None = Field(None, ge=1, le=50)   # ... or this many like the one in use


class FailBody(BuildRef):
    id: str
    color: str
    count: int = Field(1, ge=1)
    piece: str = ""                   # one piece of a part cut to fit the bed ("piece 2 of 3", "pin")


def _ref(set_id: str, scale: float, clearance: str) -> tuple[str, float, Tolerance]:
    try:
        store.get(set_id)
        return set_id, check_scale(scale), parse(clearance)
    except store.UnknownSet:
        raise HTTPException(404, "no such set") from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


def _tracked(fn, *args) -> dict[str, Any]:
    try:
        return fn(*args).model_dump()
    except progress.NotBuilt as e:
        raise HTTPException(404, e.args[0]) from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


router = APIRouter()

@router.get("/api/progress")
def get_progress(set: str, scale: float, clearance: str) -> dict[str, Any]:
    return _tracked(progress.view, *_ref(set, scale, clearance))

@router.put("/api/progress/plate")
def tick_plate(body: TickBody) -> dict[str, Any]:
    return _tracked(progress.check_off, *_ref(body.set, body.scale, body.clearance), body.number, body.done)

@router.post("/api/progress/failed")
def piece_failed(body: FailBody) -> dict[str, Any]:
    return _tracked(progress.fail, *_ref(body.set, body.scale, body.clearance), body.id, body.color, body.count,
                    body.piece)

@router.post("/api/progress/share")
def share_plates(body: ShareBody) -> dict[str, Any]:
    return _tracked(progress.share, *_ref(body.set, body.scale, body.clearance), body.printers, body.count)

@router.post("/api/progress/reprint")
def make_reprint(body: BuildRef) -> dict[str, Any]:
    ref = _ref(body.set, body.scale, body.clearance)
    try:
        path, own = progress.reprint(*ref)
    except progress.NotBuilt as e:
        raise HTTPException(404, e.args[0]) from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    return {"file": str(path) if path else None, "own_files": own, "progress": progress.view(*ref).model_dump()}

@router.post("/api/progress/reprinted")
def reprint_done(body: BuildRef) -> dict[str, Any]:
    return _tracked(progress.reprinted, *_ref(body.set, body.scale, body.clearance))

@router.delete("/api/progress")
def reset_progress(set: str, scale: float, clearance: str) -> dict[str, Any]:
    ref = _ref(set, scale, clearance)
    progress.reset(*ref)
    return _tracked(progress.view, *ref)
