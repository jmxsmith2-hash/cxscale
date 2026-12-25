"""The window's server: a small local web app (127.0.0.1 only) over the same functions the CLI uses."""

from __future__ import annotations

import base64
import json
import queue
import re
import subprocess
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

import trimesh
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field, ValidationError

from cxscale import __version__
from cxscale.app import HOSTS, minifigure_api, progress_api, sets_api, settings_api, window
from cxscale.app.common import PLATE_FILE, _emblem_view, _printer_view, _summary
from cxscale.app.jobs import STATIC, Job
from cxscale.core import backup, firstrun, phone
from cxscale.core import settings as settings_mod
from cxscale.core.eta import BuildClock
from cxscale.core.paths import FolderBusy, builds_dir, cache_dir, home
from cxscale.core.scale import SCALES, check_scale, label
from cxscale.core.tolerance import (
    FIT_RANGE,
    FIT_STEP,
    FOLLOWS,
    GRIPS,
    JOINT_NAMES,
    JOINTS,
    MIN_FIGURE_MM,
    OFF_BY_DEFAULT,
    PRESET_MM,
    Tolerance,
    parse,
)
from cxscale.library import prebuild
from cxscale.library.apart import Apart, at_once
from cxscale.library.build import PIPELINE, BuildPaused, PartBuilder
from cxscale.library.notes import META
from cxscale.library.oldsolids import OldSolids
from cxscale.outputs import fittest
from cxscale.sets import colors, history, store
from cxscale.sets.buildinfo import MINIFIGURE_FOLDER, PLATES_FOLDER, out_folder
from cxscale.sets.instructions import FOLDER as INSTRUCTIONS_FOLDER
from cxscale.sets.instructions import INDEX as INSTRUCTIONS_PAGE
from cxscale.sets.model import SetDef
from cxscale.sets.run import build_set

ASSET = re.compile(r"^(app\.css|js/[a-z]{1,20}\.js|vendor/three\.module\.min\.js|fonts/(outfit|figtree)\.woff2)$")
# ^ the page's own files under /static/: its stylesheet, scripts, the 3D library and the two typefaces
PART_FILE = re.compile(r"^[A-Za-z0-9_-]{1,60}/[^/\\]{1,200}\.3mf$")     # a built part's file: <color>/<name>.3mf
HEADER = "x-cxscale"          # every change must carry it: a page on another site cannot add a header
# on every answer: no other site may show the app in a frame (to steal a click), and no file is read as another type
SAFE_HEADERS = {"X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "frame-ancestors 'none'; object-src 'none'; base-uri 'self'"}


class BuildBody(BaseModel):
    set: str
    scale: float
    clearance: str | None = None
    gap_mm: float | None = None     # space between parts on a plate; None: the saved setting
    merge_prints: bool | None = None    # fit a print's colors to the AMS; None: the saved setting
    force: bool = False                 # build again even when nothing changed since the last build
    by_step: bool | None = None         # plates in building-step order; None: the saved setting
    step_files: bool | None = None      # ... each step a file of its own; None: the saved setting


class RestoreBody(BaseModel):
    data: str                       # the backup .zip, base64
    dry_run: bool = False


class CleanBody(BaseModel):
    drafts: bool = False            # every draft build
    orphans: bool = False           # the builds of sets that have been deleted


class BookletBody(BaseModel):
    """A set's instruction PDFs, book 1 first, each base64 (a data: URL is fine)."""
    files: list[str] = Field(min_length=1, max_length=12)


class OpenBody(BaseModel):
    set: str | None = None          # a build's folder; with none of these, the folder holding every build
    scale: float | None = None
    clearance: str | None = None
    display: str | None = None      # a scale display's color: its folder, at ``clearance``
    plates: bool = False            # with ``set``: the build's plates folder
    minifigures: bool = False          # with ``set``: the build's minifigures folder
    instructions: bool = False      # with ``set``: open the build's building instructions page in the browser
    fit_test: float | None = None   # a fit test's folder, at this scale


class BambuBody(BaseModel):
    set: str
    scale: float
    clearance: str
    file: str                       # one of the build's plate files, as the build lists it: "plates/red.3mf"


def launch_bambu(path: Path) -> bool:
    """Open ``path`` in Bambu Studio (``settings.bambu_studio``); False when it is not there or will not start."""
    exe = settings_mod.bambu_studio()
    if exe is None:
        return False
    try:
        subprocess.Popen([str(exe), str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError:
        return False


class PrebuildBody(BaseModel):
    on: bool
    scale: float
    clearance: str
    solids: bool = False        # only the solids, which serve every scale and clearance
    fine: bool = False          # the solids made for every scale (6x detail): never made again for a bigger one


class OldSolidsBody(BaseModel):
    action: Literal["check", "make", "stop"]


class ScaleBody(BaseModel):
    scale: float


class DisplayBody(BaseModel):
    clearance: str
    color: str = "red"


def create_app(apart: bool = False) -> FastAPI:
    """``apart``: the pre-build in a process of its own (the window; in-process otherwise, as the tests have it)."""
    app = FastAPI(title="CXscale", version=__version__, docs_url=None, redoc_url=None)
    jobs: dict[str, Job] = {}
    build_lock = prebuild.Turn()       # Blender is heavy: one build at a time, and the pre-build when there is none
    ldraw_job: list[str] = []          # the LDraw download in progress or last run (one at a time)
    blender_job: list[str] = []        # the Blender download, the same way
    queued: dict[str, int] = {}        # set id -> its builds asked for and not yet finished
    order: list[str] = []              # the builds' jobs not finished, in the order they run (first in, first out)
    work: queue.Queue[tuple[str, str, Callable[[], None]]] = queue.Queue()
    queue_lock = threading.Lock()
    worker: list[threading.Thread] = []
    paused: list[str] = []             # builds paused (by you, or by CXscale closing), in the order asked for
    asked: dict[str, BuildBody] = {}   # a build's job -> what it was asked to build, to carry on with it later
    queue_file = home() / "build_queue.json"

    def building_now(set_id: str) -> bool:
        return queued.get(set_id, 0) > 0

    def _say_places() -> None:
        """Each waiting build's message: how many builds run before it."""
        ahead = 0
        for j in order:
            if jobs[j].waiting:
                jobs[j].message = f"Waiting for {ahead} build{'' if ahead == 1 else 's'} before it"
            ahead += 1

    def _work() -> None:
        while True:
            job_id, set_id, run = work.get()
            job = jobs[job_id]
            with queue_lock:
                if not job.waiting:             # taken off the queue while it waited
                    continue
                job.waiting, job.message = False, "starting"
            with queue_lock:
                _save_queue()
            try:
                run()
            finally:
                with queue_lock:
                    queued[set_id] -= 1
                    if job_id in order:
                        order.remove(job_id)
                    if job.state == "paused" and job_id not in paused:
                        paused.append(job_id)
                    _say_places()
                    _save_queue()

    def _save_queue() -> None:
        """Keep the builds not finished on disk (called holding queue_lock), so they come back paused after a restart."""
        rows = [{"job": j, "body": asked[j].model_dump(), "about": jobs[j].about,
                 "paused": j in paused, "message": jobs[j].message if j in paused else ""}
                for j in [*order, *paused] if j in asked]
        try:
            tmp = queue_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(rows, indent=1), encoding="utf-8")
            tmp.replace(queue_file)
        except OSError:
            pass                            # a queue not kept only means a closed build is not offered again

    def _load_queue() -> None:
        """The builds that were waiting, building or paused when CXscale last closed: each comes back paused."""
        try:
            rows = json.loads(queue_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        for row in rows if isinstance(rows, list) else []:
            try:
                body = BuildBody.model_validate(row["body"])
                job_id = str(row["job"])
            except (KeyError, TypeError, ValidationError):
                continue
            job = jobs[job_id] = Job()
            job.state, job.about, asked[job_id] = "paused", dict(row.get("about") or {}), body
            job.message = row.get("message") or "Paused: CXscale was closed before it finished"
            paused.append(job_id)

    def enqueue(job_id: str, set_id: str, run: Callable[[], None]) -> None:
        """Run a build after the ones asked for before it, one at a time, in order."""
        with queue_lock:
            jobs[job_id].waiting = True
            order.append(job_id)
            queued[set_id] = queued.get(set_id, 0) + 1
            _say_places()
            _save_queue()
            if not worker:
                worker.append(threading.Thread(target=_work, daemon=True, name="builds"))
                worker[0].start()
        work.put((job_id, set_id, run))

    def _ended(state: str) -> None:         # a run that finished or gave up by itself switches itself off
        c = prebuild.load_choice()
        prebuild.save_choice(False, c["scale"], parse(c["clearance"]), c["solids"], c["fine"])
        p = app.state.prebuild
        phone.build_ended(f"The pre-build at {label(p.scale)}", state == "done", time.time() - p.began,
                          p.error or ("the disk is nearly full" if state == "low_disk" else ""))

    _load_queue()

    pre = prebuild.Prebuild(turn=build_lock, make_builder=lambda: PartBuilder(), on_end=_ended,
                            apart=Apart if apart else None)
    app.state.prebuild = pre

    def _old_ended(state: str, seconds: float, error: str) -> None:
        if state != "stopped":              # (stopped by you: no need to say so)
            phone.build_ended("Making the older solids again", state == "done", seconds, error)

    old_solids = OldSolids(build_lock, lambda: PartBuilder(), on_end=_old_ended)
    app.state.old_solids = old_solids
    chosen = prebuild.load_choice()
    if chosen["on"]:                        # it was on when the app last closed: carry on
        pre.start(chosen["scale"], parse(chosen["clearance"]), solids=chosen["solids"], fine=chosen["fine"])

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = (request.headers.get("host") or "").split(":")[0]
        if host not in HOSTS:
            return JSONResponse({"detail": "this app only answers on this computer"}, status_code=403)
        if request.method not in ("GET", "HEAD") and HEADER not in request.headers:
            return JSONResponse({"detail": "missing header"}, status_code=403)
        response = await call_next(request)
        response.headers.update(SAFE_HEADERS)
        return response

    @app.get("/")
    def index() -> FileResponse:
        # never cached: after an update the window must load the new page, not yesterday's buttons
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})

    @app.get("/static/{path:path}")
    def static_file(path: str, request: Request) -> Response:
        """The page's stylesheet and scripts, and nothing else in the folder. Kept by the browser but checked each
        time (``no-cache``): one that hasn't changed comes back as "not modified", so the browser keeps the scripts it
        has already compiled (three.js is 675 KB), and after an update each changed file is sent new."""
        if not ASSET.match(path):
            raise HTTPException(404, "no such file")
        try:
            st = (STATIC / path).stat()
        except OSError:
            raise HTTPException(404, "no such file") from None
        tag = f'"{st.st_mtime_ns:x}-{st.st_size:x}"'
        headers = {"Cache-Control": "no-cache", "ETag": tag}
        if tag in (request.headers.get("if-none-match") or "").replace("W/", "").split(", "):
            return Response(status_code=304, headers=headers)
        return FileResponse(STATIC / path, headers=headers)

    @app.get("/cxscale/ping")
    def ping() -> dict[str, Any]:
        return {"cxscale": __version__}

    @app.get("/api/whats-new")
    def whats_new() -> dict[str, Any]:
        from cxscale.core import news
        return {"version": __version__, "versions": news.whats_new()}

    @app.get("/api/report")
    def problem_report() -> dict[str, Any]:
        """What cxscale doctor --json gives, for Learn's Copy the details (the home folder written ~)."""
        from cxscale.core import report
        return report.facts()

    @app.get("/api/state")
    def state() -> dict[str, Any]:
        st = settings_mod.load()
        ld, bl = settings_mod.ldraw_dir(st), settings_mod.blender_path(st)
        return {
            "version": __version__,
            "colors": colors.HEX,
            "scales": [{"value": s, "label": label(s)} for s in SCALES],
            "clearances": [{"name": t.value, "mm": mm} for t, mm in PRESET_MM.items()],
            "pin_holds": [{"name": n, "mm": g} for n, g in GRIPS.items()],
            # the parts of a brick that can each have a clearance of their own (``tolerance.JOINTS``)
            "parts": [{"name": j, "label": JOINT_NAMES[j], "off": j in OFF_BY_DEFAULT, "follows": FOLLOWS.get(j)}
                      for j in JOINTS],
            "fit_range": [*FIT_RANGE, FIT_STEP], "min_figure_mm": MIN_FIGURE_MM,
            "sets": [_summary(s, st.clearance_by_scale) for s in store.list_sets()],
            "printer": _printer_view(st),
            "setup": {"ldraw": str(ld) if ld else None, "blender": str(bl) if bl else None,
                      "bambu_studio": str(bs) if (bs := settings_mod.bambu_studio(st)) else None,
                      "bed_mm": list(st.bed_mm), "plate_gap_mm": st.plate_gap_mm,
                      "plate_gap_range": list(settings_mod.PLATE_GAP_RANGE),
                      "cloth_min_mm": st.cloth_min_mm, "cloth_range": list(settings_mod.CLOTH_RANGE),
                      "merge_prints": st.merge_prints, "draft": st.draft, "ams_slots": st.ams_slots,
                      "plates_by_step": st.plates_by_step, "step_files": st.step_files,
                      "rebrickable_key": bool(settings_mod.rebrickable_key(st)),
                      "home": str(home()), "blender_url": firstrun.BLENDER_URL, "blender_min": firstrun.BLENDER_MIN,
                      "blender_download": None if bl or not (rel := firstrun.portable_blender()) else
                      {"version": firstrun.BLENDER_PORTABLE, "mb": firstrun.BLENDER_MB.get("win32" if rel[1].endswith(".zip") else "linux")},
                      "ldraw_kept": None if ld else dict(zip(("bytes", "whole"), firstrun.download_kept(), strict=True)),
                      "solids_kept": _solids_kept()},
            "emblem": _emblem_view(st),
            "paused": paused_builds(),
        }

    def _solids_kept() -> bool:
        """Any part's solid made yet (the first note found is enough): the Older solids card has nothing to look
        at before that."""
        try:
            return next((cache_dir() / f"v{PIPELINE}" / "solids").glob(f"*{META}"), None) is not None
        except OSError:
            return False

    def paused_builds() -> list[dict[str, Any]]:
        """The builds waiting to carry on (paused by you, or by CXscale closing): shown on the Sets list and sidebar."""
        with queue_lock:
            held = list(paused)
        return [{"job": j, "set": jobs[j].about.get("set"), "scale_label": jobs[j].about.get("scale_label")} for j in held]

    app.include_router(settings_api.router)
    app.include_router(sets_api.router)

    @app.delete("/api/sets/{set_id}/builds/{folder}")
    def delete_build(set_id: str, folder: str) -> dict[str, Any]:
        """Delete one of the set's builds to free its space (the progress tracker keeps what was checked)."""
        if building_now(set_id):
            raise HTTPException(409, "a build of this set is running: wait for it to finish")
        try:
            freed = history.remove_build(set_id, folder)
        except ValueError:
            raise HTTPException(404, "no such build") from None
        except FolderBusy as e:
            raise HTTPException(409, str(e)) from None
        return {"deleted": folder, "bytes": freed}

    @app.post("/api/sets/{set_id}/booklet/read")
    def read_booklet(set_id: str, body: BookletBody) -> dict[str, str]:
        """Read the set's instruction PDFs into its building steps, as a job; the result says what to check."""
        from cxscale.sets import booklet

        try:
            store.get(set_id)
            pdfs = [base64.b64decode(f.split(",")[-1], validate=True) for f in body.files]
        except store.UnknownSet:
            raise HTTPException(404, "no such set") from None
        except ValueError:
            raise HTTPException(400, "a file that isn't base64") from None
        if not all(d.startswith(b"%PDF") for d in pdfs):
            raise HTTPException(400, "these must be PDF files (the instructions from lego.com)")
        job_id = uuid.uuid4().hex[:12]
        job = jobs[job_id] = Job()

        def run() -> None:
            try:
                def progress(done: int, total: int, msg: str) -> None:
                    job.done, job.total, job.message = done, total, msg
                s, reading, _review = booklet.read_set(set_id, pdfs, progress)
                job.result = {**_summary(s), "summary": reading.summary(),
                              "problems": [*reading.check.lines(), *reading.notes],
                              "unsure": sum(1 for p in reading.pieces if p.unsure),
                              "review": f"/api/sets/{s.id}/booklet/review"}
                job.state = "done"
            except booklet.StepListError as e:
                job.state, job.error = "failed", str(e)
            except Exception as e:  # noqa: BLE001 - whatever went wrong is shown in the window
                job.state, job.error = "failed", f"{type(e).__name__}: {e}"

        threading.Thread(target=run, daemon=True).start()
        return {"job": job_id}

    @app.get("/api/backup")
    def backup_download() -> Response:
        """A backup of your sets, settings, tracker progress and the rest (not the builds), without the
        Rebrickable key."""
        name = f"cxscale-backup-{time.strftime('%Y-%m-%d')}.zip"
        return Response(backup.make(), media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})

    @app.post("/api/backup/restore")
    def backup_restore(body: RestoreBody) -> dict[str, Any]:
        """Put a backup back (``dry_run``: only say what it holds)."""
        try:
            raw = base64.b64decode(body.data.split(",")[-1], validate=True)
            done = backup.restore(raw, dry_run=body.dry_run)
        except (ValueError, backup.BackupError) as e:
            raise HTTPException(400, str(e)) from None
        return done.model_dump()

    @app.get("/api/storage")
    def storage() -> dict[str, Any]:
        """The space builds take on disk, the biggest first."""
        rows = history.stored_builds({s.id for s in store.list_sets()})
        return {"folder": str(builds_dir()), "bytes": sum(r.bytes for r in rows),
                "builds": [r.model_dump() for r in rows]}

    @app.post("/api/storage/clean")
    def storage_clean(body: CleanBody) -> dict[str, Any]:
        """Delete every draft build and/or the builds of deleted sets."""
        rows = [r for r in history.stored_builds({s.id for s in store.list_sets()})
                if (body.drafts and r.draft) or (body.orphans and r.set_deleted)]
        freed, removed, busy = 0, [], []
        for r in rows:
            if building_now(r.set):
                busy.append(f"{r.set}/{r.build} is being built")
                continue
            try:
                freed += history.remove_build(r.set, r.build)
                removed.append(f"{r.set}/{r.build}")
            except FolderBusy as e:
                busy.append(str(e))
        return {"removed": removed, "bytes": freed, "busy": busy}

    @app.post("/api/build")
    def build(body: BuildBody) -> dict[str, str]:
        try:
            s = store.get(body.set)
            scale = check_scale(body.scale)
            tol = parse(body.clearance) if body.clearance else None
            lo, hi = settings_mod.PLATE_GAP_RANGE
            if body.gap_mm is not None and not lo <= body.gap_mm <= hi:
                raise ValueError(f"the space between parts is {lo:g} to {hi:g} mm")
        except store.UnknownSet:
            raise HTTPException(404, "no such set") from None
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        job_id = uuid.uuid4().hex[:12]
        job = jobs[job_id] = Job()
        st = settings_mod.load()
        shown = tol or s.tolerance_for(scale, st.clearance_by_scale)
        job.about = {"set": s.id, "name": s.name, "scale": scale, "scale_label": label(scale),
                     "clearance": shown.value, "draft": st.draft}
        asked[job_id] = body.model_copy(update={"scale": scale})
        enqueue(job_id, s.id, _set_build(job_id, s, scale, tol, body))
        return {"job": job_id}

    def _set_build(job_id: str, s: SetDef, scale: float, tol: Tolerance | None,
                   body: BuildBody) -> Callable[[], None]:
        job = jobs[job_id]

        def run() -> None:
            with build_lock:
                job.state, job.error = "running", None
                try:
                    def progress(done: int, total: int, msg: str) -> None:
                        job.done, job.total = done, total
                        job.message = f"Pausing: finishing what is under way ({msg})" if job.stop.is_set() else msg
                    job.clock = BuildClock()
                    job.result = build_set(s, scale, tol, progress=progress, gap_mm=body.gap_mm,
                                           merge_prints=body.merge_prints, force=body.force,
                                           by_step=body.by_step, step_files=body.step_files, clock=job.clock,
                                           stop=job.stop.is_set).model_dump()
                    job.state = "done"
                except BuildPaused as e:
                    job.state, job.message = "paused", f"Paused with {e}: what was finished is kept"
                except Exception as e:  # noqa: BLE001 - whatever went wrong is shown in the window
                    job.state, job.error = "failed", f"{type(e).__name__}: {e}"
                finally:
                    job.stop.clear()
                if job.state in ("done", "failed") and job.clock is not None:
                    phone.build_ended(f"{s.name} at {label(scale)}", job.state == "done", job.clock.elapsed(),
                                      job.error or "")

        return run

    @app.get("/api/queue")
    def build_queue() -> list[dict[str, Any]]:
        """The builds asked for and not finished, in the order they run: the one building first, then those waiting."""
        with queue_lock:
            ids = list(order)
            held = list(paused)
        return [{"job": j, **jobs[j].about, "state": "waiting" if jobs[j].waiting else "building",
                 "done": jobs[j].done, "total": jobs[j].total, "message": jobs[j].message,
                 "pausing": jobs[j].stop.is_set(), "left_s": jobs[j].view().get("left_s")} for j in ids] + \
               [{"job": j, **jobs[j].about, "state": "paused", "done": jobs[j].done, "total": jobs[j].total,
                 "message": jobs[j].message, "pausing": False, "left_s": None} for j in held]

    @app.delete("/api/queue/{job_id}")
    def unqueue(job_id: str) -> dict[str, bool]:
        """Take a waiting or paused build off the queue (one building runs on: pause it first)."""
        with queue_lock:
            job = jobs.get(job_id)
            if job is not None and job_id in paused:
                paused.remove(job_id)
                job.state, job.error = "failed", "Taken off the queue."
                _save_queue()
                return {"removed": True}
            if job is None or job_id not in order:
                raise HTTPException(404, "no such build on the queue")
            if not job.waiting:
                raise HTTPException(409, "that build has started: pause it first")
            order.remove(job_id)
            job.waiting, job.state, job.error = False, "failed", "Taken off the queue."
            queued[job.about["set"]] -= 1
            _say_places()
            _save_queue()
        return {"removed": True}

    @app.post("/api/queue/{job_id}/pause")
    def pause(job_id: str) -> dict[str, str]:
        """Pause a build: one waiting is held back; one building stops once the parts under way are done (they are
        kept, so carrying on later starts from there)."""
        with queue_lock:
            job = jobs.get(job_id)
            if job is None or job_id not in order:
                raise HTTPException(404, "no such build on the queue")
            if job.waiting:
                order.remove(job_id)
                job.waiting, job.state, job.message = False, "paused", "Paused before it started"
                queued[job.about["set"]] -= 1
                paused.append(job_id)
                _say_places()
                _save_queue()
                return {"state": "paused"}
            job.stop.set()
            job.message = "Pausing: finishing what is under way"
        return {"state": "pausing"}

    @app.post("/api/queue/{job_id}/resume")
    def resume(job_id: str) -> dict[str, str]:
        """Carry on with a paused build: it goes to the back of the queue and starts from what was finished."""
        with queue_lock:
            job = jobs.get(job_id)
            if job is None or job_id not in paused:
                raise HTTPException(404, "no such paused build")
            body = asked[job_id]
            try:
                s = store.get(body.set)
                tol = parse(body.clearance) if body.clearance else None
            except store.UnknownSet:
                paused.remove(job_id)
                job.state, job.error = "failed", "Its set has been deleted."
                _save_queue()
                raise HTTPException(404, "that build's set has been deleted") from None
            paused.remove(job_id)
            job.state, job.error, job.message = "running", None, "starting"
            job.stop.clear()
        enqueue(job_id, s.id, _set_build(job_id, s, body.scale, tol, body))
        return {"state": "waiting"}

    @app.post("/api/display")
    def make_display(body: DisplayBody) -> dict[str, str]:
        """The 2x4 brick at every whole scale and 3.24x, as a job (each new scale needs Blender once)."""
        from cxscale.outputs import display

        try:
            tol = parse(body.clearance)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        if body.color not in colors.HEX:
            raise HTTPException(400, f"not a color CXscale knows: {body.color}")
        job_id = uuid.uuid4().hex[:12]
        job = jobs[job_id] = Job()

        def run() -> None:
            with build_lock:
                try:
                    def progress(done: int, total: int, msg: str) -> None:
                        job.done, job.total, job.message = done, total, msg
                    job.result = display.build_display(tol, body.color, progress=progress).model_dump()
                    job.state = "done"
                except Exception as e:  # noqa: BLE001 - whatever went wrong is shown in the window
                    job.state, job.error = "failed", f"{type(e).__name__}: {e}"

        threading.Thread(target=run, daemon=True).start()
        return {"job": job_id}

    @app.post("/api/setup/ldraw")
    def setup_ldraw() -> dict[str, str]:
        """Download the official LDraw library into CXscale's folder, as a job (bytes done and total)."""
        running = jobs.get(ldraw_job[0]) if ldraw_job else None
        if running is not None and running.state == "running":
            return {"job": ldraw_job[0]}            # pressed twice: the one already going
        job_id = uuid.uuid4().hex[:12]
        job = jobs[job_id] = Job()
        ldraw_job[:] = [job_id]

        def run() -> None:
            try:
                def progress(done: int, total: int, msg: str) -> None:
                    job.done, job.total, job.message = done, total, msg
                job.result = {"ldraw": str(firstrun.install_ldraw(progress=progress))}
                job.state = "done"
            except Exception as e:  # noqa: BLE001 - whatever went wrong is shown in the window
                job.state = "failed"
                job.error = str(e) if isinstance(e, firstrun.SetupError) else f"{type(e).__name__}: {e}"

        threading.Thread(target=run, daemon=True).start()
        return {"job": job_id}

    @app.post("/api/setup/blender-download")
    def setup_blender_download() -> dict[str, str]:
        """Download Blender into CXscale's folder (Windows and Linux), as a job: bytes, then the check, then
        unpacking."""
        running = jobs.get(blender_job[0]) if blender_job else None
        if running is not None and running.state == "running":
            return {"job": blender_job[0]}
        if firstrun.portable_blender() is None:
            raise HTTPException(400, f"CXscale can't download Blender for this computer: get it from {firstrun.BLENDER_URL}")
        job_id = uuid.uuid4().hex[:12]
        job = jobs[job_id] = Job()
        blender_job[:] = [job_id]

        def run() -> None:
            try:
                def progress(done: int, total: int, msg: str) -> None:
                    job.done, job.total, job.message = done, total, msg
                job.result = {"blender": str(firstrun.install_blender(progress=progress))}
                job.state = "done"
            except Exception as e:  # noqa: BLE001 - whatever went wrong is shown in the window
                job.state = "failed"
                job.error = str(e) if isinstance(e, firstrun.SetupError) else f"{type(e).__name__}: {e}"

        threading.Thread(target=run, daemon=True).start()
        return {"job": job_id}

    @app.post("/api/setup/blender")
    def setup_blender() -> dict[str, Any]:
        """Look for Blender again (the usual places), and remember where it is."""
        found = firstrun.find_blender()
        return {"blender": str(found) if found else None, "url": firstrun.BLENDER_URL, "min": firstrun.BLENDER_MIN}

    @app.get("/api/jobs/{job_id}")
    def job_view(job_id: str) -> dict[str, Any]:
        if job_id not in jobs:
            raise HTTPException(404, "no such job")
        return jobs[job_id].view()

    @app.get("/api/prebuild")
    def prebuild_view(scale: float | None = None, clearance: str | None = None,
                      solids: bool | None = None, fine: bool | None = None) -> dict[str, Any]:
        """The pre-build's state, and (when it is not running) what is left to build at ``scale`` and ``clearance``."""
        view = pre.view()
        view["on"] = pre.running()
        view["choice"] = prebuild.load_choice()
        if not view["on"]:
            try:
                sc = check_scale(scale if scale is not None else view["choice"]["scale"])
                tol = parse(clearance or view["choice"]["clearance"])
            except ValueError as e:
                raise HTTPException(400, str(e)) from None
            builder = PartBuilder()
            only = view["choice"]["solids"] if solids is None else solids
            for_all = view["choice"]["fine"] if fine is None else fine
            view["plan"] = (prebuild.plan(builder, sc, tol, only, at_once() if apart else 1, fine=for_all)
                            if builder.library else None)
        return view

    @app.put("/api/prebuild")
    def prebuild_set(body: PrebuildBody) -> dict[str, Any]:
        try:
            sc, tol = check_scale(body.scale), parse(body.clearance)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        if body.on and old_solids.state in ("making", "stopping"):
            raise HTTPException(409, "the older solids are being made again: stop that first, or let it finish")
        prebuild.save_choice(body.on, sc, tol, body.solids, body.fine)
        if body.on:
            try:
                pre.start(sc, tol, solids=body.solids, fine=body.fine)
            except prebuild.Busy as e:
                raise HTTPException(409, str(e)) from None
        else:
            pre.stop()
        return prebuild_view(solids=body.solids, fine=body.fine)

    @app.get("/api/solids/old")
    def old_solids_view() -> dict[str, Any]:
        """The big parts' solids made before Blender's step was last improved: whether they have been looked for,
        how many there are, and how far making them again has gotten (``library/oldsolids.py``)."""
        return old_solids.view()

    @app.post("/api/solids/old")
    def old_solids_do(body: OldSolidsBody) -> dict[str, Any]:
        """``check``: look for them; ``make``: make them again, in the background; ``stop``: stop after the parts
        being made now (the rest keep their old solid)."""
        if body.action == "stop":
            old_solids.stop()
            return old_solids.view()
        if body.action == "make" and pre.running():
            raise HTTPException(409, "the pre-build is running: switch it off first, or let it finish")
        try:
            (old_solids.check if body.action == "check" else old_solids.start)()
        except (RuntimeError, ValueError) as e:
            raise HTTPException(409, str(e)) from None
        return old_solids.view()

    @app.post("/api/shutdown")
    def shutdown() -> dict[str, bool]:
        """What ``cxscale stop`` calls: stop any pre-build and let the server loop end."""
        pre.stop()
        old_solids.stop()
        server = getattr(app.state, "server", None)     # set by `cxscale app`; absent when run another way
        if server is not None:
            server.should_exit = True
        return {"stopping": server is not None}

    @app.post("/api/open")
    def open_builds(body: OpenBody) -> dict[str, str]:
        """Show a build's folder (or the folder of all builds) in the file manager."""
        folder = builds_dir()
        if body.fit_test is not None:
            try:
                folder = fittest.out_folder(check_scale(body.fit_test))
            except ValueError as e:
                raise HTTPException(400, str(e)) from None
        elif body.display:
            from cxscale.outputs import display

            if body.display not in colors.HEX:
                raise HTTPException(400, "not a color CXscale knows")
            try:
                folder = display.out_folder(parse(body.clearance or ""), body.display)
            except ValueError as e:
                raise HTTPException(400, str(e)) from None
        elif body.set:
            try:
                store.get(body.set)
                folder = out_folder(body.set, check_scale(body.scale or 0), parse(body.clearance or ""))
            except store.UnknownSet:
                raise HTTPException(404, "no such set") from None
            except ValueError as e:
                raise HTTPException(400, str(e)) from None
            if body.plates:
                folder = folder / PLATES_FOLDER
            elif body.minifigures:
                folder = folder / MINIFIGURE_FOLDER
        if body.set and body.instructions:
            page = (folder / INSTRUCTIONS_FOLDER / INSTRUCTIONS_PAGE).resolve()
            if folder.resolve() not in page.parents or not page.is_file():
                raise HTTPException(404, "that build has no building instructions (build it first)")
            if not window.open_file(page):
                raise HTTPException(500, "couldn't open the instructions")
            return {"file": str(page)}
        if not folder.is_dir():
            raise HTTPException(404, "that build's folder isn't there (build it first)")
        if not window.open_folder(folder):
            raise HTTPException(500, "couldn't open the folder")
        return {"folder": str(folder)}

    @app.post("/api/open-in-bambu")
    def open_in_bambu(body: BambuBody) -> dict[str, str]:
        """Open one of a build's plate files in Bambu Studio. Only a file straight inside that build's plates
        folder, or its minifigures.3mf, named as the build names them: nothing else on the computer can be opened this way."""
        if not PLATE_FILE.match(body.file):
            raise HTTPException(400, "not one of the build's plate files")
        try:
            store.get(body.set)
            folder = out_folder(body.set, check_scale(body.scale), parse(body.clearance)).joinpath(
                *body.file.split("/")[:-1])
        except store.UnknownSet:
            raise HTTPException(404, "no such set") from None
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        path = (folder / Path(body.file).name).resolve()
        if path.parent != folder.resolve() or not path.is_file():
            raise HTTPException(404, "that plate file isn't there (build the set again)")
        if settings_mod.bambu_studio() is None:
            raise HTTPException(404, "Bambu Studio isn't where CXscale looks: set bambu_studio_path in settings.json")
        if not launch_bambu(path):
            raise HTTPException(500, "couldn't start Bambu Studio")
        return {"file": str(path)}

    @app.get("/api/part-mesh")
    def part_mesh(set: str, scale: float, clearance: str, file: str) -> Response:
        """One built part's shape, as binary STL, for the window's 3D view. Only a part file of that build, named
        as the build names it (``<color folder>/<file>.3mf``): nothing else on the computer can be read this way."""
        if not PART_FILE.match(file):
            raise HTTPException(400, "not one of the build's part files")
        try:
            store.get(set)
            out = out_folder(set, check_scale(scale), parse(clearance)).resolve()
        except store.UnknownSet:
            raise HTTPException(404, "no such set") from None
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        path = (out / file).resolve()
        if path.parent.parent != out or not path.is_file():
            raise HTTPException(404, "that part file isn't there (build the set again)")
        loaded = trimesh.load(path, force="mesh")
        if not isinstance(loaded, trimesh.Trimesh) or not len(loaded.faces):
            raise HTTPException(422, "that part file holds no shape to show")
        return Response(loaded.export(file_type="stl"), media_type="model/stl", headers={"Cache-Control": "no-store"})

    @app.post("/api/fit-test/open-in-bambu")
    def fit_test_in_bambu(body: ScaleBody) -> dict[str, str]:
        try:
            path = fittest.out_folder(check_scale(body.scale)) / fittest.PLATES_FILE
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        if not path.is_file():
            raise HTTPException(404, "that fit test isn't there: make it again")
        if settings_mod.bambu_studio() is None:
            raise HTTPException(404, "Bambu Studio isn't where CXscale looks: set bambu_studio_path in settings.json")
        if not launch_bambu(path):
            raise HTTPException(500, "couldn't start Bambu Studio")
        return {"file": str(path)}

    app.include_router(minifigure_api.routes(jobs, build_lock))
    app.include_router(progress_api.router)

    return app
