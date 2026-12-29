"""Page geometry: find book/gutter, text lines + edges, curvature model, dewarping.

Physical model (see dewarp.md): the page is a cylindrical surface Z(X) under a pinhole camera.
A point (x0, y0) of the flat page appears in the image at
    p = c + k(x0) * (p0 - c),   k = D / (D - Z)  (>= 1, the page rises towards the camera)
Text lines and page edges are lines of constant y0. Their curvature in the image yields k(x0);
the arc length of the surface gives the horizontal stretch when unrolling.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict

import cv2
import numpy as np
from scipy.interpolate import BSpline
from scipy.optimize import least_squares

ANALYSIS_W = 2304      # working width for the analysis (half of 4608)
N_BASIS = 7            # spline basis functions for k(t)


_PIECES: dict = {}


def _pieces(n: int, deg: int):
    """The basis as one cubic per knot span: (span starts, coefficients [span, power, function]). Worked out once."""
    key = (n, deg)
    if key not in _PIECES:
        inner = np.linspace(0, 1, n - deg + 1)
        knots = np.r_[[0] * deg, inner, [1] * deg]
        starts = inner[:-1]
        u = np.linspace(0.0, 1.0, deg + 1)[:-1] if deg > 0 else np.array([0.0])
        u = np.append(u, 1.0)[: deg + 1] * (inner[1] - inner[0]) * 0.999
        vander = np.vander(u, deg + 1, increasing=True)                    # exact: each span holds a polynomial of degree deg
        coef = np.empty((len(starts), deg + 1, n))
        for j, t0 in enumerate(starts):
            vals = BSpline.design_matrix(np.clip(t0 + u, 0, 1 - 1e-9), knots, deg).toarray()
            coef[j] = np.linalg.solve(vander, vals)
        _PIECES[key] = (starts, coef)
    return _PIECES[key]


def _bspline_basis(t: np.ndarray, n: int = N_BASIS, deg: int = 3) -> np.ndarray:
    """All basis functions at t in [0, 1] (clamped uniform B-spline), several times faster than the general routine."""
    starts, coef = _pieces(n, deg)
    t = np.asarray(t, float)
    bad = ~np.isfinite(t)
    t = np.clip(np.where(bad, 0.0, t), 0, 1 - 1e-9)
    span = np.minimum((t * len(starts)).astype(int), len(starts) - 1)
    x = (t - starts[span])[:, None]
    c = coef[span]                                                       # [points, power, function]
    B = c[:, deg]
    for k in range(deg - 1, -1, -1):                                     # Horner
        B = B * x + c[:, k]
    B[bad] = 0.0
    return B


@dataclass
class PageModel:
    """Geometric description of one page in a capture, and everything needed to flatten it.

    The page is modelled as a bent sheet: a horizontal magnification k(x, y), a spline along the width plus a linear
    term over the height, derived from the curvature of the text lines. Serialisable, so it can be cached as JSON.
    """
    part: str                      # F | L | R
    ok: bool = True
    # everything in analysis coordinates (image rotated by theta, centre c)
    scale: float = 0.5             # analysis / original
    theta: float = 0.0             # rotation in degrees (image -> straight)
    cx: float = 0.0
    cy: float = 0.0
    x_spine: float = 0.0           # flat x0 coordinate at the gutter (left edge for F)
    x_outer: float = 0.0           # flat x0 coordinate at the outer edge
    y_top: float = 0.0
    y_bottom: float = 0.0
    coef: list = field(default_factory=lambda: [0.0] * (2 * N_BASIS))   # k = 1 + B(t)·(a + yn·b)
    yscale: float = 1.0            # normalisation for yn = (y0 - cy) / yscale
    side_spine: list = field(default_factory=list)   # page edge at the gutter: x = a*y + b (rotated image)
    side_outer: list = field(default_factory=list)   # outer edge: x = a*y + b
    focal: float = 0.0             # focal length in analysis pixels
    n_lines: int = 0
    edges: dict = field(default_factory=dict)  # top/bottom/outer/spine: bool
    rms: float = 0.0
    rms_typical: float = 0.0       # the middle line's error: listings, tables and diagrams add lines that are not text and do not drag it
    source: str = "lines"          # lines | edges | prior | flat
    image_frac: float = 0.0
    curvature: float = 0.0         # max k - 1
    pose: dict = field(default_factory=dict)
    fold: list = field(default_factory=list)   # the gutter as a line x = a*y + b in the rotated image

    def k(self, x0: np.ndarray, y0=None) -> np.ndarray:
        """Magnification k(x0, y0): cylinder (a) plus a linear change over the height (b, cone/tilt)."""
        t = (np.asarray(x0) - self.x_spine) / (self.x_outer - self.x_spine + 1e-9)
        c = np.asarray(self.coef)
        if len(c) == N_BASIS:
            c = np.r_[c, np.zeros(N_BASIS)]
        B = _bspline_basis(np.ravel(t))
        ka = B @ c[:N_BASIS]
        kb = B @ c[N_BASIS:]
        if y0 is None:
            return 1.0 + ka.reshape(np.shape(t))
        yn = (np.ravel(np.broadcast_to(y0, np.shape(t))) - self.cy) / self.yscale
        return (1.0 + ka + yn * kb).reshape(np.shape(t))

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d):
        return cls(**d)


# ---------------------------------------------------------------- analysis basics

def _rot(pts: np.ndarray, deg: float, c: tuple[float, float]) -> np.ndarray:
    a = np.deg2rad(deg)
    R = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
    return (pts - c) @ R.T + c


def is_colorful(small: np.ndarray) -> bool:
    """Colour-printed book page (poster, full-page photo): the paper mask with a saturation limit is much smaller than without."""
    a1 = float((_paper_mask(small, True) > 0).mean())
    if a1 >= 0.45:
        return False
    m2 = _paper_mask(small, False)
    a2 = float((m2 > 0).mean())
    return a2 > 0.08 and a1 < 0.6 * a2


def paper_mask(small: np.ndarray) -> np.ndarray:
    """Book area: bright, weakly saturated paper. If the page is colour-printed (poster, full-page photo) this mask
    shrinks strongly - then the purely brightness-based mask is used, provided it yields a compact, rectangular area."""
    m1 = _paper_mask(small, True)
    a1 = float((m1 > 0).mean())
    if a1 < 0.45:
        m2 = _paper_mask(small, False)
        a2 = float((m2 > 0).mean())
        if a2 > 0.08 and a1 < 0.6 * a2:
            cs, _ = cv2.findContours(m2, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            if cs:
                c = max(cs, key=cv2.contourArea)
                (_, _), (rw, rh), _ = cv2.minAreaRect(c)
                if cv2.contourArea(c) / max(1.0, rw * rh) > 0.8:
                    return m2
    return m1


def _paper_mask(small: np.ndarray, use_sat: bool) -> np.ndarray:
    """Segment the paper: Otsu on brightness (optionally low saturation, no skin), morphology, large components, filled."""
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    v = cv2.GaussianBlur(hsv[..., 2], (9, 9), 0)
    t, _ = cv2.threshold(v, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    m = ((v > t) & ((hsv[..., 1] < 90) if use_sat else True)).astype(np.uint8) * 255
    if use_sat:       # a hand holding the book is bright and only weakly saturated too, but reddish - paper is not
        cr = cv2.cvtColor(small, cv2.COLOR_BGR2YCrCb)[..., 1]
        m[(cr >= 137) & (hsv[..., 1] >= 50)] = 0
    k = max(5, small.shape[1] // 150)
    # close text into paper, then remove thin bright structures (grid of a cutting mat, print on the mat)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((k * 2, k * 2), np.uint8))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((k * 3, k * 3), np.uint8))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(m)
    if n <= 1:
        return np.zeros_like(m)
    # all large components (two pages can be separated by the gutter shadow)
    areas = stats[1:, cv2.CC_STAT_AREA]
    keep = [i + 1 for i, a in enumerate(areas) if a > 0.15 * areas.max()]
    out = np.isin(lab, keep).astype(np.uint8) * 255
    # fill holes (pictures, dark print): fill the convex hull of each component row by row
    filled = out.copy()
    cnts, _ = cv2.findContours(out, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(filled, cnts, -1, 255, -1)
    return filled


def head_band(small: np.ndarray, paper: np.ndarray) -> np.ndarray:
    """A printed grey band along the head of the page (running head and page number on it) is darker than the paper, so the
    paper mask ends below it. What lies directly above the paper, is clearly lighter than the mat and wide enough belongs
    to the page. Kept apart from the paper mask: the lines are looked for on the white paper, the upper edge on both together."""
    none = np.zeros_like(paper)
    if not paper.any() or paper.all():
        return none
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    v = cv2.GaussianBlur(hsv[..., 2], (9, 9), 0)
    sheet, ground = float(np.median(v[paper > 0])), float(np.median(v[paper == 0]))
    if sheet - ground < 60:
        return none
    k = max(5, small.shape[1] // 150)
    band = ((v > ground + 0.3 * (sheet - ground)) & (hsv[..., 1] < 60)).astype(np.uint8) * 255
    band = cv2.morphologyEx(band, cv2.MORPH_OPEN, np.ones((k * 2, k * 2), np.uint8))     # grid lines of the mat go
    reach = max(3, int(0.045 * paper.shape[1]))
    above = cv2.dilate(paper, np.ones((reach, 1), np.uint8), anchor=(0, 0))             # grows upwards only
    H, W = paper.shape
    ys = np.nonzero(paper.any(axis=1))[0]
    height = ys[-1] - ys[0]
    grey = band & ~paper
    grey[int(ys[0] + 0.2 * height):] = 0                                                # not a sleeve beside the book
    strip = cv2.morphologyEx(grey & above, cv2.MORPH_OPEN, np.ones((1, int(0.03 * W)), np.uint8))      # nor the narrow cut edge of the other pages at the side
    n, lab, st, _ = cv2.connectedComponentsWithStats(strip)
    wide = [i for i in range(1, n) if st[i, cv2.CC_STAT_WIDTH] >= 0.12 * W]
    if not wide:
        return none
    out = np.isin(lab, wide).astype(np.uint8) * 255
    # the box with the number of the chapter hangs from the band, deeper than `reach`: between two stretches of the band, or beside one, what is grey
    # below the line of its upper edge belongs to it as well, and so does the white number inside
    cols = np.nonzero(out.any(axis=0))[0]
    line = np.interp(np.arange(W), cols, out.argmax(axis=0)[cols])
    line = cv2.medianBlur(line.astype(np.float32).reshape(1, -1), 5).ravel()
    reach_x = int(0.1 * W)
    zone = (np.arange(H)[:, None] >= line[None, :] - 0.01 * W) & (np.arange(W) >= cols[0] - reach_x)[None, :] & (np.arange(W) <= cols[-1] + reach_x)[None, :]
    whole = cv2.morphologyEx(((paper > 0) | (out > 0) | ((grey > 0) & zone)).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    cs, _ = cv2.findContours(whole, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(whole, [max(cs, key=cv2.contourArea)], -1, 1, -1)
    more = (whole > 0) & (paper == 0) & zone
    more[int(ys[0] + 0.2 * height):] = False
    return (more | (out > 0)).astype(np.uint8) * 255


def notch_spine(mask: np.ndarray) -> tuple[float, float, float] | None:
    """Gutter from the outline of the open book: both pages bulge up towards the fold, so the top edge dips and the
    bottom edge rises in a V-shaped notch there. Unlike shadows and text gaps this does not depend on the print, a
    hand holding the book or a blank page. Returns (a, b, depth in px) for x = a*y + b, or None.
    """
    m = mask > 0
    H, W = m.shape
    has = m.sum(axis=0) > 0.25 * H
    r, near, smooth = int(W * 0.095), int(W * 0.039), 9
    edges = []
    for y_edge, sign in ((m.argmax(axis=0), 1.0), (H - 1 - m[::-1].argmax(axis=0), -1.0)):
        e = np.convolve(np.where(has, y_edge, 0) * sign, np.ones(smooth) / smooth, "same")   # notch = local maximum
        depth = np.zeros(W)
        for x in range(max(r, int(W * 0.3)), min(W - r, int(W * 0.7))):
            if has[x - r:x + r].all():
                depth[x] = min(e[x] - e[x - r:x].min(), e[x] - e[x:x + r].min())
        found = []
        for x in np.argsort(depth)[::-1]:
            if depth[x] <= W * 0.0018 or len(found) == 4:
                break
            tip = x - near + int(np.argmax(e[x - near:x + near]))        # deepest point of this notch
            if all(abs(tip - f[0]) > W * 0.026 for f in found):
                found.append((tip, float(depth[x]), float(abs(e[tip]))))
        edges.append(found)
    cols = np.nonzero(has)[0]
    if len(cols) < 2:
        return None
    centre, width = (cols[0] + cols[-1]) / 2, cols[-1] - cols[0]      # a weight on the outline also makes a notch,
    pairs = [(t, b) for t in edges[0] for b in edges[1]               # but the fold is never far from the middle
             if abs(t[0] - b[0]) < W * 0.048 and b[2] - t[2] > H * 0.3 and abs((t[0] + b[0]) / 2 - centre) < 0.18 * width]
    if not pairs:
        return None
    (tx, td, ty), (bx, bd, by) = max(pairs, key=lambda p: p[0][1] + p[1][1])
    a = (bx - tx) / (by - ty)
    return float(a), float(tx - a * ty), td + bd


def fold_evidence(gray: np.ndarray, mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(crease, ink) maps: how much a pixel looks like the thin dark line between the pages / like a letter."""
    H, W = gray.shape
    g = gray.astype(np.float32)
    k = max(3, int(W * 0.004)) | 1
    low = cv2.erode(g, np.ones((1, 5), np.uint8))                      # darkest pixel within +-2 px
    crease = np.clip(cv2.blur(g, (4 * k + 1, 1)) - low - 6, 0, 40) / 40
    bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 15)
    bw[mask == 0] = 0
    n, lab, st, _ = cv2.connectedComponentsWithStats(bw, connectivity=8)
    letter = (st[:, cv2.CC_STAT_HEIGHT] < H * 0.035) & (st[:, cv2.CC_STAT_WIDTH] < W * 0.05) & (st[:, cv2.CC_STAT_AREA] >= 6)
    letter &= st[:, cv2.CC_STAT_HEIGHT] < 3.5 * np.maximum(1, st[:, cv2.CC_STAT_WIDTH])     # not a piece of the crease
    letter[0] = False
    ink = cv2.dilate(letter[lab].astype(np.uint8), np.ones((3, 7), np.uint8))
    return crease, ink.astype(np.float32)


def refine_fold(gray: np.ndarray, mask: np.ndarray, a0: float, b0: float) -> tuple[float, float]:
    """The gutter line near a first estimate that runs through no print and follows the visible crease best.

    The outline of the book or a shadow alone can be a few millimetres off; a cut there destroys the ends of all lines.
    """
    H, W = gray.shape
    rows = np.nonzero(mask.any(axis=1))[0]
    if len(rows) < 100:
        return a0, b0
    crease, ink = fold_evidence(gray, mask)
    ys = np.arange(int(rows[0] + 0.05 * len(rows)), int(rows[-1] - 0.05 * len(rows)), 3)
    ym = float(ys.mean())
    x0 = a0 * ym + b0
    mids = np.arange(x0 - W * 0.03, x0 + W * 0.03 + 1, 1.0)
    best = (-1e9, a0, b0)
    for a in np.arange(a0 - 0.05, a0 + 0.0501, 0.0025):
        X = np.clip(np.rint(mids[:, None] + a * (ys - ym)[None, :]).astype(int), 0, W - 1)
        Y = np.broadcast_to(ys, X.shape)
        score = (8.0 * crease[Y, X].mean(axis=1) - 120.0 * ink[Y, X].mean(axis=1)
                 - 0.6 * ((mids - x0) / (W * 0.02)) ** 2 - 0.4 * ((a - a0) / 0.03) ** 2)
        i = int(np.argmax(score))
        if score[i] > best[0]:
            best = (float(score[i]), float(a), float(mids[i] - a * ym))
    return best[1], best[2]


# ---------------------------------------------------------------- choosing the gutter among candidates
# weights of the rating, fitted on gutter positions read by hand from real captures (see tests/test_gutter.py)
FOLD_W = {"rise": 3.0, "run": 2.0, "one_sided": 1.0, "thirds": 1.0, "strength": 0.5, "covered": 2.0,
          "print": 2.0, "slope": 0.5, "outline": 0.5, "through_picture": 2.0}


def _fold_maps(gray: np.ndarray, mask: np.ndarray) -> dict[str, np.ndarray]:
    """What the rating reads along a line: `sharp` (a sharp step or thin dark line that is not print), its `strength`,
    `up`/`down` (the step goes dark to light / light to dark), `crease` and `ink` (see fold_evidence).

    The fold is where one page ends and the other begins: a sharp change from shadow to paper over the whole height of
    the book, always in the same direction. A cast shadow is a soft ramp and stays below the thresholds, and the edges
    of letters and pictures change their direction from row to row.
    """
    H, W = gray.shape
    g = cv2.GaussianBlur(gray, (3, 3), 0).astype(np.float32)
    step = np.zeros_like(g)
    step[:, 3:-3] = g[:, 6:] - g[:, :-6]
    ridge = np.clip(cv2.blur(g, (13, 1)) - g, 0, None)
    bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 15)
    bw[mask == 0] = 0
    n, lab, st, _ = cv2.connectedComponentsWithStats(bw, connectivity=8)
    letter = (st[:, cv2.CC_STAT_HEIGHT] < H * 0.022) & (st[:, cv2.CC_STAT_HEIGHT] >= 8) & (st[:, cv2.CC_STAT_WIDTH] < W * 0.05) & (st[:, cv2.CC_STAT_AREA] >= 10)
    letter[0] = False
    near = cv2.dilate(letter[lab].astype(np.uint8), np.ones((5, 15), np.uint8)) > 0
    off_print = ~near & (mask > 0)
    wide = np.ones((1, 5), np.uint8)
    crease, ink = fold_evidence(gray, mask)
    strength = (np.clip(np.maximum(np.abs(step), 2 * ridge), 0, 40) / 40 * ~near).astype(np.float32)
    return {"sharp": cv2.dilate((((np.abs(step) > 7) | (ridge > 5)) & off_print).astype(np.float32), wide),
            "strength": cv2.dilate(strength, wide),
            "up": cv2.dilate(((step > 5) & off_print).astype(np.float32), wide),
            "down": cv2.dilate(((step < -5) & off_print).astype(np.float32), wide),
            "crease": crease, "ink": ink}


def _polish(maps: dict, ys: np.ndarray, a0: float, b0: float) -> tuple[float, float]:
    """Move a candidate by a few pixels onto the edge it was aiming at, keeping clear of print."""
    W = maps["sharp"].shape[1]
    ym = float(ys.mean())
    x0 = a0 * ym + b0
    mids = x0 + np.arange(-12, 12.5, 1.0)
    best = (-1e9, a0, b0)
    for a in a0 + np.array((-0.008, -0.004, 0.0, 0.004, 0.008)):
        X = np.clip(np.rint(mids[:, None] + a * (ys - ym)[None, :]).astype(int), 0, W - 1)
        Y = np.broadcast_to(ys, X.shape)
        v = (maps["sharp"][Y, X].mean(1) + 2 * maps["strength"][Y, X].mean(1) + 2 * maps["crease"][Y, X].mean(1)
             - 16 * maps["ink"][Y, X].mean(1) - 0.02 * ((mids - x0) / 6) ** 2)
        i = int(np.argmax(v))
        if v[i] > best[0]:
            best = (float(v[i]), float(a), float(mids[i] - a * ym))
    return best[1], best[2]


def rank_folds(gray: np.ndarray, mask: np.ndarray, color: np.ndarray | None = None) -> list[tuple[float, float, float, str, float]]:
    """All plausible gutter lines x = a*y + b, best first, as (a, b, rating, source, covered share of the height).

    Candidates come from independent sources: the longest sharp lines near the middle, the notch in the outline of the
    book (also refined), the middle of the text-free gap and the shadow valley; each one as found and polished. All are
    rated the same way: how much of the height they run along an edge of one direction, in one stretch and in every
    third of the page, without crossing print, nearly upright and in line with the outline.
    """
    H, W = gray.shape
    rows = np.nonzero(mask.any(axis=1))[0]
    cols = np.nonzero(mask.sum(axis=0) > 0.25 * H)[0]
    if len(rows) < 100 or len(cols) < 2:
        return []
    maps = _fold_maps(gray, mask)
    ys = np.arange(int(rows[0] + 0.04 * len(rows)), int(rows[-1] - 0.04 * len(rows)), 4)
    ym = float(ys.mean())
    centre, width = (cols[0] + cols[-1]) / 2, cols[-1] - cols[0]

    mids = np.arange(int(centre - 0.2 * width), int(centre + 0.2 * width))
    peaks = []
    for a in np.arange(-0.07, 0.0701, 0.004):
        X = np.clip(np.rint(mids[:, None] + a * (ys - ym)[None, :]).astype(int), 0, W - 1)
        Y = np.broadcast_to(ys, X.shape)
        found = maps["sharp"][Y, X].mean(1) + maps["strength"][Y, X].mean(1) - 4 * maps["ink"][Y, X].mean(1)
        peaks += [(float(v), float(a), float(m)) for v, m in zip(found, mids)]
    lines: list[tuple[float, float, str]] = []
    taken: list[tuple[float, float]] = []
    for _, a, m in sorted(peaks, reverse=True):
        if all(abs(m - tm) > 0.0045 * W or abs(a - ta) > 0.025 for ta, tm in taken):
            taken.append((a, m))
            lines.append((a, m - a * ym, "edge"))
        if len(taken) == 14:
            break
    notch = notch_spine(mask)
    if notch:
        lines.append((notch[0], notch[1], "outline"))
        lines.append((*refine_fold(gray, mask, notch[0], notch[1]), "refined"))
    for mode in ("gap", "valley"):
        a, b, _ = find_spine(gray, mask, mode)
        lines.append((a, b, mode))
    lines += [(*_polish(maps, ys, a, b), source) for a, b, source in lines]

    # a gutter is nearly upright and near the middle of the book, whatever a source suggests
    lines = [(a, b, source) for a, b, source in lines if abs(a) <= 0.1 and abs(a * ym + b - centre) <= 0.22 * width]
    out = []
    for a, b, source in lines:
        X = np.clip(np.rint(a * ys + b).astype(int), 0, W - 1)
        hit = maps["sharp"][ys, X] > 0
        edges = np.flatnonzero(np.diff(np.r_[0, hit.astype(np.int8), 0]))
        run = float((edges[1::2] - edges[::2]).max()) / len(ys) if len(edges) else 0.0
        up, down = float(maps["up"][ys, X].mean()), float(maps["down"][ys, X].mean())
        away = 0.5
        if notch:
            away = sum(min(abs((a - notch[0]) * y + b - notch[1]), 60) for y in (ys[0], ys[-1])) / 120
        value = {"rise": up, "run": run, "one_sided": abs(up - down), "covered": float(hit.mean()),
                 "thirds": min(float(part.mean()) for part in np.array_split(hit, 3)),
                 "strength": float(maps["strength"][ys, X].mean()),
                 "print": -min(float(maps["ink"][ys, X].mean()), 0.08) * 25, "slope": -abs(a) * 20, "outline": -away}
        value["through_picture"] = 0.0
        if color is not None:          # coloured content close on BOTH sides: the line runs through a picture or a map
            sides = [color[ys, np.clip(X + d, 0, W - 1)] for d in (-30, -16, 16, 30)]
            value["through_picture"] = -float(((sides[0] | sides[1]) & (sides[2] | sides[3])).mean())
        out.append((float(a), float(b), float(sum(FOLD_W[k] * v for k, v in value.items())), source, value["covered"]))
    out.sort(key=lambda c: -c[2])
    if out and out[0][4] < FOLD_SEEN:
        # no visible edge to go by (a blank or title page): the outline of the book, else the soft shadow, is the better guide
        fallback = next((c for name in ("refined", "valley") for c in out if c[3] == name), None)
        if fallback:
            out.insert(0, out.pop(out.index(fallback)))
    return out


FOLD_SEEN = 0.2         # share of the height an edge must cover before it counts as a visible fold


def coloured(small: np.ndarray) -> np.ndarray:
    """Pixels of printed colour (not the warm tone of paper or skin-pale shadow): saturated and not dark."""
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    return (hsv[..., 1] > 55) & (hsv[..., 2] > 60)


def spine_candidates(gray: np.ndarray, mask: np.ndarray, color: np.ndarray | None = None) -> list[tuple[float, float, float, str]]:
    """Gutter lines (a, b, strength, name), best first, without near duplicates. The name is "fold" if the line is
    backed by a visible edge over most of the height; the caller then does not shift it around any further."""
    out: list[tuple[float, float, float, str]] = []
    for a, b, _, source, covered in rank_folds(gray, mask, color):
        if all(abs(b - c[1]) > 0.012 * gray.shape[1] or abs(a - c[0]) > 0.03 for c in out):
            name = "fold" if not out and covered >= 0.6 else source
            out.append((a, b, 10.0 * covered, name))
        if len(out) == 4:
            break
    return out or [(*find_spine(gray, mask, "mid")[:2], 0.0, "mid")]


def find_spine(gray: np.ndarray, mask: np.ndarray, mode: str = "auto") -> tuple[float, float, float]:
    """Gutter line x = a*y + b. Returns (a, b, strength).

    mode: auto (gap + shadow valley) | gap (middle of the text-free gap) | valley (shadow valley only) | mid (middle of the book)
    """
    H, W = gray.shape
    if mode == "auto":
        ranked = rank_folds(gray, mask)
        if ranked:
            a, b, _, _, covered = ranked[0]
            return a, b, 10.0 * covered
    ys, xs = np.nonzero(mask)
    if len(xs) < 100:
        return 0.0, W / 2, 0.0
    x0, x1 = np.percentile(xs, 1), np.percentile(xs, 99)
    y0, y1 = np.percentile(ys, 2), np.percentile(ys, 98)
    lo, hi = int(x0 + 0.3 * (x1 - x0)), int(x0 + 0.7 * (x1 - x0))
    # the gutter lies in the text-free gap between the two text blocks: restrict the search to it
    ink = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 15)
    ink[mask == 0] = 0
    rows = slice(int(y0 + 0.1 * (y1 - y0)), int(y1 - 0.1 * (y1 - y0)))
    col = ink[rows, lo:hi].mean(axis=0)
    col = np.convolve(col, np.ones(15) / 15, mode="same")
    thr = 0.25 * np.median(ink[rows, int(x0):int(x1)].mean(axis=0)[ink[rows, int(x0):int(x1)].mean(axis=0) > 1] if (ink[rows, int(x0):int(x1)].mean(axis=0) > 1).any() else 1)
    low = col <= max(thr, 1.0)
    best, cur, start = (0, None), 0, 0
    for i_, f_ in enumerate(low):
        if f_:
            if cur == 0:
                start = i_
            cur += 1
            # prefer long gaps near the middle
            score = cur * (1.0 - 0.5 * abs((start + i_) / 2 / len(low) - 0.5))
            if score > best[0]:
                best = (score, (start, i_))
        else:
            cur = 0
    if mode == "mid":
        return 0.0, (x0 + x1) / 2, 0.0
    if mode == "gap":
        if best[1] is None:
            return 0.0, (x0 + x1) / 2, 0.0
        return 0.0, lo + (best[1][0] + best[1][1]) / 2, 1.0
    if mode == "auto" and best[1] is not None and best[1][1] - best[1][0] >= 5:
        pad = max(60, (best[1][1] - best[1][0]))
        lo, hi = lo + max(0, best[1][0] - pad), lo + min(hi - lo, best[1][1] + pad)
    g = cv2.GaussianBlur(gray, (0, 0), 3).astype(np.float32)
    pts, strengths = [], []
    bands = 24
    for i in range(bands):
        ya = int(y0 + (y1 - y0) * i / bands)
        yb = int(y0 + (y1 - y0) * (i + 1) / bands)
        if mask[ya:yb, lo:hi].mean() < 255 * 0.9:
            continue          # band not completely on the book (edge, table) - unreliable
        prof = g[ya:yb, lo:hi].mean(axis=0)
        prof = np.convolve(prof, np.ones(9) / 9, mode="same")
        # gutter = narrow valley: clearly brighter on the left AND right (picture blocks have only one bright side)
        rad = max(20, (hi - lo) // 8)
        n = len(prof)
        left = np.array([prof[max(0, j - rad):j + 1].max() for j in range(n)])
        right = np.array([prof[j:min(n, j + rad + 1)].max() for j in range(n)])
        valley = np.minimum(left, right) - prof
        valley[:10] = 0
        valley[-10:] = 0
        # slight preference for the middle
        valley = valley * (1.0 - 0.3 * np.abs(np.linspace(-1, 1, n)))
        j = int(np.argmax(valley))
        pts.append(((ya + yb) / 2, lo + j))
        strengths.append(float(valley[j]))
    if len(pts) < 4:
        return 0.0, (x0 + x1) / 2, 0.0
    pts = np.array(pts)
    st = np.array(strengths)
    good = st > max(3.0, 0.3 * np.median(st))
    if good.sum() < 4:
        # no shadow: middle of the book
        return 0.0, (x0 + x1) / 2, 0.0
    P = pts[good]
    # majority decides: bands through pictures/boxes yield false valleys -> keep only points near the median
    medx = float(np.median(P[:, 1]))
    near = np.abs(P[:, 1] - medx) < 0.03 * W
    if near.sum() >= 4:
        P = P[near]
    # robust line fit
    a, b = np.polyfit(P[:, 0], P[:, 1], 1)
    for _ in range(3):
        r = np.abs(P[:, 1] - (a * P[:, 0] + b))
        keep = r < max(4.0, 2.5 * np.median(r))
        if keep.sum() < 4:
            break
        a, b = np.polyfit(P[keep, 0], P[keep, 1], 1)
    return float(a), float(b), float(np.median(st[good]))


def _robust_poly(x, y, deg, iters=4, w=None):
    if len(x) <= deg + 2:
        return None, np.inf
    keep = np.ones(len(x), bool)
    for _ in range(iters):
        c = np.polyfit(x[keep], y[keep], deg)
        r = np.abs(y - np.polyval(c, x))
        s = max(1.0, 1.4826 * np.median(r[keep]))
        nk = r < 3 * s
        if nk.sum() <= deg + 2 or (nk == keep).all():
            break
        keep = nk
    return c, float(np.sqrt(np.mean(r[keep] ** 2)))


def detect_lines(gray: np.ndarray, region: np.ndarray) -> tuple[list[np.ndarray], np.ndarray]:
    """Text lines as point sequences (Nx2, x/y) and a mask of large picture areas."""
    H, W = gray.shape
    bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 15)
    bw &= region
    n, lab, stats, _ = cv2.connectedComponentsWithStats(bw, connectivity=8)
    area = stats[:, cv2.CC_STAT_AREA]
    hh = stats[:, cv2.CC_STAT_HEIGHT]
    ww = stats[:, cv2.CC_STAT_WIDTH]
    big = (hh > H * 0.04) | (ww > W * 0.25) | (area > H * W * 0.002)
    big[0] = False
    tiny = area < 4
    imgmask = np.isin(lab, np.nonzero(big)[0]).astype(np.uint8) * 255
    text = (np.isin(lab, np.nonzero(~big & ~tiny)[0]) & (lab > 0)).astype(np.uint8) * 255
    # typical character height
    sel = ~big & ~tiny
    sel[0] = False
    ch = float(np.median(hh[sel])) if sel.sum() > 20 else 8.0
    strip_lines = _track_lines(text, ch)
    if len(strip_lines) >= 4:
        imgmask = cv2.dilate(imgmask, np.ones((9, 9), np.uint8))
        return strip_lines, imgmask
    kw = max(5, int(ch * 2.2))
    joined = cv2.morphologyEx(text, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (kw, 1)))
    n2, lab2, st2, _ = cv2.connectedComponentsWithStats(joined, connectivity=8)
    lines = []
    min_w = max(40, W * 0.08)
    for i in range(1, n2):
        x, y, w, h, a = st2[i]
        if w < min_w or h > ch * 4 or w < 4 * h:
            continue
        ys, xs = np.nonzero(lab2[y:y + h, x:x + w] == i)
        if len(xs) < 30:
            continue
        xs = xs + x
        ys = ys + y
        nb = max(8, min(40, w // 15))
        edges = np.linspace(x, x + w, nb + 1)
        idx = np.digitize(xs, edges) - 1
        pts = []
        for b in range(nb):
            m = idx == b
            if m.sum() > 3:
                pts.append((xs[m].mean(), ys[m].mean()))
        if len(pts) >= 6:
            P = np.array(pts)
            c, rms = _robust_poly(P[:, 0], P[:, 1], 3)
            if c is not None and rms < ch * 0.6:
                lines.append(P)
    # picture share
    imgmask = cv2.dilate(imgmask, np.ones((9, 9), np.uint8))
    return lines, imgmask


def _track_lines(text: np.ndarray, ch: float) -> list[np.ndarray]:
    """Track lines across vertical strips (robust for tight line spacing)."""
    from scipy.ndimage import gaussian_filter1d
    from scipy.signal import find_peaks
    H, W = text.shape
    cols = np.nonzero(text.any(axis=0))[0]
    if len(cols) < 50:
        return []
    xa, xb = np.percentile(cols, 1), np.percentile(cols, 99)
    n = 36
    sw = max(12, int((xb - xa) / n))
    peaks_all = []
    for i in range(n):
        x0 = int(xa + i * (xb - xa) / n)
        prof = text[:, x0:x0 + sw].sum(axis=1).astype(np.float32)
        if prof.max() < 3:
            peaks_all.append((x0 + sw / 2, np.array([])))
            continue
        prof = gaussian_filter1d(prof, max(1.0, ch * 0.45))
        pk, _ = find_peaks(prof, height=prof.max() * 0.25, distance=max(3, int(ch * 1.1)))
        peaks_all.append((x0 + sw / 2, pk.astype(float)))
    diffs = np.concatenate([np.diff(p) for _, p in peaks_all if len(p) > 2] or [np.array([ch * 2.0])])
    pitch = float(np.median(diffs))
    tracks = []      # [list of (x,y), last_y, slope, misses]
    for x, pk in peaks_all:
        used = set()
        for t in tracks:
            if t[3] > 2:
                continue
            pred = t[1] + t[2] * (x - t[0][-1][0])
            if len(pk):
                j = int(np.argmin(np.abs(pk - pred)))
                if abs(pk[j] - pred) < pitch * 0.35 and j not in used:
                    used.add(j)
                    if len(t[0]) >= 2:
                        t[2] = 0.7 * t[2] + 0.3 * (pk[j] - t[1]) / max(1.0, x - t[0][-1][0])
                    t[0].append((x, pk[j]))
                    t[1] = pk[j]
                    t[3] = 0
                    continue
            t[3] += 1
        for j, y in enumerate(pk):
            if j not in used:
                tracks.append([[(x, y)], y, 0.0, 0])
    out = []
    for t in tracks:
        P = np.array(t[0])
        if len(P) < 8 or (P[:, 0].max() - P[:, 0].min()) < 0.25 * (xb - xa):
            continue
        c, rms = _robust_poly(P[:, 0], P[:, 1], 3)
        if c is None or rms > max(1.5, ch * 0.4):
            continue
        r = np.abs(P[:, 1] - np.polyval(c, P[:, 0]))
        out.append(P[r < max(2.0, 3 * rms)])
    return out


BREAK = 0.3             # slope (against the middle of the edge) from which on it is no page edge any more, but a sleeve or a hand lying against it


def _until_it_breaks(P: np.ndarray, outer: float | None) -> np.ndarray:
    """The points of a page edge from the fold outwards, up to where it breaks away. A page edge bends gently; where a light sleeve lies against the corner the
    outline of the "paper" goes on down the sleeve at a steep slope, and a page fitted to that comes out bent though it lies flat in the picture. `outer`: the x
    of the outer side of the page (None: a single sheet, both ends are looked at). Towards the fold a page may dive steeply: nothing is cut there."""
    mid = 0.5 * (P[0, 0] + P[-1, 0])
    inner = np.abs(P[:, 0] - mid) < 0.3 * (P[-1, 0] - P[0, 0])
    if inner.sum() < 4:
        return P
    level = float(np.median(np.diff(P[inner, 1]) / np.diff(P[inner, 0])))
    keep = np.ones(len(P), bool)
    for side in (-1, 1):
        if outer is not None and (outer - mid) * side < 0:
            continue
        way = [i for i in (range(len(P)) if side > 0 else range(len(P) - 1, -1, -1)) if (P[i, 0] - mid) * side >= 0]
        for a, b in zip(way, way[2:]):                      # over two steps: a single uneven point is no break
            if abs((P[b, 1] - P[a, 1]) / (P[b, 0] - P[a, 0]) - level) > BREAK:
                keep &= (P[:, 0] - P[a, 0]) * side <= 0
                break
    return P[keep]


def edge_curves(mask: np.ndarray, xa: float, xb: float, obj: np.ndarray | None = None, outer: float | None = None) -> dict:
    """Top/bottom page edge as point sequences over [xa, xb]. Edges at the image border count as invalid."""
    H, W = mask.shape
    out = {}
    lo, hi = int(min(xa, xb)), int(max(xa, xb))
    w = hi - lo
    cols = np.linspace(lo + 0.04 * w, hi - 0.04 * w, 40).astype(int)
    tops, bots = [], []
    for x in cols:
        col = np.nonzero(mask[:, np.clip(x, 0, W - 1)])[0]
        if len(col) < H * 0.2:
            continue
        xi = int(np.clip(x, 0, W - 1))
        # an edge bordering an object (ruler, clamp) is not the page edge -> skip the column
        near = 30
        top_blocked = obj is not None and obj[max(0, col[0] - near):col[0] + near, xi].any()
        bot_blocked = obj is not None and obj[max(0, col[-1] - near):col[-1] + near, xi].any()
        if not top_blocked:
            tops.append((x, col[0]))
        if not bot_blocked:
            bots.append((x, col[-1]))
    for name, pts in (("top", tops), ("bottom", bots)):
        if len(pts) < 12:
            continue
        P = _until_it_breaks(np.array(pts, float), outer)
        if len(P) < 12:
            continue
        if name == "top" and np.median(P[:, 1]) < 4:
            continue
        if name == "bottom" and np.median(P[:, 1]) > H - 5:
            continue
        c, rms = _robust_poly(P[:, 0], P[:, 1], 4)
        if c is None or rms > 6:
            continue
        r = np.abs(P[:, 1] - np.polyval(c, P[:, 0]))
        out[name] = P[r < max(3, 3 * rms)]
    return out


# ---------------------------------------------------------------- model fitting

def _grouped_jacobian(resid, n_data: int, cid: np.ndarray, nb: int, n_curves: int, n_par: int):
    """Finite-difference Jacobian of fit_model's residuals that perturbs the heights of all curves at once: a point depends on
    the shape of the page, the tilt and the height of its own curve only, so those columns share evaluations (about
    a third of the calls, the same numbers). "2-point" and the default step are what least_squares itself would use."""
    try:
        from scipy.optimize._numdiff import approx_derivative
        from scipy.sparse import lil_matrix
    except ImportError:
        return "2-point"
    cache: dict = {}

    def jac(p):
        f0 = resid(p)
        if "S" not in cache or cache["S"].shape[0] != len(f0):
            S = lil_matrix((len(f0), n_par), dtype=int)
            S[:, :nb] = 1                                         # the shape of the page: everything depends on it
            S[:, n_par - 1] = 1                                   # the tilt
            S[np.arange(n_data), nb + cid] = 1                    # height of the curve a point belongs to
            cache["S"] = S.tocsc()
        return approx_derivative(resid, p, method="2-point", f0=f0, sparsity=cache["S"]).toarray()

    return jac


def fit_model(lines: list[np.ndarray], edges: dict, model: PageModel, prior: list | None = None) -> PageModel:
    """Fit k(t) and the flat y0 of the lines (robust least squares)."""
    cx, cy = model.cx, model.cy
    curves, weights = [], []
    for L in lines:
        curves.append(L)
        weights.append(1.0)
    for nm in ("top", "bottom"):
        if nm in edges:
            curves.append(edges[nm])
            weights.append(3.0)
    if not curves:
        model.coef = list(prior) if prior is not None else [0.0] * (2 * N_BASIS)
        model.source = "prior" if prior is not None else "flat"
        return model
    # only curves away from the centre carry information about k
    X = np.concatenate([c[:, 0] for c in curves])
    Y = np.concatenate([c[:, 1] for c in curves])
    cid = np.concatenate([np.full(len(c), i) for i, c in enumerate(curves)])
    W8 = np.concatenate([np.full(len(c), w) for c, w in zip(curves, weights)])
    y0_init = np.array([np.median(c[:, 1]) for c in curves])
    span = abs(model.x_outer - model.x_spine)

    NB = 2 * N_BASIS

    def unpack(p):
        return p[:NB], p[NB:-1]


    def kfun(coef, xv, yv):
        t = (xv - model.x_spine) / (model.x_outer - model.x_spine)
        B = _bspline_basis(t)
        yn = (yv - cy) / model.yscale
        return 1.0 + B @ coef[:N_BASIS] + yn * (B @ coef[N_BASIS:])

    B1 = _bspline_basis(np.array([1.0]))

    stiff = [0.02]                       # weight of the height dependence

    def resid(p):
        coef, y0 = unpack(p)
        dth = p[-1]
        ca, sa = np.cos(dth), np.sin(dth)
        Xr = cx + (X - cx) * ca + (Y - cy) * sa
        Yr = cy - (X - cx) * sa + (Y - cy) * ca
        yv = y0[cid]
        k1 = kfun(coef, Xr, yv)
        x0 = cx + (Xr - cx) / k1
        k = kfun(coef, x0, yv)
        r = ((Yr - cy) - k * (y0[cid] - cy)) * W8
        a, b = coef[:N_BASIS], coef[N_BASIS:]
        reg = [np.atleast_1d((B1 @ a)) * span * 0.5, np.atleast_1d(B1 @ b) * span * 0.5,
               np.diff(a, 2) * span * 0.3, np.diff(b, 2) * span * 0.3, b * span * stiff[0],
               np.minimum(a, 0) * span * 2,
               np.maximum(a - 0.32, 0) * span * 4]    # a page is never 1.3x closer to the camera than its edge
        if prior is not None and len(prior) == NB:
            reg.append((coef - np.asarray(prior)) * span * 0.05)
        reg.append(np.atleast_1d(dth) * span * 0.05)
        return np.concatenate([r, *reg])

    pr = np.asarray(prior) if prior is not None and len(prior) == NB else np.zeros(NB)
    p0 = np.r_[pr, y0_init, 0.0]
    jac = _grouped_jacobian(resid, len(X), cid, NB, len(curves), len(p0))
    try:
        # two passes: free first (finds the right scale), then stiff over the height - without text near the outer edge
        # a free height term bends the lines into stairs; starting stiff can end in a squeezed solution
        res = least_squares(resid, p0, loss="soft_l1", f_scale=2.0, max_nfev=300, jac=jac)
        stiff[0] = 2.0
        res = least_squares(resid, res.x, loss="soft_l1", f_scale=2.0, max_nfev=300, jac=jac)
        coef, y0 = unpack(res.x)
        model._dtheta = float(np.degrees(res.x[-1]))   # type: ignore[attr-defined]
        r = resid(res.x)[: len(X)] / W8
        model.rms = float(np.sqrt(np.mean(r ** 2)))
        per = [float(np.sqrt(np.mean(r[cid == i] ** 2))) for i in range(len(lines)) if (cid == i).sum() >= 6]
        model.rms_typical = float(np.median(per)) if len(per) >= 3 else model.rms
        model.coef = [float(v) for v in coef]
        model.source = "lines" if lines else "edges"
        ys = {}
        if "top" in edges:
            ys["top"] = float(y0[len(lines)])
        if "bottom" in edges:
            ys["bottom"] = float(y0[len(lines) + (1 if "top" in edges else 0)])
        model._y0_edges = ys          # type: ignore[attr-defined]
        model._y0_lines = [float(v) for v in y0[: len(lines)]]  # type: ignore[attr-defined]
    except Exception:
        model.coef = list(pr)
        model.source = "prior" if prior is not None else "flat"
    kk = model.k(np.linspace(model.x_spine, model.x_outer, 50))
    model.curvature = float(kk.max() - 1.0)
    return model


def _edge_fits(model: PageModel, seen: np.ndarray, y0: float, dtheta: float, slack: float) -> bool:
    """Does the flat height `y0` of a page edge, bent by the fitted model, run where the edge was seen in the picture (`seen`: its points)?
    Called with the model as it was fitted: the sides still in picture coordinates."""
    turn = np.radians(dtheta)
    x, y = seen[:, 0] - model.cx, seen[:, 1] - model.cy
    xr, yr = model.cx + x * np.cos(turn) + y * np.sin(turn), model.cy - x * np.sin(turn) + y * np.cos(turn)
    x0 = model.cx + (xr - model.cx) / model.k(xr, y0)
    laid = model.cy + model.k(x0, y0) * (y0 - model.cy)
    return float(np.median(np.abs(laid - yr))) < slack


def analyze_capture(img: np.ndarray, layout: str, focal_factor: float = 0.85,
                    priors: dict | None = None, debug: bool = False, spine: tuple | None = None):
    """Analyse a raw capture. Returns a list of PageModel (+ debug image)."""
    H0, W0 = img.shape[:2]
    s = ANALYSIS_W / W0
    small = cv2.resize(img, (ANALYSIS_W, int(H0 * s)), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    H, W = gray.shape
    mask = paper_mask(small)
    if mask.mean() < 255 * 0.05:
        mask[:] = 255
    c = (W / 2.0, H / 2.0)
    from .objects import detect_objects, mat_grid_period
    colorful = is_colorful(small)
    objmask = np.zeros_like(mask) if colorful else detect_objects(small, mask)
    per = mat_grid_period(small, mask)
    mat_dpi = per / s * 2.54 if per else None

    # book rotation from the mask (coarse) - fine value later from the lines
    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    allc = np.vstack(cnts) if cnts else np.array([[[0, 0]], [[W, H]]])
    (_, _), (rw, rh), ang = cv2.minAreaRect(allc)
    ang = (ang + 45) % 90 - 45

    parts = ["L", "R"] if layout == "double" else ["F"]
    if layout == "double":
        a, b, strength = (spine_candidates(gray, mask, coloured(small))[0] if spine is None else spine)[:3]
    band = head_band(small, mask)
    models, dbg = [], None
    if debug:
        dbg = small.copy()
    for part in parts:
        region = mask.copy()
        if layout == "double":
            yy, xx = np.mgrid[0:H, 0:W]
            xs = a * yy + b
            sel = (xx < xs - 2) if part == "L" else (xx > xs + 2)
            region = (region > 0) & sel
            region = region.astype(np.uint8) * 255
        ys, xs_ = np.nonzero(region)
        if len(xs_) < 1000:
            m = PageModel(part=part, ok=False, scale=s)
            models.append(m)
            continue
        er = cv2.erode(region, np.ones((15, 15), np.uint8))
        er[objmask > 0] = 0          # do not count weights/fingers as text
        lines, imgmask = detect_lines(gray, er)
        # rotation from the lines: median slope of a cubic fit per line
        slopes = []
        for L in lines:
            c3 = np.polyfit(L[:, 0], L[:, 1], 1)
            slopes.append(np.degrees(np.arctan(c3[0])))
        theta = float(np.median(slopes)) if len(slopes) >= 3 else float(ang if abs(ang) < 20 else 0.0)
        # bring everything into the rotated system (image -> straight)
        lines_r = [_rot(L, -theta, c) for L in lines]
        rot_region = cv2.warpAffine(region, cv2.getRotationMatrix2D(c, theta, 1.0), (W, H), flags=cv2.INTER_NEAREST)
        ys2, xs2 = np.nonzero(rot_region)
        x_l, x_r = float(np.percentile(xs2, 0.5)), float(np.percentile(xs2, 99.5))
        if part == "L":
            x_spine, x_outer = x_r, x_l
        elif part == "R":
            x_spine, x_outer = x_l, x_r
        else:
            x_spine, x_outer = x_l, x_r
        rot_obj = cv2.warpAffine(objmask, cv2.getRotationMatrix2D(c, theta, 1.0), (W, H), flags=cv2.INTER_NEAREST) if objmask.any() else None
        # the upper edge of the page is the edge of the printed band where there is one: the white paper begins below it, or half in it
        own = band.copy()
        if layout == "double":
            own[~sel] = 0
        banded = np.count_nonzero(own[:, xs_.min():xs_.max() + 1].any(axis=0)) >= 0.25 * (xs_.max() - xs_.min() + 1)
        rot_page = rot_region
        if banded:
            rot_page = cv2.warpAffine(np.maximum(region, own), cv2.getRotationMatrix2D(c, theta, 1.0), (W, H), flags=cv2.INTER_NEAREST)
            ys2 = np.nonzero(rot_page)[0]
        edges = edge_curves(rot_page, x_l, x_r, rot_obj, outer=x_outer if part in ("L", "R") else None)
        # page edges as lines x(y) (the page can look trapezoidal: perspective/tilt)
        sides = {}
        ylo, yhi = np.percentile(ys2, 5), np.percentile(ys2, 95)
        rr = np.arange(int(ylo), int(yhi), 6)
        lefts, rights = [], []
        for yv in rr:
            row = np.nonzero(rot_region[yv])[0]
            if len(row) > 20:
                lefts.append((yv, row[0]))
                rights.append((yv, row[-1]))
        for nm, pts in (("l", lefts), ("r", rights)):
            if len(pts) >= 20:
                P = np.array(pts, float)
                cfit, rms = _robust_poly(P[:, 0], P[:, 1], 1)
                if cfit is not None and rms < 8 and abs(cfit[0]) < 0.15:
                    sides[nm] = [float(cfit[0]), float(cfit[1])]
        # edges at the image border / outside
        outer_ok = (x_outer > 6) and (x_outer < W - 6)
        model = PageModel(part=part, scale=s, theta=theta, cx=c[0], cy=c[1],
                          x_spine=x_spine, x_outer=x_outer, focal=focal_factor * W,
                          yscale=H / 2.0, n_lines=len(lines), image_frac=float((imgmask > 0).sum() / max(1, (region > 0).sum())))
        if part == "L":
            model.side_spine, model.side_outer = sides.get("r", []), sides.get("l", [])
        else:
            model.side_spine, model.side_outer = sides.get("l", []), sides.get("r", [])
        model.edges = {"top": "top" in edges, "bottom": "bottom" in edges, "outer": bool(outer_ok),
                       "spine": bool(layout == "double" and strength > 3)}
        prior = (priors or {}).get(part)
        if layout != "double":
            # single sheet: regularisation flat towards the centre, prior = flat
            prior = prior if prior is not None else [0.0] * (2 * N_BASIS)
        model = fit_model(lines_r if len(lines_r) >= 4 else [], edges, model, prior=prior)
        dth = getattr(model, "_dtheta", 0.0)
        if abs(dth) < 6:
            model.theta = theta + dth
            theta = model.theta
        if len(lines_r) < 4 and not edges:
            model.source = "prior" if prior is not None else "flat"
        # vertical extent (flat y0)
        y0e = getattr(model, "_y0_edges", {})
        y0l = getattr(model, "_y0_lines", [])
        if "top" in y0e:
            model.y_top = y0e["top"]
        else:
            model.y_top = float(np.percentile(ys2, 0.5)) if not y0l else min(float(np.percentile(ys2, 0.5)), min(y0l) - 20)
        if "bottom" in y0e:
            model.y_bottom = y0e["bottom"]
        else:
            model.y_bottom = float(np.percentile(ys2, 99.5)) if not y0l else max(float(np.percentile(ys2, 99.5)), max(y0l) + 20)
        # a failed fit can place an edge far inside the page and squeeze the page into a fraction of its height
        top_m, bot_m = float(np.percentile(ys2, 2)), float(np.percentile(ys2, 98))
        # (a curved page rises towards the camera: its flat edge lies far inside the outline in the picture, and that is right - so the
        # fitted edge is laid back into the picture and compared with the edge that was seen there)
        slack = 0.04 * (bot_m - top_m)
        if model.y_top > top_m + slack and not ("top" in y0e and _edge_fits(model, edges["top"], y0e["top"], dth, slack)):
            model.y_top = top_m
        if model.y_bottom < bot_m - slack and not ("bottom" in y0e and _edge_fits(model, edges["bottom"], y0e["bottom"], dth, slack)):
            model.y_bottom = bot_m
        # flat x extent: image position -> flat position
        for nm in ("x_spine", "x_outer"):
            xv = getattr(model, nm)
            yc = 0.5 * (model.y_top + model.y_bottom)
            setattr(model, nm, float(c[0] + (xv - c[0]) / model.k(np.array([xv]), yc)[0]))
        # a fit that ran away (too little print, a hand across the page) would give a page many times the picture:
        # the page is then taken flat, as it lies
        if np.abs(model.coef).max() > 0.35 or not (-0.2 * W <= min(model.x_spine, model.x_outer) and max(model.x_spine, model.x_outer) <= 1.2 * W
                and -0.2 * H <= model.y_top < model.y_bottom <= 1.2 * H):
            model.coef = [0.0] * len(model.coef)
            model.x_spine, model.x_outer = (x_r, x_l) if part == "L" else (x_l, x_r)
            model.y_top, model.y_bottom, model.fold = top_m, bot_m, []
        if layout == "double" and strength > 0:
            # the fold is rarely vertical once the text lines of this page are level: follow it as a line
            p0, p1 = _rot(np.array([[b, 0.0], [a * H + b, H]]), -model.theta, c)
            slope = float((p1[0] - p0[0]) / (p1[1] - p0[1]))
            model.fold = [slope, float(p0[0] - slope * p0[1])]
        model.pose = {"colorful": colorful, "mat_dpi": mat_dpi, "theta": round(theta, 2), "spine_strength": round(float(strength), 1) if layout == "double" else None,
                      "x_l": x_l / s, "x_r": x_r / s}
        model.ok = True
        models.append(model)
        if debug:
            M = cv2.getRotationMatrix2D(c, -theta, 1.0)
            for L in lines:
                cv2.polylines(dbg, [L.astype(np.int32)], False, (0, 200, 0), 2)
            for nm, P in edges.items():
                Pb = _rot(P, theta, c)
                cv2.polylines(dbg, [Pb.astype(np.int32)], False, (0, 0, 255), 3)
            _ = M
    if layout == "double" and len(models) == 2:
        _height_from_partner(models)
    if debug and layout == "double":
        cv2.line(dbg, (int(b), 0), (int(a * H + b), H), (255, 0, 0), 2)
    if debug and objmask.any():
        oc, _ = cv2.findContours(objmask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(dbg, oc, -1, (255, 0, 255), 3)
    # page area (holes of pictures/fingers filled) -> everything outside does not belong to the page
    pm = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((25, 25), np.uint8))
    pc, _ = cv2.findContours(pm, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    pagemask = np.zeros_like(mask)
    cv2.drawContours(pagemask, pc, -1, 255, -1)
    pagemask = np.maximum(pagemask, np.maximum(objmask, band))
    return models, dbg, objmask, pagemask


RUNS_ON = 0.08          # share of its height a page must run past the other one before it is cut back


def _height_from_partner(models: list):
    """The two pages of a book end on the same line. Where the bottom edge of a page was not found (a sleeve, a hand, a
    shadow lie there), the page would run on into the mat: the other page says where it ends - by the bottom edge found
    there, or by its height. Only ever makes a page shorter, and never up to the lines of print found on it. The top is
    left alone: what bleeds off there (coloured heads, chapter marks) must not be cut on a guess."""
    seen = [(m.y_top, m.y_bottom, bool(m.edges.get("top")), bool(m.edges.get("bottom"))) for m in models]   # before any change
    for i, page in enumerate(models):
        other = models[1 - i]
        _, o_bottom, has_top, has_bottom = seen[1 - i]
        if not (page.ok and other.ok and has_bottom) or page.edges.get("bottom"):
            continue
        slack = 0.015 * (page.y_bottom - page.y_top)
        end = max([o_bottom, *getattr(page, "_y0_lines", [])]) + slack
        if end < page.y_bottom - RUNS_ON * (page.y_bottom - page.y_top):      # a little longer is normal and left as it is
            page.y_bottom, page.edges["from_partner"] = end, ["bottom"]


# ---------------------------------------------------------------- dewarping

def unwrap_page(img: np.ndarray, m: PageModel, grid_step: int = 8, extra_small: list | None = None, ext: float = 0.0,
                xspine: float | None = None, outer_pad: float = 0.0):
    """Create the flat page image at original resolution (arc length per row, cone term taken into account)."""
    s = m.scale
    dy_in = 0.004 * (m.y_bottom - m.y_top)
    y_top, y_bottom = m.y_top + dy_in, m.y_bottom - dy_in
    height_a = y_bottom - y_top
    rows = np.linspace(y_top, y_bottom, 64)

    def flat_x(side, default):
        if not side:
            return np.full(len(rows), default)
        ximg = side[0] * rows + side[1]
        for _ in range(2):
            pass
        kk = m.k(ximg, rows)
        return m.cx + (ximg - m.cx) / kk

    sgn = 1.0 if m.x_spine > m.x_outer else -1.0
    xs0 = m.x_spine if xspine is None else xspine
    xsp = np.full(len(rows), xs0 + sgn * ext * abs(m.x_outer - m.x_spine))   # gutter: global value + overlap
    if m.fold and xspine is None:
        xsp = flat_x(m.fold, xs0) + sgn * ext * abs(m.x_outer - m.x_spine)
    xou = flat_x(m.side_outer, m.x_outer)
    xou = xou - sgn * outer_pad * abs(m.x_outer - m.x_spine)       # optionally extend past the outer edge
    # only accept if plausible (close to the global values)
    span = abs(m.x_outer - m.x_spine)
    if not m.fold and np.any(np.abs(xsp - xs0) > 0.08 * span):
        xsp = np.full(len(rows), xs0)
    if np.any(np.abs(xou - m.x_outer) > (0.08 + outer_pad) * span):
        xou = np.full(len(rows), m.x_outer - sgn * outer_pad * span)
    tt = np.linspace(0, 1, 500)
    XS = xsp[:, None] + (xou - xsp)[:, None] * tt[None, :]
    RY = np.broadcast_to(rows[:, None], XS.shape)
    K = m.k(XS, RY)
    zd = 1.0 - 1.0 / K
    dz = np.gradient(zd, axis=1) / np.gradient(XS, axis=1) * m.focal
    ds = np.sqrt(1.0 + dz ** 2)
    arc = np.concatenate([np.zeros((len(rows), 1)),
                          np.cumsum(0.5 * (ds[:, 1:] + ds[:, :-1]) * np.abs(np.diff(XS, axis=1)), axis=1)], axis=1)
    total = arc[:, -1]
    width_a = float(np.median(total)) * 0.992       # slightly inwards
    Wout = int(round(width_a / s))
    Hout = int(round(height_a / s))
    if max(Wout, Hout) > 30000:                       # a model gone wrong (OpenCV cannot remap more than 32767 pixels a side): say so, do not crash
        raise ValueError(f"The straightened page would be {Wout}x{Hout} px - the page model is off")
    gw, gh = Wout // grid_step + 2, Hout // grid_step + 2
    uf = np.linspace(0.004, 0.996, gw)               # fraction of the arc length (from the gutter)
    # where the fold itself lands (px from the gutter side): the arc is longer where the page is steep, so this is
    # not simply the overlap's share of the width
    true_x = xsp - sgn * ext * abs(m.x_outer - m.x_spine)
    f_fold = float(np.median([np.interp(abs(true_x[i] - xsp[i]), np.abs(XS[i] - xsp[i]), arc[i] / total[i])
                              for i in range(len(rows))]))
    m.pose["fold_px"] = int(round(max(0.0, (f_fold - 0.004) / 0.992) * Wout)) if ext > 0 else 0
    v = np.linspace(y_top, y_bottom, gh)
    # per row: fraction -> x0 (rows interpolated)
    x0_rows = np.stack([np.interp(uf * total[i], arc[i], XS[i]) for i in range(len(rows))])
    X0 = np.stack([np.interp(v, rows, x0_rows[:, j]) for j in range(gw)], axis=1)
    if m.part == "L":
        X0 = X0[:, ::-1]
    V = np.broadcast_to(v[:, None], X0.shape)
    Kg = m.k(X0, V)
    xr = m.cx + Kg * (X0 - m.cx)
    yr = m.cy + Kg * (V - m.cy)
    pts = np.stack([xr.ravel(), yr.ravel()], 1)
    pts = _rot(pts, m.theta, (m.cx, m.cy))
    mapx = (pts[:, 0] / s).reshape(gh, gw).astype(np.float32)
    mapy = (pts[:, 1] / s).reshape(gh, gw).astype(np.float32)
    mapx = cv2.resize(mapx, (Wout, Hout), interpolation=cv2.INTER_LINEAR)
    mapy = cv2.resize(mapy, (Wout, Hout), interpolation=cv2.INTER_LINEAR)
    flat = cv2.remap(img, mapx, mapy, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    if xspine is None and m.part in ("L", "R"):
        mapx, mapy, flat = _relax_fold(img, m, mapx, mapy, flat)
    if extra_small is None:
        return flat
    ex = [cv2.remap(e, mapx * s, mapy * s, cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
          for e in extra_small]
    return flat, ex


def _relax_fold(img: np.ndarray, m: PageModel, mapx: np.ndarray, mapy: np.ndarray, flat: np.ndarray):
    """The last stretch before the fold comes out too narrow when the model under-reads how steeply the page dives (see foldfix):
    where the pitch of the print says so, the columns of the maps are stretched and the page is read from the camera picture again."""
    from . import foldfix as FF
    try:
        prof = FF.profile(flat, m.part)
        if prof is None or not FF.believable(*prof):
            return mapx, mapy, flat
        src = FF.stretch(prof[0], prof[1], flat.shape[1])
    except (cv2.error, ValueError, FloatingPointError):
        return mapx, mapy, flat
    if src is None:
        return mapx, mapy, flat
    W = flat.shape[1]
    col = src if m.part == "R" else (W - 1 - src)[::-1]               # source column of every output column (the gutter is at the left for R)
    xs = np.tile(col[None, :].astype(np.float32), (flat.shape[0], 1))
    ys = np.tile(np.arange(flat.shape[0], dtype=np.float32)[:, None], (1, len(col)))
    nmx = cv2.remap(mapx, xs, ys, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    nmy = cv2.remap(mapy, xs, ys, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    new = cv2.remap(img, nmx, nmy, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    fp = m.pose.get("fold_px", 0)
    if fp:                                                              # where the fold lies now, counted from the gutter side
        fwd = np.interp(fp, src, np.arange(len(src)))
        m.pose["fold_px"] = int(round(fwd))
    m.pose["fold_stretch_px"] = int(new.shape[1] - W)
    return nmx, nmy, new


def residual_deskew(flat: np.ndarray) -> tuple[np.ndarray, float]:
    """Residual skew via projection-profile sharpness (+-1.5 deg)."""
    g = cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY) if flat.ndim == 3 else flat
    sm = cv2.resize(g, (g.shape[1] // 3, g.shape[0] // 3), interpolation=cv2.INTER_AREA)
    bw = cv2.adaptiveThreshold(sm, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 15)
    if bw.mean() < 2:
        return flat, 0.0
    h, w = bw.shape
    best, best_a = -1, 0.0
    for a in np.arange(-1.5, 1.51, 0.1):
        M = cv2.getRotationMatrix2D((w / 2, h / 2), a, 1.0)
        r = cv2.warpAffine(bw, M, (w, h), flags=cv2.INTER_NEAREST)
        prof = r.sum(axis=1).astype(np.float64)
        sc = float(np.sum(np.diff(prof) ** 2))
        if sc > best:
            best, best_a = sc, a
    if abs(best_a) < 0.05:
        return flat, 0.0
    H, W = flat.shape[:2]
    M = cv2.getRotationMatrix2D((W / 2, H / 2), best_a, 1.0)
    return cv2.warpAffine(flat, M, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE), float(best_a)


def _margin_line(ys: np.ndarray, xs: np.ndarray):
    """Line through most line starts/ends (Hough-like, robust against indents and objects)."""
    best = (0, None)
    yc = ys.mean()
    for a in np.arange(-0.12, 0.1201, 0.002):
        r = xs - a * (ys - yc)
        hist, edges = np.histogram(r, bins=np.arange(r.min() - 2, r.max() + 4, 2))
        j = int(np.argmax(hist))
        cnt = hist[max(0, j - 1):j + 2].sum()
        if cnt > best[0]:
            best = (cnt, (a, edges[j] + 1))
    if best[1] is None or best[0] < 0.3 * len(ys):
        return None, np.inf
    a, b = best[1]
    sel = np.abs(xs - a * (ys - yc) - b) < 3
    c = np.polyfit(ys[sel], xs[sel], 1)
    rms = float(np.sqrt(np.mean((xs[sel] - np.polyval(c, ys[sel])) ** 2)))
    return c, rms


def _text_columns(bw: np.ndarray) -> tuple[int, int] | None:
    """The columns of the text block: the widest run of columns with print (gaps up to 3 % of the width are bridged)."""
    cols = (bw > 0).sum(axis=0).astype(float)
    on = cols[cols > 0]
    if len(on) < 20:
        return None
    dense = cols >= 0.25 * np.percentile(on, 90)
    gap, best, start, last = int(bw.shape[1] * 0.03), (0, 0), None, None
    for x in np.nonzero(dense)[0]:
        if start is None or x - last > gap:
            if start is not None and last - start > best[1] - best[0]:
                best = (start, last)
            start = x
        last = x
    if start is not None and last - start > best[1] - best[0]:
        best = (start, last)
    pad = int(bw.shape[1] * 0.01)
    return (max(0, best[0] - pad), min(bw.shape[1], best[1] + pad)) if best[1] > best[0] else None


def margin_lines(flat: np.ndarray) -> dict:
    """Measure the left and right text-block margin as lines x = a*y + b (full resolution).

    Returns a dict with cl, cr (or None), w0 (width in the middle), H, ymid and g (relative
    width change over the page height = trapezoid from camera tilt), if both margins are reliable.
    """
    g = cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY) if flat.ndim == 3 else flat
    f = 3
    sm = cv2.resize(g, (g.shape[1] // f, g.shape[0] // f), interpolation=cv2.INTER_AREA)
    h, w = sm.shape
    res = {"cl": None, "cr": None, "H": g.shape[0], "W": g.shape[1]}
    bw = cv2.adaptiveThreshold(sm, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 15)
    bw[:, : int(w * 0.04)] = 0
    bw[:, int(w * 0.96):] = 0
    n, lab, st, _ = cv2.connectedComponentsWithStats(bw, connectivity=8)
    hh = st[:, cv2.CC_STAT_HEIGHT]
    ww_ = st[:, cv2.CC_STAT_WIDTH]
    ok = (st[:, cv2.CC_STAT_AREA] >= 3)
    ok[0] = False
    chh = float(np.median(hh[ok])) if ok.sum() > 50 else 6.0
    keep = ok & (hh < chh * 2.5) & (ww_ < chh * 6)
    bw = np.isin(lab, np.nonzero(keep)[0]).astype(np.uint8) * 255
    span = _text_columns(bw)
    if span is not None:                   # ink beyond the text block (mat, hand, the next page) must not count as its margin
        bw[:, : span[0]] = 0
        bw[:, span[1]:] = 0
    rows = bw.sum(axis=1) / 255
    on = rows > max(5, np.percentile(rows, 90) * 0.4)
    ys, ls, rs = [], [], []
    for y in np.nonzero(on)[0]:
        xs = np.nonzero(bw[y])[0]
        if len(xs) > 10:
            ys.append(y)
            ls.append(np.percentile(xs, 1))
            rs.append(np.percentile(xs, 99))
    if len(ys) < 60:
        return res
    ys = np.array(ys, float)
    cl, rl = _margin_line(ys, np.array(ls))
    cr, rr = _margin_line(ys, np.array(rs))
    ymid = float(np.median(ys))
    res["ymid"] = ymid * f
    res["w0"] = float(np.median(np.array(rs) - np.array(ls))) * f
    if cl is not None and rl <= w * 0.015:
        res["cl"] = [float(cl[0]), float(cl[1]) * f]
    if cr is not None and rr <= w * 0.015:
        res["cr"] = [float(cr[0]), float(cr[1]) * f]
    if res["cl"] and res["cr"]:
        wm = (res["cr"][0] - res["cl"][0]) * res["ymid"] + res["cr"][1] - res["cl"][1]
        res["g"] = float((res["cr"][0] - res["cl"][0]) / max(1.0, wm) * res["H"])
    return res



# ---------------------------------------------------------------- what the dewarping leaves of the lines' slope

def _slope_cells(g: np.ndarray, nc: int = 5, nr: int = 8):
    """Angle of the text lines (degrees) in a grid of cells of the flat page, NaN where the cell has no clear lines.
    Returns (angles[nr, nc], centres x, centres y) in the coordinates of g."""
    bw = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 15)
    n, lab, st, _ = cv2.connectedComponentsWithStats(bw, connectivity=8)
    hh = st[:, cv2.CC_STAT_HEIGHT]
    ok = (st[:, cv2.CC_STAT_AREA] >= 3)
    ok[0] = False
    chh = float(np.median(hh[ok])) if ok.sum() > 50 else 6.0
    keep = ok & (hh < chh * 2.2) & (st[:, cv2.CC_STAT_WIDTH] < chh * 6)           # letters; no pictures, rules or the mat's grid
    bw = np.isin(lab, np.nonzero(keep)[0]).astype(np.uint8) * 255
    span = _text_columns(bw)
    h, w = bw.shape
    x0, x1 = span if span else (0, w)
    ys, xs = np.nonzero(bw[:, x0:x1])
    xs = xs + x0
    ang = np.full((nr, nc), np.nan)
    cx = x0 + (np.arange(nc) + 0.5) * (x1 - x0) / nc
    cy = (np.arange(nr) + 0.5) * h / nr
    trial = np.arange(-6.0, 6.01, 0.25)
    for r in range(nr):
        for c in range(nc):
            m = (ys >= r * h // nr) & (ys < (r + 1) * h // nr) & (xs >= x0 + c * (x1 - x0) // nc) & (xs < x0 + (c + 1) * (x1 - x0) // nc)
            if m.sum() < 500:
                continue
            y = ys[m].astype(np.float64)
            x = xs[m].astype(np.float64)
            x -= x.mean()
            score = []
            for a in trial:
                yy = y - np.tan(np.radians(a)) * x
                hist, _ = np.histogram(yy, bins=np.arange(yy.min(), yy.max() + 2.0, 1.0))
                score.append(float(hist.var()))
            score = np.array(score)
            j = int(np.argmax(score))
            if 0 < j < len(trial) - 1 and score[j] > 1.25 * np.median(score):        # a clear peak inside the range, no edge of it
                ang[r, c] = trial[j]
    return ang, cx, cy


def line_tilt(flat: np.ndarray) -> dict:
    """How far the text lines of the dewarped page still run uphill or downhill: {cells, bad, max} where `bad` counts the cells
    of the grid whose lines are tilted by 2.5 degrees or more. A page that was dewarped well has none."""
    g = cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY) if flat.ndim == 3 else flat
    f = 3
    ang, _, _ = _slope_cells(cv2.resize(g, (g.shape[1] // f, g.shape[0] // f), interpolation=cv2.INTER_AREA))
    ok = ang[~np.isnan(ang)]
    return {"cells": int(ok.size), "bad": int((np.abs(ok) >= 2.5).sum()), "max": round(float(np.abs(ok).max()), 2) if ok.size else 0.0}


MAX_SHARED_G = 0.03        # larger trapezoids of one page are the page's own, not the camera's


def apply_margin_rect(flat: np.ndarray, d: dict, g_shared: float | None = None, extra: list | None = None, w_shared: float | None = None):
    """Warp every image row so that both text-block margins are vertical.

    If a margin is missing (weight, finger) it is reconstructed from the other margin and the shared trapezoid
    (g_shared, from the neighbouring page of the same capture).
    """
    extra = list(extra or [])
    cl, cr = d.get("cl"), d.get("cr")
    if not cl and not cr:
        return flat, 0.0, extra
    if (not cl or not cr) and g_shared is None:
        return flat, 0.0, extra      # a single margin is not enough (shear and trapezoid cannot be separated)
    H, W = flat.shape[:2]
    g = d.get("g")
    if g is None:                  # a margin is hidden: the trapezoid of the neighbouring page stands in, but only a camera tilt's worth of it
        g = float(np.clip(g_shared if g_shared is not None else 0.0, -MAX_SHARED_G, MAX_SHARED_G))
    w0, ym = d["w0"], d["ymid"]
    if (not cl or not cr) and w_shared:
        w0 = w_shared              # one margin is hidden (finger, weight): what lies beyond the page (hand, mat) must not give the width of the text block
    if not cl:
        cl = [cr[0] - g * w0 / H, cr[1] + (cr[0] - (cr[0] - g * w0 / H)) * 0 - w0 - (cr[0] - (cr[0] - g * w0 / H)) * ym]
        cl[1] = cr[0] * ym + cr[1] - w0 - cl[0] * ym
    if not cr:
        cr = [cl[0] + g * w0 / H, 0.0]
        cr[1] = cl[0] * ym + cl[1] + w0 - cr[0] * ym
    yy = np.arange(H, dtype=np.float64)
    L = cl[0] * yy + cl[1]
    R = cr[0] * yy + cr[1]
    L0, R0 = cl[0] * ym + cl[1], cr[0] * ym + cr[1]
    width = R - L
    corr = float(np.max(np.abs(width / (R0 - L0) - 1)) * 100 + np.max(np.abs((L + R) / 2 - (L0 + R0) / 2)) / W * 100)
    if corr < 0.15 or corr > (25 if d.get("cl") and d.get("cr") else 12):
        return flat, 0.0, extra
    sc = (width / (R0 - L0)).astype(np.float32)
    # widen the page as far as the straightening moves it: nothing may be pushed out of the frame
    lo = int(np.floor(np.min(L0 - L / sc)))
    hi = int(np.ceil(np.max(L0 + (W - L) / sc)))
    xo = np.arange(min(0, lo), max(W, hi), dtype=np.float32)
    mapx = (L[:, None] + (xo[None, :] - L0) * sc[:, None]).astype(np.float32)
    mapy = np.repeat(np.arange(H, dtype=np.float32)[:, None], len(xo), axis=1)
    ex = [cv2.remap(e, mapx, mapy, cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT, borderValue=0) for e in extra]
    out = cv2.remap(flat, mapx, mapy, cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=(245, 245, 245))
    return out, corr, ex


def margin_shear(flat: np.ndarray, extra: list | None = None):
    """Single-page variant: measure the margins and apply them."""
    return apply_margin_rect(flat, margin_lines(flat), None, extra)


def capture_spine_candidates(img: np.ndarray) -> list[tuple[float, float, float, str]]:
    """Gutter candidates for a raw capture (in analysis coordinates, best first)."""
    H0, W0 = img.shape[:2]
    sc = ANALYSIS_W / W0
    small = cv2.resize(img, (ANALYSIS_W, int(H0 * sc)), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    mask = paper_mask(small)
    if mask.mean() < 255 * 0.05:
        mask[:] = 255
    found = spine_candidates(gray, mask, coloured(small))
    xs = np.nonzero(mask.any(axis=0))[0]
    if len(xs) > 0.3 * mask.shape[1]:                  # the middle of the book as the last resort: a page with sideways tables or rules
        mid = 0.5 * (float(np.percentile(xs, 1)) + float(np.percentile(xs, 99)))      # shows no fold of its own, and its lines fool the others
        if all(abs(mid - c[1]) > 0.03 * mask.shape[1] for c in found):
            found = found + [(0.0, mid, 0.0, "mid")]
    return found


def spine_cut_metric(flat: np.ndarray, part: str, obj: np.ndarray | None = None) -> float:
    """Share of text lines that the page cut at the gutter reaches into (print right at the gutter edge).

    On the light-corrected flat page there is normally only the white gutter margin. 0 = clean, 1 = text cut apart.
    """
    g = cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY) if flat.ndim == 3 else flat
    f = 2
    sm = cv2.resize(g, (g.shape[1] // f, g.shape[0] // f), interpolation=cv2.INTER_AREA)
    h, w = sm.shape
    bw = cv2.adaptiveThreshold(sm, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 15) > 0
    bw[: int(h * 0.03)] = False
    bw[int(h * 0.97):] = False
    if obj is not None and obj.any():
        ob = cv2.resize(obj, (w, h), interpolation=cv2.INTER_NEAREST) > 0
        bw &= ~ob
    n, lab, st, _ = cv2.connectedComponentsWithStats(bw.astype(np.uint8), connectivity=8)
    # only letter-sized marks count: the shadow line of the fold is tall, not print
    ok = (st[:, cv2.CC_STAT_AREA] >= 6) & (st[:, cv2.CC_STAT_HEIGHT] < 0.06 * h) & (st[:, cv2.CC_STAT_WIDTH] < 0.12 * w)
    ok[0] = False
    bw = np.isin(lab, np.nonzero(ok)[0])
    # text rows = rows with ink inside the text block (middle 60 %)
    body = bw[:, int(w * 0.2): int(w * 0.8)].sum(axis=1) > 3
    strip = max(3, int(w * 0.006))
    edge = bw[:, w - strip:] if part == "L" else bw[:, :strip]
    hit = edge.sum(axis=1) > 1
    if body.sum() < 20:
        return 0.0
    return float((hit & body).sum() / body.sum())


def crop_to_gutter(flat: np.ndarray, part: str, ext_px: int, extra: list | None = None):
    """Cut the flat page (extended by `ext_px` beyond the gutter) in the middle of the white gutter margin.

    The gutter line is never pixel-exact; a fixed cut would split letters. Here the gutter side is deliberately
    dewarped generously and then cut at the text-free gap between the two text blocks - both pages meet
    at the same place of the double page.
    Returns (flat, extra, cut info).
    """
    extra = list(extra or [])
    H, W = flat.shape[:2]
    if part not in ("L", "R") or ext_px <= 2:
        return flat, extra, {"cut": None}
    g = cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY)
    f = 2
    sm = cv2.resize(g, (W // f, H // f), interpolation=cv2.INTER_AREA)
    h, w = sm.shape
    bw = cv2.adaptiveThreshold(sm, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 15) > 0
    # drop noise/shadow: only character-sized components
    n, lab, st, _ = cv2.connectedComponentsWithStats(bw.astype(np.uint8), connectivity=8)
    ok = (st[:, cv2.CC_STAT_AREA] >= 5) & (st[:, cv2.CC_STAT_HEIGHT] < 0.06 * h) & (st[:, cv2.CC_STAT_WIDTH] < 0.12 * w)
    ok[0] = False
    ink = np.isin(lab, np.nonzero(ok)[0])
    body_rows = slice(int(h * 0.08), int(h * 0.92))
    col = ink[body_rows].mean(axis=0)
    e = ext_px // f
    zone = range(max(0, w - e - int(0.05 * w)), w) if part == "L" else range(0, min(w, e + int(0.05 * w)))
    thr = 0.0015
    runs, cur = [], None
    for x in zone:
        if col[x] <= thr:
            cur = [x, x] if cur is None else [cur[0], x]
        elif cur is not None:
            runs.append(cur)
            cur = None
    if cur is not None:
        runs.append(cur)
    nominal = (w - e) if part == "L" else e
    # never keep a strip of the neighbouring page: the cut may move into this page, hardly beyond the fold
    slack = int(0.01 * w)
    runs = [[r[0], min(r[1], nominal + slack)] if part == "L" else [max(r[0], nominal - slack), r[1]] for r in runs]
    runs = [r for r in runs if r[1] - r[0] >= 3]
    if not runs:
        # print runs into the fold: keep a few millimetres beyond it rather than cut through the last letters
        cutx = min(w, nominal + slack) if part == "L" else max(0, nominal - slack)
        # a bent fold is not a straight line: follow letters that reach a little further, up to the first clean column
        step, limit = (1, min(w - 1, nominal + 3 * slack)) if part == "L" else (-1, max(0, nominal - 3 * slack))
        x = int(np.clip(cutx, 0, w - 1))
        while x != limit and col[x] > thr:
            x += step
        cutx = x + step * 2
        info = {"cut": cutx * f, "gap": 0}
    else:
        # largest gap; for similar size the one closest to the nominal gutter
        best = max(runs, key=lambda r: (r[1] - r[0]) - 0.15 * abs((r[0] + r[1]) / 2 - nominal))
        cutx = (best[0] + best[1]) // 2
        info = {"cut": cutx * f, "gap": (best[1] - best[0]) * f}
    # leave a visible white rim between the last letter and the cut, as far as it stays clean
    step = 1 if part == "L" else -1
    for _ in range(8):
        nxt = cutx + step
        if not 0 <= nxt < w or col[nxt] > thr:
            break
        cutx = nxt
        info["cut"] = cutx * f
    cx = int(cutx * f)
    if part == "L":
        out = flat[:, :cx]
        ex = [e_[:, :cx] for e_ in extra]
    else:
        out = flat[:, cx:]
        ex = [e_[:, cx:] for e_ in extra]
    return out, ex, info


def trim_beyond_paper(flat: np.ndarray, part: str, extra: list, hidden: np.ndarray | None = None) -> tuple[np.ndarray, list]:
    """Cut a flat page where the paper ends: from the first mostly dark column outwards there is only cover and table.
    hidden: mask of a hand lying there - it says nothing about what is under it, so it does not count."""
    g = cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY)
    W = g.shape[1]
    rows = slice(int(g.shape[0] * 0.1), int(g.shape[0] * 0.9))
    seen = np.ones_like(g[rows], bool) if hidden is None else hidden[rows] == 0
    dark = ((g[rows] < 90) & seen).sum(axis=0) > 0.6 * np.maximum(seen.sum(axis=0), 0.2 * seen.shape[0])
    paper = ((g[rows] > 165) & seen).sum(axis=0) > 0.6 * np.maximum(seen.sum(axis=0), 0.2 * seen.shape[0])
    paper = np.convolve(paper.astype(np.float32), np.ones(max(9, W // 50)) / max(9, W // 50), "same") > 0.9   # a broad stretch of it
    if part == "L":
        dark, paper = dark[::-1], paper[::-1]
    start = int(W * 0.55)
    hits = np.nonzero(dark[start:])[0]
    for h in hits:
        x = start + h
        band = max(8, W // 100)
        # paper showing again further out means this was something printed (a dark photo), not the end of the page
        if dark[x:x + band].all() and not paper[x + band:].any():      # a solid band, not a rule or a letter stroke
            def cut(a, x=x):
                return a[:, :x] if part != "L" else a[:, W - x:]

            return cut(flat), [cut(e) for e in extra]
    return flat, extra


def unwrap_spread(img: np.ndarray, mL: PageModel, mR: PageModel):
    """Double page as ONE sheet: both halves are dewarped with a shared gutter, height and rotation so that
    pictures meet across the gutter without offset."""
    import copy
    a, b = copy.copy(mL), copy.copy(mR)
    yt, yb = (a.y_top + b.y_top) / 2, (a.y_bottom + b.y_bottom) / 2
    th, sc = (a.theta + b.theta) / 2, (a.scale + b.scale) / 2
    for m in (a, b):
        m.y_top, m.y_bottom, m.theta, m.scale = yt, yb, th, sc
    # the magnification at the gutter must be equal on both sides, otherwise the picture jumps at the seam
    a.coef, b.coef = list(a.coef), list(b.coef)
    for j in (0, N_BASIS) if len(a.coef) > N_BASIS and len(b.coef) > N_BASIS else (0,):
        mean = (a.coef[j] + b.coef[j]) / 2
        for m in (a, b):
            d = mean - m.coef[j]
            m.coef[j] += d
            if j + 1 < len(m.coef) and (j + 1) % N_BASIS != 0:
                m.coef[j + 1] += d * 0.6
    xs = (a.x_spine + b.x_spine) / 2
    fa = unwrap_page(img, a, xspine=xs)
    fb = unwrap_page(img, b, xspine=xs)
    h = min(fa.shape[0], fb.shape[0])
    fa, fb = fa[:h], fb[:h]
    # equalise brightness at the gutter (shadow remnants) - gentle cross-fade over a narrow strip
    bw = max(6, int(0.012 * (fa.shape[1] + fb.shape[1])))
    wide = np.hstack([fa, fb]).astype(np.float32)
    x = fa.shape[1]
    la = wide[:, x - bw - 4:x - 4].mean(axis=(0, 1))
    lb = wide[:, x + 4:x + bw + 4].mean(axis=(0, 1))
    d = (lb - la) / 2
    ramp = np.linspace(0, 1, bw * 6, dtype=np.float32)[None, :, None]
    wide[:, x - bw * 6:x] += d[None, None, :] * ramp
    wide[:, x:x + bw * 6] -= d[None, None, :] * ramp[:, ::-1]
    # lighten the gutter shadow: column brightness in the gutter zone against its surroundings (lightening only, limited)
    W = wide.shape[1]
    g = wide.mean(axis=2)
    h0, h1 = int(g.shape[0] * 0.15), int(g.shape[0] * 0.85)
    col = np.median(g[h0:h1], axis=0)
    zone = int(0.07 * W)
    ref = 0.5 * (np.median(col[max(0, x - 3 * zone): x - 2 * zone]) + np.median(col[x + 2 * zone: x + 3 * zone]))
    gain = np.ones(W, np.float32)
    seg = col[x - zone: x + zone]
    if ref > 40:
        gain[x - zone: x + zone] = np.clip(ref / np.maximum(seg, 20), 1.0, 1.7)
        gain = cv2.GaussianBlur(gain[None, :], (0, 0), max(3, zone / 8))[0]
        wide *= gain[None, :, None]
    return np.clip(wide, 0, 255).astype(np.uint8)


def flat_colorfulness(flat: np.ndarray) -> float:
    """Share of strongly coloured pixels (Lab chroma) on the dewarped page - maps, photos, posters; paper stays below."""
    sm = cv2.resize(flat, None, fx=0.2, fy=0.2, interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(sm, cv2.COLOR_BGR2LAB).astype(np.float32)
    ch = np.hypot(lab[..., 1] - 128, lab[..., 2] - 128)
    h, w = ch.shape
    core = ch[int(h * 0.05): int(h * 0.95), int(w * 0.05): int(w * 0.95)]
    return float((core > 22).mean())
