"""Fast frame assessment while scanning: motion, sharpness, light, book position."""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from .presence import _skin_from_outside
from .shrink import shrink


def small_gray(img: np.ndarray, width: int = 160) -> np.ndarray:
    h, w = img.shape[:2]
    s = shrink(img, width, int(h * width / w))
    g = cv2.cvtColor(s, cv2.COLOR_BGR2GRAY) if s.ndim == 3 else s
    return cv2.GaussianBlur(g, (3, 3), 0).astype(np.float32)


def motion(a: np.ndarray, b: np.ndarray) -> float:
    """Mittlere absolute Differenz zweier small_gray-Bilder."""
    return float(np.mean(np.abs(a - b)))


def book_mask(img: np.ndarray, width: int = 640) -> tuple[np.ndarray, float]:
    """Coarse book mask (bright paper on a darker background). Returns (mask, scale)."""
    h, w = img.shape[:2]
    scale = width / w
    s = shrink(img, width, int(h * scale))
    g = cv2.cvtColor(s, cv2.COLOR_BGR2GRAY)
    g = cv2.GaussianBlur(g, (7, 7), 0)
    _, m = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(m)
    if n <= 1:
        return np.zeros_like(m), scale
    big = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    return ((lab == big) * 255).astype(np.uint8), scale


def special_parts(img: np.ndarray, layout: str = "double") -> dict:
    """Detect colour-printed pages while capturing (map, poster, photo): share of strongly coloured pixels per half."""
    m, sc = book_mask(img, 640)
    s = shrink(img, m.shape[1], m.shape[0])
    lab = cv2.cvtColor(s, cv2.COLOR_BGR2LAB).astype(np.float32)
    ch = np.hypot(lab[..., 1] - 128, lab[..., 2] - 128) > 22
    ys, xs = np.where(m > 0)
    if len(xs) < 500:
        return {}
    x0, x1 = xs.min(), xs.max()
    halves = {"L": (x0, (x0 + x1) // 2), "R": ((x0 + x1) // 2, x1)} if layout == "double" else {"F": (x0, x1)}
    out = {}
    for k, (a, b) in halves.items():
        mm = m[:, a:b] > 0
        if mm.sum() > 500:
            out[k] = round(float(ch[:, a:b][mm].mean()), 3)
    return out


@dataclass
class FrameReport:
    sharpness: float = 0.0
    brightness: float = 0.0      # paper brightness (p90 inside the book area), 0..255
    clipped: float = 0.0         # share of clipped pixels inside the book
    cast: float = 0.0            # red cast: (R-B)/brightness
    noise: float = 0.0
    coverage: float = 0.0        # share of the image covered by the book
    angle: float = 0.0           # book rotation in degrees
    touches: list = field(default_factory=list)   # image borders the book touches
    center: list = field(default_factory=list)    # centre of the book in the image, 0..1 (x, y)
    light: str = "ok"            # ok | on | brighter | darker | glare
    light_level: str = "green"   # green | yellow | red
    hints: list = field(default_factory=list)
    score: float = 0.0

    def as_dict(self) -> dict:
        return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in self.__dict__.items()}


def drift_hint(centers: list, limit: float = 0.07) -> str | None:
    """The book creeps across the table while pages are turned. Say so early, before it reaches the image border:
    `centers` are the book centres of the latest captures (x, y in 0..1). Returns the usual position hint or None."""
    c = [v for v in centers[-8:] if v]
    if len(c) < 4:
        return None
    opposite = {"x": ("right", "left"), "y": ("bottom", "top")}          # drift towards smaller / larger value -> move back
    for ax, name in ((0, "x"), (1, "y")):
        v = [p[ax] for p in c]
        ref, cur = sorted(v[:3])[1], sum(v[-2:]) / 2
        steps = [b - a for a, b in zip(v, v[1:])]
        same = sum(1 for d in steps if d * (cur - ref) > 0)
        if abs(cur - ref) > limit and same >= 0.6 * len(steps):
            return "Move the book slightly to the " + opposite[name][0 if cur < ref else 1]
    return None


LIGHT_TEXT = {
    "ok": "Light OK",
    "on": "Switch the lamp on",
    "brighter": "Raise the lamp brightness",
    "darker": "Lower the lamp brightness (overexposed)",
    "glare": "Glare/reflections - lower the lamp or tilt the book slightly",
}


def rank_burst(shots: list) -> list:
    """Shots of one burst, (score, frame, report), best first. Beside the score, the pictures are compared tile by tile: a
    blur in one part only (one page still moving) costs a picture its place, although its overall sharpness looks fine."""
    if len(shots) < 2:
        return list(shots)
    maps = []
    for _, img, _ in shots:
        H, W = img.shape[:2]
        g = cv2.cvtColor(img[H // 8: 7 * H // 8, W // 8: 7 * W // 8], cv2.COLOR_BGR2GRAY)
        g = cv2.resize(g, (g.shape[1] // 2, g.shape[0] // 2), interpolation=cv2.INTER_AREA)
        lap = cv2.Laplacian(g, cv2.CV_32F)
        h, w = lap.shape
        maps.append(np.array([lap[y * h // 6: (y + 1) * h // 6, x * w // 8: (x + 1) * w // 8].var() for y in range(6) for x in range(8)]))
    maps = np.array(maps)
    best = maps.max(axis=0)
    print_ = best > 0.25 * np.median(best)                          # tiles with something in them
    local = [float(np.percentile(m[print_] / best[print_], 10)) if print_.any() else 1.0 for m in maps]
    order = sorted(range(len(shots)), key=lambda i: shots[i][0] + 10 * np.log(max(local[i], 0.01)), reverse=True)
    return [shots[i] for i in order]


def compare(old: np.ndarray, new: np.ndarray) -> str:
    """"sharper", "softer" or "same": a retake against the picture it replaces (same page in the same place)."""
    a, b = analyze(old).sharpness, analyze(new).sharpness
    if a <= 0 or b <= 0:
        return "same"
    return "sharper" if b > 1.15 * a else "softer" if b < 0.8 * a else "same"


def analyze(img: np.ndarray, full_sharpness: bool = True) -> FrameReport:
    """Fast quality assessment of one frame.

    Measures the book area without hands, exposure, colour cast, noise, sharpness and position, derives the lamp
    advice and user hints and combines it all into the score that ranks the frames of a burst.
    """
    r = FrameReport()
    mask, scale = book_mask(img)
    skin = _skin_from_outside(img)              # a hand holding the book is not the book: no false "move the book" hints
    if skin.any():
        sk = cv2.dilate(cv2.resize(skin, (mask.shape[1], mask.shape[0]), interpolation=cv2.INTER_NEAREST), np.ones((7, 7), np.uint8))
        mask = np.where(sk > 0, 0, mask).astype(mask.dtype)
    area = mask.mean() / 255.0
    r.coverage = float(area)
    h, w = mask.shape
    s = shrink(img, w, h)
    g = cv2.cvtColor(s, cv2.COLOR_BGR2GRAY)
    sel = mask > 0 if area > 0.05 else np.ones_like(mask, bool)
    vals = g[sel]
    r.brightness = float(np.percentile(vals, 90))
    r.clipped = float(np.mean(vals >= 250))
    b, gg, rr = [s[..., i][sel].astype(np.float32) for i in range(3)]
    paper = g[sel] >= np.percentile(vals, 60)
    if paper.any():
        r.cast = float((rr[paper].mean() - b[paper].mean()) / max(1.0, g[sel][paper].mean()))
    # noise: difference to the smoothed image on paper areas
    blur = cv2.GaussianBlur(g, (5, 5), 0).astype(np.float32)
    r.noise = float(np.median(np.abs(g.astype(np.float32) - blur)[sel]))

    # sharpness: Laplacian variance in the central crop at medium resolution
    H, W = img.shape[:2]
    if full_sharpness:
        crop = img[H // 4: 3 * H // 4, W // 4: 3 * W // 4]
        cg = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        cg = cv2.resize(cg, (cg.shape[1] // 2, cg.shape[0] // 2), interpolation=cv2.INTER_AREA)
        r.sharpness = float(cv2.Laplacian(cg, cv2.CV_32F).var())

    # position
    if area > 0.05:
        cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        c = max(cnts, key=cv2.contourArea)
        (_, _), (rw, rh), ang = cv2.minAreaRect(c)
        if rw < rh:
            ang = ang - 90
        ang = (ang + 45) % 90 - 45
        r.angle = float(ang)
        x, y, bw, bh = cv2.boundingRect(c)
        r.center = [round((x + bw / 2) / w, 4), round((y + bh / 2) / h, 4)]
        m = 3
        if x <= m: r.touches.append("left")
        if y <= m: r.touches.append("top")
        if x + bw >= w - m: r.touches.append("right")
        if y + bh >= h - m: r.touches.append("bottom")

    # light assistant
    if r.brightness < 90 or (r.brightness < 130 and r.cast > 0.25):
        r.light, r.light_level = "on", "red"
    elif r.brightness < 150:
        r.light, r.light_level = "brighter", "yellow"
    elif r.clipped > 0.04:
        r.light, r.light_level = "glare" if r.brightness < 250 else "darker", "red"
    elif r.clipped > 0.01 or r.brightness >= 252:
        r.light, r.light_level = "darker", "yellow"
    if r.light != "ok":
        r.hints.append(LIGHT_TEXT[r.light])

    # position hints
    if r.coverage < 0.08:
        r.hints.append("No book detected")
    else:
        if r.touches:
            opposite = {"left": "right", "right": "left", "top": "bottom", "bottom": "top"}
            if len(r.touches) >= 3:
                r.hints.append("Book fills the frame - maybe too large / too close")
            else:
                r.hints.append("Move the book slightly to the " + " / ".join(opposite[t] for t in r.touches))
        if abs(r.angle) > 3:                  # (8 degrees was far too much: a page turned by 3 is already visible in every picture)
            r.hints.append(f"Straighten the book ({r.angle:+.0f}°)")

    # overall score for best-of-N
    expo = 1.0 - min(1.0, abs(r.brightness - 225) / 120.0)
    r.score = float(np.log1p(r.sharpness) * 10 + expo * 5 - r.clipped * 50 - abs(r.angle) * 0.1
                    - 3 * len(r.touches))
    return r
