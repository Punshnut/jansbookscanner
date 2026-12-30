"""One spine from every shot of it: the upper end from one picture, the lower end from another, as they come.

Lies beside spine.py, which straightens single shots, so that better joining does not straighten the pages of any book again."""
from __future__ import annotations

import cv2
import numpy as np

from .gloss import blend_patches
from .spine import _veil, ends_visible, flatten_spine, spine_quad

WIDTH = 300              # two strips are compared at this width
LONGER = 1.03            # a shot that adds less than this to the length adds none
SCALES = np.arange(0.75, 1.34, 0.01)
SIDEWAYS = 0.15          # share of the width a strip may lie beside the other
NEAR = 0.04              # share of the width two points may miss each other to count as the same
ALIKE = 12               # points two strips must share (two different spines share up to 4, two shots of one 14 and more),
SPREAD = 0.2             # over at least this share of the width
WHITE = 190              # the usual colour of a white spine, in its darkest channel
FEATHER = 0.05           # share of the width over which one picture turns into the other at the seam


def _strip(img: np.ndarray, width: int) -> np.ndarray:
    return cv2.resize(img, (width, max(1, round(img.shape[0] * width / img.shape[1]))), interpolation=cv2.INTER_AREA)


def _points(strip: np.ndarray) -> tuple:
    grey = cv2.createCLAHE(3.0, (8, 8)).apply(cv2.cvtColor(strip, cv2.COLOR_BGR2GRAY))
    return cv2.SIFT_create(6000, contrastThreshold=0.02).detectAndCompute(grey, None)


def place(base: np.ndarray, other: np.ndarray) -> np.ndarray | None:
    """The 2x3 matrix that lays `other` onto `base` (two upright strips of the same width), None if they do not show the same print. Looked for both ways:
    in a shot that is too bright fewer points stand out, and which strip asks which decides how many of them are found."""
    M = _place(base, other)
    if M is None:
        M = _place(other, base)
        M = None if M is None else cv2.invertAffineTransform(M)
    return M


def _place(base: np.ndarray, other: np.ndarray) -> np.ndarray | None:
    k = WIDTH / base.shape[1]
    (ka, da), (kb, db) = _points(_strip(base, WIDTH)), _points(_strip(other, WIDTH))
    if da is None or db is None or len(ka) < 8 or len(kb) < 8:
        return None
    pairs = [m[0] for m in cv2.BFMatcher().knnMatch(db, da, k=2) if len(m) == 2 and m[0].distance < 0.8 * m[1].distance]
    if len(pairs) < ALIKE:
        return None
    src, dst = np.float32([kb[m.queryIdx].pt for m in pairs]), np.float32([ka[m.trainIdx].pt for m in pairs])
    best = np.zeros(len(pairs), bool)
    for scale in SCALES:                                  # every pair proposes a shift, the one most pairs agree on wins
        d = dst - src * np.float32([1.0, scale])
        far = np.linalg.norm(d[None] - d[:, None], axis=2) < NEAR * WIDTH
        far[np.abs(d[:, 0]) > SIDEWAYS * WIDTH] = False
        one = far[far.sum(axis=1).argmax()]
        if one.sum() > best.sum():
            best = one
    a, b = dst[best], src[best]
    if len({tuple(np.rint(p)) for p in a}) < ALIKE or np.ptp(a[:, 1]) < SPREAD * WIDTH:
        return None
    M = None
    if np.ptp(a[:, 1]) > WIDTH and np.ptp(a[:, 0]) > 0.3 * WIDTH:
        M, _ = cv2.estimateAffine2D(b, a, method=cv2.RANSAC, ransacReprojThreshold=2.0, maxIters=4000)
    if M is None or abs(M[0, 0] - 1) > 0.25 or max(abs(M[0, 1]), abs(M[1, 0])) > 0.12:      # too few points for the fine placing: along the spine only
        s, t = np.polyfit(b[:, 1], a[:, 1], 1)
        M = np.float64([[1, 0, np.median(a[:, 0] - b[:, 0])], [0, s, t]])
    if not SCALES[0] - 0.05 < M[1, 1] < SCALES[-1] + 0.05:
        return None
    M = M.copy()
    M[:, 2] /= k                                          # both strips were brought to WIDTH by the same factor
    return M


def fits(a: np.ndarray, b: np.ndarray) -> bool:
    """Whether two straightened spines show the same one, also where each shows another part of it."""
    a, b = (_strip(x if x.ndim == 3 else cv2.cvtColor(x, cv2.COLOR_GRAY2BGR), WIDTH) for x in (a, b))
    return min(len(a), len(b)) > 2 * WIDTH and place(a, b) is not None


def _print(img: np.ndarray, rows: int) -> np.ndarray:
    """How much print (edges) each row shows, over a band of `rows` rows; its rim is left out."""
    e = img.shape[1] // 10
    g = cv2.cvtColor(img[:, e:-e], cv2.COLOR_BGR2GRAY)
    ink = cv2.morphologyEx(g, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)).astype(np.float32).mean(axis=1)
    return cv2.blur(ink[:, None], (1, rows))[:, 0]


def _light(img: np.ndarray, there: np.ndarray) -> np.ndarray:
    """The picture without its print: colour and light, taken only from the rows the shot shows."""
    k = max(1, img.shape[1] // 40)
    size = (max(1, img.shape[1] // k), max(1, img.shape[0] // k))
    on = np.repeat(there[:, None].astype(np.float32), img.shape[1], axis=1)
    small, seen = cv2.resize(img * on[..., None], size, interpolation=cv2.INTER_AREA), cv2.resize(on, size, interpolation=cv2.INTER_AREA)
    small, seen = (cv2.GaussianBlur(x, (0, 0), 10, borderType=cv2.BORDER_REPLICATE) for x in (small, seen))
    return cv2.resize(small / np.maximum(seen, 1e-3)[..., None], (img.shape[1], img.shape[0]), interpolation=cv2.INTER_LINEAR)


def join(base: np.ndarray, other: np.ndarray, below: bool = False) -> np.ndarray | None:
    """`other` added to the spine so far, None if the two do not fit together. below: the upper end of `base` is the end of the spine, nothing is added above it."""
    M = place(base, other)
    if M is None:
        return None
    H, W = base.shape[:2]
    low, high = float(M[1, 2]), float(M[1, 1] * other.shape[0] + M[1, 2])
    if below and low < -0.05 * len(other):
        return None
    up, h = max(0, int(np.ceil(-low))), max(H, int(high)) + max(0, int(np.ceil(-low)))
    M = M + np.float64([[0, 0, 0], [0, 0, up]])
    new = cv2.warpAffine(other, M, (W, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    a = np.zeros((h, W, 3), np.uint8)
    a[up:up + H] = base
    on_a, on_b = np.zeros(h, bool), np.zeros(h, bool)
    on_a[up:up + H] = True
    on_b[max(0, up + int(np.ceil(low))):min(h, up + int(high))] = True
    both = np.nonzero(on_a & on_b)[0]
    if not len(both):
        return None
    lit = [np.median(x[both].reshape(-1, 3), axis=0) for x in (a, new)]                # the same colours on both sides of the seam
    new = np.clip(new * np.clip(lit[0] / np.maximum(1, lit[1]), 0.8, 1.25), 0, 255).astype(np.uint8)
    use = on_a.astype(np.float32)                         # 1: base, 0: other
    band = max(3, int(2 * FEATHER * W))
    cost = _print(a, band)[both] + _print(new, band)[both]
    inner = slice(min(band, len(both) // 3), max(len(both) - band, len(both) // 3 + 1))
    seam = int(both[inner][cost[inner].argmin()])         # where neither shows any print
    if up and on_b[0]:
        use[:seam] = 0
    if on_b[-1] and h > up + H:
        if up and len(both) > 2 * band:                   # the other shot is longer at both ends
            use[:both[0] + band], use[both[-1] - band:] = 0, 0
        else:
            use[seam:] = 0
    # the print changes over at the seam, the light slowly over all that both show
    shared = on_a & on_b
    soft, slow = (np.where(shared, cv2.blur(use[:, None], (1, n), borderType=cv2.BORDER_REPLICATE)[:, 0], use)[:, None, None] for n in (band, max(band, len(both) // 2)))
    light = [_light(x, on) for x, on in ((a, on_a), (new, on_b))]
    joined = np.clip(light[0] * slow + light[1] * (1 - slow) + (a - light[0]) * soft + (new - light[1]) * (1 - soft), 0, 255).astype(np.uint8)
    if min(lit[0].min(), lit[1].min()) > WHITE:            # a white spine is no reflection: repairing it would smear its print
        return joined
    there = np.zeros((h, W), np.uint8)
    there[on_b] = 255
    return blend_patches(joined, new, there, width=W * 4)[0]      # reflections, seamlessly


def stitch(images: list[np.ndarray]) -> np.ndarray:
    """All shots of one spine as one upright strip. The clearest leads; then always the shot that helps most: one that shows more of the length,
    or one that clears a reflection. A light label at the end that is new does not count as a reflection."""
    found = [(q, img) for img in images if (q := spine_quad(img)) is not None]
    if not found:
        return images[0]
    flat = [(flatten_spine(img, q), ends_visible(img, q)) for q, img in found]
    width = int(np.median([s.shape[1] for s, _ in flat]))
    strips = [(cv2.resize(s, (width, round(s.shape[0] * width / s.shape[1])), interpolation=cv2.INTER_CUBIC), e) for s, e in flat]
    out, first = strips.pop(int(np.argmin([_veil(s) for s, _ in strips])))
    while strips:
        blown, options = _veil(out), []
        for i, (strip, ends) in enumerate(strips):
            picture = join(out, strip, first[0] and not ends[0])
            if picture is None:
                continue
            left, more = _veil(picture), len(picture) / len(out)
            if left < 0.9 * blown or more > LONGER:
                options.append((left - 0.5 * (more - 1), i, picture))
        if not options:
            break
        _, i, out = min(options, key=lambda o: o[0])
        strips.pop(i)
    return out
