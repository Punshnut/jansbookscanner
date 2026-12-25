"""Printed pictures on a page: find them, so that no cleanup step ever touches them."""
from __future__ import annotations

import cv2
import numpy as np


def figure_mask(flat: np.ndarray) -> np.ndarray:
    """255 where a picture is printed (painting, photo, engraving), 0 on paper, text and objects at the page edge.

    A picture is a large, densely printed, roughly rectangular patch that leaves a paper margin at the top, bottom and
    at least one side. Text lines are thin and vanish when opened; a hand or a cover reaches the border.

    Purely morphological detector: what survives an opening and is large, dense and convex counts as a picture.
    """
    H0, W0 = flat.shape[:2]
    sc = 500 / W0
    small = cv2.resize(flat, (500, max(1, int(H0 * sc))), interpolation=cv2.INTER_AREA)
    H, W = small.shape[:2]
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    g = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    paper = float(np.percentile(g, 80))
    ink = (((hsv[..., 1] > 60) & (hsv[..., 2] > 30)) | (g < 0.62 * paper)).astype(np.uint8) * 255
    blob = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))       # hatching of engravings
    blob = cv2.morphologyEx(blob, cv2.MORPH_OPEN, np.ones((13, 13), np.uint8))     # letters and lines of text go
    blob = cv2.morphologyEx(blob, cv2.MORPH_CLOSE, np.ones((21, 21), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(blob, 8)
    out = np.zeros((H, W), np.uint8)
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if a < 0.018 * H * W or w < 0.1 * W or h < 0.06 * H:
            continue
        part = (lab[y:y + h, x:x + w] == i).astype(np.uint8)
        cnts, _ = cv2.findContours(part, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        hull_area = cv2.contourArea(cv2.convexHull(np.vstack(cnts)))
        if hull_area < 1 or a / hull_area < 0.6 or ink[y:y + h, x:x + w].mean() < 0.3 * 255:
            continue
        top, bottom, left, right = y <= 0.015 * H, y + h >= 0.985 * H, x <= 0.02 * W, x + w >= 0.98 * W
        if top or bottom or (left and right):                  # hands, cover, mat: they come in from outside
            continue
        out[y:y + h, x:x + w] = 255                            # pictures are rectangles
    return cv2.resize(out, (W0, H0), interpolation=cv2.INTER_NEAREST)


def print_mask(flat: np.ndarray) -> np.ndarray:
    """255 on letters that stand in a word: they are never painted over, not even next to a shadow or a clamp."""
    H, W = flat.shape[:2]
    g = cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY)
    ink = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 18)
    hsv = cv2.cvtColor(flat, cv2.COLOR_BGR2HSV)
    coloured = ((hsv[..., 1] > 120) & (hsv[..., 2] > 80)).astype(np.uint8)       # a red clamp is not print, however letter-like its parts
    ink[cv2.dilate(coloured, np.ones((9, 9), np.uint8)) > 0] = 0
    n, lab, st, _ = cv2.connectedComponentsWithStats(ink, 8)
    h, w, a = st[:, cv2.CC_STAT_HEIGHT], st[:, cv2.CC_STAT_WIDTH], st[:, cv2.CC_STAT_AREA]
    glyph = (h > 0.004 * H) & (h < 0.03 * H) & (w < 0.06 * W) & (a > 12)
    glyph[0] = False
    letters = glyph[lab].astype(np.uint8)
    _, words = cv2.connectedComponents(cv2.dilate(letters, np.ones((1, max(3, int(0.016 * W)) | 1), np.uint8)))
    on = letters > 0
    codes = np.unique(words[on].astype(np.int64) * (n + 1) + lab[on])        # one code per (word, letter) pair
    ids, counts = np.unique(codes // (n + 1), return_counts=True)             # letters per word
    keep = np.isin(words, ids[counts >= 3]) & (letters > 0)
    return cv2.dilate(keep.astype(np.uint8) * 255, np.ones((5, 5), np.uint8))
