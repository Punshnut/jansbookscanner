"""Is a hand on the book, and is this the same double page as before? Decides what the auto mode may capture."""
from __future__ import annotations

import cv2
import numpy as np

from ..imaging.geometry import paper_mask
from .shrink import shrink

HAND_SHARE = 0.006        # skin reaching in from the picture border, share of the frame
UNJUDGED = -1.0           # too little print on one of the two to compare them (blank pages)
SAME_PAGE = 0.2           # one double page: 0.4 and more, two different ones: below 0.05


def _skin_from_outside(img: np.ndarray, reach: float | None = None) -> np.ndarray:
    """Mask (small picture) of skin that reaches in from the picture border; skin tones in printed pictures do not.
    reach: also skin that only gets as far right as this share of the width (on a flat page the mat can show between a
    finger and the cut edge)."""
    small = shrink(img, 320)
    cr = cv2.cvtColor(small, cv2.COLOR_BGR2YCrCb)[..., 1]
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    strict = (cr >= 137) & (cr <= 178) & (s >= 45) & (s <= 180) & (v >= 70) & ((h <= 22) | (h >= 172))
    # fingers under the lamp are partly washed out (pale, yellowish): they count if they hang together with real skin tones
    washed = (cr >= 131) & (cr <= 178) & (s >= 28) & (s <= 180) & (v >= 200) & ((h <= 32) | (h >= 170))
    skin = cv2.morphologyEx((strict | washed).astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    # a bracelet or a watch cuts the hand from the arm: the pieces are looked at together (the mask itself stays as it is)
    n, lab, st, _ = cv2.connectedComponentsWithStats(cv2.dilate(skin, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11))), 8)
    H, W = skin.shape
    out = np.zeros_like(skin)
    for i in range(1, n):
        x, y, w, hh, a = st[i]
        beyond = reach is not None and x + w >= reach * W and x > 0.6 * W
        if (beyond or x <= 1 or y <= 1 or x + w >= W - 1 or y + hh >= H - 1) and a > (0.002 if reach is None else 0.0006) * H * W:
            blob = (lab == i) & (skin > 0)
            if blob.any() and strict[blob].mean() > 0.12:          # warm paper alone has no real skin tones
                out[blob] = 1
    return out


def hand_share(img: np.ndarray) -> float:
    """Share of the picture covered by skin that reaches in from outside."""
    return float(_skin_from_outside(img).mean())


HAND_ON_PAGE = 0.02       # share of the frame: a hand lying far on the page (a thumb at the edge is 0.5 to 1 %)
HAND_ON_TEXT = 0.004      # share of the frame: a hand inside the printed area
MIN_PRINT = 0.05          # share of the frame: with less printed area than this, the print says nothing about hands


def _hull_and_skin(img: np.ndarray, skin: np.ndarray | None = None):
    """Shared basis of the hand checks: (hull of the open book or None, skin mask, small picture or None). skin: the mask, if it is known already."""
    skin = _skin_from_outside(img) if skin is None else skin
    if not skin.any():
        return None, skin, None
    small = shrink(img, 320, skin.shape[0])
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


def hand_on_page(img: np.ndarray, skin: np.ndarray | None = None) -> float:
    """Share of the frame where a hand lies on the page, away from its outer edge (6 % of the width stay free)."""
    hull, skin, _ = _hull_and_skin(img, skin)
    if hull is None:
        return 0.0
    inner = cv2.erode(hull, np.ones((19, 19), np.uint8))
    return float(((skin > 0) & (inner > 0)).mean())


HAND_ISLAND = 0.01        # share of the frame: a smooth patch of skin this large, lying inside the printed area
BOOK_EDGE = 0.11          # share of the width: this far into the book from its left and right edge a hand is only holding it
HAND_BIG = 0.03           # share of the frame: a smooth patch of skin this large, lying on the open book, counts also where no print was found around it (a hand that covers the print itself)
TEXT_WIDTH = 960          # print is told from paper at this width


def _text_area(img: np.ndarray, skin: np.ndarray):
    """(small picture, mask of the printed area, mask of the lines): the convex hulls of the text blocks, found without the hands."""
    small = shrink(img, TEXT_WIDTH)
    g = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    H, W = g.shape
    bg = cv2.morphologyEx(g, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    ink = ((bg.astype(int) - g > 35) & (bg > 135)).astype(np.uint8)
    ink[cv2.dilate(cv2.resize(skin, (W, H), interpolation=cv2.INTER_NEAREST), np.ones((15, 15), np.uint8)) > 0] = 0
    lines = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (11, 1)))
    n, lab, st, _ = cv2.connectedComponentsWithStats(lines, 8)
    keep = np.zeros(n, bool)                       # only shapes like lines of print: wide and flat
    keep[1:] = (st[1:, 2] >= 22) & (st[1:, 3] <= 22) & (st[1:, 3] >= 3) & (st[1:, 2] >= 2 * st[1:, 3])
    print_ = keep[lab].astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(print_, cv2.MORPH_CLOSE, np.ones((31, 31), np.uint8)), 8)
    area = np.zeros_like(print_)
    for i in range(1, n):
        if st[i, 4] > 0.01 * H * W:
            pts = cv2.findNonZero(((lab == i) & (print_ > 0)).astype(np.uint8))
            if pts is not None:
                cv2.fillConvexPoly(area, cv2.convexHull(pts), 1)
    return small, cv2.erode(area, np.ones((7, 7), np.uint8)), print_


HIDDEN_ROWS = 14          # picture rows (960 wide; a line of print has about 6 to 9) in which the print begins or ends at a hand instead of at the edge of its column


def _columns(lines: np.ndarray, hand: np.ndarray) -> tuple[np.ndarray, int]:
    """The columns of print as full rectangles: a hand over the beginning of the lines hides exactly the print by which the area would be found, so the
    area ends beside the hand. The edge of the column is told by the other lines of it (a thumb on the last six lines of a page was not noticed).
    Also returns in how many rows the space between the edge of the column and the first (or last) letter is taken by the hand."""
    H, W = lines.shape
    hidden = 0
    out = np.zeros_like(lines)
    n, lab, st, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(lines, cv2.MORPH_CLOSE, np.ones((31, 31), np.uint8)), 8)
    for i in range(1, n):
        if st[i, 4] <= 0.01 * H * W:
            continue
        rows = [np.flatnonzero(r) for r in ((lab == i) & (lines > 0))[st[i, 1]:st[i, 1] + st[i, 3]]]
        ends = np.array([(r[0], r[-1], y) for y, r in enumerate(rows, st[i, 1]) if len(r)])
        if len(ends) < 40:
            continue
        x0, x1 = int(np.percentile(ends[:, 0], 20)), int(np.percentile(ends[:, 1], 80))
        if x1 - x0 > 40:
            out[ends[0, 2]:ends[-1, 2], x0 + 4:x1 - 4] = 1
            for a, b, y in ends:
                hidden += bool((a - x0 >= 8 and hand[y, x0:a].mean() > 0.6) or (x1 - b >= 8 and hand[y, b + 1:x1 + 1].mean() > 0.6))
    return out, hidden


def _skin_tones(small: np.ndarray) -> np.ndarray:
    """Everything in the colours of skin, wherever it lies."""
    cr = cv2.cvtColor(small, cv2.COLOR_BGR2YCrCb)[..., 1]
    h, s, v = cv2.split(cv2.cvtColor(small, cv2.COLOR_BGR2HSV))
    raw = ((cr >= 137) & (cr <= 178) & (s >= 45) & (s <= 180) & (v >= 70) & ((h <= 22) | (h >= 172))).astype(np.uint8)
    return cv2.morphologyEx(cv2.morphologyEx(raw, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8)), cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))


def _hand_island(small: np.ndarray, area: np.ndarray, raw: np.ndarray) -> float:
    """Share of the frame: the largest hand lying inside the printed area. It need not reach the picture border (the arm
    comes in a sleeve). Skin is smooth and irregular; a printed picture in skin tones has detail or a straight frame."""
    H, W = area.shape
    book = None
    edges = cv2.Canny(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), 60, 150) > 0
    n, lab, st, _ = cv2.connectedComponentsWithStats(raw, 8)
    worst = 0.0
    for i in range(1, n):
        x, y, w, hh, a = st[i]
        if a < HAND_ISLAND * H * W or a >= 0.8 * w * hh:
            continue
        blob = lab == i
        inside = (blob & (area > 0)).sum()
        core = cv2.erode(blob.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
        if not (core.any() and edges[core].mean() < 0.04):
            continue
        if inside >= 0.15 * a:
            worst = max(worst, float(inside / (H * W)))
        elif a >= HAND_BIG * H * W:                     # a large hand covers the print around it, so that no print area is left to lie in: it counts when it lies on the open book
            if book is None:
                paper = cv2.morphologyEx((paper_mask(small) > 0).astype(np.uint8), cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))
                pts = cv2.findNonZero(paper)
                book = np.zeros_like(paper)
                if pts is not None and len(pts) > 0.02 * paper.size:
                    cv2.fillConvexPoly(book, cv2.convexHull(pts), 1)
                    book = cv2.erode(cv2.copyMakeBorder(book, 0, 0, 1, 1, cv2.BORDER_CONSTANT, value=0), np.ones((1, 2 * int(BOOK_EDGE * W) + 1), np.uint8))[:, 1:-1]      # hands holding the book at its sides are fine, however large they are
            if (blob & (book > 0)).sum() >= 0.5 * a:
                worst = max(worst, float(a / (H * W)))
    return worst


def hand_look(img: np.ndarray) -> dict:
    """The hands and the print in one look: masks `skin` (320 wide), `area` and `lines` of the print (960 wide), the shares `on_page` and `on_text`,
    and `blocks`: a hand is in the way. Hands holding the book at its sides are fine, however far they reach into the picture: only a hand over the
    print blocks. Where no print is found (picture pages, blank pages) a hand lying far on the page blocks."""
    skin = _skin_from_outside(img)
    small, area, lines = _text_area(img, skin)
    on_page = hand_on_page(img, skin)
    tones = _skin_tones(small)
    columns, hidden = _columns(lines, tones)
    printed = area | columns
    island = _hand_island(small, printed, tones)
    reaching = float(((cv2.resize(skin, (area.shape[1], area.shape[0]), interpolation=cv2.INTER_NEAREST) > 0) & (printed > 0)).mean())
    on_text = max(island, reaching, HAND_ON_TEXT if hidden >= HIDDEN_ROWS else 0.0)
    blocks = on_text >= HAND_ON_TEXT or (float(area.mean()) < MIN_PRINT and on_page >= HAND_ON_PAGE)
    return {"skin": skin, "area": area, "lines": lines, "on_page": on_page, "on_text": on_text, "blocks": blocks}


def hand_blocks(img: np.ndarray) -> tuple[bool, float, float]:
    """(a hand is in the way, share far on the page, share on the printed area), see `hand_look`."""
    d = hand_look(img)
    return d["blocks"], d["on_page"], d["on_text"]


def _features(img: np.ndarray, colour: bool = False):
    """Features of the book only: the mat and the clamps look the same under every page."""
    small = cv2.resize(img, (1200, int(img.shape[0] * 1200 / img.shape[1])), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    mask = cv2.erode(paper_mask(small), np.ones((31, 31), np.uint8))
    kp, des = cv2.SIFT_create(2500).detectAndCompute(gray, mask)
    if colour and len(kp) < 60:         # a coloured cover is no "paper" (only where asked: live identity must not take a spine for its cover): take what is bright and colourful, the mat is dark
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        col = ((hsv[..., 1] > 70) & (hsv[..., 2] > 90)).astype(np.uint8)
        col = cv2.erode(cv2.morphologyEx(col, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8)), np.ones((31, 31), np.uint8))
        if col.mean() > 0.08:
            kp2, des2 = cv2.SIFT_create(2500).detectAndCompute(gray, col)
            if len(kp2) > len(kp):
                return kp2, des2
    return kp, des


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
