"""Myotube width (test, off by default: Settings › Display).

A measurement in Review.widths is {"x0", "y0", "x1", "y1", "auto"} in image px: a line across
the myotube at a place without a nucleus. Drawn by hand, or found from one click (`edges`):
the local direction of the tube from the structure tensor, then the intensity profile across
it, edge = half way down from the tube to the dip beside it (FWHM-style)."""

from __future__ import annotations

import math

import numpy as np


def length_px(m: dict) -> float:
    return math.hypot(m["x1"] - m["x0"], m["y1"] - m["y0"])


def label(m: dict, um_per_px: float) -> str:
    n = length_px(m)
    return f"{n * um_per_px:.1f} µm" if um_per_px > 0 else f"{n:.0f} px"


def _grey(img: np.ndarray) -> np.ndarray:
    # max over the colour channels: right for a single-colour fluorescence image, fine for RGB
    return img[..., :3].max(axis=2).astype(np.float32) if img.ndim == 3 else img.astype(np.float32)


def direction(img: np.ndarray, x: float, y: float, r: int = 40) -> float:
    """Angle (radians) across the tube at x, y: the dominant gradient direction around the point."""
    from scipy import ndimage as ndi
    g = _grey(img)
    h, w = g.shape
    x0, y0, x1, y1 = max(0, int(x) - r), max(0, int(y) - r), min(w, int(x) + r + 1), min(h, int(y) + r + 1)
    c = ndi.gaussian_filter(g[y0:y1, x0:x1], 2.0)
    gy, gx = np.gradient(c)
    yy, xx = np.mgrid[y0:y1, x0:x1]
    wgt = np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * (r / 2.5) ** 2))
    jxx, jyy, jxy = (wgt * gx * gx).sum(), (wgt * gy * gy).sum(), (wgt * gx * gy).sum()
    return 0.5 * math.atan2(2 * jxy, jxx - jyy)


def _edge(p: np.ndarray, t: np.ndarray, top: float) -> float | None:
    """Distance from the centre to the edge along one side (p, t start at the centre)."""
    low, k_low = top, 0
    for k in range(len(p)):
        if p[k] < low:
            low, k_low = p[k], k
        elif p[k] > low + 0.3 * (top - low) and top - low > 0.08 * top:
            break                                   # rising again: the next tube, the dip is found
    if top - low < 0.08 * max(top, 1.0):
        return None                                 # no edge: flat or the dip too shallow
    half = (top + low) / 2
    for k in range(1, k_low + 1):
        if p[k] <= half:                            # linear between the two samples
            f = (p[k - 1] - half) / max(p[k - 1] - p[k], 1e-6)
            return float(t[k - 1] + f * (t[k] - t[k - 1]))
    return None


def edges(img: np.ndarray, x: float, y: float, max_px: int = 200) -> dict | None:
    """One click in a myotube → its width line {"x0","y0","x1","y1","auto": True}, None if no edges."""
    from scipy import ndimage as ndi
    a = direction(img, x, y)
    n, s = np.array([math.cos(a), math.sin(a)]), np.array([-math.sin(a), math.cos(a)])
    t = np.arange(-max_px, max_px + 0.5, 0.5)
    g = _grey(img)
    rows = []
    for o in range(-6, 7, 2):                       # 7 parallel lines along the tube against noise
        px, py = x + t * n[0] + o * s[0], y + t * n[1] + o * s[1]
        rows.append(ndi.map_coordinates(g, [py, px], order=1, mode="nearest"))
    p = ndi.gaussian_filter1d(np.mean(rows, axis=0), 3.0)
    mid = max_px * 2                                # index of t = 0
    mid += int(np.argmax(p[mid - 16:mid + 17])) - 16  # the brightest point within ±8 px: a click near the edge still works
    top = float(p[mid])
    plus = _edge(p[mid:], t[mid:] - t[mid], top)
    minus = _edge(p[mid::-1], t[mid] - t[mid::-1], top)
    if plus is None or minus is None:
        return None
    lo, hi = t[mid] - minus, t[mid] + plus
    return {"x0": round(float(x + lo * n[0]), 1), "y0": round(float(y + lo * n[1]), 1),
            "x1": round(float(x + hi * n[0]), 1), "y1": round(float(y + hi * n[1]), 1), "auto": True}
