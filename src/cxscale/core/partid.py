"""What a part number looks like: kept apart from the build so the commands and the sets load without trimesh."""

from __future__ import annotations

import re

PID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,30}$")


def valid_pid(pid: str) -> bool:
    return bool(PID.match(pid))
