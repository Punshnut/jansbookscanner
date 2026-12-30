"""The spine of a book standing under the camera: find it, straighten it, recognise it."""
from __future__ import annotations

import cv2
import numpy as np

from .gloss import blend_patches

WORK_W = 960


def _edges(small: np.ndarray) -> np.ndarray:
    # an opening removes the thin bright grid lines of a cutting mat, the smooth halo of the lamp has no edges at all
    clean = cv2.morphologyEx(small, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9)))
    clean = cv2.medianBlur(clean, 5)
    return np.max([cv2.Canny(clean[..., k], 25, 70) for k in range(3)], axis=0)


def _long_lines(edges: np.ndarray) -> list[tuple[float, float, float]]:
    """Near-vertical straight edges as (slope dx/dy, x at mid height, summed length)."""
    H = edges.shape[0]
    segs = cv2.HoughLinesP(edges, 1, np.pi / 720, 60, minLineLength=int(H * 0.12), maxLineGap=int(H * 0.03))
    lines: list[list[float]] = []
    for x0, y0, x1, y1 in (segs.reshape(-1, 4) if segs is not None else []):
        if abs(y1 - y0) < 4 * abs(x1 - x0):                  # more than 14 degrees off vertical
            continue
        a = (x1 - x0) / (y1 - y0)
        xm, ln = x0 + a * (H / 2 - y0), float(np.hypot(x1 - x0, y1 - y0))
        for line in lines:
            if abs(line[1] - xm) < 6 and abs(line[0] - a) < 0.04:
                w = line[2] + ln
                line[0], line[1], line[2] = (line[0] * line[2] + a * ln) / w, (line[1] * line[2] + xm * ln) / w, w
                break
        else:
            lines.append([a, xm, ln])
    return [tuple(line) for line in lines if line[2] > H * 0.3]


def spine_quad(img: np.ndarray) -> np.ndarray | None:
    """Corners (top-left, top-right, bottom-right, bottom-left) of a standing spine, or None."""
    found = spine_candidate(img)
    return None if found is None else found["quad"]


def spine_candidate(img: np.ndarray) -> dict | None:
    """The best spine-like strip with its measurements: quad, score, colour (distance from both sides), length share,
    width share, evenness. None if nothing is spine-like.

    Search over pairs of roughly parallel long lines; a pair scores when the strip between them differs in colour
    from both sides over most of its length.
    """
    sc = WORK_W / img.shape[1]
    small = cv2.resize(img, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA)
    H, W = small.shape[:2]
    lab = cv2.cvtColor(cv2.morphologyEx(small, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8)), cv2.COLOR_BGR2LAB).astype(np.float32)
    lines = sorted(_long_lines(_edges(small)), key=lambda line: line[1])
    ys = np.arange(H)
    best = None
    rows_of = ys[:, None]
    total = np.concatenate([np.zeros((H, 1, 3)), np.cumsum(lab.astype(np.float64), axis=1)], axis=1)     # sums along each row: the mean of any stretch costs two look-ups

    def mean(x0: np.ndarray, x1: np.ndarray) -> np.ndarray:
        return ((total[ys, x1] - total[ys, x0]) / np.maximum(x1 - x0, 1)[:, None]).astype(np.float32)

    for i, (a1, x1, n1) in enumerate(lines):
        for a2, x2, n2 in lines[i + 1:]:
            width = x2 - x1
            if not W * 0.02 < width < W * 0.3 or abs(a1 - a2) > 0.12:
                continue
            left = np.clip((x1 + a1 * (ys - H / 2)).astype(int), 0, W - 1)
            right = np.clip((x2 + a2 * (ys - H / 2)).astype(int), 0, W - 1)
            outside = np.where((left > 4)[:, None], mean(np.maximum(0, left - int(width * 0.6)), np.maximum(1, left - 3)), lab[:, 0])
            beyond = np.where((right < W - 5)[:, None], mean(np.minimum(W - 2, right + 3), np.minimum(W, right + 3 + int(width * 0.6))), lab[:, W - 1])
            inside = lab[rows_of, np.linspace(left + 2, np.maximum(left + 3, right - 2), 9, axis=1).astype(int) % W]
            row = np.median(inside, axis=1)                        # printed title and pictures do not matter
            apart = np.minimum(np.linalg.norm(row - outside, axis=1), np.linalg.norm(row - beyond, axis=1))   # on both sides
            differs = apart > 16
            differs = cv2.morphologyEx(differs.astype(np.uint8)[:, None] * 255, cv2.MORPH_CLOSE, np.ones((H // 8, 1), np.uint8))[:, 0]
            count, run = cv2.connectedComponents(differs[:, None])
            if count < 2:
                continue
            sizes = [(int((run[:, 0] == k).sum()), k) for k in range(1, count)]
            length, label = max(sizes)
            rows = np.nonzero(run[:, 0] == label)[0]
            top, bottom = int(rows[0]), int(rows[-1])
            if length < H * 0.35 or (bottom - top) < 3.3 * width:           # a spine is tall and narrow
                continue
            colour = float(apart[top:bottom].mean())
            # one colour along the spine: a strip that runs into the mat or the cover next to it is uneven
            spread = float(np.linalg.norm(np.percentile(inside[top:bottom], 75, axis=1)
                                          - np.percentile(inside[top:bottom], 25, axis=1), axis=1).mean())
            score = (length / H) * colour * min(1.0, (n1 + n2) / (1.2 * H)) / (1.0 + spread / 40)
            score *= min(1.0, width / (W * 0.06))
            # a standing spine faces the camera: it is far more distinct from the mat than the cover seen at a slant
            score *= min(2.0, (colour / 40.0) ** 2)
            if best is None or score > best[0]:
                best = (score, a1, x1, a2, x2, top, bottom, colour, spread, length / H, width / W)
    if best is None or best[0] < 8:
        return None
    score, a1, x1, a2, x2, top, bottom, colour, spread, length, width = best
    quad = np.float32([[x1 + a1 * (top - H / 2), top], [x2 + a2 * (top - H / 2), top],
                       [x2 + a2 * (bottom - H / 2), bottom], [x1 + a1 * (bottom - H / 2), bottom]]) / sc
    return {"quad": quad, "score": float(score), "colour": colour, "spread": spread, "length": length, "width": width}


def flatten_spine(img: np.ndarray, quad: np.ndarray | None = None) -> np.ndarray:
    """The spine as an upright strip; if none is found the capture stays as it is."""
    q = spine_quad(img) if quad is None else quad
    if q is None:
        return img
    w = int(round((np.linalg.norm(q[1] - q[0]) + np.linalg.norm(q[2] - q[3])) / 2))
    h = int(round((np.linalg.norm(q[3] - q[0]) + np.linalg.norm(q[2] - q[1])) / 2))
    M = cv2.getPerspectiveTransform(q, np.float32([[0, 0], [w, 0], [w, h], [0, h]]))
    return cv2.warpPerspective(img, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def cut_off(img: np.ndarray, quad: np.ndarray) -> bool:
    """Does the spine leave the picture at the top or bottom?"""
    return bool(quad[:, 1].min() < img.shape[0] * 0.004 or quad[:, 1].max() > img.shape[0] * 0.996)


def focus_score(img: np.ndarray) -> float:
    g = cv2.cvtColor(cv2.resize(img, (1400, int(img.shape[0] * 1400 / img.shape[1])), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    h, w = g.shape
    return float(cv2.Laplacian(g[h // 5: 4 * h // 5, w // 5: 4 * w // 5], cv2.CV_64F).var())


# ---------------------------------------------------------------- standing book: which ends are visible, automatic detection

def ends_visible(img: np.ndarray, quad: np.ndarray) -> tuple[bool, bool]:
    """(upper end, lower end) of the spine lie inside the picture."""
    H = img.shape[0]
    return bool(quad[:2, 1].min() > H * 0.004), bool(quad[2:, 1].max() < H * 0.996)


SPINE_AUTO_SCORE = 28.0     # a closed book lying flat scores up to 24 (its binding edge looks like a spine), real spines 30 and more


def standing_spine(img: np.ndarray) -> np.ndarray | None:
    """The corners if the picture shows a standing book and nothing else - strict enough to suggest the spine mode."""
    found = spine_candidate(img)
    if found is None or found["score"] < SPINE_AUTO_SCORE:
        return None
    q = found["quad"]
    sc = 480 / img.shape[1]
    small = cv2.resize(img, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(cv2.morphologyEx(small, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8)), cv2.COLOR_BGR2HSV)
    paper = ((hsv[..., 2] > 150) & (hsv[..., 1] < 70)).astype(np.uint8)          # open pages are large pale areas
    cv2.fillConvexPoly(paper, (q * sc).astype(np.int32), 0)
    return q if paper.mean() < 0.06 else None


# ---------------------------------------------------------------- long spines from two or more shots

def _place(base: np.ndarray, other: np.ndarray) -> tuple[float, int] | None:
    """(scale, row of `base` at which the scaled `other` starts), from features both strips show."""
    sift = cv2.SIFT_create(4000, contrastThreshold=0.02)
    pts = []
    for strip in (base, other):
        g = cv2.cvtColor(strip, cv2.COLOR_BGR2GRAY)
        valid = cv2.erode((strip.min(axis=2) < 235).astype(np.uint8) * 255, np.ones((9, 9), np.uint8))
        pts.append(sift.detectAndCompute(g, valid))
    (ka, da), (kb, db) = pts
    if da is None or db is None or len(ka) < 8 or len(kb) < 8:
        return None
    pairs = [m for m, n in (p for p in cv2.BFMatcher().knnMatch(db, da, k=2) if len(p) == 2) if m.distance < 0.8 * n.distance]
    if len(pairs) < 6:
        return None
    src = np.float32([kb[m.queryIdx].pt for m in pairs])
    dst = np.float32([ka[m.trainIdx].pt for m in pairs])
    # both strips are upright and equally wide: only a scale near 1 and a shift along the spine are possible
    best: tuple[int, float, int] = (0, 1.0, 0)
    for scale in np.arange(0.85, 1.181, 0.01):
        d = dst - src * scale
        for dx, dy in d:
            if abs(dx) > 0.15 * base.shape[1]:
                continue
            count = int((np.hypot(d[:, 0] - dx, d[:, 1] - dy) < 0.04 * base.shape[1]).sum())
            if count > best[0]:
                best = (count, float(scale), int(round(dy)))
    return (best[1], best[2]) if best[0] >= 6 else None


def _veil(picture: np.ndarray) -> float:
    """Share that is blown out or veiled by a reflection (the soft fringe around it washes the colours out too)."""
    return float((picture.min(axis=2) > 165).mean())


def _join(out: np.ndarray, strip: np.ndarray, width: int, below: bool) -> np.ndarray | None:
    """`strip` added to the spine so far, or None if the two do not fit together."""
    place = _place(out, strip)
    if place is None or (below and place[1] < -0.05 * len(strip)):
        return None                                     # never glue unrelated pictures
    scale, dy = place
    strip = cv2.resize(strip, None, fx=1.0, fy=scale, interpolation=cv2.INTER_CUBIC)
    top, h = min(0, dy), max(len(out), dy + len(strip)) - min(0, dy)
    layers, covers = [], []
    for part, at in ((out, -top), (strip, dy - top)):
        canvas, mask = np.zeros((h, width, 3), np.uint8), np.zeros((h, width), np.uint8)
        canvas[at:at + len(part)], mask[at:at + len(part)] = part, 255
        layers.append(canvas)
        covers.append(mask)
    (base, new), (has_base, has_new) = layers, covers
    # extend with what only the new shot shows, feathered and tone-matched at the seam
    both = (has_base > 0) & (has_new > 0)
    if both.any():
        seen = both & (base.min(axis=2) < 235) & (new.min(axis=2) < 235)
        if seen.sum() > 500:
            gain = np.clip(np.median(base[seen], axis=0) / np.maximum(1, np.median(new[seen], axis=0)), 0.8, 1.25)
            new = np.clip(new * gain, 0, 255).astype(np.uint8)
    w = cv2.distanceTransform(has_base, cv2.DIST_L2, 3) / (0.5 * width)
    w = np.where(has_new > 0, np.minimum(1.0, w), 1.0) * (has_base > 0)
    joined = (base * w[..., None] + new * (1 - w[..., None])).astype(np.uint8)
    patched, _ = blend_patches(joined, new, has_new, width=width * 4)      # reflections, seamlessly
    return patched


def stitch_spine(images: list[np.ndarray]) -> np.ndarray:
    """One upright spine from several shots (upper and lower part; reflections lie at other places in each).

    Greedy multi-shot fusion: start with the least reflective strip and add whichever shot improves it most.
    """
    strips = []
    for img in images:
        q = spine_quad(img)
        if q is not None:
            strips.append((flatten_spine(img, q), ends_visible(img, q)))
    if not strips:
        return images[0]
    width = int(np.median([s.shape[1] for s, _ in strips]))
    strips = [(cv2.resize(s, (width, int(round(s.shape[0] * width / s.shape[1]))), interpolation=cv2.INTER_CUBIC), e) for s, e in strips]
    glare = [_veil(t[0]) for t in strips]
    clearest = int(np.argmin(glare))
    strips = [strips[clearest]] + sorted((t for i, t in enumerate(strips) if i != clearest), key=lambda t: (not t[1][0], t[1][1]))
    out, first_ends = strips[0]
    remaining = strips[1:]
    while remaining:                                     # always add the shot that helps most; drop the useless ones
        blown = _veil(out)
        options = []
        for index, (strip, ends) in enumerate(remaining):
            picture = _join(out, strip, width, first_ends[0] and not ends[0])
            if picture is None:
                continue
            left = _veil(picture)
            longer = len(picture) > 1.03 * len(out)
            if left < 0.9 * blown or (longer and left <= blown + 0.01):
                options.append((left - 0.5 * (len(picture) - len(out)) / len(out), index, picture))
        if not options:
            break
        _, index, out = min(options, key=lambda o: o[0])
        remaining = remaining[:index] + remaining[index + 1:]
    return out
