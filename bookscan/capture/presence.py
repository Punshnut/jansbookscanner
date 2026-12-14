"""Is a hand on the book, and is this the same double page as before? Decides what the auto mode may capture."""
from __future__ import annotations

import cv2
import numpy as np

from ..imaging.geometry import paper_mask

HAND_SHARE = 0.006        # skin reaching in from the picture border, share of the frame
SAME_PAGE = 0.2           # one double page: 0.4 and more, two different ones: below 0.05


def hand_share(img: np.ndarray) -> float:
    """Share of the picture covered by skin that reaches in from outside (skin tones in printed pictures do not)."""
    small = cv2.resize(img, (320, int(img.shape[0] * 320 / img.shape[1])), interpolation=cv2.INTER_AREA)
    cr = cv2.cvtColor(small, cv2.COLOR_BGR2YCrCb)[..., 1]
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    skin = ((cr >= 137) & (cr <= 178) & (s >= 45) & (s <= 180) & (v >= 70) & ((h <= 22) | (h >= 172))).astype(np.uint8)
    skin = cv2.morphologyEx(skin, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(skin, 8)
    H, W = skin.shape
    total = 0
    for i in range(1, n):
        x, y, w, hh, a = st[i]
        if (x <= 1 or y <= 1 or x + w >= W - 1 or y + hh >= H - 1) and a > 0.002 * H * W:
            total += a
    return float(total / (H * W))


def _features(img: np.ndarray):
    """Features of the book only: the mat and the clamps look the same under every page."""
    small = cv2.resize(img, (1200, int(img.shape[0] * 1200 / img.shape[1])), interpolation=cv2.INTER_AREA)
    mask = cv2.erode(paper_mask(small), np.ones((31, 31), np.uint8))
    return cv2.SIFT_create(2500).detectAndCompute(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), mask)


def same_page(a: np.ndarray, b: np.ndarray) -> float:
    """Share of the features of one capture found again, consistently placed, in the other (0..1)."""
    (ka, da), (kb, db) = _features(a), _features(b)
    if da is None or db is None or len(ka) < 60 or len(kb) < 60:
        return 0.0
    pairs = [m for m, n in (p for p in cv2.BFMatcher().knnMatch(da, db, k=2) if len(p) == 2) if m.distance < 0.7 * n.distance]
    if len(pairs) < 12:
        return 0.0
    src = np.float32([ka[m.queryIdx].pt for m in pairs])
    dst = np.float32([kb[m.trainIdx].pt for m in pairs])
    _, inliers = cv2.findHomography(src, dst, cv2.RANSAC, 12.0)
    return float(inliers.sum() / min(len(ka), len(kb))) if inliers is not None else 0.0
