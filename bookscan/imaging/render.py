"""Final rendering: place a page on its canvas and produce the three variants (color, gray, bw)."""
from __future__ import annotations

import cv2
import numpy as np
from PIL import Image

from . import paperclean as PCL
from .pageclean import is_rule
from .light import head_strip, printed_band


def _above_head_band(g: np.ndarray, paper: float) -> np.ndarray:
    """What lies above a printed head band is no print: the page begins with the band. Marks of the underlay and bits of its edge stand
    there where the paper edge was cut. Per column: the band is a run of grey (darker than paper, lighter than the mat) at least a
    quarter of a percent of the page high at the very top; everything above it in that column becomes paper."""
    H, W = g.shape
    top = g[: int(0.1 * H)]
    grey = cv2.medianBlur(((top < 0.75 * paper) & (top > 0.2 * paper)).astype(np.uint8) * 255, 5) > 0
    high = int(0.012 * H)
    if (cv2.erode(grey.astype(np.uint8), np.ones((high, 1), np.uint8)) > 0).any(axis=0).mean() < 0.3:
        return np.zeros(g.shape, bool)                           # no band on this page: the strokes of a first line are none
    need = max(12, int(0.0045 * H))
    out = np.zeros(g.shape, bool)
    cum = np.cumsum(np.vstack([np.zeros((1, W), np.int32), grey.astype(np.int32)]), axis=0)
    run = cum[need:] - cum[:-need] == need                       # a window of `need` rows that is all grey starts here
    has = run.any(axis=0)
    first = np.argmax(run, axis=0)
    for x in np.nonzero(has & (first > 4))[0]:
        out[: first[x] - 3, x] = True          # a little room: the edge of the band is never touched
    return out


def is_word(marks: np.ndarray) -> bool:
    """Are these dark marks the letters of a word (and not a broken ruler of the mat)? Letters are separate marks as high as the word and hardly
    wider than high, and they fill most of its width; the teeth of a ruler are low, solid blocks, its lines long and thin. Measured on 2057 pages
    of four books: words from 0.42 of the width, rulers up to 0.30."""
    h, w = marks.shape
    _n, _lab, st, _ = cv2.connectedComponentsWithStats(marks.astype(np.uint8), connectivity=8)
    bw, bh, area = st[1:, cv2.CC_STAT_WIDTH], st[1:, cv2.CC_STAT_HEIGHT], st[1:, cv2.CC_STAT_AREA]
    high = (area > 12) & (bh > 0.35 * h)
    letters = high & (bw < 1.8 * bh)
    if not letters.any() or float(np.median(area[high] / (bw[high] * bh[high]))) > 0.68:
        return False
    return float(bw[letters].sum()) >= 0.36 * w


def wipe_margin_fragments(flat: np.ndarray, box: list) -> np.ndarray:
    """Black rests in the margin (the mat's grid and lettering pulled in by the straightening, a sliver of the page stack,
    a shadow of a clamp) become paper. Only solid or long dark shapes outside the column of print are taken: letters,
    page numbers and pencil notes are small and stay."""
    H, W = flat.shape[:2]
    g = cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY)
    paper = np.median(g[g > 150]) if (g > 150).any() else 235.0
    dark = (g < 0.55 * paper).astype(np.uint8)
    pad_x, pad_y = int(0.02 * W), int(0.015 * H)
    x0, y0, x1, y1 = box
    inside = dark.copy()
    dark[max(0, y0 - pad_y): y1 + pad_y, max(0, x0 - pad_x): x1 + pad_x] = 0
    # solid black bars in the head or foot band are never print, even where the column of text was measured to include them
    band = np.zeros_like(inside)
    band[: int(0.07 * H)] = band[int(0.86 * H):] = 1
    m, blab, bst, _ = cv2.connectedComponentsWithStats(cv2.dilate(inside & band, np.ones((3, 3), np.uint8)), connectivity=8)
    solid = (bst[:, cv2.CC_STAT_WIDTH] > 0.08 * W) & (bst[:, cv2.CC_STAT_HEIGHT] > 0.007 * H) & \
            (bst[:, cv2.CC_STAT_AREA] > 0.2 * bst[:, cv2.CC_STAT_WIDTH] * bst[:, cv2.CC_STAT_HEIGHT])
    solid[0] = False
    for i in np.nonzero(solid)[0]:              # (letters set close together hang together as well, and the line under a running head slopes: no bars)
        x, y, bw, bh = bst[i, :4]
        marks = (inside & band)[y: y + bh, x: x + bw] & (blab[y: y + bh, x: x + bw] == i)
        within = y >= y0 - 0.004 * H and y + bh <= y1 + 0.02 * H and x >= x0 - 0.08 * W and x + bw <= x1 + 0.08 * W
        solid[i] = not (is_word(marks) or (within and is_rule(marks, H)))
    if solid.any():                             # the loose pieces beside such a bar belong to the same rest
        near = cv2.dilate(solid[blab].astype(np.uint8), np.ones((int(0.02 * H) | 1, int(0.12 * W) | 1), np.uint8)) > 0
        solid[np.unique(blab[near & (inside & band > 0)])] = True
        solid[0] = False
    n, lab, st, _ = cv2.connectedComponentsWithStats(cv2.dilate(dark, np.ones((3, 3), np.uint8)), connectivity=8)
    w, h, area = st[:, cv2.CC_STAT_WIDTH], st[:, cv2.CC_STAT_HEIGHT], st[:, cv2.CC_STAT_AREA]
    junk = (h > 0.05 * H) | (w > 0.12 * W) | ((area > 0.0006 * H * W) & (area > 0.45 * w * h))
    junk[0] = False
    # the margin is blank paper: patches left by whitened hands, streaks of the page stack and tints even out. Dark
    # marks (page numbers, pencil notes) stay
    blank = (g > 0.8 * paper).astype(np.uint8)
    blank[max(0, y0 - pad_y): y1 + pad_y, max(0, x0 - pad_x): x1 + pad_x] = 0
    mask = cv2.dilate(junk[lab].astype(np.uint8), np.ones((9, 9), np.uint8)) | blank
    mask[max(0, y0 - pad_y): y1 + pad_y, max(0, x0 - pad_x): x1 + pad_x] = 0
    tone = np.median(flat[g > 0.9 * paper].reshape(-1, 3), axis=0) if (g > 0.9 * paper).any() else (245, 245, 245)
    out = flat.copy()
    gone = (mask > 0) | (cv2.dilate(solid[blab].astype(np.uint8), np.ones((9, 9), np.uint8)) > 0)
    strip = head_strip(flat)
    gone |= _above_head_band(g, paper)
    gone &= strip == 0                             # a printed grey head band with the page number stays
    lim = int(min(0.035 * H, 0.6 * y0))            # the print starts well below: the ruler of the mat along the very edge is no print
    if lim > 0.008 * H:
        edge = np.zeros_like(gone)
        edge[:lim] = True
        gone |= edge & (cv2.dilate((g < 0.85 * paper).astype(np.uint8), np.ones((9, 9), np.uint8)) > 0) & ~printed_band(strip)
    out[gone] = tone
    return out


def clear_empty_page(flat: np.ndarray) -> np.ndarray:
    """A page without print that shows rests of the mat (ruler ticks along the edge) or of a clamp: everything that is clearly darker than the
    paper becomes paper, and the outer bands at the top and foot go entirely. Only used where the measurement found nothing but such rests."""
    H, W = flat.shape[:2]
    g = cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY)
    paper = np.median(g[g > 150]) if (g > 150).any() else 235.0
    mask = cv2.dilate((g < 0.93 * paper).astype(np.uint8), np.ones((15, 15), np.uint8))
    mask[: int(0.14 * H)] = 1
    mask[int(0.88 * H):] = 1
    tone = np.median(flat[g > 0.95 * paper].reshape(-1, 3), axis=0) if (g > 0.95 * paper).any() else (245, 245, 245)
    out = flat.copy()
    out[mask > 0] = tone
    return out


def clear_around_plate(flat: np.ndarray) -> np.ndarray:
    """A plate (picture page) with fingers and mat at its sides: they become paper.

    Hands and the mat come in from the left or right edge. What is skin or nearly black, reaches such an edge and is not
    part of the picture itself is painted as paper. Only on pages that show a white sheet around their print: a map or a
    flap printed to the edge stays exactly as it is."""
    H, W = flat.shape[:2]
    k = 800 / max(H, W)
    small = cv2.resize(flat, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    h, w = small.shape[:2]
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    g = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    paper = np.percentile(g, 92)
    white = (g > 0.82 * paper) & (hsv[..., 1] < 35)
    if paper < 150 or white.mean() < 0.3:                      # no sheet around the print: nothing to tell apart
        return flat
    # the picture: large areas of print that stay away from the sides
    ink = (~white).astype(np.uint8)
    core = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(core, connectivity=8)
    edge = max(3, int(0.02 * w))
    free = (st[:, 0] > edge) & (st[:, 0] + st[:, 2] < w - edge) & (st[:, cv2.CC_STAT_AREA] > 0.01 * w * h)
    free[0] = False
    picture = np.zeros_like(ink)
    for i in np.nonzero(free)[0]:
        x, y, bw, bh = st[i, :4]
        picture[y: y + bh, x: x + bw] = 1
    ycc = cv2.cvtColor(small, cv2.COLOR_BGR2YCrCb)
    skin = (ycc[..., 1] > 137) & (ycc[..., 1] < 180) & (ycc[..., 2] > 80) & (ycc[..., 2] < 135) & (g > 50)
    foreign = cv2.morphologyEx(((skin | (g < 45)) & (picture == 0)).astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(foreign, connectivity=8)
    at_side = (st[:, 0] <= edge) | (st[:, 0] + st[:, 2] >= w - edge)
    take = at_side & (st[:, cv2.CC_STAT_AREA] > 0.003 * w * h) & (st[:, 2] < 0.3 * w)
    take[0] = False
    if not take.any() or not white.any():
        return flat
    # with the shaded rim of the fingers and what they wear (a plaster is white, not skin)
    mask = cv2.dilate(take[lab].astype(np.uint8), np.ones((31, 31), np.uint8))
    mask[picture > 0] = 0
    mask = cv2.resize(mask, (W, H), interpolation=cv2.INTER_NEAREST) > 0
    out = flat.copy()
    out[mask] = np.median(small[white].reshape(-1, 3), axis=0)
    return out


def remove_clamps(cover: np.ndarray) -> np.ndarray:
    """A clamp that holds a closed book down: black and red, sticking in from a side. It is filled from the cover around
    it - but only where that is one even surface, so that nothing of a picture or lettering is ever painted over."""
    H, W = cover.shape[:2]
    k = 900 / max(H, W)
    small = cv2.resize(cover, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    h, w = small.shape[:2]
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    red = ((hsv[..., 0] < 8) | (hsv[..., 0] > 170)) & (hsv[..., 1] > 150) & (hsv[..., 2] > 70)
    black = (hsv[..., 2] < 80) & (hsv[..., 1] < 140)                 # the arm of the clamp; the cover itself is coloured
    found = cv2.morphologyEx((red | black).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(found, connectivity=8)
    mask = np.zeros((h, w), np.uint8)
    for i in range(1, n):
        x, y, bw, bh, area = st[i]
        at_side = x <= 0.08 * w or x + bw >= 0.92 * w
        if not at_side or not 0.0008 * w * h < area < 0.02 * w * h or bw > 0.2 * w or bh > 0.12 * h:
            continue
        part = (lab == i).astype(np.uint8)
        if not (red & (part > 0)).any():                        # the red jaws tell a clamp from print
            continue
        ring = cv2.dilate(part, np.ones((41, 41), np.uint8)) - cv2.dilate(part, np.ones((15, 15), np.uint8))
        around = small[ring > 0].astype(np.float32)
        # one even surface: few pixels far from its middle colour (lettering and pictures have many)
        if len(around) < 50 or float((np.abs(around - np.median(around, axis=0)).max(axis=1) > 45).mean()) > 0.2:
            continue                                            # a picture or lettering there: leave it
        mask |= cv2.dilate(part, np.ones((15, 15), np.uint8))
        # and what is left of it towards the edge of the book
        ys = np.nonzero(part.sum(axis=1))[0]
        if x <= 0.08 * w:
            mask[max(0, ys[0] - 7): ys[-1] + 8, :x] = 1
        else:
            mask[max(0, ys[0] - 7): ys[-1] + 8, x + bw:] = 1
    if not mask.any():
        return cover
    big = cv2.resize(mask, (W, H), interpolation=cv2.INTER_NEAREST)
    fill = cv2.resize(cv2.inpaint(small, mask, 7, cv2.INPAINT_TELEA), (W, H), interpolation=cv2.INTER_CUBIC)
    out = cover.copy()
    out[big > 0] = fill[big > 0]
    return out


def render_page(flat_path: str, imask_path: str, canvas: tuple[int, int], pl: dict, out_base: str,
                black: float, keep_tone: bool, q: dict, tone_gain=None) -> dict:
    """Render one flattened page onto the common book canvas.

    Applies tone and scale, fades shadow remnants at the edges without touching print, places the page on paper
    coloured background, carries the picture mask along and hands over to enhance_and_save() for the variants.
    """
    cv2.setNumThreads(2)
    flat = cv2.imread(flat_path, cv2.IMREAD_COLOR)
    if tone_gain:                                  # book-wide evening out of the natural paper tone (keep_paper_tone)
        flat = np.clip(flat.astype(np.float32) * np.array(tone_gain, np.float32)[None, None, :], 0, 255).astype(np.uint8)
    cw, ch = canvas
    if pl.get("keep") and not q.get("keep_original"):
        flat = wipe_margin_fragments(flat, pl["keep"])
    elif pl.get("empty") and not q.get("keep_original"):
        flat = clear_empty_page(flat)
    elif pl.get("cover") and not q.get("keep_original"):
        flat = remove_clamps(flat)
    elif pl.get("plate") and not q.get("keep_original"):
        flat = clear_around_plate(flat)
    for x0, y0, x1, y1 in pl.get("redact") or []:   # blacked out: the cleaning above takes a black field for a clamp or a rest of the table
        flat[max(0, int(y0 * flat.shape[0])): int(np.ceil(y1 * flat.shape[0])), max(0, int(x0 * flat.shape[1])): int(np.ceil(x1 * flat.shape[1]))] = 0
    if pl.get("corners"):                          # said by hand: where the four corners of the page are (shares of the straightened picture)
        flat = warp_corners(flat, pl["corners"])
    if pl.get("tilt"):                             # said by hand: turned by a few degrees
        flat = tilt_flat(flat, float(pl["tilt"]))
    sc = pl["scale"]
    sy = pl.get("scale_y", sc)                     # a page the straightening made too tall or too low has a height of its own
    if abs(sc - 1.0) > 1e-3 or abs(sy - 1.0) > 1e-3:
        flat = cv2.resize(flat, (int(round(flat.shape[1] * sc)), int(round(flat.shape[0] * sy))), interpolation=cv2.INTER_AREA if sc < 1 else cv2.INTER_CUBIC)
    # clean the edge strip: pull residual shadow (gutter/cut) at the outermost edge to paper white
    fh0, fw0 = flat.shape[:2]
    band = 0 if pl.get("anchor") in ("fullbleed", "spread") else max(4, int(0.03 * fw0))
    if band == 0:
        band = 1
    g0 = flat.mean(axis=2)
    # print close to the edge (line ends at the gutter) must survive: only fade what is not near any glyph
    ink = cv2.adaptiveThreshold(g0.astype(np.uint8), 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 20)
    near_ink = cv2.dilate(ink, np.ones((9, 9), np.uint8)) > 0
    for sl, ramp in ((np.s_[:, :band], np.linspace(1, 0, band)[None, :]),
                     (np.s_[:, fw0 - band:], np.linspace(0, 1, band)[None, :]),
                     (np.s_[:band // 2, :], np.linspace(1, 0, band // 2)[:, None]),
                     (np.s_[fh0 - band // 2:, :], np.linspace(0, 1, band // 2)[:, None])):
        reg = flat[sl].astype(np.float32)
        light_px = ((g0[sl] > 120) & ~near_ink[sl])[..., None]
        w = (ramp[..., None] * light_px)
        if pl.get("anchor") not in ("fullbleed", "spread"):
            flat[sl] = (reg * (1 - w) + 245.0 * w).astype(np.uint8)
    if pl.get("bright"):                               # said by hand: this page lighter or darker (mid tones; black and white stay)
        curve = (255.0 * (np.arange(256) / 255.0) ** (1.6 ** (-float(pl["bright"]) / 2.0))).round().astype(np.uint8)
        flat = cv2.LUT(flat, curve)
    if pl.get("blackpt") or pl.get("contrast"):        # said by hand: the black point (what is nearly black becomes black) and the contrast
        x = np.arange(256, dtype=np.float32)
        bp = float(pl.get("blackpt") or 0)
        y = np.clip((x - bp) / max(1.0, 255.0 - bp), 0, 1)
        c = float(pl.get("contrast") or 0) * 0.35
        if c:
            y = np.clip(0.5 + (y - 0.5) * (1 + c), 0, 1) if c > 0 else np.clip(0.5 + (y - 0.5) / (1 - c), 0, 1)
        flat = cv2.LUT(flat, (y * 255).round().astype(np.uint8))
    paper = np.median(flat[flat.mean(axis=2) > 200].reshape(-1, 3), axis=0) if (flat.mean(axis=2) > 200).any() else np.array([245, 245, 245])
    if not keep_tone:
        paper = np.array([245, 245, 245])
    canvas_img = np.empty((ch, cw, 3), np.uint8)
    canvas_img[:] = paper.astype(np.uint8)
    dx, dy = int(round(pl["dx"])), int(round(pl["dy"]))
    fh, fw = flat.shape[:2]
    x0, y0 = max(0, dx), max(0, dy)
    x1, y1 = min(cw, dx + fw), min(ch, dy + fh)
    if x1 > x0 and y1 > y0:
        canvas_img[y0:y1, x0:x1] = flat[y0 - dy:y1 - dy, x0 - dx:x1 - dx]
    # bring the picture-area mask onto the canvas
    mcan = np.zeros((ch, cw), np.uint8)
    im = cv2.imread(imask_path, cv2.IMREAD_GRAYSCALE)
    if im is not None and im.any():
        im = cv2.resize(im, (int(round(im.shape[1] * 4 * sc)), int(round(im.shape[0] * 4 * sy))), interpolation=cv2.INTER_NEAREST)
        ih, iw = im.shape
        xa, ya = max(0, dx), max(0, dy)
        xb, yb = min(cw, dx + iw), min(ch, dy + ih)
        if xb > xa and yb > ya:
            mcan[ya:yb, xa:xb] = im[ya - dy:yb - dy, xa - dx:xb - dx]
    if pl.get("anchor") == "fullbleed":
        q = {**q, "picture": True, "jpeg": max(q["jpeg"], 95)}          # pictures in the best quality
    for x0, y0, x1, y1 in pl.get("erase") or []:                  # areas rubbed out by hand, as shares of the finished page
        area = np.s_[int(y0 * ch): int(np.ceil(y1 * ch)), int(x0 * cw): int(np.ceil(x1 * cw))]
        canvas_img[area] = paper.astype(np.uint8)
        mcan[area] = 0
    def area(rect):
        x0, y0, x1, y1 = rect
        return np.s_[int(y0 * ch): int(np.ceil(y1 * ch)), int(x0 * cw): int(np.ceil(x1 * cw))]

    for rect in pl.get("picture") or []:                           # said by hand: a picture, keeps its tones in black and white
        mcan[area(rect)] = 255
    if pl.get("crop"):                                             # only this stays, the rest is plain paper
        outside = np.ones((ch, cw), bool)
        outside[area(pl["crop"])] = False
        canvas_img[outside] = paper.astype(np.uint8)
        mcan[outside] = 0
    if pl.get("retype"):                                          # said by hand: words set into the picture, in the look of the book
        from . import retype
        retype.apply(canvas_img, pl["retype"], pl.get("retype_words") or [], paper)
    for sp in pl.get("spots") or []:                              # said by hand: spots painted over with the paper around them
        m = np.zeros((ch, cw), np.uint8)
        pts = [(int(x * cw), int(y * ch)) for x, y in sp["pts"]]
        r = max(2, int(sp.get("r", 0.006) * cw))
        for a_, b_ in zip(pts, pts[1:] or pts):
            cv2.line(m, a_, b_, 255, 2 * r)
        cv2.circle(m, pts[0], r, 255, -1)
        box = cv2.boundingRect(m)
        pad = 12
        xa, ya, xb, yb = max(0, box[0] - pad), max(0, box[1] - pad), min(cw, box[0] + box[2] + pad), min(ch, box[1] + box[3] + pad)
        canvas_img[ya:yb, xa:xb] = cv2.inpaint(canvas_img[ya:yb, xa:xb], m[ya:yb, xa:xb], 5, cv2.INPAINT_TELEA)
        mcan[ya:yb, xa:xb][m[ya:yb, xa:xb] > 0] = 0
    for z in pl.get("recolor") or []:                               # said by hand: this area in another colour
        recolor_area(canvas_img, area(z["rect"]), z.get("mode", "ink"), z.get("color", "#c0392b"), paper, z.get("from", "#000000"), float(z.get("tol", 70)))
    if pl.get("redact"):                                          # stays evenly black, whatever is done to the tones and the paper
        solid = cv2.morphologyEx((canvas_img.max(axis=2) < 14).astype(np.uint8), cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))
        q = {**q, "solid": solid}
    if pl.get("pale"):                                            # its words were found eaten (imaging/printkept.py)
        q = {**q, "pale": True}
    return enhance_and_save(canvas_img, mcan, out_base, black, q)


def unsharp(img: np.ndarray, sigma: float, amount: float, thresh: float = 2.0) -> np.ndarray:
    """Unsharp mask with a threshold (noise is not amplified)."""
    f = img.astype(np.float32)
    bl = cv2.GaussianBlur(f, (0, 0), sigma)
    d = f - bl
    d = np.where(np.abs(d) > thresh, d, 0)
    return np.clip(f + amount * d, 0, 255).astype(np.uint8)


def paper_level(color: np.ndarray, imgmask: np.ndarray | None = None) -> float:
    """The brightness of this page's own paper (grey, 0..255), so that every page of a book comes out with the same white: the light
    of one capture is a little different from the next. The 90th percentile of what is not picture stands on the margins and between
    the lines. Out of reach of reasonable paper (a dark picture page, an unusual stock) the usual 245 is kept."""
    g = cv2.cvtColor(cv2.resize(color, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    if imgmask is not None and imgmask.any():
        m = cv2.resize((imgmask > 0).astype(np.uint8), (g.shape[1], g.shape[0]), interpolation=cv2.INTER_NEAREST) == 0
        if m.mean() < 0.4:
            return 245.0
        g = g[m]
    level = float(np.percentile(g, 90))
    return level if 228.0 <= level <= 252.0 else 245.0


PALE_PRINT = 0.76       # share of the paper white: print that came out pale (out of focus, a fine line) still has a darker core than this, the other side of the sheet never has


def dark_ground(img: np.ndarray, imgmask: np.ndarray, black: float) -> float | np.ndarray:
    """The black point, pixel by pixel where a picture has a large ground that is darker than the book's black (a plot or a screen, white on black): there it is the
    level of that ground, else its fine pale lines, only a little lighter than the ground, would go down with it. One number where there is no such picture."""
    if not imgmask.any():
        return black
    h, w = img.shape[:2]
    small = cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (max(1, w // 8), max(1, h // 8)), interpolation=cv2.INTER_AREA)
    inside = cv2.resize(imgmask, small.shape[1::-1], interpolation=cv2.INTER_NEAREST) > 0
    ground = cv2.medianBlur(small, 31).astype(np.float32) + 3.0                # (31 of these pixels are about an inch; the grain stays below it)
    ground[~inside] = black
    if float((ground < black - 4).mean()) < 0.004:
        return black
    ground = cv2.GaussianBlur(np.minimum(ground, black), (0, 0), 3)
    return cv2.resize(ground, (w, h), interpolation=cv2.INTER_LINEAR)[..., None]


PALE_SHEET = 0.90       # the same on a page whose own print is pale (a blurred shot, grey letters): what shows through there is paler still


def pale_print(gray: np.ndarray) -> np.ndarray:
    """The print of a page that came out pale (`gray`: toned, paper about 252): marks with a core that is a little darker than the paper, larger than grain."""
    core = (cv2.GaussianBlur(gray, (0, 0), 1.0) < PALE_SHEET * 252).astype(np.uint8)
    _n, lab, st, _ = cv2.connectedComponentsWithStats(core, connectivity=8)
    big = st[:, cv2.CC_STAT_AREA] >= 20
    big[0] = False
    return big[lab]


def deepen(g8: np.ndarray, dpi: float) -> np.ndarray:
    """Pale print made as dark as any other, each place by its own darkest strokes: black and white knows no grey, half a letter is lost at the threshold."""
    depth = np.maximum(252.0 - g8.astype(np.float32), 0)
    k = max(5, int(0.08 * dpi)) | 1                       # about the height of a line
    around = cv2.GaussianBlur(cv2.dilate(cv2.GaussianBlur(depth, (0, 0), 1.0), np.ones((k, k), np.uint8)), (0, 0), k / 3.0)
    gain = np.where(around > 18, np.clip(170.0 / np.maximum(around, 1.0), 1.0, 4.0), 1.0)
    own = cv2.GaussianBlur(cv2.dilate(pale_print(g8.astype(np.float32)).astype(np.uint8), np.ones((9, 9), np.uint8)).astype(np.float32), (0, 0), 1.5)
    return np.clip(252.0 - depth * (1.0 + (gain - 1.0) * own), 0, 255).astype(np.uint8)


def suppress_showthrough(f: np.ndarray, imgmask: np.ndarray | None = None, printed: tuple[np.ndarray, np.ndarray] | None = None) -> np.ndarray:
    """The print of the other side of the sheet shows through as faint, thin grey strokes in the margins and between the lines. After the
    tones are stretched they sit a little below the paper white; a text recognition reads them as words. Thin, faintly dark marks that are
    far from real ink go back to paper. Kept: everything near print, dark or pale (its soft edges), tinted areas and long printed lines, also pale ones
    (`paperclean.design`), and picture areas. `f` is the toned float image (paper about 252)."""
    gray = f.mean(axis=2) if f.ndim == 3 else f
    dark, ink = gray < 0.55 * 252, gray < PALE_PRINT * 252
    x = np.nonzero(dark[dark.mean(axis=1) < 0.4])[1]     # (a dark band at the head runs to the cut and says nothing about the column)
    if len(x):                                     # beside the column of print a pale line is the cut of the sheet, not print
        a, b = np.percentile(x, (0.5, 99.5))
        pad = 0.006 * gray.shape[1]
        ink[:, : max(0, int(a - pad))] = dark[:, : max(0, int(a - pad))]
        ink[:, int(b + pad):] = dark[:, int(b + pad):]
    tint, rule = (cv2.resize(m, gray.shape[1::-1], interpolation=cv2.INTER_NEAREST) for m in (printed or PCL.design(np.clip(f, 0, 255).astype(np.uint8), imgmask)))
    ink = cv2.dilate((ink | (rule > 0)).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13)))
    faint = ((gray < 0.965 * 252) & (ink == 0)).astype(np.uint8)
    if imgmask is not None and imgmask.any():
        faint[imgmask > 0] = 0
    if not faint.any():
        return f
    lift = faint & (cv2.dilate(tint, np.ones((9, 9), np.uint8)) == 0)
    w = cv2.GaussianBlur(cv2.dilate(lift, np.ones((5, 5), np.uint8)).astype(np.float32), (0, 0), 2.0)
    w = np.minimum(1.0, w * 1.5) * (1.0 - np.clip(cv2.GaussianBlur(ink.astype(np.float32), (0, 0), 3.0) * 1.0, 0, 1))
    paper = np.array([252.0, 252.0, 252.0], np.float32)
    return f + (paper - f) * w[..., None] if f.ndim == 3 else f + (252.0 - f) * w


def enhance_and_save(color: np.ndarray, imgmask: np.ndarray, out_base: str, black: float, q: dict) -> dict:
    """Modern scan post-processing per variant, at target resolution.

    Color:  denoise -> tones (black/white point) -> slight saturation in pictures -> upscale (Lanczos) -> sharpen
    Gray:   from the processed colour -> tones/gamma -> upscale -> stronger sharpening
    BW:     600 dpi from gray -> adaptive threshold (smooth edges by upscaling before thresholding) -> despeckle;
            pictures are halftoned (dithering)
    """
    out = {}
    ch, cw = color.shape[:2]
    up_c = q["up_color"]
    up_b = q["up_bw"]
    # huge formats (fold-outs, posters): cap the pixel count, otherwise memory and PDF tools blow up
    Hc, Wc = color.shape[:2]
    cap = lambda up, limit: max(1.0, min(up, (limit / max(1, Hc * Wc)) ** 0.5))  # noqa: E731
    up_c, up_b = cap(up_c, 90e6), cap(up_b, 120e6)
    # denoise (camera noise, mostly from brightened shadow areas)
    den = cv2.fastNlMeansDenoisingColored(color, None, q["denoise"], q["denoise"], 5, 15) if q["denoise"] > 0 else color
    # tones: book-wide black point -> 12, paper -> 252
    f, printed = den.astype(np.float32), None
    if not q.get("picture"):                        # covers, maps, posters keep their own tones
        white = paper_level(den, imgmask)
        low = dark_ground(den, imgmask, black)
        f = np.clip((f - low) / (white - low), 0, 1.1) * 240.0 + 12.0
        printed = PCL.design(np.clip(f, 0, 255).astype(np.uint8), imgmask)       # tinted boxes and lines: they are no veil
        if q.get("pale"):                           # its print is guarded like a printed line, from the show-through as from the veil
            own = cv2.dilate(pale_print(f.mean(axis=2)).astype(np.uint8), np.ones((7, 7), np.uint8))
            printed = (printed[0], printed[1] | (cv2.resize(own * 255, printed[1].shape[::-1], interpolation=cv2.INTER_AREA) > 40).astype(np.uint8))
        f = suppress_showthrough(f, imgmask, printed)
    # picture areas: a little more colour
    if imgmask.any():
        hsv = cv2.cvtColor(np.clip(f, 0, 255).astype(np.uint8), cv2.COLOR_BGR2HSV).astype(np.float32)
        mm = cv2.GaussianBlur((imgmask > 0).astype(np.float32), (0, 0), 4)
        hsv[..., 1] = np.clip(hsv[..., 1] * (1 + 0.12 * mm), 0, 255)
        f = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR).astype(np.float32)
    col = np.clip(f, 0, 255).astype(np.uint8)
    level = q.get("paper_clean") if not q.get("picture") else None          # covers, maps and posters keep their own surface
    veil = PCL.prepare(col, imgmask, level, printed=printed) if level else None             # the veil of the page: light, tint, stains (imaging/paperclean.py)
    W2, H2 = int(round(cw * up_c)), int(round(ch * up_c))
    col_up = cv2.resize(col, (W2, H2), interpolation=cv2.INTER_LANCZOS4) if up_c != 1 else col
    col_up = unsharp(col_up, 1.0 * up_c, q["sharpen"] * (0.4 if q.get("picture") else 1.0))
    if veil:                                          # after the sharpening: its light halos go, the veil is evened, the grain stays
        col_up = PCL.apply(col_up, veil, level)
    def blacked(img):
        if q.get("solid") is not None:
            img[cv2.resize(q["solid"], img.shape[1::-1], interpolation=cv2.INTER_NEAREST) > 0] = 0
        return img

    p_color = out_base + "_color.jpg"
    cv2.imwrite(p_color, blacked(col_up), [cv2.IMWRITE_JPEG_QUALITY, q["jpeg"], cv2.IMWRITE_JPEG_OPTIMIZE, 1])
    out["color"] = p_color
    # grayscale
    g = cv2.cvtColor(col, cv2.COLOR_BGR2GRAY).astype(np.float32)
    g = 255.0 * (np.clip(g, 0, 255) / 255.0) ** 1.08
    g8 = g.astype(np.uint8)
    g_up = cv2.resize(g8, (W2, H2), interpolation=cv2.INTER_LANCZOS4) if up_c != 1 else g8
    g_up = unsharp(g_up, 1.0 * up_c, q["sharpen"] * 1.3)
    if veil:
        g_up = PCL.apply(g_up, veil, level)
    p_gray = out_base + "_gray.jpg"
    cv2.imwrite(p_gray, blacked(g_up), [cv2.IMWRITE_JPEG_QUALITY, q["jpeg"], cv2.IMWRITE_JPEG_OPTIMIZE, 1])
    out["gray"] = p_gray
    if veil:
        g8 = PCL.apply(g8, veil, level)                   # the quieter background gives a cleaner threshold
    if q.get("pale"):
        g8 = deepen(g8, q["dpi"])
    # black/white at high resolution
    W3, H3 = int(round(cw * up_b)), int(round(ch * up_b))
    gb = cv2.resize(g8, (W3, H3), interpolation=cv2.INTER_LANCZOS4)
    gb = cv2.GaussianBlur(gb, (0, 0), 0.6 * up_b)          # smooth stair-steps/noise before thresholding
    block = int(0.12 * q["dpi_bw"]) | 1                   # ~3 mm neighbourhood
    bw = binarize(gb, q.get("bw_method", "adaptive"), block)
    bw = np.where(gb < 100, 0, bw).astype(np.uint8)
    # despeckle: remove tiny black dots
    n, lab, st, _ = cv2.connectedComponentsWithStats(255 - bw, connectivity=8)
    tiny = np.nonzero(st[:, cv2.CC_STAT_AREA] < max(4, int((q["dpi_bw"] / 600) ** 2 * 6)))[0]
    tiny = tiny[tiny > 0]
    if len(tiny):
        bw[np.isin(lab, tiny)] = 255
    if imgmask.any():
        mb = cv2.resize(imgmask, (W3, H3), interpolation=cv2.INTER_NEAREST)
        gd = cv2.resize(g8, (W3, H3), interpolation=cv2.INTER_CUBIC)
        dith = np.asarray(Image.fromarray(gd).convert("1"), dtype=np.uint8) * 255
        bw = np.where((mb > 0) & (gd < 235), dith, bw).astype(np.uint8)
    p_bw = out_base + "_bw.png"
    Image.fromarray(blacked(bw)).convert("1").save(p_bw, optimize=True)
    out["bw"] = p_bw
    th = cv2.resize(g8, (cw // 6, ch // 6), interpolation=cv2.INTER_AREA)
    p_th = out_base + "_thumb.jpg"
    cv2.imwrite(p_th, th, [cv2.IMWRITE_JPEG_QUALITY, 80])
    out["thumb"] = p_th
    out["dpi_color"] = out["dpi_gray"] = q["dpi"] * up_c
    out["dpi_bw"] = q["dpi"] * up_b
    return out


def binarize(g: np.ndarray, method: str, block: int) -> np.ndarray:
    """Grey picture -> black (0) and white (255). adaptive: local Gaussian mean (the default); sauvola and wolf: thresholds from the local
    mean and spread (good against uneven paper and faint ink); otsu: one threshold for the whole page (flat, even pages)."""
    if method == "otsu":
        return cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
    if method in ("sauvola", "wolf"):
        f = g.astype(np.float32)
        k = (block, block)
        mean = cv2.boxFilter(f, -1, k, borderType=cv2.BORDER_REFLECT)
        sq = cv2.boxFilter(f * f, -1, k, borderType=cv2.BORDER_REFLECT)
        std = np.sqrt(np.maximum(sq - mean * mean, 0))
        if method == "sauvola":
            t = mean * (1 + 0.3 * (std / 128.0 - 1))
        else:
            mn, a = float(f.min()), 0.5
            t = (1 - a) * mean + a * mn + a * (std / max(float(std.max()), 1.0)) * (mean - mn)         # Wolf and Jolion
        return np.where(f > t, 255, 0).astype(np.uint8)
    return cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, block, 14)


def quality_params(s: dict, dpi: float) -> dict:
    out_dpi = float(s.get("out_dpi") or 400)
    bw_dpi = float(s.get("bw_dpi") or 600)
    return {"dpi": dpi, "up_color": max(1.0, out_dpi / dpi), "up_bw": max(1.0, bw_dpi / dpi),
            "dpi_bw": max(dpi, bw_dpi), "denoise": int(s.get("denoise", 3)), "sharpen": float(s.get("sharpen", 0.6)),
            "jpeg": int(s.get("jpeg_out", 90)),
            **({"keep_original": True} if s.get("keep_original") else {}),
            **({"paper_clean": str(s["paper_clean"])} if str(s.get("paper_clean", "light")) in ("light", "normal", "strong") and not s.get("keep_original") else {}),
            **({"bw_method": s["bw_method"]} if s.get("bw_method", "adaptive") != "adaptive" else {})}


def hex_bgr(colour: str) -> np.ndarray:
    """"#rrggbb" -> (b, g, r); anything else gives a dark red."""
    c = str(colour).lstrip("#")
    try:
        r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    except (ValueError, IndexError):
        r, g, b = 192, 57, 43
    return np.array([b, g, r], np.float32)


def recolor_area(img: np.ndarray, area, mode: str, colour: str, paper: np.ndarray, src_colour: str = "#000000", tol: float = 70.0) -> None:
    """Recolours one area of the finished page in place.
    mode "ink": text and line art take the colour. How much ink a pixel carries (its darkness against the paper) stays, so the soft
    edges of the letters stay soft: new = paper + (colour - paper) * ink.
    mode "swap": every colour near `from` (within `tol`) takes the new colour, the more strongly the nearer it was.
    mode "hue": pictures take the hue of the colour, their brightness and the strength of their colours stay (the paper stays paper)."""
    reg = img[area]
    if reg.size == 0:
        return
    target = hex_bgr(colour)
    if mode == "swap":                                          # one colour for another: what is near `src` moves by the difference, the more the nearer it is
        src = hex_bgr(src_colour)
        d = np.sqrt(((reg.astype(np.float32) - src) ** 2).sum(axis=2))
        w = np.clip(1.0 - d / max(1.0, tol), 0, 1)[..., None]
        img[area] = np.clip(reg.astype(np.float32) + (target - src) * w, 0, 255).astype(np.uint8)
        return
    if mode == "hue":
        hsv = cv2.cvtColor(reg, cv2.COLOR_BGR2HSV)
        want = cv2.cvtColor(target.astype(np.uint8).reshape(1, 1, 3), cv2.COLOR_BGR2HSV)[0, 0]
        hsv[..., 0] = want[0]
        out = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
        # a grey or white pixel has no hue to turn: the colour comes in with the saturation of the target, weighted by how coloured it was
        weight = np.clip(hsv[..., 1].astype(np.float32) / 40.0, 0, 1)[..., None]
        img[area] = (reg * (1 - weight) + out * weight).astype(np.uint8)
        return
    lum = reg.astype(np.float32).mean(axis=2)
    paper_lum = float(np.mean(paper))
    ink = np.clip((paper_lum - lum) / max(1.0, paper_lum - 30.0), 0, 1)[..., None]
    img[area] = np.clip(paper.astype(np.float32) * (1 - ink) + target * ink, 0, 255).astype(np.uint8)


def warp_corners(flat: np.ndarray, corners) -> np.ndarray:
    """The quadrilateral of `corners` (top left, top right, bottom right, bottom left, as shares of the picture) is stretched over the whole picture."""
    h, w = flat.shape[:2]
    src = np.array([[x * (w - 1), y * (h - 1)] for x, y in corners], np.float32)
    dst = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], np.float32)
    return cv2.warpPerspective(flat, cv2.getPerspectiveTransform(src, dst), (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def hand_transform(w: int, h: int, pl: dict) -> np.ndarray | None:
    """Where a point of the straightened page goes when the hand work on its geometry (corners, then tilt) is applied: the 3 x 3 matrix of
    `warp_corners` and `tilt_flat` together, in pixels of a picture w x h. None when there is none. Words read from the untouched page are
    placed through it."""
    m = np.eye(3)
    if pl.get("corners"):
        src = np.array([[x * (w - 1), y * (h - 1)] for x, y in pl["corners"]], np.float32)
        dst = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], np.float32)
        m = cv2.getPerspectiveTransform(src, dst).astype(np.float64) @ m
    if pl.get("tilt"):
        r = cv2.getRotationMatrix2D((w / 2, h / 2), -float(pl["tilt"]), 1.0)
        m = np.vstack([r, [0, 0, 1]]).astype(np.float64) @ m
    return None if np.allclose(m, np.eye(3)) else m


def tilt_flat(flat: np.ndarray, deg: float) -> np.ndarray:
    """The picture turned by `deg` degrees (positive: clockwise) around its middle; what comes in at the edges is the paper colour."""
    h, w = flat.shape[:2]
    paper = np.median(flat.reshape(-1, 3)[::97], axis=0)
    m = cv2.getRotationMatrix2D((w / 2, h / 2), -deg, 1.0)
    return cv2.warpAffine(flat, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=tuple(float(v) for v in paper))
