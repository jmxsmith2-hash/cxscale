"""The window's settings: the printer in use and the others, its clearances and fit tests, the plates'
settings, the phone alert, the stud emblem and filament on hand. (The build queue's routes are in server.py.)"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from cxscale.app.common import _bambu_model, _emblem_view, _printer_view
from cxscale.core import phone
from cxscale.core import settings as settings_mod
from cxscale.core.paths import builds_dir
from cxscale.core.scale import SCALES, check_scale, label
from cxscale.core.tolerance import parse
from cxscale.outputs import bambu, coupon, fittest
from cxscale.outputs.threemf import write_3mf
from cxscale.sets import colors

router = APIRouter()


class GapBody(BaseModel):
    gap_mm: float = Field(ge=settings_mod.PLATE_GAP_RANGE[0], le=settings_mod.PLATE_GAP_RANGE[1])


class ClothBody(BaseModel):
    mm: float = Field(ge=settings_mod.CLOTH_RANGE[0], le=settings_mod.CLOTH_RANGE[1])


class MergeBody(BaseModel):
    on: bool


class StepPlatesBody(BaseModel):
    mode: Literal["color", "step", "files"]    # by color; in step order, one file; a file for each step


class PhoneBody(BaseModel):
    url: str = ""                   # "": no alerts
    minutes: float | None = None
    test: bool = False              # send a test alert to it too


class EmblemBody(BaseModel):
    svg: str | None = None          # the SVG's text; None turns the emblem off
    filename: str = "emblem.svg"


class FilamentBody(BaseModel):
    color: str
    grams: float | None = Field(None, ge=0, le=1_000_000)       # None: stop counting this color


class PrinterBody(BaseModel):
    name: str
    bambu_model: str | None = None   # "" for none: the bed says which, else the P2S
    nozzle_mm: float | None = None
    bed_mm: tuple[float, float, float] | None = None
    ams_slots: int | None = Field(None, ge=1)
    spool_price: float | None = Field(None, ge=0)
    spool_g: float | None = Field(None, gt=0)
    currency: str | None = Field(None, max_length=4)


class PrinterClearanceBody(BaseModel):
    scale: float
    clearance: str | None = None      # None: forget the fit test's choice at this scale
    joint: str | None = None          # for this joint alone (core.tolerance.JOINTS)


class FitTestBody(BaseModel):
    scale: float
    clearances: list[str] | None = None
    joints: list[str] | None = None


class FitPickBody(BaseModel):
    scale: float
    number: int
    joint: str | None = None          # for this joint alone; None: for every joint


class PartFitBody(BaseModel):
    scale: float
    joint: str                        # a part of a brick (core.tolerance.JOINTS)
    mm: float | str | None = None     # mm a wall, or a preset's name; None: it takes what it gets by default again
    every: bool = False               # also every other scale where this part has no number of its own


class TechnicBody(BaseModel):
    scale: float
    clearance: str | None = None      # None: pins and axles take the studs' clearance again
    every: bool = False               # also every other scale that has no Technic number of its own


class PinHoldBody(BaseModel):
    scale: float
    grip: float | None = None         # mm a pin's lip stands proud of its hole; None: the default (0.12)


class CouponBody(BaseModel):
    scale: float
    clearance: str


@router.put("/api/settings/plate-gap")
def set_plate_gap(body: GapBody) -> dict[str, float]:
    """Keep the space between parts on a plate (mm) with the other settings."""
    with settings_mod.changing() as st:
        st.plate_gap_mm = body.gap_mm
    return {"plate_gap_mm": st.plate_gap_mm}


@router.put("/api/settings/cloth")
def set_cloth(body: ClothBody) -> dict[str, float]:
    """Keep how thick a cloth part (a cape) is made at least (mm; 0: as LDraw draws it)."""
    with settings_mod.changing() as st:
        st.cloth_min_mm = body.mm
    return {"cloth_min_mm": st.cloth_min_mm}


@router.put("/api/settings/plates-by-step")
def set_plates_by_step(body: MergeBody) -> dict[str, bool]:
    """Keep whether a set with building steps gets its plates in step order."""
    with settings_mod.changing() as st:
        st.plates_by_step = body.on
    return {"plates_by_step": st.plates_by_step}


@router.put("/api/settings/step-files")
def set_step_files(body: MergeBody) -> dict[str, bool]:
    """Keep whether plates by step give each step a 3MF of its own (as many plates as the step needs)."""
    with settings_mod.changing() as st:
        st.step_files = body.on
    return {"step_files": st.step_files}


@router.put("/api/settings/step-plates")
def set_step_plates(body: StepPlatesBody) -> dict[str, bool]:
    """How a set with building steps lays out its plates, both settings at once so they can't disagree:
    ``color`` (a plate per color), ``step`` (in step order, one file) or ``files`` (a file for each step)."""
    with settings_mod.changing() as st:
        st.plates_by_step = body.mode != "color"
        st.step_files = body.mode == "files"
    return {"plates_by_step": st.plates_by_step, "step_files": st.step_files}


@router.put("/api/settings/phone")
def set_phone(body: PhoneBody) -> dict[str, Any]:
    """The phone alert's ntfy address ("" for none) and the shortest build it is sent for; ``test`` sends one."""
    st = settings_mod.load()
    try:
        st.phone_alert_url = phone.check_url(body.url) if body.url.strip() else ""
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    if body.minutes is not None:
        if body.minutes < 0:
            raise HTTPException(400, "the minutes are 0 or more")
        st.phone_alert_minutes = body.minutes
    settings_mod.save(st)
    if body.test and st.phone_alert_url:
        try:
            phone.send(st.phone_alert_url, "CXscale", "A test: build alerts will come here.", "bell")
        except OSError as e:
            raise HTTPException(502, f"saved, but the test could not be sent: {e}") from None
    return {"printer": _printer_view(st)}


@router.put("/api/settings/draft")
def set_draft(body: MergeBody) -> dict[str, bool]:
    """Keep whether parts are built as drafts (quicker, a little less exact; their own caches and folders)."""
    with settings_mod.changing() as st:
        st.draft = body.on
    return {"draft": st.draft}


@router.put("/api/settings/merge-prints")
def set_merge_prints(body: MergeBody) -> dict[str, bool]:
    """Keep whether a print with more colors than the AMS holds is merged down to fit."""
    with settings_mod.changing() as st:
        st.merge_prints = body.on
    return {"merge_prints": st.merge_prints}


@router.put("/api/emblem")
def set_emblem(body: EmblemBody) -> dict[str, Any]:
    """Keep the SVG as ~/.cxscale/emblem.svg (after checking it can be engraved), or turn the emblem off."""
    st = settings_mod.load()
    if body.svg is None:
        st.emblem_svg = ""
    else:
        from cxscale.core.paths import home
        from cxscale.library import emblem

        dst = home() / "emblem.svg"
        tmp = home() / "emblem.new.svg"
        tmp.write_text(body.svg, encoding="utf-8", newline="")     # as sent: Windows would add CRs
        try:
            emblem.load_outline(tmp)
        except emblem.EmblemError as e:
            tmp.unlink(missing_ok=True)
            raise HTTPException(400, f"{body.filename}: {e}") from None
        tmp.replace(dst)
        st.emblem_svg = str(dst)
    settings_mod.save(st)
    return _emblem_view(st)


@router.put("/api/filament")
def set_filament(body: FilamentBody) -> dict[str, Any]:
    """What you have of a color (None: stop counting it)."""
    name = colors.normalize(body.color)
    if name == colors.UNKNOWN:
        raise HTTPException(400, f"{body.color!r} isn't a color CXscale knows")
    st = settings_mod.load()
    if body.grams is None:
        st.filament_on_hand.pop(name, None)
    else:
        st.filament_on_hand[name] = round(body.grams, 1)
    settings_mod.save(st)
    return {"filament_on_hand": dict(sorted(st.filament_on_hand.items()))}


@router.put("/api/printer")
def use_printer(body: PrinterBody) -> dict[str, Any]:
    """Switch to a printer (a new name starts as a copy of the one in use), and set its bed or AMS."""
    try:
        st = settings_mod.load()
        if body.name.strip() != st.printer:
            st = settings_mod.use_printer(body.name)
        if any(v is not None for v in (body.bambu_model, body.nozzle_mm, body.bed_mm, body.ams_slots,
                                       body.spool_price, body.spool_g, body.currency)):
            if body.bambu_model is not None:
                st.bambu_model = _bambu_model(body.bambu_model)
                if body.bed_mm is None and st.bambu_model:      # a new printer: its bed, unless one is given
                    st.bed_mm = bambu.models()[st.bambu_model]
            if body.nozzle_mm is not None:
                st.nozzle_mm = settings_mod.check_nozzle(body.nozzle_mm)
            if body.bed_mm is not None:
                st.bed_mm = settings_mod.check_bed(body.bed_mm)
            if body.ams_slots is not None:
                st.ams_slots = body.ams_slots
            if body.spool_price is not None:
                st.spool_price = body.spool_price
            if body.spool_g is not None:
                st.spool_g = body.spool_g
            if body.currency is not None:
                st.currency = body.currency.strip() or "$"
            settings_mod.save(st)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    return _printer_view(st)


@router.delete("/api/printers/{name}")
def remove_printer(name: str) -> dict[str, Any]:
    try:
        return _printer_view(settings_mod.remove_printer(name))
    except KeyError:
        raise HTTPException(404, "no such printer") from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


@router.put("/api/printer/clearance")
def printer_clearance(body: PrinterClearanceBody) -> dict[str, Any]:
    try:
        tol = parse(body.clearance) if body.clearance else None
        return _printer_view(settings_mod.set_clearance(check_scale(body.scale), tol, body.joint))
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


@router.get("/api/fit-test")
def last_fit_test(scale: float, joints: str = "", clearances: str = "") -> dict[str, Any]:
    """The fit test last made at ``scale``, and what one with these joints and clearances would take."""
    try:
        sc = check_scale(scale)
        steps = [parse(c) for c in clearances.split(",")] if clearances else None
        plan = fittest.plan(sc, steps, joints.split(",") if joints else None)
        r = fittest.last(sc)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    return {"fit_test": r.model_dump() if r else None, "plan": plan, "joints": list(fittest.ROWS),
            "default_joints": list(fittest.DEFAULT_ROWS),
            "ladder": [t.value for t in fittest.LADDER]}


@router.post("/api/fit-test")
def make_fit_test(body: FitTestBody) -> dict[str, Any]:
    """The joints at several clearances, numbered: no Blender and a few seconds, so not a job."""
    try:
        steps = [parse(c) for c in body.clearances] if body.clearances else None
        return fittest.make(check_scale(body.scale), steps, chosen=body.joints).model_dump()
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


@router.post("/api/fit-test/pick")
def pick_fit(body: FitPickBody) -> dict[str, Any]:
    try:
        if body.joint == fittest.HOLD:
            hold = fittest.pick_hold(body.scale, body.number)
        else:
            tol = fittest.pick(body.scale, body.number, body.joint)
    except LookupError as e:
        raise HTTPException(404, e.args[0]) from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    if body.joint == fittest.HOLD:
        return {"hold_mm": hold, "joint": body.joint, "printer": _printer_view(settings_mod.load())}
    return {"clearance": tol.value, "joint": body.joint, "printer": _printer_view(settings_mod.load())}


@router.put("/api/printer/technic-clearance")
def technic_clearance(body: TechnicBody) -> dict[str, Any]:
    """Technic pins and axles' clearance on the printer in use, apart from the studs': at ``scale``, and with
    ``every`` at each other scale that has none of its own yet."""
    try:
        scale = check_scale(body.scale)
        tol = parse(body.clearance) if body.clearance else None
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    scales = [scale]
    if body.every:
        have = settings_mod.load().joint_clearance_by_scale
        scales += [sc for sc in SCALES if sc != scale and not set(settings_mod.TECHNIC) & set(have.get(label(sc), {}))]
    st = settings_mod.set_technic(scales, tol)
    return {"printer": _printer_view(st)}


@router.put("/api/printer/part-fit")
def printer_part_fit(body: PartFitBody) -> dict[str, Any]:
    """One part of a brick's clearance on the printer in use, apart from the rest: at ``scale``, and with ``every``
    at each other scale where it has none of its own yet."""
    try:
        scale = check_scale(body.scale)
        scales = [scale]
        if body.every:
            have = settings_mod.load().joint_clearance_by_scale
            scales += [sc for sc in SCALES if sc != scale and body.joint not in have.get(label(sc), {})]
        st = settings_mod.set_fit(scales, body.joint, body.mm)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    return {"printer": _printer_view(st)}


@router.put("/api/printer/pin-hold")
def pin_hold(body: PinHoldBody) -> dict[str, Any]:
    """How hard Technic pins' lips grip (mm proud of the hole), for every scale; a fit test's number at ``scale``
    is forgotten, so the choice takes effect there too."""
    try:
        scale = check_scale(body.scale)
        settings_mod.set_pin_grip([scale], None, tested=True)
        st = settings_mod.set_pin_grip([], body.grip)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    return {"printer": _printer_view(st)}


@router.post("/api/coupon")
def make_coupon(body: CouponBody) -> dict[str, str]:
    try:
        scale, tol = check_scale(body.scale), parse(body.clearance)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    mesh = coupon.make(scale, tol.mm)
    path = builds_dir() / f"test-fit-{label(scale)}-{tol.value}.3mf"
    write_3mf(path, mesh, f"Test fit {label(scale)} {tol.value}", "unknown", "#9BA19D",
              {"Scale": label(scale), "Clearance": f"{tol.value} ({tol.mm:g} mm per wall)"})
    return {"file": str(path)}
