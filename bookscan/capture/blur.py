"""Is a capture sharp everywhere? Measured by the width of the letter edges, which hardly depends on what is printed: on
440 real captures of three books it lay between 2.2 and 2.5 pixels (at half size). A moved or unfocused picture widens
them everywhere; a page that lies too steep, or one still turning, widens them in one part."""
from __future__ import annotations

import cv2
import numpy as np

from . import quality as Q

ROWS, COLS = 4, 8
WHOLE = 2.7              # edge width of the sharper quarter from which a picture is soft, when nothing is known about this set-up
RISE = 1.18              # ... or this much above what this set-up usually gives
PART_AT, PART_RISE, PART_TILES = 3.0, 1.35, 4      # a part is soft: this many tiles that wide


def widths(img: np.ndarray) -> np.ndarray:
    """Edge width per tile (ROWS x COLS), nan where there is no print to judge."""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    g = cv2.resize(g, (g.shape[1] // 2, g.shape[0] // 2), interpolation=cv2.INTER_AREA).astype(np.float32)
    mask = cv2.resize(Q.book_mask(img)[0], (g.shape[1], g.shape[0]), interpolation=cv2.INTER_NEAREST)
    mask = cv2.erode(mask, np.ones((41, 41), np.uint8))
    k = np.ones((9, 9), np.uint8)
    contrast = cv2.dilate(g, k) - cv2.erode(g, k)
    H, W = g.shape
    out = np.full((ROWS, COLS), np.nan)
    for dx, dy in ((1, 0), (0, 1)):                     # movement blurs one direction only
        slope = np.abs(cv2.Sobel(g, cv2.CV_32F, dx, dy, ksize=1)) / 2
        edge = (slope >= 0.9 * cv2.dilate(slope, k)) & (contrast > 50) & (slope > 2) & (mask > 0)
        width = contrast / np.maximum(slope, 1)
        for r in range(ROWS):
            for c in range(COLS):
                sl = (slice(r * H // ROWS, (r + 1) * H // ROWS), slice(c * W // COLS, (c + 1) * W // COLS))
                if edge[sl].sum() > 300:
                    out[r, c] = np.fmax(out[r, c], np.median(width[sl][edge[sl]]))
    return out


def assess(img: np.ndarray, usual: float | None = None) -> dict:
    """{width, soft, partial, where}: width is the edge width of the sharper quarter of the picture (so that one soft half does
    not count as all of it); where is "all", "left", "right", "fold" or "part" for a
    soft picture, "" for a good one. A picture with hardly any print is not judged."""
    t = widths(img)
    seen = t[~np.isnan(t)]
    if len(seen) < 4:
        return {"width": 0.0, "soft": False, "partial": False, "where": ""}
    med = float(np.percentile(seen, 25))
    whole = med > (usual * RISE if usual else WHOLE)
    base = min(med, usual or med)
    bad = np.nan_to_num(t) > max(PART_AT, PART_RISE * base)
    partial = not whole and int(bad.sum()) >= PART_TILES
    where = "all" if whole else ""
    if partial:
        per = bad.sum(axis=0)
        left, middle, right = int(per[:3].sum()), int(per[3:5].sum()), int(per[5:].sum())
        where = max((("left", left), ("fold", middle), ("right", right)), key=lambda x: x[1])
        where = where[0] if where[1] >= 0.6 * bad.sum() else "part"
    return {"width": round(med, 2), "soft": whole or partial, "partial": partial, "where": where}
