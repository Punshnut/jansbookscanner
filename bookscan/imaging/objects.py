"""Detect objects on the book (weights, fingers, clamps) and remove them from the pages.

Idea: a weight is neither paper nor a printed picture. It
  - is dark or skin-coloured,
  - usually reaches beyond the book edge (lies *on* the book, part of it outside the book outline),
  - or has an irregular shape (printed pictures are almost always rectangular).
Detected areas are filled with paper in the flat page and noted in the report.
Text underneath cannot be recovered - hence the "occluded" hint.
"""
from __future__ import annotations

import cv2
import numpy as np
from ..core.log import swallowed


def _text_touches(gray: np.ndarray, comp: np.ndarray, bbox) -> int:
    """Count on how many sides (left/right) print directly borders the area.

    Printed pictures have white space to the text; an object lying on the page cuts lines off.
    """
    H, W = gray.shape
    x, y, w, h = bbox
    bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 15) > 0
    band = max(4, int(W * 0.012))
    rows = np.arange(y + h // 6, y + h - h // 6)
    if len(rows) < 5:
        return 0
    touches = 0
    for side in (-1, 1):
        hits = 0
        for r in rows[:: max(1, len(rows) // 40)]:
            xs = np.nonzero(comp[r])[0]
            if not len(xs):
                continue
            edge = xs[0] if side < 0 else xs[-1]
            a, b = (edge - band, edge - 2) if side < 0 else (edge + 2, edge + band)
            a, b = max(0, a), min(W, b)
            if b > a and bw[max(0, r - 3):r + 4, a:b].mean() > 0.06:
                hits += 1
        if hits >= 0.35 * min(40, len(rows)):
            touches += 1
    return touches


def print_regions(gn: np.ndarray, hull: np.ndarray, border: np.ndarray, k: int, book_angle: float) -> np.ndarray:
    """Printed illustrations/photos: dense, non-black tone areas (text is thin -> low density), rectangular,
    aligned with the book, not at the book edge and not deep black (objects lying on the page)."""
    H, W = gn.shape
    win = k * 7
    dens = cv2.blur((gn < 0.75).astype(np.float32), (win, win))
    cand = (dens > 0.33).astype(np.uint8) * 255
    cand[hull == 0] = 0
    cand = cv2.morphologyEx(cand, cv2.MORPH_CLOSE, np.ones((win, win), np.uint8))
    cand = cv2.morphologyEx(cand, cv2.MORPH_OPEN, np.ones((win, win), np.uint8))
    out = np.zeros((H, W), np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(cand)
    for i in range(1, n):
        a = st[i, cv2.CC_STAT_AREA]
        if a < 0.002 * H * W or a > 0.3 * H * W:
            continue
        comp = lab == i
        if (cv2.dilate(comp.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0)[border].any():
            continue
        ys, xs = np.nonzero(comp)
        (_, _), (w, h), ang = cv2.minAreaRect(np.stack([xs, ys], 1).astype(np.float32))
        fill = a / max(1.0, w * h)
        dev = abs(((ang - book_angle) + 45) % 90 - 45)
        vals = gn[comp]
        mostly_black = (vals < 0.25).mean() > 0.5
        if fill > 0.75 and dev < 6 and not mostly_black:
            out[comp] = 255
    return cv2.dilate(out, np.ones((k * 3, k * 3), np.uint8))


def _grow(out: np.ndarray, grow_mask: np.ndarray) -> np.ndarray:
    """Extend the mask into adjacent pixels of grow_mask (connected parts)."""
    n, lab, _, _ = cv2.connectedComponentsWithStats(((grow_mask > 0) | (out > 0)).astype(np.uint8))
    ids = np.unique(lab[out > 0])
    ids = ids[ids > 0]
    res = out.copy()
    if len(ids):
        res[np.isin(lab, ids) & (grow_mask > 0)] = 255
    return res


def _paper_reference(small: np.ndarray, hsv: np.ndarray, paper: np.ndarray, pp: np.ndarray) -> tuple:
    """Brightness relative to the local paper (lamp cones), chroma distance to the paper colour and local contrast.

    Returns (lmap, gn, chroma, sd).
    """
    H, W = paper.shape
    v = hsv[..., 2].astype(np.float32)
    level = float(np.percentile(v[pp], 90)) if pp.any() else 200.0
    # --- local paper brightness (lamp cones!) and chroma distance to the paper colour
    f = 8
    vs = cv2.resize(v, (W // f, H // f), interpolation=cv2.INTER_AREA)
    ps = cv2.resize(paper, (W // f, H // f), interpolation=cv2.INTER_NEAREST)
    vs = np.where(ps > 0, vs, 0).astype(np.float32)
    env = cv2.dilate(vs, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (W // f // 6 * 2 + 1,) * 2))
    env = np.maximum(cv2.GaussianBlur(env, (0, 0), W // f // 12), 0.3 * level)
    lmap = cv2.resize(env, (W, H), interpolation=cv2.INTER_LINEAR)
    gn = v / np.maximum(lmap, 1.0)
    lab = cv2.cvtColor(small, cv2.COLOR_BGR2LAB).astype(np.float32)
    bright_paper = pp & (gn > 0.8)
    if bright_paper.sum() < 200:
        bright_paper = pp
    a0 = float(np.median(lab[..., 1][bright_paper])) if bright_paper.any() else 128.0
    b0 = float(np.median(lab[..., 2][bright_paper])) if bright_paper.any() else 128.0
    chroma = np.sqrt((lab[..., 1] - a0) ** 2 + (lab[..., 2] - b0) ** 2)
    mu = cv2.blur(gn, (9, 9))
    sd = np.sqrt(np.maximum(cv2.blur(gn * gn, (9, 9)) - mu * mu, 0))
    return lmap, gn, chroma, sd


def _book_outline(paper: np.ndarray, k: int) -> tuple | None:
    """Outline of the book: (hull, filled page area, border strip, distance to the outline, angle, width); None without paper."""
    H, W = paper.shape
    # --- book outline, page area, distance to the outline
    cnts, _ = cv2.findContours(paper, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        return None
    big = [c for c in cnts if cv2.contourArea(c) > 0.012 * H * W] or [max(cnts, key=cv2.contourArea)]
    hull = np.zeros_like(paper)
    cv2.fillPoly(hull, [cv2.convexHull(np.vstack(big))], 255)
    pf = cv2.morphologyEx(paper, cv2.MORPH_CLOSE, np.ones((25, 25), np.uint8))
    pcs, _ = cv2.findContours(pf, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    paper_filled = np.zeros_like(paper)
    cv2.drawContours(paper_filled, pcs, -1, 255, -1)
    border = (hull > 0) & (cv2.erode(hull, np.ones((k * 2 + 1, k * 2 + 1), np.uint8)) == 0)
    depth = cv2.distanceTransform((hull > 0).astype(np.uint8), cv2.DIST_L2, 3)       # distance to the book outline
    hc, _ = cv2.findContours(hull, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    book_angle = cv2.minAreaRect(max(hc, key=cv2.contourArea))[2] if hc else 0.0
    hull_w = float(np.ptp(np.nonzero(hull)[1])) if hull.any() else W
    return hull, paper_filled, border, depth, book_angle, hull_w


def _object_candidates(hsv, v, pp, lmap, gn, chroma, sd, hull, pf_outside, depth, hull_w: float, k: int) -> tuple:
    """Independent detectors: skin, strong colour, dark areas and ruler-like strips. Returns (cand, col_u8, skin, colored, dark)."""
    H, W = v.shape
    h_, sat = hsv[..., 0], hsv[..., 1]
    # --- detectors
    dark = gn < 0.45
    psat = float(np.percentile(sat[pp], 75)) + 8 if pp.any() else 40.0
    skin = (((h_ < 20) | (h_ > 170)) & (sat > max(45.0, float(np.percentile(sat[pp], 70)) + 28 if pp.any() else 45.0))
            & (sat < 190) & (v > 0.35 * lmap) & (v < 1.1 * lmap))
    skin_soft = (((h_ < 22) | (h_ > 168)) & (sat > max(35.0, psat + 12)) & (v > 0.3 * lmap) & (v < 0.98 * lmap))
    sk_core = cv2.dilate(skin.astype(np.uint8), np.ones((5, 5), np.uint8))
    _, labsk, _, _ = cv2.connectedComponentsWithStats((skin_soft.astype(np.uint8) | sk_core))
    core_ids = np.unique(labsk[skin & (sk_core > 0)])
    skin = (skin | (np.isin(labsk, core_ids[core_ids > 0]) & skin_soft))
    skin = cv2.morphologyEx(skin.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8)) > 0
    skin &= chroma < 40                                                                  # strong red/orange is a clamp, not skin
    colored = (chroma > 40) & (v > 0.2 * lmap)                                   # strong colour (red, blue, green, wood)
    light_obj = (gn < 0.88) & (gn > 0.3) & (sd < 0.03)

    # coloured parts (clamps) are searched separately from dark areas so that a dark shadow cannot swallow them
    col_u8 = (colored.astype(np.uint8) * 255)
    col_u8 = cv2.morphologyEx(col_u8, cv2.MORPH_OPEN, np.ones((max(2, k - 1), max(2, k - 1)), np.uint8))
    col_u8 = cv2.morphologyEx(col_u8, cv2.MORPH_CLOSE, np.ones((k * 2, k * 2), np.uint8))
    cand = ((dark | skin).astype(np.uint8) * 255)
    cand = cv2.morphologyEx(cand, cv2.MORPH_OPEN, np.ones((k, k), np.uint8))
    cand = cv2.morphologyEx(cand, cv2.MORPH_CLOSE, np.ones((k * 3, k * 3), np.uint8))
    near_hull = cv2.dilate(hull, np.ones((int(0.07 * W) | 1, int(0.07 * W) | 1), np.uint8))
    cand[near_hull == 0] = 0
    col_u8[near_hull == 0] = 0
    # dark areas outside the page area are table - only colour/skin counts there (a clamp reaching over the edge)
    cand[pf_outside & ~skin] = 0
    # bright, smooth areas with sharp, straight edges (ruler) - not along the book edge (page edge of the book block)
    lo = light_obj.astype(np.uint8) * 255
    lo[hull == 0] = 0
    lo = cv2.morphologyEx(lo, cv2.MORPH_OPEN, np.ones((k * 2, k * 2), np.uint8))
    gmag = np.sqrt(cv2.Sobel(gn, cv2.CV_32F, 1, 0, ksize=3) ** 2 + cv2.Sobel(gn, cv2.CV_32F, 0, 1, ksize=3) ** 2)
    n3, lab3, st3, _ = cv2.connectedComponentsWithStats(lo)
    for j in range(1, n3):
        a3 = st3[j, cv2.CC_STAT_AREA]
        if a3 < 0.002 * H * W:
            continue
        c3 = lab3 == j
        ring3 = cv2.morphologyEx(c3.astype(np.uint8), cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)) > 0
        sharp = float(np.mean(gmag[ring3])) if ring3.any() else 0.0
        y3, x3 = np.nonzero(c3)
        (_, _), (w3, h3), _ = cv2.minAreaRect(np.stack([x3, y3], 1).astype(np.float32))
        straight = a3 / max(1.0, w3 * h3) > 0.8
        el3 = max(w3, h3) / max(1.0, min(w3, h3))
        deep = float(np.percentile(depth[c3], 90)) > 0.05 * W          # reaches into the book interior
        if sharp > 0.08 and straight and el3 > 4 and max(w3, h3) > 0.25 * hull_w and deep:
            cand[c3] = 255
    return cand, col_u8, skin, colored, dark


def _score_candidates(small, paper, cand, col_u8, skin, colored, dark, gn, sd, hull, paper_filled, border, depth, prints, hull_w: float, k: int,
                      debug: dict | None) -> np.ndarray:
    """Judge every connected candidate by shape, colour and surroundings; printed pictures and page edges are rejected."""
    # --- score candidates
    out = np.zeros_like(paper)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    H, W = paper.shape
    sets = []
    for cm in (cand, col_u8):
        nn, ll, ss, _ = cv2.connectedComponentsWithStats(cm, connectivity=8)
        sets.extend((ll, ss, ii) for ii in range(1, nn))
    for labc, st, i in sets:
        area = st[i, cv2.CC_STAT_AREA]
        if area < 0.0007 * H * W:
            continue
        comp = labc == i
        reason = None
        outside = (paper_filled[comp] > 0).mean() < 0.3
        if outside and not ((colored[comp] | skin[comp]).mean() > 0.5):
            continue                                  # outside the page (table, overhang) - the page mask takes over
        # what follows only needs the surroundings of the candidate (dilations reach 4 k): a window instead of the whole picture
        bx, by, bw_, bh_ = (int(v) for v in st[i, :4])
        pad = 4 * k + 4
        wy0, wy1, wx0, wx1 = max(0, by - pad), min(H, by + bh_ + pad), max(0, bx - pad), min(W, bx + bw_ + pad)
        win = (slice(wy0, wy1), slice(wx0, wx1))
        comp_w = comp[win]
        near_border = (cv2.dilate(comp_w.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0)[border[win]].any()
        ys, xs = np.nonzero(comp_w)
        pts = np.stack([xs, ys], 1).astype(np.float32)
        (_, _), (rw, rh), _ = cv2.minAreaRect(pts)
        rect = area / max(1.0, rw * rh)
        elong = max(rw, rh) / max(1.0, min(rw, rh))
        f_skin = float(skin[comp].mean())
        f_col = float(colored[comp].mean())
        f_dark = float(dark[comp].mean())
        med = float(np.median(gn[comp]))
        d90 = float(np.percentile(depth[comp], 90))
        thin = min(rw, rh) < 0.012 * W
        edge_hug = d90 < 0.05 * W and elong > 2.5 and f_skin < 0.3 and f_dark < 0.5 and f_col < 0.3

        # surrounded by a mid-bright, neither white nor black area -> part of a printed photo (e.g. coloured dots)
        ring = cv2.dilate(comp_w.astype(np.uint8), np.ones((k * 8 + 1, k * 8 + 1), np.uint8)) & (1 - comp_w.astype(np.uint8))
        rg = gn[win][ring > 0] if ring.any() else np.array([1.0])
        in_photo = (rg < 0.86).mean() > 0.75 and (rg > 0.3).mean() > 0.9 and np.median(rg) > 0.4 and not near_border and med > 0.4
        if in_photo:
            continue
        if rect < 0.18 and f_skin < 0.3:
            continue                                  # ring/frame along the book edge (shadow, cut edge), not a body
        if f_skin > 0.45 and f_col < 0.2:
            reason = "skin"
        elif edge_hug:
            continue                                  # page edge/cut of the book block
        elif f_col >= 0.2 and (f_col + f_skin) > 0.5:
            # strong colour: clamp/wood - but not if in the middle of a printed picture
            in_print = prints[comp].mean() > 0.15 and not near_border
            near_edge = d90 < 0.09 * W or near_border
            if not in_print and (near_edge or elong > 4 or f_dark > 0.15):
                reason = "colored"
        elif f_dark > 0.5 or med < 0.55:
            if prints[comp].mean() > 0.15 and not near_border:
                continue                              # part of a printed illustration
            if thin and not near_border:
                continue
            solid = float(np.mean((gn[comp] < 0.2) & (sd[comp] < 0.03))) > 0.5 and rect > 0.6 and area > 0.004 * H * W
            bar = elong > 4 and max(rw, rh) > 0.25 * hull_w
            cuts = False if (solid or near_border or bar) else _text_touches(gray, comp, (st[i, 0], st[i, 1], st[i, 2], st[i, 3])) >= 1
            if solid or near_border or bar or cuts:
                reason = "dark"
        else:
            if elong > 4 and max(rw, rh) > 0.25 * hull_w:
                reason = "strip"
        if reason:
            out[comp & ((hull > 0) | outside)] = 255
            if debug is not None:
                debug.setdefault("objects", []).append({"reason": reason, "bbox": [int(x) for x in st[i, :4]], "area": int(area)})
    return out


def _grow_objects(out, skin, colored, dark, gn, sd, hull, k: int) -> np.ndarray:
    """Extend the found objects over their smooth parts and clamp bodies, fill holes and drop thin leftovers."""
    H, W = hull.shape
    if not out.any():
        return out
    # take along adjacent smooth, non-white parts (caps, housing edges, clamp body) - no print
    smooth_nonpaper = ((gn < 0.8) & (sd < 0.04)) | dark
    zone = cv2.dilate(out, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k * 6 + 1, k * 6 + 1)))
    out = _grow(out, ((smooth_nonpaper) & (zone > 0)).astype(np.uint8) * 255)
    out = cv2.morphologyEx(out, cv2.MORPH_CLOSE, np.ones((k * 2, k * 2), np.uint8))
    inv = (out == 0).astype(np.uint8)
    nh, labh, sth, _ = cv2.connectedComponentsWithStats(inv)
    for hidx in range(1, nh):                      # fill small holes (imprints, gloss)
        x_, y_, w_, h2, a_ = sth[hidx]
        if not (x_ == 0 or y_ == 0 or x_ + w_ >= W or y_ + h2 >= H) and a_ < 0.004 * H * W:
            out[labh == hidx] = 255
    # take along parts just outside the book outline (clamp body over the edge)
    full = (dark | colored).astype(np.uint8) * 255
    band = cv2.dilate(out, np.ones((k * 5 + 1, k * 5 + 1), np.uint8))          # only directly at the object, not the whole table
    _, lab4, _, _ = cv2.connectedComponentsWithStats((((full > 0) & (band > 0) & (hull == 0)).astype(np.uint8)) | (out > 0).astype(np.uint8))
    hit = np.unique(lab4[out > 0])
    hit = hit[hit > 0]
    if len(hit):
        out[np.isin(lab4, hit) & (band > 0)] = 255
    # long thin remnants (edge, ring) are not objects
    opened = cv2.morphologyEx(out, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k * 6 + 1, k * 6 + 1)))
    thin_r = (out > 0) & (opened == 0)
    nth, labth, stth, _ = cv2.connectedComponentsWithStats(thin_r.astype(np.uint8))
    for t in range(1, nth):
        cm = labth == t
        if max(stth[t, cv2.CC_STAT_WIDTH], stth[t, cv2.CC_STAT_HEIGHT]) > 0.3 * W and skin[cm].mean() < 0.3:
            out[cm] = 0
    out = cv2.dilate(out, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k + 1 | 1, k + 1 | 1)))
    return out


def detect_objects(small: np.ndarray, paper: np.ndarray, debug: dict | None = None) -> np.ndarray:
    """Detect objects on the book (clamps, weights, rulers, fingers). Mask 255 = object.

    Several independent detectors deliver candidates; every candidate is scored by its properties:
      * colored (chroma distance to the paper colour, e.g. red clamp, wood)
      * dark    (relative to the local paper brightness; battery, black clamp)
      * skin    (fingers)
      * bright-smooth with sharp edges (ruler)
    Printed photos/graphics (dense tone area, rectangular, aligned with the book) and the page edge of the book block
    (narrow strip along the outline) are not objects.

    Candidates are generated independently of each other and then judged by shape and context, which keeps printed
    pictures from being erased.
    """
    H, W = paper.shape
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    v = hsv[..., 2].astype(np.float32)
    pp = paper > 0
    k = max(3, W // 400)
    lmap, gn, chroma, sd = _paper_reference(small, hsv, paper, pp)
    outline = _book_outline(paper, k)
    if outline is None:
        return np.zeros_like(paper)
    hull, paper_filled, border, depth, book_angle, hull_w = outline
    prints = print_regions(gn, hull, border, k, book_angle)
    closed = cv2.morphologyEx(paper, cv2.MORPH_CLOSE, np.ones((25, 25), np.uint8))
    cand, col_u8, skin, colored, dark = _object_candidates(hsv, v, pp, lmap, gn, chroma, sd, hull, closed == 0, depth, hull_w, k)
    out = _score_candidates(small, paper, cand, col_u8, skin, colored, dark, gn, sd, hull, paper_filled, border, depth, prints, hull_w, k, debug)
    return _grow_objects(out, skin, colored, dark, gn, sd, hull, k)


def border_junk(flat: np.ndarray) -> np.ndarray:
    """Large dark remnants at the border of the flat page (table, clamps, book-block edge outside the page)."""
    g = cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY)
    H, W = g.shape
    paper = float(np.percentile(g, 85))
    hsv = cv2.cvtColor(flat, cv2.COLOR_BGR2HSV)
    sat, hue = hsv[..., 1], hsv[..., 0]
    red = (sat > 140) & ((hue < 10) | (hue > 170))          # red/orange clamps
    dark = ((g < 0.55 * paper) | red).astype(np.uint8) * 255
    dark = cv2.morphologyEx(dark, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(dark)
    out = np.zeros((H, W), np.uint8)
    for i in range(1, n):
        x, y, w, h, a = st[i]
        touches = x <= 2 or y <= 2 or x + w >= W - 2 or y + h >= H - 2
        if touches and a > 0.0004 * H * W and (w > 0.02 * W or h > 0.02 * H):
            # text lines at the border are narrow and fragmented; only large, connected areas count here
            if a / max(1, w * h) > 0.25:
                out[lab == i] = 255
    return cv2.dilate(out, np.ones((9, 9), np.uint8))


def _smooth_pair(num: np.ndarray, den: np.ndarray, sigma: float) -> tuple[np.ndarray, np.ndarray]:
    """Gaussian blur of both parts of a normalised convolution. A wide blur is smooth anyway: it is done on a smaller
    picture (sigma about 5 px there) and scaled back, which is many times faster and the same to the eye."""
    d = int(sigma // 5)
    if d < 2:
        return cv2.GaussianBlur(num, (0, 0), sigma), cv2.GaussianBlur(den, (0, 0), sigma)
    h, w = den.shape[:2]
    size = (max(2, w // d), max(2, h // d))
    a = cv2.resize(num, size, interpolation=cv2.INTER_AREA)
    b = cv2.resize(den, size, interpolation=cv2.INTER_AREA)
    a, b = cv2.GaussianBlur(a, (0, 0), sigma / d), cv2.GaussianBlur(b, (0, 0), sigma / d)
    return (cv2.resize(a, (w, h), interpolation=cv2.INTER_LINEAR).reshape(num.shape),
            cv2.resize(b, (w, h), interpolation=cv2.INTER_LINEAR))


def _fill_base(img: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """Continue the smooth paper colour into the gap (multi-stage, normalised convolution).

    The colour is smooth by nature, so it is worked out on a picture of half the size and scaled back: a quarter of the work,
    and the difference to the full size is far below what the eye (or a later measurement) sees.
    """
    H, W = valid.shape[:2]
    d = 2 if min(H, W) >= 800 else 1
    if d > 1:
        size = (W // d, H // d)
        v = cv2.resize(valid.astype(np.float32), size, interpolation=cv2.INTER_AREA)
        f = cv2.resize(img.astype(np.float32) * valid.astype(np.float32)[..., None], size, interpolation=cv2.INTER_AREA)
        f = f / np.maximum(v[..., None], 1e-3)                     # the mean colour of the valid pixels of each cell
    else:
        f = img.astype(np.float32)
        v = valid.astype(np.float32)
    out = np.zeros_like(f)
    done = np.zeros(v.shape, bool)
    for sigma in (6, 20, 60, 160):
        num, den = _smooth_pair(f * v[..., None], v, sigma / d)
        den = den[..., None]
        est = num / np.maximum(den, 1e-3)
        ok = (den[..., 0] > 0.12) & ~done
        out[ok] = est[ok]
        done |= ok
    out[~done] = np.median(f[v > 0].reshape(-1, f.shape[-1]), axis=0) if (v > 0).any() else 245
    if d > 1:
        out = cv2.resize(out, (W, H), interpolation=cv2.INTER_LINEAR)
    return out


def _paper_texture(gray_hp: np.ndarray, valid: np.ndarray, shape: tuple[int, int], rng: np.random.Generator,
                   patch: int = 96) -> np.ndarray:
    """Imitate paper texture: high-pass patches (fibres, grain) of real paper spots, assembled with overlap
    and a Hann window into one surface (no visible pattern, no repetition edges).

    Patch-based texture synthesis: overlapping high-pass tiles, windowed to hide the seams.
    """
    H, W = shape
    # suitable source spots: paper without text (small high-pass values), far away from the hole
    ok = cv2.erode(valid.astype(np.uint8), np.ones((patch, patch), np.uint8)) > 0
    ys, xs = np.nonzero(ok)
    if len(ys) < 50:
        sd = float(np.std(gray_hp[valid > 0])) if (valid > 0).any() else 1.5
        return rng.normal(0, sd, (H, W)).astype(np.float32)
    # candidates with typical (not too high) variance: exclude text/edges
    idx = rng.choice(len(ys), size=min(400, len(ys)), replace=False)
    cands = []
    for k in idx:
        y, x = ys[k], xs[k]
        pt = gray_hp[y - patch // 2: y + patch // 2, x - patch // 2: x + patch // 2]
        if pt.shape != (patch, patch):
            continue
        if float(np.abs(pt).max()) > 5.0 * max(float(pt.std()), 1.0):
            continue                                   # a stroke or an edge in the patch: no texture of paper
        cands.append((float(pt.std()), pt))
    if not cands:
        return np.zeros((H, W), np.float32)
    sds = np.array([c[0] for c in cands])
    lim = np.percentile(sds, 60)
    pool = [c[1] for c in cands if c[0] <= lim]
    win = np.outer(np.hanning(patch), np.hanning(patch)).astype(np.float32) + 1e-3
    acc = np.zeros((H, W), np.float32)
    wsum = np.zeros((H, W), np.float32)
    step = patch // 2
    for y0 in range(-step, H, step):
        for x0 in range(-step, W, step):
            pt = pool[rng.integers(len(pool))]
            if rng.random() < 0.5:
                pt = pt[:, ::-1]
            if rng.random() < 0.5:
                pt = pt[::-1]
            ya, yb = max(0, y0), min(H, y0 + patch)
            xa, xb = max(0, x0), min(W, x0 + patch)
            if yb <= ya or xb <= xa:
                continue
            acc[ya:yb, xa:xb] += (pt * win)[ya - y0:yb - y0, xa - x0:xb - x0]
            wsum[ya:yb, xa:xb] += win[ya - y0:yb - y0, xa - x0:xb - x0]
    tex = acc / np.maximum(wsum, 1e-3)
    # restore variance (blending smooths): normalise to the source variance
    src_sd = float(np.mean([p.std() for p in pool]))
    cur = float(tex.std())
    tex = tex * (src_sd / cur) if cur > 1e-3 else tex
    lim = 3.5 * 1.4826 * float(np.median(np.abs(tex - np.median(tex)))) + 1e-3            # grain stays grain: no outlier strokes
    return np.clip(tex, -lim, lim)


def fill_objects(img: np.ndarray, mask: np.ndarray, paper_value: int = 245, texture: bool = True) -> np.ndarray:
    """Remove objects: clean the border (dark edges/strokes), continue the paper colour smoothly, imitate the paper
    texture, blend softly.

    Inpainting tailored to paper: grow the mask over object remnants, rebuild the background tone, re-add grain.
    """
    if mask is None or not mask.any():
        return img
    H, W = mask.shape[:2]
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    r = max(3, int(W * 0.003))
    m = (mask > 0).astype(np.uint8)
    # 1) refine the mask edge: take along adjacent dark, smooth remnants (object edge, black strokes)
    band = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * int(W * 0.012) + 1,) * 2)) & (1 - m)
    paper_lvl = float(np.percentile(g[(m == 0)], 80)) if (m == 0).any() else paper_value
    mu = cv2.blur(g, (7, 7))
    sd = np.sqrt(np.maximum(cv2.blur(g * g, (7, 7)) - mu * mu, 0))
    resid = ((g < 0.86 * paper_lvl) & (band > 0)).astype(np.uint8)
    # print is fine and rich in texture; object remnants are flat -> open first
    resid = cv2.morphologyEx(resid, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(resid | m, connectivity=8)
    hit = np.unique(lab[m > 0])
    hit = hit[hit > 0]
    grow = np.isin(lab, hit) & (band > 0)
    # thin strokes right at the edge: closing
    m2 = (m | grow.astype(np.uint8))
    m2 = cv2.morphologyEx(m2, cv2.MORPH_CLOSE, np.ones((2 * r + 1, 2 * r + 1), np.uint8))
    m2 = cv2.dilate(m2, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)))
    # 2) lift shadows in the wider surroundings to paper brightness (smooth, without print)
    ring_r = max(8, int(W * 0.03))
    ring = cv2.dilate(m2, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * ring_r + 1,) * 2)) & (1 - m2)
    shadow = (ring > 0) & (sd < 6) & (g < paper_lvl - 8)
    out = img.astype(np.float32)
    if shadow.any():
        gain = np.clip(paper_lvl / np.maximum(cv2.GaussianBlur(np.where(shadow, g, paper_lvl), (0, 0), 6), 1), 1, 3)
        near = cv2.GaussianBlur((ring > 0).astype(np.float32), (0, 0), 4)
        out = np.clip(out * (1 + (gain - 1) * near)[..., None], 0, 255)
    # 3) fill: smooth surrounding colour + imitated texture
    valid = ((m2 == 0) & (cv2.dilate(m2, np.ones((9, 9), np.uint8)) == 0)).astype(np.uint8)
    # text and dark spots are not a paper source
    near_dark = cv2.dilate((g < 0.8 * paper_lvl).astype(np.uint8), np.ones((9, 9), np.uint8))
    valid &= ((g > 0.72 * paper_lvl) & (near_dark == 0)).astype(np.uint8)
    base = _fill_base(out, valid)
    fill = base
    if texture:
        rng = np.random.default_rng(7)
        hp = g - cv2.GaussianBlur(g, (0, 0), 2.0)
        tex = _paper_texture(hp, valid, (H, W), rng)
        fill = base + tex[..., None]
    # 4) soft transition (distance to the edge, smoothstep)
    dist = cv2.distanceTransform(m2, cv2.DIST_L2, 3)
    feather = max(3.0, W * 0.004)
    t = np.clip(dist / feather, 0, 1)
    mf = (t * t * (3 - 2 * t))
    mf = np.maximum(mf, cv2.GaussianBlur(m2.astype(np.float32), (0, 0), 1.5) * (dist > 0))
    mf = mf[..., None]
    res = out * (1 - mf) + np.clip(fill, 0, 255) * mf
    res = np.clip(res, 0, 255).astype(np.uint8)
    # Poisson blending: adapt brightness/colour of the fill smoothly to the surroundings (no glow, no edges)
    try:
        pad = 24
        P = cv2.copyMakeBorder(res, pad, pad, pad, pad, cv2.BORDER_REPLICATE)
        Pm = cv2.copyMakeBorder((m2 * 255).astype(np.uint8), pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
        nn, labm, stm, _ = cv2.connectedComponentsWithStats(Pm)
        for i in range(1, nn):
            x, y, w, h, a = stm[i]
            if a < 200:
                continue
            x0, y0, x1, y1 = max(1, x - 6), max(1, y - 6), min(P.shape[1] - 1, x + w + 6), min(P.shape[0] - 1, y + h + 6)
            msk = ((labm[y0:y1, x0:x1] == i) * 255).astype(np.uint8)
            src = np.clip(base_fill_pad(fill, pad, P.shape), 0, 255).astype(np.uint8)[y0:y1, x0:x1]
            if msk.shape[0] < 8 or msk.shape[1] < 8:
                continue
            cloned = cv2.seamlessClone(src, P[:y1, :x1] if False else P, msk_full(msk, P.shape, x0, y0), cen_full(x0, y0, x1, y1), cv2.NORMAL_CLONE)
            P = cloned
        res = P[pad:-pad, pad:-pad]
    except Exception:
        swallowed("objects.fill_objects")
    return res


def base_fill_pad(fill: np.ndarray, pad: int, shape) -> np.ndarray:
    return cv2.copyMakeBorder(np.clip(fill, 0, 255).astype(np.uint8), pad, pad, pad, pad, cv2.BORDER_REPLICATE)


def msk_full(msk, shape, x0, y0):
    full = np.zeros(shape[:2], np.uint8)
    full[y0:y0 + msk.shape[0], x0:x0 + msk.shape[1]] = msk
    return full


def cen_full(x0, y0, x1, y1):
    return ((x0 + x1) // 2, (y0 + y1) // 2)


def mat_grid_period(small: np.ndarray, paper: np.ndarray) -> float | None:
    """Grid spacing of a cutting mat (px in the analysis image), measured next to the book.

    Yields the scale (1 grid cell = 1 cm on common mats) -> real DPI, even if the scanner height
    was changed. None if no regular grid is visible.
    """
    g = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.float32)
    H, W = g.shape
    bg = cv2.dilate(paper, np.ones((41, 41), np.uint8)) == 0
    periods = []
    for axis in (0, 1):
        prof_list = []
        if axis == 0:   # column profile (vertical lines) from rows without the book
            rows = np.nonzero(bg.mean(axis=1) > 0.95)[0]
            if len(rows) > 30:
                prof_list.append(g[rows].mean(axis=0))
        else:
            cols = np.nonzero(bg.mean(axis=0) > 0.95)[0]
            if len(cols) > 30:
                prof_list.append(g[:, cols].mean(axis=1))
        for prof in prof_list:
            p = prof - cv2.GaussianBlur(prof.reshape(1, -1), (0, 0), 25).ravel()
            n = len(p)
            spec = np.abs(np.fft.rfft(p * np.hanning(n)))
            freqs = np.fft.rfftfreq(n)
            sel = (freqs > 1 / 200) & (freqs < 1 / 12)
            if not sel.any():
                continue
            j = np.argmax(spec * sel)
            if spec[j] > 15 * np.median(spec[sel]):
                periods.append(1.0 / freqs[j])
    if not periods:
        return None
    return float(np.median(periods))
