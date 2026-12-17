"""A print taken from a photo: the four corners you click, and every pixel snapped to one of your filaments.

You photograph the part (or use a picture of it) and click the four corners of its printed area: top left, top
right, bottom right, bottom left, as you look at it. Those four points fix where every point of the part's face
is in the photo (a homography: exact for a flat face seen in perspective, and close for a head, whose curve is
gentle across the front). So nothing is warped or resampled ahead of time: when a face of the 3D part asks what
colour it is, the point is looked up in the photo itself, at the photo's full resolution.

The colours are snapped to the filaments you have, by how alike they look (CIE Lab), since a print can only
be made from those. Specks thinner than the nozzle draws are then voted away by their neighbours, so the
painted part has no flecks the printer would smear.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter, ImageOps
from scipy import ndimage

Point = tuple[float, float]
MARGIN_PX = 4              # kept round the clicked corners when the photo is cropped to them
OUTSIDE = -1               # a point outside the clicked area or the photo
MIN_SHARE = 0.005          # a colour covering less of a print than this is left out of the suggestions


def load(path: Path | str) -> np.ndarray:
    """A photo as an (H, W, 3) array of 0-255, turned the way the camera held it."""
    with Image.open(path) as im:
        return np.asarray(ImageOps.exif_transpose(im).convert("RGB"))


def hex_rgb(hex_colour: str) -> tuple[int, int, int]:
    h = hex_colour.strip().lstrip("#")
    if len(h) != 6:
        raise ValueError(f"not a #RRGGBB colour: {hex_colour!r}")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def rgb_hex(rgb: Sequence[float]) -> str:
    return "#" + "".join(f"{int(round(min(255, max(0, c)))):02X}" for c in rgb)


def lab(rgb: np.ndarray) -> np.ndarray:
    """sRGB 0-255 (..., 3) to CIE Lab (D65)."""
    c = np.asarray(rgb, dtype=np.float64) / 255.0
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    xyz = c @ np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]]).T
    xyz /= np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], axis=-1)


def homography(src: Sequence[Point], dst: Sequence[Point]) -> np.ndarray:
    """The 3x3 projective map taking the four ``src`` points to the four ``dst`` points."""
    a, b = [], []
    for (x, y), (u, v) in zip(src, dst, strict=True):
        a.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        a.append([0, 0, 0, x, y, 1, -v * x, -v * y])
        b += [u, v]
    try:
        h = np.linalg.solve(np.array(a, dtype=np.float64), np.array(b, dtype=np.float64))
    except np.linalg.LinAlgError as e:
        raise ValueError("the four corners must be four different points, no three in a line") from e
    return np.append(h, 1.0).reshape(3, 3)


def apply(h: np.ndarray, pts: np.ndarray) -> np.ndarray:
    """Points (N, 2) through a homography."""
    p = np.asarray(pts, dtype=np.float64)
    q = np.c_[p, np.ones(len(p))] @ h.T
    w = q[:, 2:3]
    w = np.where(np.abs(w) < 1e-12, 1e-12, w)
    return q[:, :2] / w


def inside_quad(quad: np.ndarray, pts: np.ndarray) -> np.ndarray:
    """Is each point inside the convex quad (corners in order, either way round)?"""
    q = np.asarray(quad, dtype=np.float64)
    signs = []
    for i in range(4):
        a, b = q[i], q[(i + 1) % 4]
        signs.append((b[0] - a[0]) * (pts[:, 1] - a[1]) - (b[1] - a[1]) * (pts[:, 0] - a[0]))
    s = np.stack(signs, axis=1)
    return np.asarray((s >= -1e-9).all(axis=1) | (s <= 1e-9).all(axis=1), dtype=bool)


def snap(pixels: np.ndarray, palette: Sequence[str]) -> np.ndarray:
    """The palette index nearest each pixel (H, W, 3), by how alike they look. Each distinct colour (to 2 bits
    less than a camera's 8, far finer than any two filaments differ) is worked out once."""
    pal = lab(np.array([hex_rgb(c) for c in palette], dtype=np.float64))
    q = (np.asarray(pixels, dtype=np.int64).reshape(-1, 3) >> 2)
    keys, inverse = np.unique(q[:, 0] * 4096 + q[:, 1] * 64 + q[:, 2], return_inverse=True)
    rgb = np.stack([keys // 4096, (keys // 64) % 64, keys % 64], axis=1) * 4 + 2
    d = ((lab(rgb)[:, None, :] - pal[None, :, :]) ** 2).sum(axis=2)
    return d.argmin(axis=1)[inverse.ravel()].reshape(pixels.shape[:2])


def px_per_ldu(corners_px: Sequence[Point] | np.ndarray, quad: Sequence[Point] | np.ndarray) -> float:
    """How many photo pixels one LDU of the face spans, on average along the clicked edges."""
    c = np.asarray(corners_px, dtype=np.float64)
    q = np.asarray(quad, dtype=np.float64)
    edges_px = np.linalg.norm(c - np.roll(c, -1, axis=0), axis=1)
    edges_ldu = np.linalg.norm(q - np.roll(q, -1, axis=0), axis=1)
    return float((edges_px / edges_ldu).mean())


def majority(labels: np.ndarray, size: int, keep: np.ndarray | None = None) -> np.ndarray:
    """Each pixel takes the label most of a ``size`` x ``size`` square round it has: lines and dots much thinner
    than the square go. Pixels where ``keep`` is False don't vote."""
    if size <= 1:
        return labels
    n = int(labels.max()) + 1
    votes = np.stack([ndimage.uniform_filter(((labels == k) & (keep if keep is not None else True)).astype(np.float32),
                                             size=size, mode="nearest") for k in range(n)])
    return votes.argmax(axis=0)


class PhotoPrint:
    """A print as clicked on a photo, ready to answer "what colour is here" for points on the part's face.

    ``view`` points are in the part's own face plane, in LDU (see ``body.Region``); ``quad`` is where the four
    clicked corners are in that plane. The answer is an index into ``palette``, or ``OUTSIDE``.
    """

    def __init__(self, photo: np.ndarray, corners_px: Sequence[Point], quad: Sequence[Point], palette: Sequence[str],
                 px_per_feature: float = 0.0):
        if len(corners_px) != 4 or len(quad) != 4:
            raise ValueError("a print needs exactly four corners")
        self.palette = list(palette)
        self.quad = np.asarray(quad, dtype=np.float64)
        corners = np.asarray(corners_px, dtype=np.float64)
        self.to_px = homography([(float(x), float(y)) for x, y in self.quad], [(float(x), float(y)) for x, y in corners])       # face plane (LDU) -> photo pixel
        h, w = photo.shape[:2]
        x0 = int(max(0, np.floor(np.min(corners[:, 0])) - MARGIN_PX))
        y0 = int(max(0, np.floor(np.min(corners[:, 1])) - MARGIN_PX))
        x1 = int(min(w, np.ceil(np.max(corners[:, 0])) + MARGIN_PX + 1))
        y1 = int(min(h, np.ceil(np.max(corners[:, 1])) + MARGIN_PX + 1))
        if x1 - x0 < 2 or y1 - y0 < 2:
            raise ValueError("the corners are outside the photo")
        self.origin = np.array([x0, y0], dtype=np.float64)
        crop = np.ascontiguousarray(photo[y0:y1, x0:x1])
        yy, xx = np.mgrid[y0:y1, x0:x1]
        pix = np.c_[xx.ravel() + 0.5, yy.ravel() + 0.5]
        inside = inside_quad(corners, pix).reshape(crop.shape[:2])
        if inside.any() and not inside.all():
            # outside the corners takes the nearest colour inside, so the background can't bleed in along the
            # edges when the noise is filtered (a grey table snaps to black, and would leave a dark rim)
            _, (iy, ix) = ndimage.distance_transform_edt(~inside, return_indices=True)
            crop = crop[iy, ix]
        crop = np.asarray(Image.fromarray(crop).filter(ImageFilter.MedianFilter(3)))   # camera noise, JPEG blocks
        labels = snap(crop, self.palette)
        self.labels = majority(labels, int(round(px_per_feature)), inside)
        self.labels[~inside] = OUTSIDE

    @property
    def px_per_ldu(self) -> float:
        """How many photo pixels one LDU of the face spans, on average over the clicked edges."""
        return px_per_ldu(apply(self.to_px, self.quad), self.quad)

    def at(self, view: np.ndarray) -> np.ndarray:
        """The palette index at each face point (N, 2) in LDU, or ``OUTSIDE``."""
        v = np.asarray(view, dtype=np.float64).reshape(-1, 2)
        out = np.full(len(v), OUTSIDE, dtype=np.int64)
        ok = inside_quad(self.quad, v)
        if not ok.any():
            return out
        px = apply(self.to_px, v[ok]) - self.origin
        col, row = np.floor(px[:, 0]).astype(np.int64), np.floor(px[:, 1]).astype(np.int64)
        h, w = self.labels.shape
        good = (col >= 0) & (col < w) & (row >= 0) & (row < h)
        got = np.full(len(px), OUTSIDE, dtype=np.int64)
        got[good] = self.labels[row[good], col[good]]
        out[np.flatnonzero(ok)] = got
        return out

    def flat(self, px_per_ldu: float = 16.0) -> Image.Image:
        """The print laid flat (as on the part, face on) in its snapped colours: what will be painted.
        Outside the clicked area is transparent."""
        lo, hi = self.quad.min(axis=0), self.quad.max(axis=0)
        w = max(1, int(np.ceil((hi[0] - lo[0]) * px_per_ldu)))
        h = max(1, int(np.ceil((hi[1] - lo[1]) * px_per_ldu)))
        yy, xx = np.mgrid[0:h, 0:w]
        view = np.c_[lo[0] + (xx.ravel() + 0.5) / px_per_ldu, lo[1] + (yy.ravel() + 0.5) / px_per_ldu]
        idx = self.at(view)
        pal = np.array([[*hex_rgb(c), 255] for c in self.palette] + [[0, 0, 0, 0]], dtype=np.uint8)
        return Image.fromarray(pal[idx].reshape(h, w, 4), "RGBA")

    def used(self) -> set[int]:
        """The palette indexes the print uses."""
        return {int(i) for i in np.unique(self.labels) if i != OUTSIDE}


def suggest(photo: np.ndarray, corners_px: Sequence[Point], k: int = 6) -> list[tuple[str, float]]:
    """The main colours inside the clicked area, most common first, with the share of the area each covers:
    what filaments the print wants. (k-means on Lab, a few rounds.)"""
    corners = np.asarray(corners_px, dtype=np.float64)
    x0, y0 = np.floor(corners.min(axis=0)).astype(int).clip(0)
    x1, y1 = np.ceil(corners.max(axis=0)).astype(int) + 1
    crop = photo[y0:y1, x0:x1]
    yy, xx = np.mgrid[y0:y0 + crop.shape[0], x0:x0 + crop.shape[1]]
    inside = inside_quad(corners, np.c_[xx.ravel() + 0.5, yy.ravel() + 0.5])
    px = crop.reshape(-1, 3)[inside].astype(np.float64)
    if not len(px):
        return []
    rng = np.random.default_rng(0)
    sample = px[rng.choice(len(px), size=min(len(px), 20000), replace=False)]
    pts = lab(sample)
    k = max(1, min(k, len(pts)))
    # seeded farthest first, so a small patch of a colour unlike the rest (a yellow dot on a red torso) gets a
    # centre of its own instead of being outvoted by shades of the big colours
    seeds = [pts[np.argmin(((pts - np.median(pts, axis=0)) ** 2).sum(axis=1))]]
    gap = ((pts - seeds[0]) ** 2).sum(axis=1)
    for _ in range(k - 1):
        seeds.append(pts[int(gap.argmax())])
        gap = np.minimum(gap, ((pts - seeds[-1]) ** 2).sum(axis=1))
    centres = np.array(seeds)
    for _ in range(12):
        near = ((pts[:, None] - centres[None]) ** 2).sum(axis=2).argmin(axis=1)
        for j in range(k):
            if (near == j).any():
                centres[j] = pts[near == j].mean(axis=0)
    near = ((pts[:, None] - centres[None]) ** 2).sum(axis=2).argmin(axis=1)
    out = []
    for j in range(k):
        mine = near == j
        if mine.mean() >= MIN_SHARE:
            out.append((rgb_hex(np.median(sample[mine], axis=0).tolist()), float(mine.mean())))
    return sorted(out, key=lambda c: -c[1])
