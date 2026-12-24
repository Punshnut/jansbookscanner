"""Residual foreshortening at the fold.

The page model unrolls the page by arc length, but the last stretch before the fold is seen almost edge-on and its
curvature is the least certain part of the model: the print there often comes out a few to 20 percent too narrow. The
print itself tells how much: letters repeat at a steady pitch, so the pitch of the lines in a narrow strip against the
pitch in the middle of the page is the scale of that strip. Where the strips near the gutter are narrower in a smooth,
believable way (it rises towards 1 as it leaves the fold), the columns are stretched back, and the page is rebuilt from the
camera picture through the stretched map, never by resampling the flat page twice.
"""
from __future__ import annotations

import cv2
import numpy as np

LAGS = 72
ZONE = 0.30            # share of the page width measured from the gutter
STEP = 0.025
WIN = 0.075            # strip width (share of the page width)
MIN_BANDS = 8
MAX_STRETCH = 1.35


def _bands(ink: np.ndarray) -> list[tuple[int, int]]:
    H = ink.shape[0]
    sm = np.convolve(ink.mean(axis=1), np.ones(7) / 7, "same")
    on = sm > 0.45 * np.percentile(sm, 90)
    out, y = [], 0
    while y < H:
        if on[y]:
            y0 = y
            while y < H and on[y]:
                y += 1
            if 10 <= y - y0 <= int(0.035 * H):
                out.append((y0, y))
        y += 1
    return out


def _ac(ink: np.ndarray, bands: list, x0: int, x1: int) -> np.ndarray | None:
    acc, n = np.zeros(LAGS), 0
    for y0, y1 in bands:
        seg = ink[y0:y1, x0:x1].mean(axis=0)
        if len(seg) < LAGS * 1.6 or seg.std() < 1e-2:
            continue
        s = seg - seg.mean()
        a = np.correlate(s, s, "full")[len(s) - 1:][:LAGS]
        if a[0] > 0:
            acc += a / a[0]
            n += 1
    return acc / n if n >= 6 else None


def _scale(ref: np.ndarray, ac: np.ndarray | None) -> float:
    """The factor s that makes `ref` (stretched by s) look like `ac`: below 1 the print of the strip is narrower than in the middle."""
    if ac is None:
        return float("nan")
    lag = np.arange(LAGS, dtype=np.float32)
    m = (lag >= 3) & (lag < 60)
    best, bs = -2.0, 1.0
    for s in np.arange(0.6, 1.2, 0.01):
        c = np.corrcoef(np.interp(lag / s, lag, ref, right=0)[m], ac[m])[0, 1]
        if c > best:
            best, bs = c, float(s)
    return bs if best > 0.5 else float("nan")


def profile(flat: np.ndarray, part: str) -> tuple[np.ndarray, np.ndarray] | None:
    """(distance from the gutter as a share of the width, scale of the print there) for the strips along the fold, or None."""
    if part not in ("L", "R"):
        return None
    g = cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY)
    H, W = g.shape
    ink = np.clip(cv2.GaussianBlur(g, (0, 0), 14).astype(np.float32) - g.astype(np.float32), 0, None)
    bands = _bands(ink)
    if len(bands) < MIN_BANDS:
        return None
    side = (lambda a, b: (W - b, W - a)) if part == "L" else (lambda a, b: (a, b))
    mid = [_ac(ink, bands, *map(int, side(int(0.40 * W), int(0.40 * W) + int(WIN * W * 1.6)))),
           _ac(ink, bands, *map(int, side(int(0.52 * W), int(0.52 * W) + int(WIN * W * 1.6))))]
    mid = [m for m in mid if m is not None]
    if not mid:
        return None
    ref = np.mean(mid, axis=0)
    us = np.arange(STEP * 0.5 + 0.0125, ZONE, STEP)
    sc = []
    for u in us:
        a, b = max(0.0, u - WIN / 2), u + WIN / 2
        sc.append(_scale(ref, _ac(ink, bands, *map(int, side(int(a * W), int(b * W))))))
    return us, np.array(sc)


def _lead(sc: np.ndarray) -> np.ndarray | None:
    """The scales from the first strip that could be measured (the blank margin at the fold has no print); None if the rest has holes."""
    ok = ~np.isnan(sc)
    if not ok.any():
        return None
    f = int(np.argmax(ok))
    rest = sc[f:f + 8]
    if f > 4 or len(rest) < 7 or np.isnan(rest).any():
        return None
    return sc.copy() if f == 0 else np.r_[np.full(f, rest[0]), sc[f:]]


def believable(us: np.ndarray, sc: np.ndarray) -> bool:
    """A foreshortened strip next to the fold is narrower, grows smoothly and reaches 1 well before the middle."""
    q = _lead(sc)
    if q is None:
        return False
    q = np.minimum(q, 1.05)
    head = q[:9][~np.isnan(q[:9])]
    if len(head) < 6 or (head < 0.6).any() or (np.diff(head) < -0.035).any() or (np.diff(head) > 0.1).any():
        return False
    return bool(head[-1] > 0.95 and head[0] < 0.97)


def stretch(us: np.ndarray, sc: np.ndarray, width: int) -> np.ndarray | None:
    """Source column (distance from the gutter in pixels) for every output column of the stretched page, or None when nothing is to be done.

    The scale of the strips is taken at the strip centres; the column density is 1/scale there (never narrower than 1), 1 beyond the zone.
    """
    q = _lead(sc)
    if q is None:
        return None
    s = np.clip(np.where(np.isnan(q), 1.0, np.minimum(q, 1.0)), 1.0 / MAX_STRETCH, 1.0)
    u = np.r_[0.0, us]
    s = np.r_[s[0], s]
    dens = 1.0 / np.interp(np.arange(width) / width, u, s, right=1.0)
    dens = np.where(np.arange(width) / width > us[-1], 1.0, dens)
    dens = np.convolve(np.pad(dens, 12, mode="edge"), np.ones(25) / 25, "valid")[:width]
    if float(dens[: int(0.12 * width)].mean()) < 1.03:
        return None
    new_pos = np.r_[0.0, np.cumsum(dens)]               # output position of each source column
    out = np.arange(int(round(new_pos[-1])))
    return np.interp(out, new_pos, np.arange(width + 1)).astype(np.float32)
