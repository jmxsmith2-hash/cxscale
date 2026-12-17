"""What the commands share: printing a result as text or JSON, sizes, counts and money."""

from __future__ import annotations

import argparse
import json

from cxscale.core import settings as settings_mod


def _out(args: argparse.Namespace, data: object, text: str) -> None:
    print(json.dumps(data, indent=1) if getattr(args, "json", False) else text)


def _mb(n: int) -> str:
    return f"{n / 1e9:.2f} GB" if n >= 1e9 else f"{n / 1e6:.1f} MB"


def _n(count: int, word: str) -> str:
    """``1 part``, ``2 parts``."""
    return f"{count:,} {word}{'' if count == 1 else 's'}"


def _money(grams: float) -> str:
    from cxscale.outputs import estimate

    return estimate.money(grams, settings_mod.load())
