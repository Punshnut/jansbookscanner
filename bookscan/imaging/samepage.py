"""Where a page lies in another picture of the same page: found by matching what is printed on it. Used to find an area again that was marked on a
straightened page, in the camera picture (core/burn.py) and on the page after it was straightened anew (imaging/redact.py)."""
from __future__ import annotations

import cv2
import numpy as np


def features(img: np.ndarray, side: int):
    k = min(1.0, side / max(img.shape[:2]))
    g = cv2.cvtColor(cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    pts, des = cv2.SIFT_create(nfeatures=12000).detectAndCompute(g, None)
    return np.float32([p.pt for p in pts]) / k, des


def _terms(p: np.ndarray, scale: np.ndarray) -> np.ndarray:
    x, y = (p / scale).T
    return np.stack([x ** i * y ** j for i in range(4) for j in range(4 - i)], axis=1)      # a page curves: third order


def match(page, picture) -> dict | None:
    """How the straightened page lies in a camera picture: {n, to(points) -> points, error, near(rect)}; None if it is not there."""
    (fp, fd), (rp, rd) = page, picture
    if fd is None or rd is None or len(rp) < 2:
        return None
    pairs = cv2.BFMatcher(cv2.NORM_L2).knnMatch(fd, rd, k=2)
    good = [a for a, b in (m for m in pairs if len(m) == 2) if a.distance < 0.75 * b.distance]
    if len(good) < 8:
        return None
    src, dst = fp[[m.queryIdx for m in good]], rp[[m.trainIdx for m in good]]
    H, mask = cv2.findHomography(src, dst, cv2.RANSAC, 30.0)
    if H is None:
        return None
    use = mask.ravel().astype(bool)
    if use.sum() < 8:
        return None
    scale = np.maximum(src.max(axis=0), 1.0)
    A = _terms(src, scale)
    for _ in range(6):                                          # bend the flat fit along the page, dropping what disagrees
        if use.sum() < 12:
            return {"n": int(use.sum()), "to": None, "error": 99.0, "src": src[use]}
        coef = np.linalg.lstsq(A[use], dst[use], rcond=None)[0]
        off = np.linalg.norm(A @ coef - dst, axis=1)
        use = off < max(4.0, 3 * float(np.median(off[use])))
    return {"n": int(use.sum()), "to": lambda p: _terms(p, scale) @ coef, "error": float(np.median(off[use])), "src": src[use]}
