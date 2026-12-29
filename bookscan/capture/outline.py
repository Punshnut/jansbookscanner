"""The outline of the book in the live picture: four gentle edges instead of a rubber band around everything bright.

A rubber band (convex hull) cuts across the dip at the gutter and is pulled out to every sleeve that touches the paper. Here each edge is a smooth
curve that most of the measured places agree on. Where the paper is seen close to that curve the outline follows the paper; where a hand hides the edge or a
sleeve lengthens it, the curve bridges the gap.
"""
from __future__ import annotations

import cv2
import numpy as np

NEAR = 0.005       # share of the width: a measured place this close to the curve agrees with it
FOLLOW = 0.007     # share of the width: this close the outline follows the paper itself
AGREE = 0.35       # at least this share of the places has to agree, else the edge is not known
GAP = 0.004        # share of the width: dark gaps up to this are print or dirt (the paper itself comes already closed)
CORNER = 0.075     # share of the width: so far from a corner the paper may be rounded off
TRIES = 150
TINTED = 0.3       # between the table (0) and the paper (1): from this brightness on it is still paper, printed grey (a band across the head of the page)
STRIP = 0.03       # share of the width: a dark strip at least this long at the end of the page parts it from what lies beside it (a laptop, a sleeve)
ZONE = 0.07        # share of the height: so far inwards such a strip is looked for
BOW = 0.012        # share of the width: a side of the book is bent by no more than this
ARCH = 0.05        # share of the width: and the upper or lower edge of a page arches by no more than this
MEET = 0.05        # share of the height: at the gutter the edges of the two pages lie no further apart
CLEAR = 70         # grey levels between table and paper from which that can be told


def _gaps(dark: np.ndarray, y0: float, y1: float) -> np.ndarray:
    """The dark strips that run along the upper and the lower end of the body (rows y0 to y1): between the book and a bright thing right beside it."""
    H, W = dark.shape
    out = cv2.morphologyEx(dark, cv2.MORPH_OPEN, np.ones((2, int(STRIP * W)), np.uint8))
    out[int(max(0, y0 + ZONE * H)):int(max(0, y1 - ZONE * H))] = 0         # (further inside it is a picture, not the end of the page)
    return out


def with_tinted(small: np.ndarray, bare: np.ndarray, body: np.ndarray) -> np.ndarray:
    """The paper with its parts printed in grey (0/1): what reaches the edge of the page there is darker than paper, but far brighter than the table."""
    H, W = bare.shape
    v, sat = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), cv2.cvtColor(small, cv2.COLOR_BGR2HSV)[..., 1]
    beside = cv2.dilate(bare, np.ones((int(0.03 * W) | 1,) * 2, np.uint8)) == 0
    m = (bare > 0).astype(np.uint8)
    if beside.sum() < 0.02 * H * W or not body.any():
        return m
    table, paper = float(np.median(v[beside])), float(np.median(v[body > 0]))
    if paper - table < CLEAR:
        return m
    grey = ((v > table + TINTED * (paper - table)) & (sat < 60)).astype(np.uint8)
    grey = cv2.morphologyEx(grey, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))       # (the lines of a cutting mat are thinner)
    m |= grey
    dark = (v < table + 0.25 * (paper - table)).astype(np.uint8)
    ys, xs = np.nonzero(body)
    (y0, y1), (x0, x1) = np.percentile(ys, [1, 99]), np.percentile(xs, [1, 99])
    m[(_gaps(dark, y0, y1) | _gaps(dark.T.copy(), x0, x1).T) > 0] = 0
    return m


def _curve(t: np.ndarray, v: np.ndarray, degree: int, near: float, lean: float | None = None, bow: float = np.inf):
    """The polynomial most places agree on, continued straight on beyond the outermost of them
    (leaning by `lean` if that is known), bent by no more than `bow`; None if too few agree."""
    ok = np.isfinite(v)
    if ok.sum() < 12:
        return None
    a, b = t[ok], v[ok]
    least = max(12, AGREE * max(len(a), len(t) / 2))
    mid, half = (t[0] + t[-1]) / 2, max(1.0, (t[-1] - t[0]) / 2)
    X = np.vander((a - mid) / half, degree + 1)
    rng = np.random.default_rng(1)                               # the same picture gives the same outline
    n, pick = len(a), []
    for lo, hi in ((0, n), (0, 3 * n // 4), (n // 4, n)):        # over the whole edge, and with one end left out: that quarter may be all sleeve
        bands = np.array_split(np.arange(lo, hi), degree + 1)    # one place out of each stretch: a curve through neighbours says nothing
        pick.append(np.stack([rng.choice(s, TRIES // 3) for s in bands], axis=1))
    pick = np.concatenate(pick)
    A = X[pick]
    good = np.abs(np.linalg.det(A)) > 1e-4
    if not good.any():
        return None
    C = np.linalg.solve(A[good], b[pick][good][..., None])[..., 0]
    C = C[np.abs(C[:, :-2]).sum(axis=1) <= bow]
    if not len(C):
        return None
    on = np.abs(C @ X.T - b) < near
    best = on[(on.sum(axis=1) - 40 * np.abs(C[:, :-2]).sum(axis=1) / (half + 1)).argmax()]     # of two equal ones the straighter
    for _ in range(2):
        if best.sum() < least:
            return None
        c = np.linalg.lstsq(X[best], b[best], rcond=None)[0]
        best = np.abs(X @ c - b) < near
    if best.sum() < least:
        return None
    lo, hi = (a[best].min() - mid) / half, (a[best].max() - mid) / half
    slope = np.polyder(c)

    def at(x):
        u = (np.asarray(x, float) - mid) / half
        w = np.clip(u, lo, hi)
        return np.polyval(c, w) + (np.polyval(slope, w) if lean is None else lean * half) * (u - w)
    return at


def _ends(m: np.ndarray, start: int, gap: int) -> tuple[np.ndarray, np.ndarray]:
    """For each column of the mask: where the paper around the row `start` begins and ends (nan: no paper there)."""
    H, W = m.shape
    bridged = cv2.morphologyEx(np.pad(m, ((gap, gap), (0, 0))), cv2.MORPH_CLOSE, np.ones((gap, 1), np.uint8))[gap:-gap] > 0
    rows = np.arange(H)[:, None]
    dark_up = np.where(~bridged & (rows < start), rows, -1).max(axis=0)
    dark_down = np.where(~bridged & (rows > start), rows, H).min(axis=0)
    first, last = dark_up + 1.0, dark_down - 1.0
    none = ~bridged[start]
    first[none] = last[none] = np.nan
    return first, last


def _uncovered(e: np.ndarray, hand: np.ndarray) -> np.ndarray:
    """The edge places without those a hand lies at: there the paper ends at the hand, not at its own edge."""
    n = np.arange(len(e))
    at = np.clip(np.nan_to_num(e), 0, hand.shape[0] - 1).astype(int)
    return np.where(hand[at, n] > 0, np.nan, e)


def _followed(t, v, fit, reach):
    """The measured edge where it runs beside the curve, else the curve."""
    d = v - fit
    d = np.where(np.isfinite(d) & (np.abs(d) < reach), d, 0.0).astype(np.float32)
    return fit + cv2.GaussianBlur(cv2.medianBlur(d.reshape(1, -1), 5), (25, 1), 0).ravel()


def _from_neighbour(fits: list, seam: float, tilt: float, H: int) -> list:
    """Two pages meet at the gutter. Where the lower (or upper) edge of one is hidden, or runs along a sleeve far outside the other page, it is the
    neighbour's edge mirrored at the gutter (`tilt`: how much the whole book leans, that is not mirrored)."""
    fits = [list(f) for f in fits]
    for k in (0, 1):
        ends = [f[k](seam) if f[k] else None for f in fits]
        if None not in ends and abs(ends[0] - ends[1]) > MEET * H:
            ends[int(np.argmax([abs(e - H / 2) for e in ends]))] = None      # the one further out is no edge of the book
        for i in (0, 1):
            if ends[i] is None and ends[1 - i] is not None:
                fits[i][k] = lambda x, f=fits[1 - i][k]: f(2 * seam - x) - 2 * tilt * (x - seam)
    return fits


def book_outline(small: np.ndarray, bare: np.ndarray, body: np.ndarray, skin: np.ndarray, fold: tuple | None) -> np.ndarray | None:
    """The closed outline (points in pixels) of the book, or None if its edges are not clear enough.

    small: the colour picture; bare: the paper without hands; body: its solid parts, without what only hangs on by a narrow neck; skin: the hands; fold: (a, b) of the gutter
    x = a*y + b, or None for one single sheet.
    """
    H, W = bare.shape
    ys, xs = np.nonzero(body)
    if len(ys) < 0.02 * H * W:
        return None
    m = with_tinted(small, bare, body)
    m[skin > 0] = 1                                              # (a hand on the page parts nothing; where the page ends at a hand, no edge is seen)
    near, gap = NEAR * W, int(GAP * W) | 1
    cy, cx = int(np.median(ys)), int(np.median(xs))
    left = _ends(m.T, int(np.clip(fold[0] * cy + fold[1] - 0.05 * W, 0, W - 1)) if fold else cx, gap)[0]
    right = _ends(m.T, int(np.clip(fold[0] * cy + fold[1] + 0.05 * W, 0, W - 1)) if fold else cx, gap)[1]
    hand = cv2.dilate((skin > 0).astype(np.uint8), np.ones((15, 15), np.uint8))
    left, right = _uncovered(left, hand.T), _uncovered(right, hand.T)
    y0, y1 = (int(v) for v in np.percentile(ys, [3, 97]))
    rows = np.arange(y0, y1 + 1, 4)
    lean = fold[0] if fold else None                             # (a side that a hand hides runs on as the gutter does)
    sides = [_curve(rows, e[rows], 2, near, lean, BOW * W) or _curve(rows, e[rows], 2, 2 * near, lean, BOW * W) for e in (left, right)]
    if None in sides:
        return None
    x0, x1 = int(max(0, sides[0](cy))), int(min(W - 1, sides[1](cy)))
    seam = fold[0] * cy + fold[1] if fold else None
    parts = [(x0, int(seam) - 3), (int(seam) + 3, x1)] if fold and x0 + 0.1 * W < seam < x1 - 0.1 * W else [(x0, x1)]
    allx, ally = np.arange(W), np.arange(H)
    first, last = (_uncovered(e, hand) for e in _ends(m, cy, gap))
    fits = []
    for a, b in parts:
        cols = np.arange(a, b + 1, 4)
        fits.append([_curve(cols, e[cols], 3 if len(parts) == 2 else 2, near, None, ARCH * W) for e in (first, last)])
    if len(parts) == 2:
        fits = _from_neighbour(fits, seam, fold[0], H)
    if any(None in f for f in fits):
        return None
    top, bottom = np.zeros(W), np.zeros(W)
    for i, (a, _) in enumerate(parts):
        here = slice(0 if i == 0 else a - 3, W)
        top[here], bottom[here] = fits[i][0](allx[here]), fits[i][1](allx[here])
    lx, rx = sides[0](ally), sides[1](ally)
    reach = FOLLOW * W
    top, bottom = _followed(allx, first, top, reach), _followed(allx, last, bottom, reach)
    lx, rx = _followed(ally, left, lx, reach), _followed(ally, right, rx, reach)
    X, Y = np.meshgrid(allx, ally)
    page = ((Y >= top[None]) & (Y <= bottom[None]) & (X >= lx[:, None]) & (X <= rx[:, None])).astype(np.uint8)
    # corners that are rounded or bent away: there the paper itself decides, unless a hand lies on it
    r = int(CORNER * W)
    seen = cv2.dilate(skin.astype(np.uint8), np.ones((2 * (r // 2) + 1,) * 2, np.uint8)) if skin.any() else skin
    for ex, ey in ((lx, top), (rx, top), (lx, bottom), (rx, bottom)):
        x, y = float(ex[cy]), 0.0
        for _ in range(4):                                       # where the two edges meet
            y = float(ey[int(np.clip(x, 0, W - 1))])
            x = float(ex[int(np.clip(y, 0, H - 1))])
        box = np.s_[max(0, int(y) - r):max(0, int(y) + r), max(0, int(x) - r):max(0, int(x) + r)]
        if page[box].size and not seen[box].any() and m[box].sum() > 0.6 * page[box].sum():
            page[box] &= m[box]
    page = cv2.morphologyEx(page, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
    cs, _ = cv2.findContours(page, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    c = max(cs, key=cv2.contourArea, default=None)
    if c is None or (page & (body > 0)).sum() < 0.75 * (body > 0).sum():
        return None
    return cv2.approxPolyDP(c, 0.0012 * W, True).reshape(-1, 2).astype(np.float32)
