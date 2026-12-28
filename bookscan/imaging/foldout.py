"""Parts of a book that are no page: the flap of a jacket with its text, and sheets that fold out (maps, plans, diagrams over two, three panels).

Both have a size of their own and carry no page number. A sheet that does not fit into one picture, shines, or is held by a hand is made from
several pictures: they are laid on one another by what is printed on the sheet (never by the mat, which stays where it is when the book moves),
and each place is taken from the picture that shows it best. Then the sheet is cut out along its own sides and laid flat.
"""
from __future__ import annotations

import cv2
import numpy as np

from ..capture.look_closed import WIDE, apart
from ..capture.presence import one_to_one
from ..capture.shrink import shrink
from .gloss import glare_map
from .spine import _edges, _long_lines

MATCH_W = 1600            # pictures are compared at this width
MIN_MATCHES = 30          # places two pictures must have in common to belong to one sheet
BEND = 14.0               # px at MATCH_W: so far a sheet that is not quite flat may deviate from a plane
MAX_SIDE = 16000          # px: a joined sheet never gets larger than this
STAY = 1.6                # another picture must show a place this much better before it is taken from there: few seams
PANEL = (0.22, 1.2)       # width of a flap as a share of its height
ACROSS = 0.62             # share of the sheet's height over which the two sides of a fold or a flap's edge must differ
TILT = 0.1                # a fold leans no more than this (6 degrees)
RIM = 0.03                # share of the size: so far in from the sides the mat may still show through where two panels do not meet at the same height
CUT = 0.12                # share of a side that lies at the frame of the pictures: the sheet goes on there
PAPER = 60                # grey steps: paper is brighter than the mat by this
DIFFERS = 7.0             # colour distance that counts as different
INSET = 0.0025            # share of the size that is cut off all round: the rim itself is half mat


# ------------------------------------------------------------------ several pictures of one sheet

def _features(img: np.ndarray, use: np.ndarray):
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    kp, des = cv2.SIFT_create(6000).detectAndCompute(gray, use)
    return np.float32([k.pt for k in kp]).reshape(-1, 2), des


def _pair(a, b):
    """Places of b that are the same as places of a: (points in a, points in b), or None."""
    if a[1] is None or b[1] is None or min(len(a[0]), len(b[0])) < MIN_MATCHES:
        return None
    m = one_to_one(a[1], b[1])
    if len(m) < MIN_MATCHES:
        return None
    # `one_to_one` matches the first against the second set
    pa, pb = np.float32([a[0][x.queryIdx] for x in m]), np.float32([b[0][x.trainIdx] for x in m])
    H, ok = cv2.findHomography(pb, pa, cv2.USAC_MAGSAC, BEND)
    if H is None or ok.sum() < MIN_MATCHES:
        return None
    size = np.sqrt(abs(np.linalg.det(H[:2, :2])))
    if not 0.5 < size < 2.0:
        return None
    keep = ok.ravel() > 0
    return pa[keep], pb[keep]


def _terms(p: np.ndarray) -> np.ndarray:
    x, y = p[..., 0], p[..., 1]
    return np.stack([np.ones_like(x), x, y, x * x, x * y, y * y, x ** 3, x * x * y, x * y * y, y ** 3], axis=-1)


class _Lay:
    """Where a place of the joined picture lies in one of the pictures: a plane, and on top of it the gentle bend of the paper."""

    def __init__(self, on: np.ndarray, there: np.ndarray):
        self.H, _ = cv2.findHomography(on, there, cv2.RANSAC, BEND)
        self.lo, self.hi = np.percentile(on, 1, axis=0), np.percentile(on, 99, axis=0)
        left = there - self._plane(on)
        T = _terms(self._unit(on))
        w = np.ones(len(on))
        self.bend = np.zeros((T.shape[1], 2))
        for _ in range(4):                                         # what does not fit in is left out step by step
            A = T * w[:, None]
            self.bend = np.linalg.solve(A.T @ T + 0.02 * len(on) * np.diag([0, *[1e-2] * 2, *[0.05] * 7]) + 1e-6 * np.eye(T.shape[1]), A.T @ left)
            r = np.linalg.norm(left - T @ self.bend, axis=1)
            w = 1.0 / (1.0 + (r / max(0.5, 2 * np.median(r))) ** 2)
        self.error = float(np.median(r))

    def _plane(self, p):
        return cv2.perspectiveTransform(p.reshape(-1, 1, 2).astype(np.float32), self.H).reshape(p.shape)

    def _unit(self, p):                                            # beyond the places in common the bend stays as it is at their rim
        return 2 * (np.clip(p, self.lo, self.hi) - self.lo) / np.maximum(self.hi - self.lo, 1) - 1

    def __call__(self, p: np.ndarray) -> np.ndarray:
        return self._plane(p) + _terms(self._unit(p)) @ self.bend


def _worth(img: np.ndarray, sheet: np.ndarray, skin: np.ndarray) -> np.ndarray:
    """How well each place of the sheet can be seen in this picture (at WIDE): nothing under a hand, a reflection or outside the sheet, little at the rim."""
    small = shrink(img, WIDE)
    glare = cv2.dilate(cv2.resize(glare_map(small), sheet.shape[::-1], interpolation=cv2.INTER_NEAREST), np.ones((13, 13), np.uint8)) > 0
    good = (sheet > 0) & (cv2.dilate(skin, np.ones((9, 9), np.uint8)) == 0)
    good[[0, -1]] = good[:, [0, -1]] = False
    d = cv2.distanceTransform(good.astype(np.uint8), cv2.DIST_L2, 5)
    w = 0.02 * (sheet > 0) + np.minimum(d, 60) / 60
    w[glare] *= 0.03                                               # better than nothing, if no other picture shows the place
    return w.astype(np.float32)


def _only_hands(seen: dict) -> dict:
    """Print in the colour of skin that runs out of the picture (a large sheet, taken in parts) is no hand: at the frame it lies between other print, a hand comes in over the mat."""
    skin, fine = seen["skin"], seen["fine"]
    n, lab = cv2.connectedComponents(cv2.dilate(skin, np.ones((3, 3), np.uint8)), connectivity=8)
    if n < 2:
        return seen
    d = 2
    rim = lambda m: np.concatenate([m[d, :], m[:, -1 - d], m[-1 - d, ::-1], m[::-1, d]])          # noqa: E731 - once around the picture
    at, on = rim(lab), rim(fine)
    keep = np.zeros(n, bool)
    for i in range(1, n):
        run = np.nonzero(at == i)[0]
        if not len(run):
            continue                                               # (does not reach the frame at all: print, or a finger of a hand that does)
        ends = [run[0] - np.arange(8, 40), run[-1] + np.arange(8, 40)]
        beside = [on[e % len(on)][at[e % len(at)] == 0] for e in ends]
        keep[i] = not all(len(b) and b.mean() > 0.5 for b in beside)
    return {**seen, "skin": ((skin > 0) & keep[lab]).astype(np.uint8)}


def join(images: list[np.ndarray]) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, dict]:
    """One picture of the sheet from all: (picture, its sheet mask, hands on it, mask of what is still under a hand or a reflection, what happened)."""
    seen = [_only_hands(apart(im)) for im in images]
    if len(images) == 1:
        w = _worth(images[0], seen[0]["fine"], seen[0]["skin"])
        return images[0], seen[0]["fine"], seen[0]["skin"], ((seen[0]["fine"] > 0) & (w < 0.031) & _inner(seen[0]["fine"])).astype(np.uint8), {"shots": 1, "used": [0], "error": 0.0, "inside": _interior(w.shape)}
    small = [shrink(im, MATCH_W) for im in images]
    feats = []
    for s, a in zip(small, seen):
        use = cv2.resize(cv2.erode(a["fine"] * (cv2.dilate(a["skin"], np.ones((9, 9), np.uint8)) == 0).astype(np.uint8), np.ones((5, 5), np.uint8)) * 255, s.shape[1::-1], interpolation=cv2.INTER_NEAREST)
        feats.append(_features(s, use))
    n = len(images)
    pairs = {}
    for i in range(n):
        for j in range(i + 1, n):
            got = _pair(feats[i], feats[j])
            if got:
                pairs[i, j], pairs[j, i] = got, got[::-1]
    links = [sum(len(pairs[i, j][0]) for j in range(n) if (i, j) in pairs) for i in range(n)]
    home = int(np.argmax(links)) if any(links) else 0
    # from the picture in the middle outwards: a picture that shares nothing with it is laid on by way of one that does
    lays: dict[int, list] = {home: []}
    while True:
        open_ = [(len(pairs[i, j][0]), i, j) for i in lays for j in range(n) if j not in lays and (i, j) in pairs]
        if not open_:
            break
        _, i, j = max(open_)
        lays[j] = [*lays[i], _Lay(*pairs[i, j])]

    def there(j: int, p: np.ndarray) -> np.ndarray:
        for lay in lays[j]:
            p = lay(p)
        return p
    # the frame that holds the sheet as all pictures show it, in the coordinates of the one in the middle
    boxes = []
    for j in lays:
        h, w = small[j].shape[:2]
        ys, xs = np.nonzero(cv2.resize(seen[j]["fine"], (w, h), interpolation=cv2.INTER_NEAREST))
        if not len(xs):
            continue
        c = np.float32([[xs.min(), ys.min()], [xs.max(), ys.min()], [xs.max(), ys.max()], [xs.min(), ys.max()]])
        back = c
        for lay in reversed(lays[j]):                              # (the way back is the inverse of the planes)
            back = cv2.perspectiveTransform(back.reshape(-1, 1, 2), np.linalg.inv(lay.H)).reshape(-1, 2)
        boxes.append(back)
    pts = np.vstack(boxes)
    h0, w0 = small[home].shape[:2]
    lo = np.floor(np.maximum(pts.min(axis=0) - 0.05 * w0, [-1.6 * w0, -1.6 * h0]))
    hi = np.ceil(np.minimum(pts.max(axis=0) + 0.05 * w0, [2.6 * w0, 2.6 * h0]))
    zoom = images[home].shape[1] / w0
    zoom = min(zoom, MAX_SIDE / float((hi - lo).max()))
    W, H = (np.ceil((hi - lo) * zoom)).astype(int)
    # places are looked up on a coarse grid; between its points a straight line is close enough
    step = 16
    gx, gy = np.meshgrid(np.arange(0, W + step, step), np.arange(0, H + step, step))
    grid = np.stack([gx, gy], axis=-1).astype(np.float32) / zoom + lo.astype(np.float32)
    order = sorted(lays, key=lambda j: j != home)
    fine_at = WIDE / images[home].shape[1]                          # what is measured is measured as large as in a single picture
    cw, ch = max(1, round(W * fine_at)), max(1, round(H * fine_at))
    worth, sheets, hands, maps, insides, coarse = [], [], [], [], [], {}
    for j in order:
        g = there(j, grid.reshape(-1, 2)).reshape(grid.shape).astype(np.float32)
        coarse[j] = g
        gg = _fill(g, step, W, H, cw, ch)
        k = WIDE / small[j].shape[1]
        hands.append(cv2.remap(seen[j]["skin"], gg[..., 0] * k, gg[..., 1] * k, cv2.INTER_NEAREST, borderValue=0))
        maps.append(gg * k)
        insides.append(cv2.remap(_interior(seen[j]["fine"].shape), gg[..., 0] * k, gg[..., 1] * k, cv2.INTER_NEAREST, borderValue=0))
        worth.append(cv2.remap(_worth(images[j], seen[j]["fine"], seen[j]["skin"]), gg[..., 0] * k, gg[..., 1] * k, cv2.INTER_LINEAR, borderValue=0))
        sheets.append(cv2.remap(seen[j]["fine"], gg[..., 0] * k, gg[..., 1] * k, cv2.INTER_NEAREST, borderValue=0))
    # what has the colour of skin in every picture that shows the place is printed there: a hand holds the sheet somewhere else each time
    shows = np.stack(sheets) > 0
    printed = (shows.sum(axis=0) > 1) & ((np.stack(hands) > 0) | ~shows).all(axis=0)
    printed = cv2.morphologyEx(printed.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    if printed.any():
        for n_, j in enumerate(order):
            a = seen[j]
            free = cv2.remap(_worth(images[j], a["fine"], np.zeros_like(a["skin"])), maps[n_][..., 0], maps[n_][..., 1], cv2.INTER_LINEAR, borderValue=0)
            near = cv2.dilate(printed, np.ones((9, 9), np.uint8)) > 0
            worth[n_] = np.where(near, np.maximum(free, worth[n_]), worth[n_])
    skin = ((np.stack(hands) > 0).any(axis=0) & (printed == 0)).astype(np.uint8)
    inside = np.stack(insides).max(axis=0)
    stack = np.stack(worth)
    stack[0] *= STAY
    pick = stack.argmax(axis=0).astype(np.uint8)
    pick = cv2.medianBlur(pick, 15)
    skin &= np.take_along_axis(np.stack(hands), pick[None].astype(int), axis=0)[0]
    sheet = (np.stack(sheets).max(axis=0) > 0).astype(np.uint8)
    hidden = ((sheet > 0) & (np.stack(worth).max(axis=0) < 0.031) & _inner(sheet)).astype(np.uint8)
    out, total = np.zeros((H, W, 3), np.float32), np.zeros((H, W), np.float32)
    base = None
    for n_, j in enumerate(order):
        share = (pick == n_).astype(np.float32)
        if n_ and not share.any():
            continue
        warped = _warp(images[j], coarse[j], step, W, H, images[j].shape[1] / small[j].shape[1])
        tiny = cv2.resize(warped, (cw, ch), interpolation=cv2.INTER_AREA).astype(np.float32)
        if base is None:
            base, cover = tiny.copy(), worth[n_] > 0.2
        else:
            both = cover & (worth[n_] > 0.2)
            if both.sum() > 200:                                   # the lamp stands elsewhere now: brought to the light of what is there already
                gain = np.clip(np.median(base[both], axis=0) / np.maximum(1, np.median(tiny[both], axis=0)), 0.7, 1.4)
                warped = np.clip(warped.astype(np.float32) * gain, 0, 255)
                tiny = tiny * gain
            new = (worth[n_] > 0.2) & ~cover
            base[new], cover = tiny[new], cover | new
        a = cv2.resize(cv2.GaussianBlur(share, (0, 0), 1.6), (W, H), interpolation=cv2.INTER_LINEAR)
        if n_ == 0:
            a = np.maximum(a, 1e-4)
        out += warped.astype(np.float32) * a[..., None]
        total += a
    out /= np.maximum(total, 1e-6)[..., None]
    lost = [j for j in range(n) if j not in lays]
    return out.clip(0, 255).astype(np.uint8), sheet, skin, hidden, {"shots": n, "inside": inside, "used": sorted(lays), "lost": lost, "error": round(max((lay.error for v in lays.values() for lay in v), default=0.0), 2)}


def _interior(shape) -> np.ndarray:
    """1 where a picture shows a place with room around it, 0 along the frame of the picture."""
    m = np.zeros(shape[:2], np.uint8)
    d = max(3, shape[1] // 80)
    m[d:-d, d:-d] = 1
    return m


def _inner(sheet: np.ndarray) -> np.ndarray:
    return cv2.erode(sheet, np.ones((15, 15), np.uint8)) > 0


def _fill(g: np.ndarray, step: int, W: int, H: int, w: int, h: int) -> np.ndarray:
    """The coarse grid read at w x h places of a picture of W x H."""
    x, y = np.meshgrid((np.arange(w) + 0.5) * W / w / step, (np.arange(h) + 0.5) * H / h / step)
    return cv2.remap(g, x.astype(np.float32), y.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def _warp(img: np.ndarray, g: np.ndarray, step: int, W: int, H: int, zoom: float) -> np.ndarray:
    out = np.zeros((H, W, 3), np.uint8)
    for y in range(0, H, 1024):                                    # in strips: the full grid of a large sheet would take a gigabyte
        h = min(1024, H - y)
        a, b = np.meshgrid(np.arange(W, dtype=np.float32) / step, np.arange(y, y + h, dtype=np.float32) / step)
        m = cv2.remap(g, a, b, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE) * zoom
        out[y: y + h] = cv2.remap(img, m[..., 0], m[..., 1], cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT)
    return out


# ------------------------------------------------------------------ the sheet in the picture

def folds(img: np.ndarray, sheet: np.ndarray) -> list[dict]:
    """Lines from top to bottom of the sheet on whose two sides it looks different: the gutter, the edge of a flap. {a, b: x = a*y + b, at, apart, along}, in
    shares of the picture's width, from left to right."""
    small = shrink(img, 960)
    H, W = small.shape[:2]
    mask = cv2.resize(sheet, (W, H), interpolation=cv2.INTER_NEAREST)
    lab = cv2.cvtColor(cv2.medianBlur(small, 5), cv2.COLOR_BGR2LAB).astype(np.float32)
    ys = np.nonzero(mask.sum(axis=1) > 0.15 * W)[0]
    if len(ys) < 0.2 * H:
        return []
    rows = np.arange(ys[0], ys[-1] + 1, 3)
    out = []
    for a, xm, _ in _long_lines(_edges(small)):
        if abs(a) > TILT:                                          # a slanting line is drawn on the map
            continue
        x = xm + a * (rows - H / 2)
        off = np.array([5, 9, 13, 17, 21, 25])
        left, right = np.rint(x[:, None] - off).astype(int), np.rint(x[:, None] + off).astype(int)
        if left.min() < 0 or right.max() >= W:
            continue
        on = (mask[rows[:, None], left].mean(axis=1) > 0.7) & (mask[rows[:, None], right].mean(axis=1) > 0.7)
        if on.mean() < ACROSS:                                     # an outer side: mat beyond it
            continue
        d = np.linalg.norm(np.median(lab[rows[:, None], left], axis=1) - np.median(lab[rows[:, None], right], axis=1), axis=1)[on]
        near = np.array([3, 5])                                    # right beside the line: of several lines next to each other the one on the step itself counts
        step = np.linalg.norm(lab[rows[:, None], np.rint(x[:, None] - near).astype(int)].mean(axis=1) - lab[rows[:, None], np.rint(x[:, None] + near).astype(int)].mean(axis=1), axis=1)[on]
        out.append({"step": float(np.median(step)), "a": float(a), "b": float((xm - a * H / 2) / W), "at": float(x.mean() / W), "apart": float(np.median(d)), "along": float((d > DIFFERS).mean())})
    out = sorted((f for f in out if f["along"] >= ACROSS), key=lambda f: f["at"])
    kept: list[dict] = []
    for f in out:
        if kept and f["at"] - kept[-1]["at"] < 0.02:
            if f["step"] > kept[-1]["step"]:
                kept[-1] = f
        else:
            kept.append(f)
    return kept


def _smooth(x: np.ndarray, y: np.ndarray, deg: int, outward: float) -> np.ndarray:
    """A curve through the rim of the sheet; what lies inside it (a hand, a clamp bites a piece out) counts little."""
    u = 2 * (x - x[0]) / max(1.0, x[-1] - x[0]) - 1
    w = np.ones(len(x))
    c = np.polyfit(u, y, deg)
    for _ in range(12):
        r = (y - np.polyval(c, u)) * outward                       # positive: outside the curve
        s = max(0.6, 1.5 * np.median(np.abs(r)))
        w = np.where(r > 0, 1.0 / (1 + (r / (3 * s)) ** 2), 1.0 / (1 + (r / s) ** 2))
        c = np.polyfit(u, y, deg, w=w)
    return c


def _rim(x: np.ndarray, y: np.ndarray, deg: int, outward: float, reach: float) -> np.ndarray:
    """The rim itself, place by place: the curve, and what the paper really does around it (a fold is a kink, no bend), as far as that is no bite and no crumb."""
    fit = np.polyval(_smooth(x, y, deg, outward), 2 * (x - x[0]) / max(1.0, x[-1] - x[0]) - 1)
    off = y - fit
    ok = np.abs(off) < reach
    if not reach or ok.sum() < 0.3 * len(x):
        return fit
    off = np.interp(x, x[ok], off[ok])
    k = max(3, len(x) // 20) | 1
    pad = np.pad(off, k // 2, mode="edge")
    off = np.median(np.lib.stride_tricks.sliding_window_view(pad, k), axis=1)
    for _ in range(2):                                             # without a step: a step in the rim would become a step in the print
        off = np.convolve(np.pad(off, k // 2, mode="edge"), np.ones(k) / k, mode="valid")
    return fit + off


def flatten(img: np.ndarray, sheet: np.ndarray, skin: np.ndarray, left: dict | None = None, right: dict | None = None, stiff: bool = False) -> tuple[np.ndarray, np.ndarray] | None:
    """The part of the sheet between two folds (None: up to its own outer side), laid flat: upper and lower rim become straight lines. stiff: one panel
    without a fold of its own, whose rim is a gentle bend and nothing else. Returns (picture, where its places lie in `sheet`) or None: no outline."""
    k = img.shape[1] / sheet.shape[1]
    H, W = sheet.shape
    ys, xs = np.mgrid[0:H, 0:W]
    part = sheet > 0
    for f, side in ((left, 1), (right, -1)):
        if f:
            part &= side * (xs - (f["a"] * ys + f["b"] * W)) > 0
    hand = cv2.dilate(cv2.morphologyEx(skin, cv2.MORPH_CLOSE, np.ones((25, 25), np.uint8)), np.ones((13, 13), np.uint8))
    m = cv2.morphologyEx((part & (hand == 0)).astype(np.uint8), cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, 8)
    if n < 2:
        return None
    keep = [i for i in range(1, n) if st[i, 4] > 0.1 * st[1:, 4].max()]
    m = np.isin(lab, keep).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((21, 21), np.uint8))
    if m.sum() < 0.01 * m.size:
        return None
    rows = np.nonzero(m.sum(axis=1) > 0.3 * m.sum(axis=1).max())[0]
    mid = rows[len(rows) // 8: -max(1, len(rows) // 8)]

    def side_line(fold, edge, outward):
        if fold:
            return np.array([fold["a"], fold["b"] * W])
        near = np.clip(edge[:, None] + outward * np.arange(2, 12), 0, W - 1).astype(int)
        seen = hand[mid[:, None], near].max(axis=1) == 0           # where a hand holds the sheet, nothing is known about its side
        rows_, edge = (mid[seen], edge[seen]) if seen.sum() > 0.2 * len(mid) else (mid, edge)
        c = _smooth(rows_.astype(float), edge, 1, outward)
        slope = 2 * c[0] / max(1.0, float(rows_[-1] - rows_[0]))
        return np.array([slope, c[1] - c[0] - slope * rows_[0]])
    lin = side_line(left, m[mid].argmax(axis=1).astype(float), -1.0)
    rin = side_line(right, (W - m[mid][:, ::-1].argmax(axis=1)).astype(float), 1.0)
    cols = np.nonzero(m.sum(axis=0) > 0.4 * np.percentile(m.sum(axis=0)[m.any(axis=0)], 80))[0]
    if len(cols) < 12:
        return None
    cols = cols[len(cols) // 50: len(cols) - len(cols) // 50]
    deg = 2 if stiff else 5 if len(cols) > 0.6 * len(rows) else 3
    reach = 0 if stiff else 0.02 * len(rows)
    top = _rim(cols.astype(float), m[:, cols].argmax(axis=0).astype(float), deg, -1.0, reach)
    bottom = _rim(cols.astype(float), (H - m[::-1, cols].argmax(axis=0)).astype(float), deg, 1.0, reach)
    last = max(4, len(cols) // 12)

    def curve(c, x):                                               # beyond its ends the rim goes on straight
        a0, a1 = (c[last] - c[0]) / (cols[last] - cols[0]), (c[-1] - c[-1 - last]) / (cols[-1] - cols[-1 - last])
        return np.interp(x, cols, c) + a0 * np.minimum(0, x - cols[0]) + a1 * np.maximum(0, x - cols[-1])

    def corner(line, c):                                           # where a side meets the upper or lower rim
        y = float(np.mean(rows))
        for _ in range(8):
            y = float(curve(c, line[0] * y + line[1]))
        return line[0] * y + line[1]
    x0, x1, x2, x3 = corner(lin, top), corner(rin, top), corner(lin, bottom), corner(rin, bottom)
    n = 129
    t = np.linspace(0, 1, n)
    ut, ub = x0 + (x1 - x0) * t, x2 + (x3 - x2) * t
    yt, yb = curve(top, ut), curve(bottom, ub)
    wide = 0.5 * (np.hypot(np.diff(ut), np.diff(yt)).sum() + np.hypot(np.diff(ub), np.diff(yb)).sum())
    high = float(np.median(np.hypot(yb - yt, ub - ut)))
    if wide < 20 or high < 20:
        return None
    ow, oh = int(round(wide * k)), int(round(high * k))
    v = np.linspace(INSET, 1 - INSET, 65)
    inset = np.linspace(0 if left else INSET, 1 if right else 1 - INSET, n)      # at a fold print runs right up to it
    ut, ub, yt, yb = (np.interp(inset, t, q) for q in (ut, ub, yt, yb))
    gx = ut[None] * (1 - v[:, None]) + ub[None] * v[:, None]
    gy = yt[None] * (1 - v[:, None]) + yb[None] * v[:, None]
    grid = np.dstack([gx, gy]).astype(np.float32) * k
    a, b = np.meshgrid(np.linspace(0, n - 1, ow, dtype=np.float32), np.linspace(0, 64, oh, dtype=np.float32))
    full = cv2.remap(grid, a, b, cv2.INTER_LINEAR)
    out = cv2.remap(img, full[..., 0], full[..., 1], cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return out if stiff else _no_mat(out, _mat_light(img, sheet)), grid / k


def _mat_light(img: np.ndarray, sheet: np.ndarray) -> float:
    """How bright the mat is right around the sheet."""
    ring = (cv2.dilate(sheet, np.ones((41, 41), np.uint8)) > 0) & (cv2.dilate(sheet, np.ones((9, 9), np.uint8)) == 0)
    gray = cv2.cvtColor(shrink(img, WIDE), cv2.COLOR_BGR2GRAY)
    gray = cv2.resize(gray, sheet.shape[::-1])
    return float(np.median(gray[ring])) if ring.any() else 0.0


def _no_mat(img: np.ndarray, mat: float) -> np.ndarray:
    """What shows of the mat at the upper and lower rim (two panels do not always meet at the same height) gets the colour of the paper right beside it."""
    h, w = img.shape[:2]
    d = max(8, int(h * RIM))
    for a in (img, img[::-1]):
        gray = cv2.blur(cv2.cvtColor(a[:3 * d], cv2.COLOR_BGR2GRAY), (5, 3)).astype(np.float32)
        paper = np.median(gray[d:], axis=0)
        dark = (gray[:d] < mat + 0.6 * (paper - mat)).astype(np.uint8)
        dark = cv2.morphologyEx(cv2.copyMakeBorder(dark, 12, 0, 0, 0, cv2.BORDER_REPLICATE), cv2.MORPH_CLOSE, np.ones((5, 31), np.uint8))[12:]      # over the lines of the grid
        depth = np.where(dark.all(axis=0), 0, (1 - dark).argmax(axis=0))
        gone = np.nonzero((depth > 0) & (paper - mat > PAPER))[0]      # dark print does not tell itself from the mat: left alone
        if not len(gone):
            continue
        depth = np.minimum(depth + 5, d)                           # (the cut edge of the paper is darker)
        tone = cv2.blur(a[:3 * d], (61, 5))
        edge = tone[np.minimum(depth[gone] + 3, 3 * d - 1), gone]
        for y in range(int(depth[gone].max())):
            on = y < depth[gone]
            a[y, gone[on]] = edge[on]
    return img


def _extent(sheet: np.ndarray) -> tuple[float, float, float]:
    """Left and right end and height of the sheet, as shares of the picture's width."""
    m = _open_big(sheet)
    cols, rows = np.nonzero(m.sum(axis=0) > 0.15 * m.shape[0])[0], np.nonzero(m.sum(axis=1) > 0.1 * m.shape[1])[0]
    if not len(cols) or not len(rows):
        return 0.0, 1.0, 1.0
    W = m.shape[1]
    return cols[0] / W, cols[-1] / W, (rows[-1] - rows[0]) / W


def _open_big(sheet: np.ndarray) -> np.ndarray:
    m = cv2.morphologyEx(sheet, cv2.MORPH_OPEN, np.ones((25, 25), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, 8)
    return m if n < 3 else np.isin(lab, [i for i in range(1, n) if st[i, 4] > 0.12 * st[1:, 4].max()]).astype(np.uint8)


def find_flap(img: np.ndarray, sheet: np.ndarray, side: str | None = None) -> tuple[str, dict, dict | None] | None:
    """(side it lies on, its inner edge, the gutter if it can be seen), or None: the panel between an outer side and the first edge inwards."""
    x0, x1, high = _extent(sheet)
    lines = folds(img, sheet)
    best = None
    for s in ("L", "R") if side not in ("L", "R") else (side,):
        run = lines if s == "L" else lines[::-1]
        for i, f in enumerate(run):
            wide = f["at"] - x0 if s == "L" else x1 - f["at"]
            if not PANEL[0] * high < wide < PANEL[1] * high:
                continue
            score = f["step"] * f["along"]
            if best is None or score > best[0]:
                best = (score, s, f, run[i + 1] if i + 1 < len(run) else None)
            break
    return best[1:] if best else None


def find_sheet(img: np.ndarray, sheet: np.ndarray, side: str | None = None) -> tuple[dict | None, dict | None]:
    """(left fold, right fold) between which the unfolded sheet lies; None: it ends at its own outer side. side: "L" | "R" (the half of the capture it lies in),
    "whole": it goes across the gutter; not given: the wider half, or everything if no gutter can be told."""
    if side == "whole":
        return None, None
    x0, x1, _ = _extent(sheet)
    lines = [f for f in folds(img, sheet) if min(f["at"] - x0, x1 - f["at"]) > 0.12 * (x1 - x0)]
    if not lines:
        return None, None
    if side in ("L", "R"):
        f = max(lines, key=lambda f: f["step"] * f["along"])
        return (None, f) if side == "L" else (f, None)
    f = max(lines, key=lambda f: f["step"] * f["along"])
    l, r = f["at"] - x0, x1 - f["at"]
    if max(l, r) < 1.12 * min(l, r):                               # both halves alike: a picture across the whole opening
        return None, None
    return (None, f) if l > r else (f, None)


def gutter(img: np.ndarray, kind: str, side: str) -> dict | None:
    """Where the page beside a flap or an unfolded sheet begins, in one picture."""
    sheet = apart(img)["fine"]
    if kind == "flap":
        got = find_flap(img, sheet, side)
        return (got[2] or got[1]) if got else None
    left, right = find_sheet(img, sheet, side)
    return left or right


def cover_up(img: np.ndarray, fold: dict | None, side: str) -> np.ndarray:
    """The picture with everything on one side of the fold painted like the mat: what is left is the page beside it."""
    if fold is None or side not in ("L", "R"):
        return img
    H, W = img.shape[:2]
    top, foot = fold["b"] * W, fold["a"] * H + fold["b"] * W
    edge = 0 if side == "L" else W
    out = img.copy()
    rim = np.concatenate([img[: H // 40: 8, ::16].reshape(-1, 3), img[-H // 40:: 8, ::16].reshape(-1, 3)])
    cv2.fillConvexPoly(out, np.int32([[edge, 0], [round(top), 0], [round(foot), H], [edge, H]]), [int(v) for v in np.median(rim, axis=0)])
    return out


def make(images: list[np.ndarray], kind: str, side: str | None = None) -> tuple[np.ndarray, dict]:
    """The flat picture of a flap ("flap") or an unfolded sheet ("foldout"), and what is known about it. Never fails: without a clear outline the
    picture stays as it is."""
    img, sheet, skin, hidden, info = join(images)
    info["side"] = side
    left = right = None
    if kind == "flap":
        got = find_flap(img, sheet, side)
        if got:
            info["side"], edge, gutter_ = got
            left, right = (None, edge) if info["side"] == "L" else (edge, None)
            info["gutter"] = gutter_ or edge
    else:
        left, right = find_sheet(img, sheet, side)
        info["gutter"] = left or right
        info["side"] = side or ("R" if left else "L" if right else "whole")
    flat = flatten(img, sheet, skin, left, right, stiff=kind == "flap")
    info["outline"] = flat is not None
    inside = info.pop("inside")
    info["hidden"], info["cut"] = 0.0, []
    if flat is None:
        return img, info
    flat, at = flat
    look = lambda m, g: cv2.remap(m, g[..., 0], g[..., 1], cv2.INTER_NEAREST, borderValue=0)          # noqa: E731
    info["hidden"] = round(float(look(hidden, at).mean()), 4)          # share of the flat sheet nobody has seen yet
    frame = {"left": None if left else at[:, :1], "right": None if right else at[:, -1:], "top": at[:1], "bottom": at[-1:]}
    info["cut"] = [name for name, g in frame.items() if g is not None and look(1 - inside, g).mean() + (_outside(g, inside.shape)).mean() > CUT]
    return flat, info


def _outside(g: np.ndarray, shape) -> np.ndarray:
    return (g[..., 0] < 0) | (g[..., 1] < 0) | (g[..., 0] > shape[1] - 1) | (g[..., 1] > shape[0] - 1)
