"""A closed book or its spine under the camera: its four sides, and what lies on it or holds it.

`look` starts from the paper; a cover is no paper. Here everything counts that differs from the mat around it, in colour or by being bright, and
four straight sides are laid through its rim. For the live picture only: `imaging.gloss.cover_quad` straightens the finished cover from the full picture.
"""
from __future__ import annotations

import cv2
import numpy as np

from ..imaging.gloss import glare_map
from .shrink import shrink
from .presence import _skin_from_outside

WIDE = 640                # everything is measured at this width
DIFFERS = 18.0            # distance from the colour of the mat (brightness counts a tenth: a lamp makes the mat lighter, not bluer)
CLEARLY = 34.0            # the same for a second, stricter look: a warm lamp colours the mat itself up to about 25
COLOURS = 0.12            # share of the outline the lamp adds at most this way: more is a dark part of the cover
BRIGHT = 70               # brighter than the mat by this: white covers, without colour of their own,
SHARP = 30                # as long as they end sharply (step at the rim, 0..255): the shine of the lamp on the mat fades out
THICK = 25                # px: clamps, cables and fingers are thinner than that, a spine is not
SMALLEST_BOOK = 0.03      # share of the picture
PIECE = 0.06              # share of the largest piece: a smaller one is no part of the book
FILLED = 0.86             # share of the four sides' area that must differ from the mat
GRID = 9                  # px: on the open mat a line of its grid is nowhere farther away than this
ON_MAT = 0.02             # share of a strip that lies off the lines of the grid: on the open mat none does, on the darkest cover 0.07 and more
STEP = 7.0                # difference in colour or brightness across the side of a book whose cover is about as dark as the mat
SMALLEST = 0.0009         # share of the picture: anything smaller is not worth an outline
CELL = 13                 # px: a window that finds a line of the grid nearly everywhere on the open mat, and none on the arm of a clamp
LONG = 0.002              # share of the picture: a thing beside the cover is at least this large
HIDES = 0.012             # share of the cover that a hand may take at its rim before it hides something
SPINE = 0.36              # width over height: narrower than this is a spine
UPRIGHT = 0.78            # wider than this may just as well be an open book
COLOURED = 0.12           # share of the book that is no white paper: without it, it may just as well be a single sheet


def _open(mask: np.ndarray, k: int) -> np.ndarray:
    return cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((k, k), np.uint8))


def _close(mask: np.ndarray, k: int) -> np.ndarray:
    return cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))


def _filled(mask: np.ndarray) -> np.ndarray:
    """Without its holes: a reflection in the middle of a cover is part of it."""
    cs, _ = cv2.findContours(_close(mask, 5), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    whole = np.zeros_like(mask)
    cv2.drawContours(whole, [c for c in cs if cv2.contourArea(c) > 400], -1, 1, -1)
    return cv2.erode(whole, np.ones((3, 3), np.uint8)) | mask


def _sides(mask: np.ndarray) -> np.ndarray | None:
    """Four corners (top left first, clockwise) of the four straight sides laid through the rim of the blob. Of each side only what most of it agrees on
    counts: a hand that bites a piece out of it or a clamp that sticks out does not bend it."""
    pts = cv2.findNonZero(mask)
    if pts is None:
        return None
    (cx, cy), _, angle = cv2.minAreaRect(pts)
    a = np.radians((angle + 45) % 90 - 45)
    R = np.float32([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]])
    H, W = mask.shape
    size = int(np.hypot(H, W)) + 2
    M = np.hstack([R, (np.float32([size / 2, size / 2]) - R @ np.float32([cx, cy]))[:, None]])
    up = cv2.warpAffine(mask, M, (size, size), flags=cv2.INTER_NEAREST) > 0       # the book stands upright
    lines = []
    for turned in (up, up.T):                                                     # left and right side, then upper and lower one
        rows = np.nonzero(turned.any(axis=1))[0]
        if len(rows) < 12:
            return None
        cut = max(2, len(rows) // 20)
        rows = rows[cut:-cut]
        first, last = turned[rows].argmax(axis=1), size - 1 - turned[rows][:, ::-1].argmax(axis=1)
        for at in (first, last):
            i, j = np.triu_indices(min(len(rows), 60), 1)
            pick = np.linspace(0, len(rows) - 1, min(len(rows), 60)).astype(int)
            r, v = rows[pick].astype(np.float64), at[pick].astype(np.float64)
            far = r[j] - r[i] > 0.3 * (r[-1] - r[0])
            slope = (v[j] - v[i])[far] / (r[j] - r[i])[far]                       # every pair of points proposes a line, the one most points lie on wins
            base = v[i][far] - slope * r[i][far]
            near = np.abs(v[None] - slope[:, None] * r[None] - base[:, None]) < 2.0
            best = near[near.sum(axis=1).argmax()]
            lines.append(np.polyfit(r[best], v[best], 1))
    left, right, top, bottom = lines
    out = []
    for (m, b), (n, c) in ((left, top), (right, top), (right, bottom), (left, bottom)):
        y = (n * b + c) / (1 - m * n)                                             # x = m*y + b and y = n*x + c
        out.append([m * y + b, y])
    return (np.float32(out) - M[:, 2]) @ R


def _sharp(bright: np.ndarray, coloured: np.ndarray, light: np.ndarray) -> np.ndarray:
    """The bright patches without the shine of the lamp on the mat."""
    step = cv2.morphologyEx(light, cv2.MORPH_GRADIENT, np.ones((5, 5), np.uint8))
    rim = (cv2.erode(bright, np.ones((3, 3), np.uint8)) == 0) & (bright > 0) & (cv2.dilate(coloured.astype(np.uint8), np.ones((7, 7), np.uint8)) == 0)
    n, lab = cv2.connectedComponents(bright)
    count = np.maximum(1, np.bincount(lab[rim], minlength=n))
    soft = np.bincount(lab[rim & (step < SHARP)], minlength=n) / count > 0.5
    sharp = (bright > 0) & ~soft[lab]
    sure = _open(_close((sharp | coloured).astype(np.uint8), 15), THICK)     # a reflection on the cover fades out too: inside what is certain it stays
    n, lab, st, _ = cv2.connectedComponentsWithStats(sure)
    if n < 2:
        return sharp
    pieces = np.isin(lab, [i for i in range(1, n) if st[i, 4] > 2 * PIECE * st[1:, 4].max()]).astype(np.uint8)
    hull = np.zeros_like(bright)
    cv2.fillConvexPoly(hull, cv2.convexHull(cv2.findNonZero(pieces)), 1)
    return sharp | ((bright > 0) & (hull > 0))


def _off_grid(im: np.ndarray) -> np.ndarray:
    """Where no line of the grid is near."""
    ridge = cv2.morphologyEx(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), cv2.MORPH_TOPHAT, np.ones((7, 7), np.uint8)) > 12
    return (cv2.distanceTransform((~ridge).astype(np.uint8), cv2.DIST_L2, 3) > GRID).astype(np.uint8)


def _without_grid(im: np.ndarray) -> np.ndarray:
    """Where the grid of the mat is interrupted by more than print."""
    away = _off_grid(im)
    return _close(cv2.dilate(away, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * GRID + 1,) * 2)), THICK)


def _on_grid(im: np.ndarray, book: np.ndarray) -> np.ndarray:
    """What lies on the mat beside the book and is as dark as the mat: the lines of the grid are weaker there than round about."""
    lines = cv2.morphologyEx(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), cv2.MORPH_TOPHAT, np.ones((7, 7), np.uint8))
    here = cv2.dilate(lines, np.ones((CELL, CELL), np.uint8)).astype(np.float32)
    mat = (~book).astype(np.float32)
    usual = cv2.blur(here * mat, (121, 121)) / np.maximum(cv2.blur(mat, (121, 121)), 0.02)
    weak = _open(((here < 0.55 * usual) & (usual > 20) & ~book).astype(np.uint8), 3)
    return cv2.dilate(weak, np.ones((CELL, CELL), np.uint8)) & (~book).astype(np.uint8)


def _area(shape: tuple, quad: np.ndarray) -> np.ndarray:
    m = np.zeros(shape[:2], np.uint8)
    cv2.fillConvexPoly(m, np.rint(quad).astype(np.int32), 1)
    return m


def _open_mat(area: np.ndarray, off: np.ndarray) -> bool:
    """Whether an area (its rim left out) shows nothing but the lines of the grid. off: `_off_grid`."""
    inner = cv2.erode(area, np.ones((5, 5), np.uint8)) > 0
    return bool(inner.any()) and float(off[inner].mean()) < ON_MAT


def _strict(quad: np.ndarray, body: np.ndarray, far: np.ndarray, white: np.ndarray, im: np.ndarray) -> np.ndarray:
    """The outline without the mat that a warm lamp has coloured: looked at again more strictly, and what this leaves out has to be open mat."""
    sure = _open(_close(_filled(((body > 0) & ((far > CLEARLY) | (white > 0))).astype(np.uint8)), 15), THICK)
    n, blobs, st, _ = cv2.connectedComponentsWithStats(sure, 8)
    if n < 2:
        return quad
    less = _sides((blobs == 1 + int(st[1:, 4].argmax())).astype(np.uint8))
    if less is None or not np.isfinite(less).all():
        return quad
    whole, left = _area(im.shape, quad), _area(im.shape, less)
    out = whole & (1 - left)
    return less if out.sum() < COLOURS * whole.sum() and _open_mat(out, _off_grid(im)) else quad


def _grow(quad: np.ndarray, lab: np.ndarray, im: np.ndarray) -> np.ndarray:
    """A cover may be dark at one end (a band, a black foot): the sides are followed on as long as inside and outside differ on both of them.
    Not over the open mat: the lamp colours it too, but the lines of its grid go on there."""
    H, W = lab.shape[:2]
    away = None
    lab = cv2.blur(lab, (5, 5))
    for k in range(4):                                            # the side from corner k to k+1 moves outwards
        a, b, a0, b0 = quad[k], quad[(k + 1) % 4], quad[(k + 3) % 4], quad[(k + 2) % 4]
        la, lb = float(np.linalg.norm(a - a0)), float(np.linalg.norm(b - b0))
        if min(la, lb) < 10:
            continue
        t = np.arange(4, max(H, W), 2.0)
        across = (b - a) / max(1.0, float(np.linalg.norm(b - a)))
        good = np.ones(len(t), bool)
        for at, way, inward in ((a, (a - a0) / la, across), (b, (b - b0) / lb, -across)):
            on = at + way * t[:, None]
            good &= (on[:, 0] >= 0) & (on[:, 0] < W) & (on[:, 1] >= 0) & (on[:, 1] < H)
            seen = []
            for sign in (1, -1):
                q = np.rint(on[:, None] + sign * inward * np.float32([5, 9, 13, 17])[:, None]).astype(int)
                good &= ((q[:, 0] >= 0) & (q[:, 0] < (W, H))).all(axis=1)          # (a side that lies on the rim of the picture says nothing)
                seen.append(np.median(lab[np.clip(q[..., 1], 0, H - 1), np.clip(q[..., 0], 0, W - 1)], axis=1))
            good &= np.linalg.norm(seen[0] - seen[1], axis=1) > STEP
        good = cv2.morphologyEx(good.astype(np.uint8)[:, None], cv2.MORPH_CLOSE, np.ones((9, 1), np.uint8))[:, 0] > 0
        far = len(good) if good.all() else int(good.argmin())
        if far >= 12:                                             # (less may be a shadow or the shine of the lamp)
            a1, b1 = a + (a - a0) / la * t[far - 1], b + (b - b0) / lb * t[far - 1]
            away = _off_grid(im) if away is None else away
            if _open_mat(_area(im.shape, np.float32([a1, b1, b, a])), away):
                continue
            quad = quad.copy()
            quad[k], quad[(k + 1) % 4] = a1, b1
    return quad


def _tilt(quad: np.ndarray) -> float:
    """Degrees the book is turned out of the upright: the mean of its left and right side."""
    down = (quad[3] - quad[0]) + (quad[2] - quad[1])
    return round(float(np.degrees(np.arctan2(-down[0], down[1]))), 1)


def apart(img: np.ndarray) -> dict:
    """What is not the mat, at WIDE: fine (1 where something lies on it), skin, white (bright without a colour of its own), and what it was measured from."""
    im = shrink(img, WIDE)
    H, W = im.shape[:2]
    lab = cv2.cvtColor(cv2.morphologyEx(cv2.medianBlur(im, 3), cv2.MORPH_OPEN, np.ones((7, 7), np.uint8)), cv2.COLOR_BGR2LAB).astype(np.float32)
    ring = np.ones((H, W), bool)
    ring[H // 12: -H // 12, W // 12: -W // 12] = False
    mat = np.median(lab[ring], axis=0)
    d = lab - mat
    far = np.sqrt((0.1 * d[..., 0]) ** 2 + d[..., 1] ** 2 + d[..., 2] ** 2)
    skin = cv2.resize(_skin_from_outside(im), (W, H), interpolation=cv2.INTER_LINEAR)
    held = _close(cv2.dilate(skin, np.ones((5, 5), np.uint8)), 25) > 0            # the hands, with the pale spots the lamp leaves on them
    bright = _sharp(((d[..., 0] > BRIGHT) & ~held).astype(np.uint8), (far > DIFFERS) & ~held, lab[..., 0])
    white = bright & (far < DIFFERS)
    fine = _filled((((far > DIFFERS) & ~(held & (skin == 0) & (d[..., 0] > BRIGHT) & (d[..., 2] > 0))) | bright).astype(np.uint8))
    return {"im": im, "lab": lab, "mat": mat, "far": far, "skin": skin, "white": white, "fine": fine.astype(np.uint8)}


def closed_book(small: np.ndarray, sure: bool = False) -> dict | None:
    """{quad, kind, tilt, cut (reaches out of the picture), on (its area), ...} at WIDE, or None. sure: somebody said that a cover or a spine lies there, so it need not prove that it is one."""
    seen = apart(small)
    im, lab, mat, far, skin, white, fine = (seen[k] for k in ("im", "lab", "mat", "far", "skin", "white", "fine"))
    H, W = skin.shape
    free = fine * (cv2.dilate(skin, np.ones((5, 5), np.uint8)) == 0)
    n, blobs, st, _ = cv2.connectedComponentsWithStats(_open(_close(free, 15), THICK), 8)
    if sure and (n < 2 or st[1:, 4].max() < SMALLEST_BOOK * H * W):       # a cover as dark as the mat: it is where the grid is not
        fine = _without_grid(im)
        free = fine * (skin == 0)
        n, blobs, st, _ = cv2.connectedComponentsWithStats(_open(free, THICK + 12), 8)
        for i in range(1, n):                                      # (the table beside the mat has no grid either)
            if st[i, 0] <= 1 or st[i, 0] + st[i, 2] >= W - 1:
                st[i, 4] = 0
    if n < 2:
        return None
    best = 1 + int(st[1:, 4].argmax())
    if st[best, 4] < SMALLEST_BOOK * H * W:
        return None
    body = (blobs == best).astype(np.uint8)
    for i in sorted((i for i in range(1, n) if i != best and st[i, 4] > PIECE * st[best, 4]), key=lambda i: -st[i, 4]):
        both = body | (blobs == i).astype(np.uint8)               # print or a finger across the book can part it: pieces that make one straight-sided thing together belong together
        box = np.zeros((H, W), np.uint8)
        cv2.fillConvexPoly(box, np.rint(cv2.boxPoints(cv2.minAreaRect(cv2.findNonZero(both)))).astype(np.int32), 1)
        if ((fine > 0) | (skin > 0))[box > 0].mean() > FILLED:
            body = both
    quad = _sides(body)
    if quad is None or not np.isfinite(quad).all():
        return None
    quad = _strict(quad, body, far, white, im)
    grown = _grow(quad, lab, im)
    dark = grown is not quad
    quad = grown
    book = np.zeros((H, W), np.uint8)
    cv2.fillConvexPoly(book, np.rint(quad).astype(np.int32), 1)
    on = book > 0
    if on.sum() < SMALLEST_BOOK * H * W:
        return None
    filled = 1.0 if dark else float(((_close(free, 15) > 0) | (skin > 0))[on].mean())
    sides = [float(np.linalg.norm(quad[(k + 1) % 4] - quad[k])) for k in range(4)]
    aspect = (sides[0] + sides[2]) / max(1.0, sides[1] + sides[3])
    coloured = float(1 - white[on & (skin == 0)].mean()) if (on & (skin == 0)).any() else 0.0
    x, y, w, h = cv2.boundingRect(body)
    out = {"quad": quad, "box": np.float32([[x, y], [x + w, y + h]]), "aspect": aspect, "filled": filled, "coloured": coloured, "kind": "spine" if aspect < SPINE else "cover", "tilt": _tilt(quad), "cut": bool((quad < 2).any() or (quad[:, 0] > W - 3).any() or (quad[:, 1] > H - 3).any()),
           "im": im, "on": on, "differs": far > DIFFERS, "skin": skin, "lab": lab, "light": lab[..., 0], "mat": float(mat[0])}
    if filled < (0.7 if sure else FILLED) or not (sure or (aspect < UPRIGHT and coloured > COLOURED)):
        return None
    return out


def _box(points: np.ndarray, cell: float | None) -> list | None:
    if not cell:
        return None
    (_, _), (w, h), _ = cv2.minAreaRect(points.astype(np.float32))
    return [round(min(w, h) / cell, 1), round(max(w, h) / cell, 1)]


def things_at(c: dict, cell: float | None) -> list:
    """What holds the closed book or lies on it: hands, clamps (the coloured tip and the dark body as one thing), and reflections that hide print."""
    im, on, skin, lab = c["im"], c["on"], c["skin"], c["lab"]
    H, W = on.shape
    book = on.astype(np.uint8)
    reach = cv2.dilate(book, np.ones((9, 9), np.uint8)) > 0
    deep = cv2.erode(book, np.ones((9, 9), np.uint8)) > 0
    near = cv2.dilate(book, np.ones((25, 25), np.uint8)) > 0
    pale = ((lab[..., 1] > 134) & (lab[..., 2] > 130) & c["differs"] | (c["light"] > c["mat"] + 2 * BRIGHT)) & ~reach     # palm and fingertips under the lamp are paler than what counts as skin: they belong to the hand they hang on
    hand = _close(skin, 25) & ~(deep & (skin == 0)).astype(np.uint8)
    for m in _blobs(_open((pale & (hand == 0)).astype(np.uint8), 7), SMALLEST):
        if (cv2.dilate(m.astype(np.uint8), np.ones((9, 9), np.uint8))[hand > 0] > 0).sum() > 30:
            hand[m] = 1
    found = []
    hand = _open(_close(hand, 9), 11)                              # (a strip of brown table that hangs on a finger goes)
    for m in _blobs(hand, SMALLEST):
        x, y, w, h = cv2.boundingRect(m.astype(np.uint8))
        if (m & reach).any() or (m.mean() > 0.004 and min(w, h) > 0.07 * H):                       # (a brown table beside the mat is a strip along the rim of the picture)
            found.append((m, "hand"))
    beside = ~reach & (cv2.dilate(hand, np.ones((9, 9), np.uint8)) == 0)
    colour = _open((c["differs"] & beside).astype(np.uint8), 5)
    dark = _on_grid(im, reach) & beside.astype(np.uint8)
    for m in _blobs(_close(colour | dark, 9), SMALLEST):           # beside the book only what touches it: the rest of the table is nobody's business
        x, y, w, h = cv2.boundingRect(m.astype(np.uint8))
        touch = m & near
        along = touch.sum() / 8.0                                  # how long it runs along the side: a shadow or the block of pages does so for long
        if not touch.any() or along > 0.2 * np.sqrt(on.sum()) or m.sum() < LONG * m.size or x <= 1 or y <= 1 or y + h >= H - 1 or x + w >= W - 1:
            continue
        tipped = False
        spot = cv2.dilate(touch.astype(np.uint8), np.ones((61, 61), np.uint8)) > 0
        cover = np.median(lab[spot & deep], axis=0) if (spot & deep).any() else None
        if cover is not None:                                      # the tip lies on the cover: what has another colour there and hangs on the body
            tip = _open((spot & on & (np.linalg.norm(lab - cover, axis=2) > 40)).astype(np.uint8), 5)
            for t in _blobs(tip, 0.0002):
                if t.mean() < 0.004 and (t & (cv2.dilate(m.astype(np.uint8), np.ones((25, 25), np.uint8)) > 0)).any():
                    m, tipped = _close((m | t).astype(np.uint8), 25) > 0, True
        found.append((m, "clamp" if tipped else "coloured" if (colour > 0)[m].mean() > 0.4 else "dark"))
    glare = cv2.resize(glare_map(im), (W, H), interpolation=cv2.INTER_NEAREST) > 0
    glare = _close(cv2.dilate((glare & deep & (hand == 0)).astype(np.uint8), np.ones((7, 7), np.uint8)), 35)      # (one lamp often leaves two spots)
    if glare.sum() < 0.25 * on.sum():                              # more than that is a white cover, too brightly lit
        found += [(m & on, "glare") for m in _blobs(glare, SMALLEST)]
    hides = HIDES * (4 if c["kind"] == "spine" else 1)             # (a spine has to be held)
    out = []
    for m, kind in found:
        cs, _ = cv2.findContours(m.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        k = max(cs, key=cv2.contourArea)
        line = cv2.approxPolyDP(k, 0.003 * cv2.arcLength(k, True), True).reshape(-1, 2)
        if len(line) < 3:
            continue
        share = float((m & on).sum() / max(1, on.sum()))
        out.append({"kind": kind, "on": "print" if kind == "glare" or share > hides else "edge", "poly": (line / [W, H]).round(4).tolist(), "cm": _box(k.reshape(-1, 2), cell), "share": round(100 * share, 1)})
    return sorted(out, key=lambda o: (o["on"] != "print", -o["share"]))[:12]


def _blobs(mask: np.ndarray, least: float) -> list:
    n, lab, st, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), 8)
    return [lab == i for i in range(1, n) if st[i, 4] >= least * mask.size]
