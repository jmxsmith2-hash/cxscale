"""How much memory the computer has free, so a build doesn't start more Blenders than fit (``library.build``).

Windows asks the system (``GlobalMemoryStatusEx``); Linux reads ``/proc/meminfo`` and, in a container, its own
limit (cgroup); a Mac asks ``vm_stat``. None when it can't be told: then nothing is held back.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

GB = 1024 ** 3


def available_gb() -> float | None:
    """Memory free for new work now, in GB (what can be had without swapping), or None if unknown."""
    try:
        if sys.platform == "win32":
            return _windows()
        if sys.platform == "darwin":
            return _mac()
        return _linux()
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _windows() -> float | None:
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

    s = Status()
    s.dwLength = ctypes.sizeof(Status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)):  # type: ignore[attr-defined,unused-ignore]
        return None
    return s.ullAvailPhys / GB


def _linux() -> float | None:
    found = re.search(r"^MemAvailable:\s+(\d+) kB", Path("/proc/meminfo").read_text(), re.M)
    free = int(found.group(1)) * 1024 / GB if found else None
    room = _cgroup_room()
    if room is not None:
        free = room if free is None else min(free, room)
    return free


def _cgroup_room() -> float | None:
    """In a container with a memory limit: the limit less what is in use (cgroup v2, then v1)."""
    for limit, used in (("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory.current"),
                        ("/sys/fs/cgroup/memory/memory.limit_in_bytes", "/sys/fs/cgroup/memory/memory.usage_in_bytes")):
        try:
            most = Path(limit).read_text().strip()
            now = int(Path(used).read_text().strip())
        except (OSError, ValueError):
            continue
        if not most.isdigit() or int(most) >= 1 << 60:     # "max", or no limit to speak of
            return None
        return max(0, int(most) - now) / GB
    return None


def _mac() -> float | None:
    out = subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=5).stdout
    page = int(m.group(1)) if (m := re.search(r"page size of (\d+) bytes", out)) else os.sysconf("SC_PAGE_SIZE")  # type: ignore[attr-defined,unused-ignore]
    pages = sum(int(m.group(1)) for name in ("free", "inactive", "speculative")
                if (m := re.search(rf"Pages {name}:\s+(\d+)", out)))
    return pages * page / GB if pages else None
