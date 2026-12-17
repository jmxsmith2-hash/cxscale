"""The minifigure maker's routes: its page, the photos and models it keeps, the preview and the build."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import re
import threading
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ValidationError

from cxscale.app import window
from cxscale.app.jobs import STATIC, Job
from cxscale.core import settings as settings_mod
from cxscale.core.paths import builds_dir, home
from cxscale.core.scale import SCALES, check_scale, label
from cxscale.core.tolerance import PRESET_MM, parse
from cxscale.library.prebuild import Turn
from cxscale.sets import colors


class PhotoBody(BaseModel):
    filename: str = "photo.jpg"
    data: str                      # base64, with or without a data: prefix


class ModelUploadBody(BaseModel):
    filename: str = "model.stl"
    data: str                      # base64, with or without a data: prefix
    ldu: bool = False              # drawn in LDraw units, not millimetres


class PreviewBody(BaseModel):
    photo: str
    region: str
    corners: list[tuple[float, float]]
    filaments: list[str]
    scale: float = 4.0
    head: str | None = None        # the head's LDraw part, for a moulded head's own photo box


class MinifigureBody(BaseModel):
    spec: dict[str, Any]


PHOTO_ID = re.compile(r"^[0-9a-f]{16}\.png$")
MAX_PHOTO_BYTES = 40 * 1024 * 1024
MODEL_ID = re.compile(r"^[0-9a-f]{16}\.(stl|3mf|obj)$")
MAX_MODEL_BYTES = 100 * 1024 * 1024


def photos_dir() -> Path:
    d = home() / "minifigures" / "photos"
    d.mkdir(parents=True, exist_ok=True)
    return d


def models_dir() -> Path:
    d = home() / "minifigures" / "models"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _model_path(model_id: str) -> Path:
    if not MODEL_ID.match(model_id):
        raise HTTPException(400, "not a model id")
    path = models_dir() / model_id
    if not path.is_file():
        raise HTTPException(404, "that model isn't there any more: add it again")
    return path


def _model_info(path: Path, ldu: bool, shown: str = "") -> dict[str, Any]:
    """What a kept model holds at 1x, or a 400 saying in plain English why it can't be used."""
    from cxscale.minifigure import custom

    try:
        mesh = custom.load(path, ldu)
    except ValueError as e:
        raise HTTPException(400, str(e).replace(path.name, shown or path.name)) from None
    return {"faces": int(len(mesh.faces)), "size_mm": [round(float(v), 1) for v in mesh.extents]}


def _photo_path(photo_id: str) -> Path:
    if not PHOTO_ID.match(photo_id):
        raise HTTPException(400, "not a photo id")
    path = photos_dir() / photo_id
    if not path.is_file():
        raise HTTPException(404, "that photo isn't there any more: add it again")
    return path


def routes(jobs: dict[str, Job], build_lock: Turn) -> APIRouter:
    """The minifigure routes, sharing the server's jobs and its one-build-at-a-time lock."""
    r = APIRouter()

    @r.get("/minifigure")
    def minifigure_page() -> FileResponse:
        return FileResponse(STATIC / "minifigure.html", headers={"Cache-Control": "no-store"})

    @r.get("/api/minifigure/info")
    def minifigure_info() -> dict[str, Any]:
        from cxscale.minifigure import body as mbody
        from cxscale.minifigure import figure

        try:
            saved = json.loads((home() / "minifigures" / "draft.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = None
        return {"regions": [{"key": r.key, "title": r.title, "how": r.how, "quad": r.quad, "mirror": r.mirror}
                            for r in mbody.REGIONS.values()],
                "special_head_how": mbody.SPECIAL_HEAD_HOW,
                "slots": [{"key": k, "title": mbody.SLOT_NAMES[k], "part": v, "color": mbody.DEFAULT_COLORS[k]}
                          for k, v in mbody.PARTS.items()],
                "colors": colors.HEX, "scales": [{"value": v, "label": label(v)} for v in SCALES],
                "clearances": {t.value: mm for t, mm in PRESET_MM.items()},
                "ams_slots": settings_mod.load().ams_slots, "draft": saved,
                "builds": str(builds_dir() / figure.FOLDER)}

    @r.put("/api/minifigure/draft")
    def minifigure_draft(body: MinifigureBody) -> dict[str, bool]:
        d = home() / "minifigures"
        d.mkdir(parents=True, exist_ok=True)
        (d / "draft.json").write_text(json.dumps(body.spec), encoding="utf-8")
        return {"saved": True}

    @r.post("/api/minifigure/photo")
    def minifigure_photo(body: PhotoBody) -> dict[str, Any]:
        """Keep a photo for a print (in ~/.cxscale/minifigures/photos); returns its id and size."""
        from PIL import Image, ImageOps, UnidentifiedImageError

        data = body.data.split(",", 1)[1] if body.data.startswith("data:") else body.data
        try:
            raw = base64.b64decode(data, validate=True)
        except ValueError:
            raise HTTPException(400, "the photo did not arrive whole") from None
        if len(raw) > MAX_PHOTO_BYTES:
            raise HTTPException(400, "that photo is over 40 MB")
        try:
            with Image.open(io.BytesIO(raw)) as opened:
                im = ImageOps.exif_transpose(opened).convert("RGB")
        except (UnidentifiedImageError, OSError) as e:
            raise HTTPException(400, f"that is not a photo CXscale can read ({e})") from None
        pid = hashlib.sha1(raw).hexdigest()[:16] + ".png"
        path = photos_dir() / pid
        if not path.is_file():
            im.save(path)             # turned the way the camera held it, so the corners clicked match
        return {"id": pid, "width": im.size[0], "height": im.size[1]}

    @r.post("/api/minifigure/model")
    def minifigure_model(body: ModelUploadBody) -> dict[str, Any]:
        """Keep your own model for a minifigure (in ~/.cxscale/minifigures/models) after checking it can be used:
        returns its id, its size at 1x and what it holds, or says in plain English what is wrong."""
        from cxscale.minifigure import custom

        data = body.data.split(",", 1)[1] if body.data.startswith("data:") else body.data
        try:
            raw = base64.b64decode(data, validate=True)
        except ValueError:
            raise HTTPException(400, "the model did not arrive whole") from None
        if len(raw) > MAX_MODEL_BYTES:
            raise HTTPException(400, "that model file is over 100 MB")
        ext = Path(body.filename).suffix.lower()
        if ext not in custom.SUFFIXES:
            raise HTTPException(400, f"{body.filename}: CXscale reads STL, 3MF and OBJ files for your own model")
        mid = hashlib.sha1(raw).hexdigest()[:16] + ext
        path = models_dir() / mid
        if not path.is_file():
            path.write_bytes(raw)
        try:
            return {"id": mid, **_model_info(path, body.ldu, body.filename)}
        except HTTPException:
            path.unlink(missing_ok=True)
            raise

    @r.get("/api/minifigure/model/{model_id}")
    def minifigure_model_check(model_id: str, ldu: bool = False, filename: str = "") -> dict[str, Any]:
        """Check a kept model again, as millimetres or as LDraw units."""
        return _model_info(_model_path(model_id), ldu, filename)

    @r.get("/api/minifigure/photo/{photo_id}")
    def minifigure_photo_get(photo_id: str) -> FileResponse:
        return FileResponse(_photo_path(photo_id))

    @r.post("/api/minifigure/preview")
    def minifigure_preview(body: PreviewBody) -> dict[str, Any]:
        """The print laid flat in your filaments, as it will be painted, and the photo's own main colours."""
        from cxscale.core.scale import mm_per_ldu
        from cxscale.minifigure import body as mbody
        from cxscale.minifigure import figure, photo

        region = mbody.REGIONS.get(body.region)
        if region is None:
            raise HTTPException(400, "not a print area")
        try:
            palette = [figure.color_hex(c) for c in body.filaments] or ["#FFFFFF"]
            img = photo.load(_photo_path(body.photo))
            mm = mm_per_ldu(check_scale(body.scale))
            quad = region.quad
            if body.region.startswith("head") and body.head and not figure.is_standard_head(body.head):
                from cxscale.library.ldraw import Library

                root = settings_mod.ldraw_dir(settings_mod.load())
                quad = figure.head_shape(Library(root, hires=True) if root else None, body.head)[1]
            pp = photo.PhotoPrint(img, body.corners, quad, palette,
                                  px_per_feature=photo.px_per_ldu(body.corners, quad) * figure.NOZZLE_MM / mm)
            found = figure.suggest_named(img, body.corners, 6)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        buf = io.BytesIO()
        pp.flat(16).save(buf, "PNG")
        return {"png": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(),
                "used": [palette[i] for i in sorted(pp.used())],
                "px_per_ldu": round(pp.px_per_ldu, 2),
                "finest_mm": round(mm / pp.px_per_ldu, 3),
                "found": found}

    @r.post("/api/minifigure/build")
    def minifigure_build(body: MinifigureBody) -> dict[str, str]:
        from cxscale.minifigure import figure

        try:
            spec = figure.MinifigureSpec.model_validate(body.spec)
            for ps in spec.prints.values():
                ps.photo = str(_photo_path(ps.photo))
            for ms in spec.models:
                ms.file = str(_model_path(ms.file))
            check_scale(spec.scale)
            parse(spec.clearance)
        except (ValidationError, ValueError) as e:
            raise HTTPException(400, str(e)) from None
        job_id = uuid.uuid4().hex[:12]
        job = jobs[job_id] = Job()

        def run() -> None:
            with build_lock:
                try:
                    def progress(done: int, total: int, msg: str) -> None:
                        job.done, job.total, job.message = done, total, msg
                    job.result = figure.build_minifigure(spec, progress=progress).model_dump()
                    job.state = "done"
                except Exception as e:  # noqa: BLE001 - whatever went wrong is shown in the window
                    job.state, job.error = "failed", f"{type(e).__name__}: {e}"

        threading.Thread(target=run, daemon=True).start()
        return {"job": job_id}

    @r.post("/api/minifigure/open")
    def minifigure_open(body: MinifigureBody) -> dict[str, str]:
        from cxscale.minifigure import figure

        try:
            folder = figure.out_folder(figure.MinifigureSpec.model_validate(body.spec))
        except (ValidationError, ValueError) as e:
            raise HTTPException(400, str(e)) from None
        if not folder.is_dir():
            raise HTTPException(404, "that mini figure is not built yet")
        if not window.open_folder(folder):
            raise HTTPException(500, "could not open the folder")
        return {"folder": str(folder)}

    return r
