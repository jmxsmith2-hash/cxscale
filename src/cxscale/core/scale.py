"""Scales: 1x to 10x in steps of 0.5, plus the extra 3.24x (a real brick is 0.4 mm per LDraw unit)."""

from __future__ import annotations

MM_PER_LDU_REAL = 0.4
MIN_SCALE = 1.0
MAX_SCALE = 10.0
STEP = 0.5
EXTRA_SCALES: list[float] = [3.24]       # scales outside the 0.5 steps
SCALES: list[float] = sorted({MIN_SCALE + STEP * i for i in range(int((MAX_SCALE - MIN_SCALE) / STEP) + 1)} | set(EXTRA_SCALES))


def check_scale(value: float) -> float:
    """The scale as a float, or ValueError when it is not one of 1, 1.5, ... 10 or 3.24."""
    try:
        s = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"scale must be a number, not {value!r}") from None
    if s not in SCALES:
        raise ValueError(f"scale must be 1 to 10 in steps of 0.5, or 3.24, not {s:g}")
    return s


def mm_per_ldu(scale: float) -> float:
    return MM_PER_LDU_REAL * check_scale(scale)


def label(scale: float) -> str:
    """``2x``, ``3.5x``: for names and the window."""
    return f"{check_scale(scale):g}x"
