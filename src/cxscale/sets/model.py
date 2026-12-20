"""A set: the parts it needs (with a count and a color each), and the clearance you chose for it."""

from __future__ import annotations

import re
from collections.abc import Callable

from pydantic import BaseModel, Field, field_validator, model_validator

from cxscale.core.partid import valid_pid
from cxscale.core.scale import SCALES, label
from cxscale.core.tolerance import Fits, Tolerance, check_joint, merged, resolve, upgraded
from cxscale.sets import colors

# Also a file and folder name on every system: not ending in '.' (Windows drops it, so "abc." would share abc's
# builds) and not a name Windows keeps for a device (a "nul" folder can't hold files).
SET_ID_RULE = ("a set id is letters, digits, '.', '_' or '-', not ending in '.', and not a name Windows "
               "keeps for a device (con, prn, aux, nul, com1 to com9, lpt1 to lpt9)")
SET_ID = re.compile(r"^(?!(?i:con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\.|$))[A-Za-z0-9][A-Za-z0-9_.-]{0,40}(?<!\.)$")

_LINKED = re.compile(r"(?<![\d.])(\d{3,7}-\d{1,3})(?![\d.])")      # 42115-1 in a Rebrickable or BrickLink link
_LINK_END = re.compile(r"-(\d{3,7})/?(?:[?#].*)?$")                   # lego.com/en-us/product/lamborghini-sian-fkp-37-42115


def number_in(text: str) -> str:
    """A set number as typed, or the one in a pasted link (rebrickable.com/sets/42115-1/..., BrickLink's
    catalogitem.page?S=10019-1, a lego.com product page ending -42115); anything else as typed."""
    t = (text or "").strip()
    if not any(c in t for c in "/?="):
        return t
    m = _LINKED.search(t) or _LINK_END.search(t)
    return m.group(1) if m else t
FIGURE_STEP = "Minifigure"     # a model file's step of only minifigure pieces: "Minifigure 1" (``step_labels``)
MAX_QTY = 1_000_000         # pieces of one part in one color (a big mosaic has a few thousand)


class SetPart(BaseModel):
    id: str
    qty: int = Field(1, ge=1, le=MAX_QTY)
    color: str = colors.UNKNOWN

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not valid_pid(v):
            raise ValueError(f"{v!r} is not a valid part id")
        return v

    @field_validator("color")
    @classmethod
    def _color(cls, v: str) -> str:
        return colors.normalize(v)


class StepPiece(BaseModel):
    """One piece placed in a model step: the part, its color as the set uses it, and where it sits in the model."""
    id: str
    color: str = colors.UNKNOWN
    matrix: list[float] = Field(min_length=16, max_length=16)       # 4x4, row by row, LDraw units, translation last in each of the first three rows

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not valid_pid(v):
            raise ValueError(f"{v!r} is not a valid part id")
        return v

    @field_validator("color")
    @classmethod
    def _color(cls, v: str) -> str:
        return colors.normalize(v)


class Step(BaseModel):
    """The pieces a model adds in one building step."""
    pieces: list[StepPiece]


class BookletStep(BaseModel):
    """The pieces one step of a printed instruction booklet adds, with no positions: read from LEGO's PDF
    (``sets/booklet.py``) or a step list (``importers.steps_from_csv``). ``number`` is the booklet's own ("12"),
    ``book`` its booklet (1 for the first) and ``page`` its page there; ``bag`` the numbered bag it opens, if any."""
    number: str
    parts: list[SetPart] = []
    book: int = Field(1, ge=1)
    page: int = Field(0, ge=0)          # 0: not known
    bag: int | None = None

    def label(self, books: int = 1) -> str:
        """"12", or "book 2 step 12" when the set has several booklets."""
        return f"book {self.book} step {self.number}" if books > 1 else self.number


class MissingPart(BaseModel):
    """A part this set needs that LDraw does not have: listed in the report and skipped."""
    id: str
    name: str = ""
    note: str = ""


class SetDef(BaseModel):
    id: str
    name: str
    notes: str = ""
    parts: list[SetPart]
    missing: list[MissingPart] = []
    tolerance: Tolerance = Tolerance.NORMAL                  # for every scale without its own
    tolerance_by_scale: dict[str, Tolerance] = {}            # "3.5x": "loose"
    # parts of a brick with a clearance of their own, in mm a wall (core.tolerance.JOINTS): for every scale, and for
    # one; either comes before the printer's number for that part
    fits: Fits = {}                                          # {"tubes": 0.15}
    fits_by_scale: dict[str, Fits] = {}                      # {"3.24x": {"walls": 0.1}}
    steps: list[Step] = []          # the building steps of a model file (.ldr, .mpd, .io); none for any other import
    # where each piece goes, from a model file put with a set that has no steps of its own (a parts list), or from
    # the set's own model file when it has no STEP lines: for the 3D model, and for its stickers (``stickers.stick``),
    # printed on the pieces they're stuck to
    placed: list[Step] = []
    placed_own: bool = False        # ``placed`` is the set's own model file's (one with no STEP lines), not put with it
    # the steps of the set's printed instructions, with no positions (a set with no model file): plates by step
    # follow these when ``steps`` is empty
    booklet: list[BookletStep] = []
    # parts printed plain, in their own color: their printed pattern is left off (it can cost hours of filament
    # changes: ``BuiltPart.print_hours``)
    plain: list[str] = []
    # plates in any color: every piece printed in whatever filament is loaded, packed by size alone onto as few
    # plates as they fill (a build to use up old spools); prints left off. The 3D model and instructions keep the
    # set's own colors. (``run.build_set``)
    any_color: bool = False

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not SET_ID.match(v):
            raise ValueError(SET_ID_RULE)
        return v

    @field_validator("tolerance_by_scale")
    @classmethod
    def _scales(cls, v: dict[str, Tolerance]) -> dict[str, Tolerance]:
        valid = {label(s) for s in SCALES}
        bad = [k for k in v if k not in valid]
        if bad:
            raise ValueError(f"not scales (1x to 10x in steps of 0.5, or 3.24x): {', '.join(bad)}")
        return v

    @field_validator("fits", mode="before")
    @classmethod
    def _fits(cls, v: dict) -> Fits:
        for j in v:
            check_joint(j)
        return upgraded(v)

    @field_validator("fits_by_scale", mode="before")
    @classmethod
    def _fits_by_scale(cls, v: dict) -> dict[str, Fits]:
        cls._scales(v)
        return {k: cls._fits(each) for k, each in v.items() if each}

    @model_validator(mode="before")
    @classmethod
    def _old_names(cls, data: object) -> object:
        """A set saved before CXscale spelled its names the American way says ``any_colour``."""
        if isinstance(data, dict) and "any_colour" in data:
            data = dict(data)
            data.setdefault("any_color", data.pop("any_colour"))
        return data

    @model_validator(mode="after")
    def _merge_duplicates(self) -> SetDef:
        merged: dict[tuple[str, str], SetPart] = {}
        for p in self.parts:
            key = (p.id, p.color)
            if key in merged:
                qty = merged[key].qty + p.qty
                if qty > MAX_QTY:
                    raise ValueError(f"{qty:,} of part {p.id} in {p.color}: more than {MAX_QTY:,}")
                merged[key] = merged[key].model_copy(update={"qty": qty})
            else:
                merged[key] = p
        self.parts = list(merged.values())
        return self

    def tolerance_for(self, scale: float, printer: dict[str, Tolerance] | None = None) -> Tolerance:
        """This set's clearance at ``scale``; ``printer`` is the printer's fit-tested choice per scale."""
        return resolve(self.tolerance, self.tolerance_by_scale, scale, printer)

    def fits_for(self, scale: float, printer: Fits | None = None) -> Fits:
        """Each part's clearance at ``scale`` that isn't what it gets by default: this set's for that scale, else its
        own for every scale, else the printer's (``printer``)."""
        return merged(printer, self.fits, self.fits_by_scale.get(label(scale)))

    def part_ids(self) -> list[str]:
        return list(dict.fromkeys(p.id for p in self.parts))

    def step_pieces(self) -> list[list[tuple[str, str]]]:
        """The (part id, color) of each piece each building step adds, one entry per copy: the model file's
        steps when it has them, else the booklet's."""
        if self.steps:
            return [[(p.id, p.color) for p in st.pieces] for st in self.steps]
        return [[(p.id, p.color) for p in st.parts for _ in range(p.qty)] for st in self.booklet]

    def step_labels(self, figure: Callable[[str], bool] | None = None) -> list[str]:
        """What each building step is called: "1", "2" ... for a model file's, the booklet's own numbers else. With
        ``figure`` (is this part id a minifigure's?), a model file's step of only minifigure pieces is
        "Minifigure 1", "Minifigure 2" ... and the other steps count from 1 without them, as a booklet does."""
        if self.steps:
            out, n, k = [], 0, 0
            for st in self.steps:
                if figure is not None and st.pieces and all(figure(p.id) for p in st.pieces):
                    k += 1
                    out.append(f"{FIGURE_STEP} {k}")
                else:
                    n += 1
                    out.append(str(n))
            return out
        books = len({st.book for st in self.booklet})
        return [st.label(books) for st in self.booklet]

    def step_stems(self, figure: Callable[[str], bool] | None = None) -> list[str]:
        """Each building step's file name, no extension: "step-001" ..., "minifigure-1" for a model file's
        minifigure step (``step_labels``). A booklet's steps go by their place in it (its numbers may repeat)."""
        if not self.steps:
            return [f"step-{n:03d}" for n in range(1, len(self.booklet) + 1)]
        return [f"minifigure-{lab.split()[-1]}" if lab.startswith(FIGURE_STEP) else f"step-{int(lab):03d}"
                for lab in self.step_labels(figure)]
