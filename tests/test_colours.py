"""The window's colours meet WCAG 2.2 AA contrast, in light and dark (app/static/app.css's tokens).

Text needs 4.5:1 against what it sits on (1.4.3); the edges of controls and colours that carry a meaning, such as a
clearance's chip, need 3:1 (1.4.11). Each pair below is one the stylesheet uses."""

import math
import re
from pathlib import Path

import pytest

STATIC = Path(__file__).parents[1] / "src" / "cxscale" / "app" / "static"
CSS = STATIC / "app.css"

# (foreground, background) text pairs: 4.5:1
TEXT = [
    *[(fg, bg) for fg in ("ink", "ink-2", "muted") for bg in ("bg", "rail", "panel", "panel-2", "sunk")],
    *[(fg, bg) for fg in ("accent", "bad", "warn", "ok") for bg in ("bg", "panel", "panel-2")],
    ("bad", "bad-soft"), ("warn", "warn-soft"), ("ok", "ok-soft"), ("ink", "brick-soft"), ("#1C1915", "tape"), ("tape", "plate"), ("tape", "plate-2"),
    ("brick-ink", "brick"), ("brick-ink", "brick-deep"), ("accent-ink", "accent"),
    ("plate-ink", "plate"), ("plate-ink", "plate-2"), ("plate-muted", "plate"), ("plate-muted", "plate-2"),
    ("side-ink", "side"), ("side-ink", "side-2"), ("side-muted", "side"), ("side-muted", "side-2"),
    ("head-ink", "head"), ("panel", "ink"), ("panel", "bad"), ("panel", "warn"), ("panel", "ok"),   # icons' marks
    *[(f"on-{c}", c) for c in ("firm", "press", "zero", "snug", "tight", "easy", "normal", "loose")],
]
# colours that mean something, and the edges of fields, switches and choices (--control; buttons carry their own
# label, and --line-strong only divides panels), against the surfaces they sit on: 3:1
SHAPES = [
    *[(c, bg) for c in ("firm", "press", "zero", "snug", "tight", "easy", "normal", "loose")
      for bg in ("panel", "panel-2")],
    ("brick", "panel"), ("brick", "bg"), ("control", "panel"), ("control", "panel-2"), ("control", "bg"),
]


def _tokens() -> dict[str, dict[str, str]]:
    css = CSS.read_text(encoding="utf-8")
    light = css[css.index(":root {"):css.index("@media (prefers-color-scheme: dark)")]
    dark = css[css.index("@media (prefers-color-scheme: dark)"):]
    dark = dark[:dark.index("\n}\n")]

    def read(block: str) -> dict[str, str]:
        return {m[1]: m[2].strip() for m in re.finditer(r"--([\w-]+):\s*([^;]+);", block)}

    lt = read(light)
    return {"light": lt, "dark": {**lt, **read(dark)}}       # dark keeps what it doesn't change


def _srgb(value: str) -> tuple[float, float, float]:
    """A token's colour as linear sRGB (0..1): #rgb, #rrggbb or oklch(L C H)."""
    v = value.strip()
    if v.startswith("#"):
        h = v[1:]
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        rgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb)  # type: ignore[return-value]
    m = re.fullmatch(r"oklch\(\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*\)", v)
    assert m, f"can't read colour {value!r}"
    L, C, H = (float(x) for x in m.groups())
    a, b = C * math.cos(math.radians(H)), C * math.sin(math.radians(H))
    l_ = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m_ = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s_ = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    r = 4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_
    g = -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_
    bl = -0.0041960863 * l_ - 0.7034186147 * m_ + 1.7076147010 * s_
    return tuple(min(1.0, max(0.0, c)) for c in (r, g, bl))  # type: ignore[return-value]


def _resolve(tokens: dict[str, str], name: str) -> str:
    if name.startswith("#"):                             # a literal colour, e.g. the dark type always used on tape
        return name
    v = tokens[name]
    while v.startswith("var("):
        v = tokens[v[4:-1].strip().lstrip("-")]
    return v


def contrast(fg: str, bg: str) -> float:
    def lum(c: str) -> float:
        r, g, b = _srgb(c)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    hi, lo = sorted((lum(fg), lum(bg)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_the_contrast_formula_matches_wcags_own_examples():
    assert contrast("#000000", "#FFFFFF") == pytest.approx(21.0)
    assert contrast("#767676", "#FFFFFF") == pytest.approx(4.54, abs=0.01)      # the classic just-passing grey
    assert contrast("oklch(1 0 0)", "#000000") == pytest.approx(21.0, abs=0.01)


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize(("fg", "bg"), TEXT)
def test_text_has_aa_contrast(scheme, fg, bg):
    t = _tokens()[scheme]
    ratio = contrast(_resolve(t, fg), _resolve(t, bg))
    assert ratio >= 4.5, f"{scheme}: --{fg} on --{bg} is {ratio:.2f}:1"


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize(("fg", "bg"), SHAPES)
def test_meanings_and_edges_have_3_to_1(scheme, fg, bg):
    t = _tokens()[scheme]
    ratio = contrast(_resolve(t, fg), _resolve(t, bg))
    assert ratio >= 3.0, f"{scheme}: --{fg} against --{bg} is {ratio:.2f}:1"


def test_every_set_mark_colour_takes_white_letters():
    js = (STATIC / "js" / "base.js").read_text(encoding="utf-8")
    swatches = re.findall(r"#[0-9A-Fa-f]{6}", js[js.index("const SWATCHES"):].split(chr(10), 1)[0])
    assert len(swatches) >= 8
    for s in swatches:
        assert contrast("#FFFFFF", s) >= 4.5, f"white on the set mark {s} is {contrast('#FFFFFF', s):.2f}:1"
