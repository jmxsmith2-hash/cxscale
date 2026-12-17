"""Rough print totals and the bed check. Estimates only: your slicer knows better."""

from __future__ import annotations

from cxscale.core.settings import Settings

# What another nozzle does to the estimate's numbers, which are a 0.4 mm nozzle's: (``shell_mm``, ``sparse_infill``,
# ``flow_mm3_per_s``, ``minutes_per_mm``) times these. Fitted to Bambu Studio 02.09 slicing a 2 x 4 brick, a 2 x 4
# plate and a round 1 x 1 at 1x, 2.5x and 5x on a P2S with each nozzle's own Standard process and Generic PLA
# (2026-11-28): wider lines make thicker walls and denser infill, put down more plastic a second, and the thicker
# layers mean fewer of them. A 0.2 mm nozzle takes about four times as long as a 0.4; a 0.8 about the same as a 0.4
# for a big part (more plastic, faster) and half for a small one.
NOZZLE_FACTORS: dict[float, tuple[float, float, float, float]] = {
    0.2: (0.92, 0.96, 0.18, 2.25),
    0.4: (1.0, 1.0, 1.0, 1.0),
    0.6: (1.26, 1.18, 1.16, 0.46),
    0.8: (1.6, 1.46, 1.3, 0.29),
}


def _nozzle(s: Settings) -> tuple[float, float, float, float]:
    return NOZZLE_FACTORS.get(round(float(s.nozzle_mm), 1), NOZZLE_FACTORS[0.4])


def fits_bed(dims_mm: list[float], bed_mm: tuple[float, float, float]) -> bool:
    """Does the part fit the bed in some orientation? (Largest side against the largest, and so on.)"""
    return all(d <= b + 1e-6 for d, b in zip(sorted(dims_mm), sorted(bed_mm), strict=True))


def printed_mm3(volume_mm3: float, s: Settings, area_mm2: float = 0.0) -> float:
    """The plastic a part takes when sliced. Its outside is printed solid to a fixed depth at every scale (walls,
    top and bottom skins: ``shell_mm``), and what is left inside at ``sparse_infill``. So a 1x part is nearly
    solid and a 10x one mostly infill, and filament grows more slowly than the cube of the scale. Without the
    part's surface (a part built before it was kept), ``infill_factor`` of its volume, as before."""
    if area_mm2 <= 0:
        return volume_mm3 * s.infill_factor
    k_shell, k_sparse, _, _ = _nozzle(s)
    shell = min(volume_mm3, area_mm2 * s.shell_mm * k_shell)
    return shell + (volume_mm3 - shell) * min(1.0, s.sparse_infill * k_sparse)


def filament_g(volume_mm3: float, s: Settings, area_mm2: float = 0.0) -> float:
    return printed_mm3(volume_mm3, s, area_mm2) / 1000.0 * s.filament_density_g_cm3


def minutes(volume_mm3: float, s: Settings, area_mm2: float = 0.0, height_mm: float = 0.0) -> float:
    """About how long a part takes to print, not counting the printer's start (``plate_minutes`` adds that): its
    plastic at ``flow_mm3_per_s``, and ``minutes_per_mm`` for each mm of its height as it stands on the plate (each
    layer has its moves and a least time to cool, which is most of a small part's time). Within about 15% of
    Bambu Studio on average, on bricks and plates from 1x to 5x. Another nozzle than 0.4 mm scales both
    (``NOZZLE_FACTORS``)."""
    _, _, k_flow, k_mm = _nozzle(s)
    return (printed_mm3(volume_mm3, s, area_mm2) / (s.flow_mm3_per_s * k_flow) / 60.0
            + s.minutes_per_mm * k_mm * max(0.0, height_mm))


def plate_minutes(parts_minutes: float, plates: int, s: Settings) -> float:
    """The parts' own minutes, and the printer's start before each of ``plates``."""
    return parts_minutes + s.plate_start_minutes * max(0, plates)


def cost(grams: float, s: Settings) -> float | None:
    """What ``grams`` of filament cost at the spool's price, or None when no price is given."""
    if s.spool_price <= 0:
        return None
    return round(grams * s.spool_price / s.spool_g, 2)


def money(grams: float, s: Settings) -> str:
    """" (about $3.20)" for the CLI's lines, or "" when no price is given."""
    c = cost(grams, s)
    return "" if c is None else f" (about {s.currency}{c:.2f})"
