"""Is a hand on the book, and is this the same double page as before? Decides what the auto mode may capture."""
from __future__ import annotations

import cv2
import numpy as np

from ..imaging.geometry import paper_mask

HAND_SHARE = 0.006        # skin reaching in from the picture border, share of the frame
UNJUDGED = -1.0           # too little print on one of the two to compare them (blank pages)
SAME_PAGE = 0.2           # one double page: 0.4 and more, two different ones: below 0.05


def _skin_from_outside(img: np.ndarray, reach: float | None = None) -> np.ndarray:
    """Mask (small picture) of skin that reaches in from the picture border; skin tones in printed pictures do not.
    reach: also skin that only gets as far right as this share of the width (on a flat page the mat can show between a
    finger and the cut edge)."""
    small = cv2.resize(img, (320, int(img.shape[0] * 320 / img.shape[1])), interpolation=cv2.INTER_AREA)
    cr = cv2.cvtColor(small, cv2.COLOR_BGR2YCrCb)[..., 1]
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    strict = (cr >= 137) & (cr <= 178) & (s >= 45) & (s <= 180) & (v >= 70) & ((h <= 22) | (h >= 172))
    # fingers under the lamp are partly washed out (pale, yellowish): they count if they hang together with real skin tones
    washed = (cr >= 131) & (cr <= 178) & (s >= 28) & (s <= 180) & (v >= 200) & ((h <= 32) | (h >= 170))
    skin = cv2.morphologyEx((strict | washed).astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(skin, 8)
    H, W = skin.shape
    out = np.zeros_like(skin)
    for i in range(1, n):
        x, y, w, hh, a = st[i]
        beyond = reach is not None and x + w >= reach * W and x > 0.6 * W
        if (beyond or x <= 1 or y <= 1 or x + w >= W - 1 or y + hh >= H - 1) and a > (0.002 if reach is None else 0.0006) * H * W:
            blob = lab == i
            if strict[blob].mean() > 0.12:          # warm paper alone has no real skin tones
                out[blob] = 1
    return out


def hand_share(img: np.ndarray) -> float:
    """Share of the picture covered by skin that reaches in from outside."""
    return float(_skin_from_outside(img).mean())


HAND_ON_PAGE = 0.02       # share of the frame: a hand lying far on the page (a thumb at the edge is 0.5 to 1 %)
HAND_ON_TEXT = 0.009      # share of the frame: a hand that covers printed text (fingers under the book's lower edge are not)


def _hull_and_skin(img: np.ndarray):
    """Shared basis of the hand checks: (hull of the open book or None, skin mask, small picture or None)."""
    skin = _skin_from_outside(img)
    if not skin.any():
        return None, skin, None
    small = cv2.resize(img, (320, skin.shape[0]), interpolation=cv2.INTER_AREA)
    paper = paper_mask(small)
    if paper.shape != skin.shape:
        paper = cv2.resize(paper, (skin.shape[1], skin.shape[0]), interpolation=cv2.INTER_NEAREST)
    paper = cv2.morphologyEx((paper > 0).astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    pts = cv2.findNonZero(paper)
    if pts is None or len(pts) < 0.02 * paper.size:
        return None, skin, small                        # no open pages to judge (cover, spine, empty table)
    hull = np.zeros_like(paper)
    cv2.fillConvexPoly(hull, cv2.convexHull(pts), 1)    # the outline of the open book, also where a hand covers its edge
    return hull, skin, small


def hand_on_page(img: np.ndarray) -> float:
    """Share of the frame where a hand lies on the page, away from its outer edge (6 % of the width stay free)."""
    hull, skin, _ = _hull_and_skin(img)
    if hull is None:
        return 0.0
    inner = cv2.erode(hull, np.ones((19, 19), np.uint8))
    return float(((skin > 0) & (inner > 0)).mean())


def hand_on_text(img: np.ndarray) -> float:
    """Share of the frame where a hand covers (or touches) printed text. A thumb in the margin hides nothing; the text
    blocks are found without the hand itself, so that the skin does not make its own text."""
    hull, skin, small = _hull_and_skin(img)
    if hull is None:
        return 0.0
    g = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    detail = (cv2.absdiff(g, cv2.GaussianBlur(g, (0, 0), 3)) > 9).astype(np.uint8)
    near_skin = cv2.dilate((skin > 0).astype(np.uint8), np.ones((9, 9), np.uint8))
    detail[near_skin > 0] = 0
    blocks = cv2.dilate(cv2.morphologyEx(detail, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8)), np.ones((9, 9), np.uint8))
    return float(((skin > 0) & (blocks > 0) & (hull > 0)).mean())


def hand_blocks(img: np.ndarray) -> tuple[bool, float, float]:
    """(a hand is in the way, share on the page, share on text): in the way if it covers text or lies far on the page."""
    on_page, on_text = hand_on_page(img), hand_on_text(img)
    return (on_page >= HAND_ON_PAGE or on_text >= HAND_ON_TEXT), on_page, on_text


def _features(img: np.ndarray):
    """Features of the book only: the mat and the clamps look the same under every page."""
    small = cv2.resize(img, (1200, int(img.shape[0] * 1200 / img.shape[1])), interpolation=cv2.INTER_AREA)
    mask = cv2.erode(paper_mask(small), np.ones((31, 31), np.uint8))
    return cv2.SIFT_create(2500).detectAndCompute(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), mask)


def one_to_one(da: np.ndarray, db: np.ndarray) -> list:
    """Ratio-test matches from a to b, each feature of b used once (the closest wins). Without this, many features of a
    page may all point at the same few of another page, and a degenerate homography "confirms" pages that share nothing."""
    best: dict[int, object] = {}
    for p in cv2.BFMatcher().knnMatch(da, db, k=2):
        if len(p) == 2 and p[0].distance < 0.7 * p[1].distance:
            m = p[0]
            if m.trainIdx not in best or m.distance < best[m.trainIdx].distance:
                best[m.trainIdx] = m
    return list(best.values())


def same_page(a: np.ndarray, b: np.ndarray) -> float:
    """Share of the features of one capture found again, consistently placed, in the other (0..1)."""
    (ka, da), (kb, db) = _features(a), _features(b)
    if da is None or db is None or len(ka) < 60 or len(kb) < 60:
        return UNJUDGED
    pairs = one_to_one(da, db)
    if len(pairs) < 12:
        return 0.0
    src = np.float32([ka[m.queryIdx].pt for m in pairs])
    dst = np.float32([kb[m.trainIdx].pt for m in pairs])
    _, inliers = cv2.findHomography(src, dst, cv2.RANSAC, 12.0)
    return float(inliers.sum() / min(len(ka), len(kb))) if inliers is not None else 0.0
