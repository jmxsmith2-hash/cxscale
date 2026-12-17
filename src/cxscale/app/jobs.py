"""What the window's server and its route modules share."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from cxscale.core.eta import BuildClock

STATIC = Path(__file__).parent / "static"


class Job:
    def __init__(self) -> None:
        self.state = "running"          # running | done | failed | paused
        self.done = 0
        self.total = 0
        self.message = "starting"
        self.result: dict[str, Any] | None = None
        self.error: str | None = None
        self.waiting = False            # a build on the queue, not started yet
        self.about: dict[str, Any] = {}     # a build: its set, name, scale and clearance, for the queue
        self.clock: BuildClock | None = None    # a set's build, once it has started: how long it has left
        self.stop = threading.Event()   # a build asked to pause: it stops at its next safe point

    def view(self) -> dict[str, Any]:
        v = {"state": self.state, "done": self.done, "total": self.total, "message": self.message,
             "result": self.result, "error": self.error, "waiting": self.waiting}
        if self.clock is not None and self.state == "running":
            left = self.clock.left()
            v.update({"elapsed_s": round(self.clock.elapsed(), 1),
                      "left_s": None if left is None else round(left),
                      "blender_left": self.clock.blender,
                      "blender_again": self.clock.again if self.clock.blender else 0})
        return v
