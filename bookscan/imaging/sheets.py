"""Single sheets (letters, printouts): find the four corners, straighten to the true format and give the PDF page exactly
that size. The corners come from the outline finder and are then settled on the paper's edges at full resolution."""
from __future__ import annotations

import cv2
import numpy as np

from .gloss import cover_quad

FORMATS = {"a4": (210.0, 297.0), "a5": (148.0, 210.0), "a6": (105.0, 148.0), "letter": (215.9, 279.4)}
DPI = 300
RATIO_SLACK = 0.04        # how far the measured proportion may be off the format's


def refine(img: np.ndarray, quad: np.ndarray, reach: int = 40) -> np.ndarray:
    """Each side anew: along it, the strongest step in brightness across it; a line through those points, and the
    corners where neighbouring lines meet. Falls back to the given corner where a side cannot be followed."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    H, W = gray.shape
    lines = []
    centre = quad.mean(axis=0)
    for k in range(4):
        a, b = quad[k], quad[(k + 1) % 4]
        along = b - a
        normal = np.array([-along[1], along[0]]) / max(1.0, np.linalg.norm(along))
        if np.dot(normal, centre - (a + b) / 2) < 0:
            normal = -normal                                   # pointing into the sheet
        pts = []
        for t in np.linspace(0.08, 0.92, 60):
            at = a + along * t
            steps = at + normal * np.arange(-reach, reach + 1)[:, None]
            xs, ys = np.clip(steps[:, 0], 0, W - 1).astype(int), np.clip(steps[:, 1], 0, H - 1).astype(int)
            profile = cv2.GaussianBlur(gray[ys, xs].reshape(-1, 1), (1, 5), 0).ravel()
            rise = np.diff(profile)                            # from the darker table into the lighter paper
            i = int(np.argmax(rise))
            if rise[i] > 8:
                pts.append(steps[i] + normal * 0.5)
        if len(pts) < 20:
            lines.append(None)
            continue
        vx, vy, x0, y0 = cv2.fitLine(np.float32(pts), cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
        lines.append((np.array([x0, y0]), np.array([vx, vy])))
    out = quad.astype(np.float64).copy()
    for k in range(4):
        one, two = lines[(k - 1) % 4], lines[k]
        if one is None or two is None:
            continue
        cross = one[1][0] * two[1][1] - one[1][1] * two[1][0]
        if abs(cross) < 1e-3:
            continue
        t = ((two[0][0] - one[0][0]) * two[1][1] - (two[0][1] - one[0][1]) * two[1][0]) / cross
        corner = one[0] + one[1] * t
        if np.linalg.norm(corner - quad[k]) <= reach * 1.5:
            out[k] = corner
    return out.astype(np.float32)


def size_of(quad: np.ndarray) -> tuple[float, float]:
    return (float(np.linalg.norm(quad[1] - quad[0]) + np.linalg.norm(quad[2] - quad[3])) / 2,
            float(np.linalg.norm(quad[3] - quad[0]) + np.linalg.norm(quad[2] - quad[1])) / 2)


def pick_format(width_px: float, height_px: float, px_per_mm: float, wanted: str = "auto") -> tuple[float, float] | None:
    """(width, height) in millimetres for a sheet measured in pixels: the wanted format, or with "auto" the one whose
    proportion fits and whose size is nearest (the camera scale is only about right). None: no standard format."""
    landscape = width_px > height_px
    short, long_ = sorted((width_px, height_px))
    ratio = long_ / max(1.0, short)
    names = [wanted] if wanted in FORMATS else list(FORMATS)
    fits = [(abs(short / px_per_mm - FORMATS[n][0]) / FORMATS[n][0], n) for n in names
            if wanted in FORMATS or abs(ratio / (FORMATS[n][1] / FORMATS[n][0]) - 1) <= RATIO_SLACK]
    if not fits:
        return None
    off, name = min(fits)
    if wanted not in FORMATS and off > 0.2:
        return None
    w, h = FORMATS[name]
    return (h, w) if landscape else (w, h)


def straighten(img: np.ndarray, px_per_mm: float, wanted: str = "auto") -> tuple[np.ndarray, dict] | None:
    """The sheet as a flat page at DPI in its true size, or None if no sheet is found. info: {mm, format_found}."""
    q = cover_quad(img)
    if q is None:
        return None
    q = refine(img, q)
    w_px, h_px = size_of(q)
    mm = pick_format(w_px, h_px, px_per_mm, wanted)
    found = mm is not None
    if mm is None:                                             # any size: its own proportions, at the camera's scale
        mm = (w_px / px_per_mm, h_px / px_per_mm)
    w, h = int(round(mm[0] / 25.4 * DPI)), int(round(mm[1] / 25.4 * DPI))
    matrix = cv2.getPerspectiveTransform(q, np.float32([[0, 0], [w, 0], [w, h], [0, h]]))
    flat = cv2.warpPerspective(img, matrix, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return flat, {"mm": [round(mm[0], 1), round(mm[1], 1)], "format_found": found, "corners": q.tolist()}
