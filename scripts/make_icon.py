"""Draw the CXscale icon (a white CX on a brick-red tile with its darker side, three growing squares under it) and write
src/cxscale/app/static/cxscale.ico and docs/images/logo.png.

Needs only numpy. Run: python scripts/make_icon.py
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src" / "cxscale" / "app" / "static" / "cxscale.ico"
LOGO = ROOT / "docs" / "images" / "logo.png"
SIZES = (16, 24, 32, 48, 64, 128, 256)
BIG = 1536                                   # drawn once this big, then shrunk, so edges are smooth


def hexrgb(h: str) -> np.ndarray:
    return np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], float) / 255.0


def rrect(x, y, x0, y0, x1, y1, r):
    """Coverage 0..1 of a rounded rectangle (soft one-pixel edge)."""
    cx, cy, hw, hh = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
    qx, qy = np.abs(x - cx) - (hw - r), np.abs(y - cy) - (hh - r)
    d = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - r
    return np.clip(0.5 - d * BIG, 0, 1)


def paint(img, mask, color, alpha=1.0):
    m = (mask * alpha)[..., None]
    img[..., :3] = img[..., :3] * (1 - m) + np.asarray(color) * m
    img[..., 3:] = np.maximum(img[..., 3:], m)


def cover(d):
    """Coverage 0..1 from a signed distance (negative inside), with a soft one-pixel edge."""
    return np.clip(0.5 - d * BIG, 0, 1)


def capsule(x, y, x0, y0, x1, y1, w):
    """Signed distance to a stroke of width ``w`` from (x0, y0) to (x1, y1), round ends."""
    dx, dy = x1 - x0, y1 - y0
    t = np.clip(((x - x0) * dx + (y - y0) * dy) / (dx * dx + dy * dy), 0, 1)
    return np.hypot(x - x0 - t * dx, y - y0 - t * dy) - w / 2


def arc(x, y, cx, cy, r, w, gap):
    """Signed distance to a ring open on its right by ``gap`` radians either side, round ends."""
    ang = np.arctan2(y - cy, x - cx)
    ring = np.abs(np.hypot(x - cx, y - cy) - r) - w / 2
    ends = np.minimum(*(np.hypot(x - cx - r * np.cos(s * gap), y - cy - r * np.sin(s * gap)) - w / 2 for s in (1, -1)))
    return np.where(np.abs(ang) < gap, ends, ring)


def draw() -> np.ndarray:
    ys, xs = np.mgrid[0:BIG, 0:BIG]
    x, y = (xs + 0.5) / BIG, (ys + 0.5) / BIG
    img = np.zeros((BIG, BIG, 4))

    tile = rrect(x, y, 0.03, 0.03, 0.97, 0.97, 0.16)
    # brick red, with the brick's darker side along the bottom (the window's one accent)
    paint(img, tile, hexrgb("#C23B22"))
    paint(img, tile * (y > 0.66), hexrgb("#8C2614"))
    # a little light across the top of the tile
    paint(img, tile * np.clip(1 - (y - 0.03) / 0.3, 0, 1), hexrgb("#FFFFFF"), 0.1)

    w, cy = 0.095, 0.43

    def cx_mark(dy: float):
        """The C and the X as one signed distance, moved down by ``dy``."""
        yy = y - dy
        c = arc(x, yy, 0.33, cy, 0.165, w, 0.75)
        return np.minimum(c, np.minimum(capsule(x, yy, 0.58, cy - 0.15, 0.80, cy + 0.15, w),
                                        capsule(x, yy, 0.58, cy + 0.15, 0.80, cy - 0.15, w)))

    paint(img, cover(cx_mark(0.014)) * tile, hexrgb("#4A1208"), 0.4)   # a soft shadow just below
    paint(img, cover(cx_mark(0.0)), hexrgb("#FFFFFF"))

    # scale cue: three squares growing left to right, standing on one line
    base = 0.835
    for i, h in enumerate((0.07, 0.10, 0.13)):
        px = 0.27 + i * 0.165 + (0.13 - h) / 2
        paint(img, rrect(x, y, px, base - h, px + h, base, 0.022), hexrgb("#FFFFFF"), 0.85)
    return img


def shrink(img: np.ndarray, size: int) -> np.ndarray:
    k = BIG // size
    a = img[..., 3:]
    rgb = (img[..., :3] * a).reshape(size, k, size, k, 3).mean((1, 3))
    al = a.reshape(size, k, size, k, 1).mean((1, 3))
    rgb = np.where(al > 0, rgb / np.maximum(al, 1e-6), 0)
    return np.clip(np.concatenate([rgb, al], axis=2) * 255 + 0.5, 0, 255).astype(np.uint8)


def png(px: np.ndarray) -> bytes:
    h, w = px.shape[:2]
    raw = b"".join(b"\x00" + px[r].tobytes() for r in range(h))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def main() -> None:
    img = draw()
    pngs = [png(shrink(img, s)) for s in SIZES]
    head = struct.pack("<HHH", 0, 1, len(pngs))
    offset = 6 + 16 * len(pngs)
    entries = b""
    for s, data in zip(SIZES, pngs, strict=True):
        entries += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    OUT.write_bytes(head + entries + b"".join(pngs))
    LOGO.write_bytes(pngs[SIZES.index(256)])

    print(f"wrote {OUT} ({OUT.stat().st_size} bytes) and {LOGO}")


if __name__ == "__main__":
    main()
