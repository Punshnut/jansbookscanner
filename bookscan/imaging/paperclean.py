"""Paper refinement: stains, tints, shading and the light halos around letters are smoothed, the print and the grain of the paper stay.

The way a photographer retouches a skin: split the picture into the slowly changing veil (light, tint, stains, shadows) and the fine texture (fibres, grain). Only the veil is
evened out, the texture is laid back on, and everything that is print is left alone.

Under dense text the paper of a scan is darker than on the margins, and the print of the other side of the sheet adds grey and coloured clouds to it. All of that is no
design: it goes back to the tone the margins have. What is printed in a pale tone stays: `design` tells a tinted box, the fields of a table and the grey line below a
running head from such clouds by their form (filled evenly, with a sharp rim that no letter touches, or framed by lines).

    scan = veil(x, y) * paper-and-print(x, y)

The veil is estimated from the paper far from any print (normalised convolution on a reduced picture); a pixel next to a letter that is only a faint edge response of the
sharpening (a light halo, a faint dark ring) becomes paper; a pixel that is print keeps its own value. Pictures and coloured marks (stamps, pencil) are protected.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

# strength per level: the share of the veil (shading, tint, stains, the other side of the sheet) that is evened out; the weight of the fine texture that is laid back on;
# share of print below which a pixel is paper and from which it is print, directly beside strong print (the faint edges and hairlines of letters belong to them)
LEVELS: dict[str, dict] = {
    "off": {},
    "light": {"even": 0.85, "tex": 1.0, "near": (0.03, 0.08)},
    "normal": {"even": 1.0, "tex": 1.0, "near": (0.05, 0.11)},
    "strong": {"even": 1.0, "tex": 1.0, "near": (0.07, 0.14)},
}
WORK = 900             # the veil is worked out on a picture of about this width
A_FAR = (0.08, 0.24)   # the same shares as `near`, farther away from print: a faint response there is a halo or a ring of the sharpening, not a letter
CORE = 0.4             # share of print from which a pixel is a core of print
VEIL = (26.0, 44.0)    # grey levels of deviation up to which something is a veil (full correction) and from which it is design (none)
MAX_SHIFT = 40.0       # the veil is never moved by more than this many grey levels


TINT = 6.5             # grey levels below the paper from which an evenly filled area can be a printed tint
RULE = 28.0            # a long straight line that is this much darker than its surroundings is printed; one that shows through is paler
PALE_RULE = 18.0       # the same for a line across a good part of the page (0.3 of its width), like the pale one below a running head: no row of letters is that long


def _odd(x: float) -> int:
    return int(x) | 1


def design(col: np.ndarray, imgmask: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """(tinted areas, long lines) printed on the page, as masks (0/1) of a reduced picture about WORK pixels wide. `col`: the page with its tones stretched
    (paper about 250), BGR or grey."""
    H, W = col.shape[:2]
    f = max(1, int(round(W / WORK)))
    s = cv2.resize(col, (W // f, H // f), interpolation=cv2.INTER_AREA).astype(np.float32)
    s = cv2.GaussianBlur(s if s.ndim == 3 else np.dstack([s] * 3), (0, 0), 0.9)
    h, w = s.shape[:2]
    u = w / 900.0
    box = lambda n: np.ones((_odd(n * u),) * 2, np.uint8)      # noqa: E731
    d = (np.array([np.percentile(s[::2, ::2, c], 92) for c in range(3)], np.float32) - s).max(axis=2)          # how far below the paper, in the channel that shows it best
    ground = cv2.dilate(cv2.erode(d, box(9)), box(9))                      # without strokes
    ink = ((d - ground > RULE) | (d > 75)).astype(np.uint8)
    n = _odd(60 * u)
    rule = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((1, n), np.uint8)) | cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((n, 1), np.uint8))
    rule = _without_cuts(rule | _pale_rules(d, u), d)
    m = pictures(d, imgmask)
    beside_text = cv2.dilate(ink & (cv2.dilate(rule, box(5)) == 0), box(7))
    solid = ((d > TINT) & (d < 75)).astype(np.uint8)
    empty = cv2.erode(solid & (cv2.dilate(ink, box(3)) == 0), box(15))     # filled places without any print: a cloud between lines of text has none
    frame = _frames(d, u)
    bars = cv2.morphologyEx((d > 90).astype(np.uint8), cv2.MORPH_CLOSE, box(7))                  # dark bars (the head of a table, with its pale letters): a box can begin at one
    bars = cv2.morphologyEx(bars, cv2.MORPH_OPEN, np.ones((_odd(17 * u), _odd(60 * u)), np.uint8))
    steps = _steps(d, ink == 0, (beside_text > 0) & (cv2.dilate(bars, box(9)) == 0), frame | (bars - cv2.erode(bars, np.ones((3, 3), np.uint8))), u)
    if imgmask is not None and imgmask.any():                  # the rim of a picture, or of a place where a finger was taken out, is no side of a box
        rims = cv2.dilate((cv2.resize(imgmask, (w, h), interpolation=cv2.INTER_NEAREST) > 0).astype(np.uint8), box(11)) > 0
        steps = [s & ~rims for s in steps]
    tint = _boxes(d, ink == 0, steps, frame, u)
    c = cv2.morphologyEx(solid | ink, cv2.MORPH_OPEN, box(13)) & (m == 0) & (tint == 0)
    count, lab, stat, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(c, cv2.MORPH_CLOSE, box(9)), connectivity=4)
    for i in range(1, count):                                  # tinted areas of any other form
        x, y, ww, hh, area = (int(v) for v in stat[i])
        if min(ww, hh) < 60 * u or area < 0.5 * ww * hh or x > 0.86 * w or x + ww < 0.14 * w:        # (what lies in the outer margin alone is a shadow)
            continue
        sl = np.s_[y: y + hh, x: x + ww]
        here = (lab[sl] == i).astype(np.uint8)
        if empty[sl][here > 0].mean() > 0.08 and _sharp_rim(here, d[sl], ink[sl], beside_text[sl]) > 0.7:
            tint[sl] |= _closed(here, _odd(45 * u))
    tint[m > 0] = 0
    return tint, rule


def _sides(mask: np.ndarray, u: float) -> list[tuple[int, int, float, float]]:
    """The long, nearly level stretches in a mask of steps: (from x, to x, y at the left end, y at the right end)."""
    c = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, _odd(9 * u)), np.uint8))
    c = cv2.morphologyEx(c, cv2.MORPH_OPEN, np.ones((1, _odd(25 * u)), np.uint8))
    count, lab, stat, _ = cv2.connectedComponentsWithStats(c, connectivity=8)
    out, joined = [], []
    for i in range(1, count):
        x, y, ww, hh, _a = (int(v) for v in stat[i])
        if ww < 50 * u or hh > 30 * u:
            continue
        here = lab[y: y + hh, x: x + ww] == i
        e = max(5, ww // 8)
        out.append((x, x + ww, y + float(np.nonzero(here[:, :e])[0].mean()), y + float(np.nonzero(here[:, -e:])[0].mean())))
    out.sort()
    for i, a in enumerate(out):                                # a side that letters interrupt is one side: its pieces lie on one line
        for b in out[i + 1:]:
            if 0 < b[0] - a[1] < 160 * u and abs(b[2] - a[3]) < 5 * u:
                a = (a[0], b[1], a[2], b[3])
                joined.append(a)
    return out + joined


def _boxes(d: np.ndarray, bare: np.ndarray, steps: list[np.ndarray], frame: np.ndarray, u: float) -> np.ndarray:
    """The rectangles filled with a tint: a side where the paper gets darker, one below it where it gets lighter again, the same at the left and the right, and all rows
    in between darker than the paper around. (Lines of the other side of the sheet have light gaps between them, a cloud has no sides.)"""
    h, w = d.shape
    tint = np.zeros((h, w), np.uint8)
    lower = _sides(steps[1], u)
    lines = [cv2.dilate(frame, np.ones((_odd(7 * u),) * 2, np.uint8)) > 0] * 4
    pairs = [(min(yc - ya, yd - yb), max(x0, v0), min(x1, v1), ya, yb, yc, yd) for x0, x1, ya, yb in _sides(steps[0], u) for v0, v1, yc, yd in lower
             if min(x1, v1) - max(x0, v0) > max(45 * u, 0.75 * min(x1 - x0, v1 - v0))]
    for hh, a, b, ya, yb, yc, yd in sorted(pairs):             # the low ones first: what holds one of them is a box itself only if the rest of it has the same tone
        t, e = int(min(ya, yb)), int(max(yc, yd))
        if (a < 0.03 * w or b > 0.97 * w) and (b - a) * hh > 0.5 * w * h:              # the sheet itself, not a box on it
            continue
        if hh < 28 * u or not _four_sides(steps, a, t, b - a, e - t, u):
            continue
        (la, lb), (ra, rb) = _upright(steps[2], a, t, e, u), _upright(steps[3], b, t, e, u)
        inside = np.zeros((h, w), np.uint8)
        cv2.fillConvexPoly(inside, np.round(np.array([(la, ya), (ra, yb), (rb, yd), (lb, yc)], np.float32)).astype(np.int32), 1)
        rest = (inside > 0) & (tint == 0)
        share = 1.0 - rest.sum() / max(1, inside.sum())
        if share > 0.93:                                       # found already
            continue
        around = cv2.dilate(inside, np.ones((_odd(25 * u),) * 2, np.uint8)) & (cv2.dilate(inside, np.ones((_odd(7 * u),) * 2, np.uint8)) == 0)
        ring = d[(around > 0) & bare]
        if ring.size < 50:
            continue
        paper = float(np.median(ring))
        deep = np.where((cv2.erode(inside, np.ones((_odd(9 * u),) * 2, np.uint8)) > 0) & bare, d, np.nan)[t: e, a: b]
        known = deep[np.isfinite(deep)]
        if known.size < 50:
            continue
        tone = float(np.median(known))
        if share > 0.02:
            if not _four_sides(steps, a, t, b - a, e - t, u, 0.8):
                continue
            more = np.where(rest[t: e, a: b], deep, np.nan)
            had = deep[~rest[t: e, a: b] & np.isfinite(deep)]
            line = more[np.isfinite(more).mean(axis=1) > 0.15]
            old = float(np.median(had)) if had.size else tone
            if not len(line) or float((np.abs(np.nanmedian(line, axis=1) - old) < 0.3 * (old - paper)).mean()) < 0.8:
                continue
        light = _light_lines(np.nan_to_num(deep, nan=99.0) < paper + 0.45 * (tone - paper), u)          # the white lines between the fields of a table
        deep[light > 0] = np.nan
        rows = deep[np.isfinite(deep).mean(axis=1) > 0.2]
        if tone < paper + 4 or len(rows) < 8 * u or float((np.nanmedian(rows, axis=1) > paper + 3.5).mean()) < 0.78:
            continue
        # one line of the other side is as wide as a low box, but it has light gaps between its letters
        if float(np.nanpercentile(deep, 8)) - paper < (0.58 if hh < 70 * u else 0.02) * (tone - paper):
            continue
        if _four_sides(lines, a, t, b - a, e - t, u, 0.9) or _clear_border(d, bare, inside, paper, u):
            tint[inside > 0] = 1
            tint[t: e, a: b][(light > 0) & (inside[t: e, a: b] > 0)] = 0
            up, down = _reach(d, bare, a, b, t, e, paper, u)               # the rest of a table whose first rows are close under its dark head
            if up < t:
                tint[up: int(max(ya, yb)) + 2, a: b] = 1
            if down > e:
                tint[int(min(yc, yd)) - 2: down, a: b] = 1
    return tint


def _reach(d: np.ndarray, bare: np.ndarray, a: int, b: int, top: int, end: int, paper: float, u: float) -> tuple[int, int]:
    """How far the tone of a box goes on above and below it, row by row (thin white lines between the rows are stepped over)."""
    m = max(3, int(6 * u))
    part = np.where(bare[:, a + m: b - m], d[:, a + m: b - m], np.nan)
    known = np.isfinite(part).mean(axis=1) > 0.25
    row = np.full(len(d), np.nan, np.float32)
    row[known] = np.nanmedian(part[known], axis=1)
    k = max(4, int(10 * u))
    beside = [d[:, max(0, a - m - k): max(1, a - m)], d[:, min(d.shape[1] - 1, b + m): b + m + k]]
    beside = np.min([np.median(x, axis=1) for x in beside], axis=0)            # the paper at the left or at the right of it: a box ends there too
    out = []
    for start, step in ((top + m, -1), (end - m, 1)):
        near = row[max(0, min(start, start - step * int(40 * u))): max(start, start - step * int(40 * u)) + 1]
        tone = float(np.nanmedian(near)) if np.isfinite(near).any() else paper
        y, last = start, start
        while 0 <= y < len(row) and abs(y - last) <= 6 * u and tone > paper + 4:
            if np.isfinite(row[y]) and abs(row[y] - tone) < 0.3 * (tone - paper) and beside[y] < tone - 0.4 * (tone - paper):
                last = y
            y += step
        out.append(last)
    up, down = out
    return (up if top - up > 10 * u else top), (down if down - end > 10 * u else end)


def _clear_border(d: np.ndarray, bare: np.ndarray, inside: np.ndarray, paper: float, u: float) -> bool:
    """A box has a border between its sides and its text that is free of letters and tinted all along. (The shade under a paragraph ends where the letters end.)"""
    ys, xs = np.nonzero(inside)
    sl = np.s_[ys.min(): ys.max() + 1, xs.min(): xs.max() + 1]
    c = cv2.copyMakeBorder(inside[sl], 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
    dist = cv2.distanceTransform(c, cv2.DIST_C, 3)[1:-1, 1:-1]
    zone = (dist > 2.5 * u) & (dist <= 8.5 * u)
    dd, bb = d[sl], bare[sl]
    h, w = zone.shape
    e = int(9 * u) + 1
    shares = []
    for part, axis in ((np.s_[:h // 2, e: w - e], 0), (np.s_[h // 2:, e: w - e], 0), (np.s_[e: h - e, :w // 2], 1), (np.s_[e: h - e, w // 2:], 1)):
        z = zone[part]
        n = np.maximum(z.sum(axis), 1)
        fill = (np.where(bb[part], dd[part], 0.0) * z).sum(axis) / np.maximum((z & bb[part]).sum(axis), 1)
        shares.append(float((((z & bb[part]).sum(axis) > 0.7 * n) & (fill > paper + 4)).mean()) if z.any() else 0.0)
    return min(shares) > 0.5 and sum(shares) > 3.45


def _light_lines(light: np.ndarray, u: float) -> np.ndarray:
    """The straight, thin, light lines across a good part of a tinted area."""
    m, thick = light.astype(np.uint8), _odd(13 * u)
    wide, high = (max(_odd(40 * u), _odd(0.7 * k)) for k in light.shape[::-1])
    out = np.zeros_like(m)
    for run, across in (((1, wide), (thick, 1)), ((high, 1), (1, thick))):
        ln = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones(run, np.uint8))
        out |= ln & (cv2.morphologyEx(ln, cv2.MORPH_OPEN, np.ones(across, np.uint8)) == 0)
    return out


def _upright(mask: np.ndarray, x: int, top: int, end: int, u: float) -> tuple[float, float]:
    """Where the side of a box near `x` runs: its place at the upper and at the lower end."""
    r = max(6, int(round(12 * u)))
    x0 = max(0, x - r)
    ys, xs = np.nonzero(mask[top: end, x0: x + r])
    if len(ys) < 10:
        return float(x), float(x)
    n = max(1, end - top)
    count = np.maximum(np.bincount(ys, minlength=n), 1)
    place = np.bincount(ys, weights=xs, minlength=n) / count
    known = np.unique(ys)
    k = max(1, len(known) // 3)
    a, b = float(np.median(place[known[:k]])), float(np.median(place[known[-k:]]))
    return x0 + a + (a - b) * 0.25, x0 + b + (b - a) * 0.25    # (the thirds have their middles at 1/6 and 5/6)


def pictures(d: np.ndarray, imgmask: np.ndarray | None) -> np.ndarray:
    """The picture areas on the reduced picture, without the places in the outer margin where a finger was taken out: those are paper, and pale all over."""
    h, w = d.shape
    if imgmask is None or not imgmask.any():
        return np.zeros((h, w), np.uint8)
    m = (cv2.resize(imgmask, (w, h), interpolation=cv2.INTER_NEAREST) > 0).astype(np.uint8)
    count, lab, stat, _ = cv2.connectedComponentsWithStats(m)
    for i in range(1, count):
        x, y, ww, hh, _a = (int(v) for v in stat[i])
        if x > 0.8 * w or x + ww < 0.2 * w or (ww < 0.35 * w and (x < 0.03 * w or x + ww > 0.97 * w)):
            sl = np.s_[y: y + hh, x: x + ww]
            here = lab[sl] == i
            if float(np.percentile(d[sl][here], 95)) < 35:
                m[sl][here] = 0
    return m


def _frames(d: np.ndarray, u: float) -> np.ndarray:
    """The dark, thin, long lines that frame boxes and part the fields of a table."""
    dark = (d > 55).astype(np.uint8)
    n, t = _odd(100 * u), _odd(13 * u)
    out = np.zeros_like(dark)
    for run, thick in (((1, n), (t, 1)), ((n, 1), (1, t))):
        ln = cv2.morphologyEx(dark, cv2.MORPH_OPEN, np.ones(run, np.uint8))
        out |= ln & (cv2.morphologyEx(ln, cv2.MORPH_OPEN, np.ones(thick, np.uint8)) == 0)
    return out


def _steps(d: np.ndarray, bare: np.ndarray, beside_text: np.ndarray, frame: np.ndarray, u: float) -> list[np.ndarray]:
    """Where the paper gets darker by one sharp step along a straight stretch, going down, up, right and left (masks: top, bottom, left and right sides of boxes).
    A line of a frame counts as a side as well; beside letters nothing is said."""
    n, k, off = _odd(15 * u), max(3, int(round(5 * u))), max(3, int(round(4 * u)))
    v = bare.astype(np.float32)
    out = []
    near = cv2.dilate(frame, np.ones((_odd(7 * u),) * 2, np.uint8)) > 0
    for turned in (False, True):
        size = (_odd(k), n) if turned else (n, _odd(k))        # (width, height) of the strip
        weight = cv2.boxFilter(v, -1, size)
        mean = cv2.boxFilter(d * v, -1, size) / np.maximum(weight, 1e-3)
        axis = 1 if turned else 0
        after, before = np.roll(mean, -off, axis), np.roll(mean, off, axis)
        known = (np.roll(weight, -off, axis) > 0.3) & (np.roll(weight, off, axis) > 0.3) & ~beside_text
        out += [((after - before > 5) & known) | near, ((before - after > 5) & known) | near]
    return out


def _four_sides(steps: list[np.ndarray], x: int, y: int, ww: int, hh: int, u: float, least: float = 0.45) -> bool:
    """Do all four sides of this rectangle run along sharp steps (it may be a little askew)?"""
    top, bottom, left, right = steps
    h, w = top.shape
    r = max(6, int(round(9 * u)))
    cut = lambda a, b, n: slice(max(0, a - r), min(n, b + r))  # noqa: E731
    xs, ys = slice(x + 3, max(x + 4, x + ww - 3)), slice(y + 3, max(y + 4, y + hh - 3))
    share = [top[cut(y, y, h), xs].any(0).mean(), bottom[cut(y + hh, y + hh, h), xs].any(0).mean(),
             left[ys, cut(x, x, w)].any(1).mean(), right[ys, cut(x + ww, x + ww, w)].any(1).mean()]
    return min(share) > least and sum(share) > 2.6


def _sharp_rim(c: np.ndarray, d: np.ndarray, ink: np.ndarray, beside_text: np.ndarray) -> float:
    """Share of the rim of an area with a sharp step to the paper around it, and no letter that touches it."""
    pad, k = 8, 9
    c, d, ink, beside_text = (cv2.copyMakeBorder(a, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0) for a in (c, d, ink, beside_text))
    rim = (c - cv2.erode(c, np.ones((3, 3), np.uint8))) > 0
    if not rim.any():
        return 0.0
    bare = ink == 0
    inner, outer = ((c > 0) & bare).astype(np.float32), ((cv2.dilate(c, np.ones((3, 3), np.uint8)) == 0) & bare).astype(np.float32)
    mean = lambda m: cv2.boxFilter(d * m, -1, (k, k), normalize=False) / np.maximum(cv2.boxFilter(m, -1, (k, k), normalize=False), 1.0)      # noqa: E731
    return float(((mean(inner) - mean(outer) > 5) & (beside_text == 0))[rim].mean())


def _without_cuts(rule: np.ndarray, d: np.ndarray) -> np.ndarray:
    """The lines without the pale upright ones beside the column of print: those are the cut of the sheet or the fold."""
    print_ = d > 110
    x = np.nonzero(print_[print_.mean(axis=1) < 0.4])[1]
    if not len(x) or not rule.any():
        return rule
    a, b = np.percentile(x, (0.5, 99.5))
    count, lab, stat, _ = cv2.connectedComponentsWithStats(rule, connectivity=8)
    for i in range(1, count):
        x0, y0, ww, hh, _a = (int(v) for v in stat[i])
        if hh > 4 * ww and (x0 > b or x0 + ww < a):
            sl = np.s_[y0: y0 + hh, x0: x0 + ww]
            here = lab[sl] == i
            if float(np.median(d[sl][here])) < 100:
                rule[sl][here] = 0
    return rule


def _pale_rules(d: np.ndarray, u: float) -> np.ndarray:
    """Pale lines across a good part of the page, however close the text is above them, with the short uprights that stand on them. `d`: depth below the paper,
    `u`: pixels per 1/900 of the page width."""
    def lines(n: int, turned: bool) -> np.ndarray:             # what is dark all along `n` pixels, less what is broad
        along, across = (n, 1), (1, _odd(15 * u))
        if not turned:
            along, across = along[::-1], across[::-1]
        run = cv2.morphologyEx(d, cv2.MORPH_OPEN, np.ones(along, np.uint8))
        return (run - cv2.morphologyEx(run, cv2.MORPH_OPEN, np.ones(across, np.uint8)) > PALE_RULE).astype(np.uint8)

    n, up = _odd(0.3 * d.shape[1]), _odd(22 * u)
    level, upright = lines(n, False), lines(n, True)
    if not (level.any() or upright.any()):
        return level
    out = level | upright
    parts = lines(up, True) if level.any() else lines(up, False)
    count, lab = cv2.connectedComponents(parts)
    on = np.unique(lab[cv2.dilate(out, np.ones((_odd(5 * u),) * 2, np.uint8)) > 0]) if count > 1 else []
    return out | (np.isin(lab, on) & (lab > 0)).astype(np.uint8)


def _closed(c: np.ndarray, k: int) -> np.ndarray:
    """An area without its gaps: the holes in it, and notches where its rim was too pale."""
    pad = k
    c = cv2.morphologyEx(cv2.copyMakeBorder(c, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0), cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    outside = c.copy()
    cv2.floodFill(outside, None, (0, 0), 1)                    # what the outside does not reach is a hole
    c = c | (outside == 0).astype(np.uint8)
    return c[pad:-pad, pad:-pad]


@dataclass
class Field:
    """The veil of one page, on the reduced picture: as it is (`mid`), and as it shall be (`new`)."""
    mid: np.ndarray            # reduced picture, float32 BGR
    new: np.ndarray
    ink_level: float           # grey of full print
    size: tuple[int, int]      # (H, W) of the picture the field was made from
    protect: np.ndarray        # reduced mask (uint8, 255 = leave alone): pictures, coloured marks


def paper_field(ch: np.ndarray, valid: np.ndarray, sigma: float, prior=None, lam: float = 0.15) -> np.ndarray:
    """Smooth field of the paper under the print: blur of the valid pixels over blur of the validity (normalised convolution). Where hardly any paper is in reach
    (a dense block of text) the field leans on `prior` (a coarser field, or the median of the paper) instead of running off: `lam` is the weight of that lean."""
    v = valid.astype(np.float32)
    num = cv2.GaussianBlur(ch * v, (0, 0), sigma)
    den = cv2.GaussianBlur(v, (0, 0), sigma)
    if prior is None:
        prior = float(np.median(ch[valid])) if valid.any() else 200.0
    return (num + lam * prior) / (den + lam)


def _smoothstep(x: np.ndarray) -> np.ndarray:
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


def _veil_like(d: np.ndarray) -> np.ndarray:
    """1 for deviations of a few grey levels (stains, shading), falling to 0 at the size of a printed tint."""
    return 1.0 - _smoothstep((np.abs(d) - VEIL[0]) / (VEIL[1] - VEIL[0]))


def _tones(small: np.ndarray, mid: np.ndarray, tint: np.ndarray, far: np.ndarray, t: np.ndarray) -> np.ndarray:
    """The tone of every tinted area: one for all of it where it is nearly even (the evening of the light has made the middle of a box lighter than its rim), its own
    course where it has several (a picture, a gradient)."""
    out = mid.copy()
    count, lab, stat, _ = cv2.connectedComponentsWithStats(tint, connectivity=4)
    for i in range(1, count):
        x, y, ww, hh, _a = (int(v) for v in stat[i])
        sl = np.s_[y: y + hh, x: x + ww]
        here = lab[sl] == i
        bare = here & far[sl]
        if bare.sum() < 50:
            continue
        px = small[sl][bare]
        lo, tone, hi = np.percentile(px, (20, 35, 80), axis=0)
        if float((hi - lo).max()) < 24:
            out[sl][here] = np.minimum(tone, t - 5.0)
    return out


def prepare(col: np.ndarray, imgmask: np.ndarray | None, level: str, target: tuple[float, float, float] | None = None,
            printed: tuple[np.ndarray, np.ndarray] | None = None) -> Field | None:
    """The veil of a page picture (BGR uint8): None if the level is off or there is too little paper to see. `target`: the paper colour the veil is led to (book-wide);
    without it the light end of the page (its 95th percentile) is the target. `printed`: what `design` found, where it has been looked for already."""
    cfg = LEVELS.get(level) or {}
    if not cfg:
        return None
    H, W = col.shape[:2]
    f = max(1, int(round(W / WORK)))
    small = cv2.resize(col, (W // f, H // f), interpolation=cv2.INTER_AREA).astype(np.float32) if f > 1 else col.astype(np.float32)
    h, w = small.shape[:2]
    g = small.mean(axis=2)
    # print on the reduced picture: darker than the paper right around it (the lightest value within about a line height, smoothed), so that shading and stains of the
    # paper are not taken for print; thin strokes survive the averaging with a lower bar
    k = max(9, int(0.03 * w)) | 1
    local = cv2.GaussianBlur(cv2.dilate(g, np.ones((k, k), np.uint8)), (0, 0), k / 3.0)
    ink = (g < 0.86 * local).astype(np.uint8)
    r = max(2, int(0.0045 * w))
    far = cv2.dilate(ink, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1,) * 2)) == 0
    if far.mean() < 0.12:
        return None
    # protect pictures and coloured marks (stamps, pencil): strong colour that is not a tint of the paper
    prot = np.zeros((h, w), np.uint8)
    if imgmask is not None and imgmask.any():
        prot |= pictures((np.percentile(small[::2, ::2], 92, axis=(0, 1)).astype(np.float32) - small).max(axis=2), imgmask)
    hsv = cv2.cvtColor(np.clip(small, 0, 255).astype(np.uint8), cv2.COLOR_BGR2HSV)
    lightest = float(np.percentile(local[:: 2, :: 2], 80))                  # (solid marks are larger than the window of `local`: the page as a whole is the measure)
    prot |= ((hsv[..., 1] > 90) & (hsv[..., 2] > 40) & (g < 0.9 * np.maximum(local, 0.9 * lightest))).astype(np.uint8)
    prot = cv2.dilate(prot, np.ones((5, 5), np.uint8))
    far &= prot == 0
    if far.mean() < 0.12:
        return None
    s_mid, s_coarse = 0.004 * w, 0.03 * w
    coarse = np.dstack([paper_field(small[..., c], far, s_coarse) for c in range(3)])
    mid = np.dstack([paper_field(small[..., c], far, s_mid, prior=coarse[..., c]) for c in range(3)])
    t = np.array(target if target is not None else [np.percentile(coarse[..., c], 95) for c in range(3)], np.float32)
    if target is None and float(t.max() - t.min()) < 5.0:                   # white paper: a trace of colour is the light, not the paper
        t[:] = float(t.mean())
    # all paper goes to one tone; what is far from it (a band of colour) is the design of the page: the less a deviation looks like a veil, the less it is touched
    new = mid + np.clip(-cfg["even"] * (mid - t) * _veil_like(mid - t), -MAX_SHIFT, MAX_SHIFT)
    tint, rule = printed or design(col, imgmask)
    if tint.any():                                                         # a tinted area keeps its tone, and has one tone
        tint = cv2.resize(tint, (w, h), interpolation=cv2.INTER_NEAREST)
        flat = _tones(small, mid, tint, far, t)
        soft = cv2.GaussianBlur(tint.astype(np.float32), (0, 0), 0.6)[..., None]
        new = new * (1.0 - soft) + flat * soft
    if rule.any():                                                         # a pale line is print from edge to edge, not only where it is darkest
        prot = prot | cv2.resize(rule, (w, h), interpolation=cv2.INTER_NEAREST)
    gi = float(np.percentile(g[ink > 0], 3)) if (ink > 0).any() else 0.0
    return Field(mid=mid, new=new.astype(np.float32), ink_level=gi, size=(H, W), protect=prot * 255)


def apply(img: np.ndarray, field: Field, level: str) -> np.ndarray:
    """The refined picture (same size and kind as `img`: BGR or grey, any resolution, e.g. after sharpening): halo and ring are paper, the veil is led to its new form,
    the fine texture of the free paper is laid back on, print and protected areas keep their values."""
    cfg = LEVELS.get(level) or {}
    if not cfg:
        return img
    gray = img.ndim == 2
    H, W = img.shape[:2]
    out = np.empty_like(img)
    step, pad = 900, 6
    any_prot = bool(field.protect.any())
    span = max(float(field.mid.mean()) - field.ink_level, 20.0)
    ks = max(1.0, 1.2 * W / field.size[1])                                  # the grain is one scale on the page whatever the resolution
    for y0 in range(0, H, step):
        y1 = min(H, y0 + step)
        ya, yb = max(0, y0 - pad), min(H, y1 + pad)
        sl = img[ya:yb].astype(np.float32)
        mid = _up(field.mid, ya, yb - ya, H, W)
        new = _up(field.new, ya, yb - ya, H, W)
        if gray:
            mid, new = mid.mean(axis=2), new.mean(axis=2)
            g, bg = sl, mid
        else:
            g, bg = cv2.cvtColor(sl, cv2.COLOR_BGR2GRAY), cv2.cvtColor(mid, cv2.COLOR_BGR2GRAY)
        alpha = np.clip((bg - g) * (1.0 / span), 0.0, 1.0)
        rr = max(2, int(0.0012 * W))
        near = cv2.dilate((alpha > CORE).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * rr + 1,) * 2)) > 0
        nf = near.astype(np.float32)
        a0 = A_FAR[0] + (cfg["near"][0] - A_FAR[0]) * nf
        a1 = A_FAR[1] + (cfg["near"][1] - A_FAR[1]) * nf
        w_print = _smoothstep((alpha - a0) / (a1 - a0))                    # 0: paper (also halo and ring), 1: print
        ratio = new / np.maximum(mid, 1.0)
        wp = w_print if gray else w_print[..., None]
        base = new + wp * (sl - mid) * ratio                                # print keeps its own difference to the veil, scaled with it
        # the fine texture of free paper (fibres, grain), clipped so that no edge gets in
        tex = g - cv2.GaussianBlur(g, (0, 0), ks)                           # the grain is a matter of light: one texture for all channels
        lim = 3.0 * (float(np.median(np.abs(tex[::4, ::4]))) + 0.5)
        tex = np.clip(tex, -lim, lim)
        free = cv2.GaussianBlur(cv2.erode(1.0 - w_print, np.ones((3, 3), np.uint8)), (0, 0), ks)
        tex *= cfg["tex"] * free
        base = base + (tex if gray else tex[..., None])
        if any_prot:                                                        # pictures and stamps keep their values
            prot = _up(field.protect.astype(np.float32), ya, yb - ya, H, W) / 255.0
            keep = prot if gray else prot[..., None]
            res = base * (1.0 - keep) + sl * keep
        else:
            res = base
        out[y0:y1] = np.clip(res[y0 - ya: y0 - ya + (y1 - y0)], 0, 255).astype(img.dtype)
    return out


def _up(small: np.ndarray, ya: int, rows: int, H: int, W: int) -> np.ndarray:
    """Rows ya .. ya + rows of a reduced field enlarged to the picture of H x W (bilinear, the edge continued)."""
    h, w = small.shape[:2]
    sx, sy = w / W, h / H
    m = np.array([[sx, 0.0, 0.5 * sx - 0.5], [0.0, sy, (ya + 0.5) * sy - 0.5]], np.float32)
    big = cv2.warpAffine(small, m, (W, rows), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
    return big if big.ndim == 3 or small.ndim == 3 else big


def refine(col: np.ndarray, level: str, imgmask: np.ndarray | None = None, target: tuple[float, float, float] | None = None) -> np.ndarray:
    """One step: the veil of `col` and the refined `col`."""
    f = prepare(col, imgmask, level, target)
    return apply(col, f, level) if f else col
