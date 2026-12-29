"""Illumination correction: lamp cones, gutter and other shadows (see dewarp.md)."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np


def estimate_illumination(img: np.ndarray, text_h: float = 0.0, exclude: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray, dict]:
    """Estimate the illumination field (per colour channel) of a flat page.

    Returns (illum at full resolution float32 0..255, image-area mask, statistics).

    Flat-field estimation: text is removed morphologically, pictures are masked out and the remaining paper is
    extrapolated, at quarter resolution for speed.
    """
    H, W = img.shape[:2]
    f = 4
    sm = cv2.resize(img, (W // f, H // f), interpolation=cv2.INTER_AREA)
    k = max(9, int((text_h / f if text_h else 6) * 3) | 1)
    se = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    # remove text: closing (dark strokes vanish), per channel
    bg = np.stack([cv2.morphologyEx(sm[..., i], cv2.MORPH_CLOSE, se) for i in range(3)], -1)
    bgg = cv2.cvtColor(bg, cv2.COLOR_BGR2GRAY).astype(np.float32)
    # paper vs. picture/graphic: where the background after closing is clearly darker than its surroundings
    local = cv2.dilate(bgg, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k * 4 + 1, k * 4 + 1)))
    local = cv2.GaussianBlur(local, (0, 0), k * 2)
    sat = cv2.cvtColor(bg, cv2.COLOR_BGR2HSV)[..., 1]
    nonpaper = ((bgg < 0.72 * local) | (sat > 70)).astype(np.uint8) * 255
    nonpaper = cv2.morphologyEx(nonpaper, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    if exclude is not None and exclude.any():
        ex_s = cv2.resize(exclude, (nonpaper.shape[1], nonpaper.shape[0]), interpolation=cv2.INTER_NEAREST)
    else:
        ex_s = None
    # edge strips (gutter/cut shadows) are not pictures; neither are small blobs
    hh, ww = nonpaper.shape
    bx, by = int(ww * 0.05), int(hh * 0.03)
    nonpaper[:, :bx] = 0
    nonpaper[:, ww - bx:] = 0
    nonpaper[:by] = 0
    nonpaper[hh - by:] = 0
    n, lab, st, _ = cv2.connectedComponentsWithStats(nonpaper)
    small = [i for i in range(1, n) if st[i, cv2.CC_STAT_AREA] < 0.004 * hh * ww]
    if small:
        nonpaper[np.isin(lab, small)] = 0
    nonpaper = cv2.dilate(nonpaper, np.ones((k, k), np.uint8))
    if ex_s is not None:
        nonpaper[ex_s > 0] = 255
    # remove picture areas from the illumination field and fill them smoothly
    small_f = 4
    bg2 = cv2.resize(bg, (bg.shape[1] // small_f, bg.shape[0] // small_f), interpolation=cv2.INTER_AREA)
    np2 = cv2.resize(nonpaper, (bg2.shape[1], bg2.shape[0]), interpolation=cv2.INTER_NEAREST)
    if np2.mean() > 0:
        bg2 = _fill_holes_poly(bg2, np2)
    bg2 = cv2.medianBlur(bg2, 5)
    bg2 = cv2.GaussianBlur(bg2, (0, 0), 2)
    illum = cv2.resize(bg2, (W, H), interpolation=cv2.INTER_CUBIC).astype(np.float32)
    illum = np.maximum(illum, 8.0)
    mask_full = cv2.resize(nonpaper, (W, H), interpolation=cv2.INTER_NEAREST)
    paper = illum.mean(axis=2)[mask_full == 0] if (mask_full == 0).any() else illum.mean(axis=2).ravel()
    stats = {
        "paper_mean": float(np.mean(paper)),
        "unevenness": float(np.std(paper) / max(1.0, np.mean(paper))),   # before
        "shadow_depth": float(1.0 - np.percentile(paper, 2) / max(1.0, np.percentile(paper, 90))),
        "image_frac": float((mask_full > 0).mean()),
    }
    return illum, mask_full, stats


def head_strip(flat: np.ndarray) -> np.ndarray:
    """Mask of a printed grey band along the head of a page (running head and page number, often in white letters)."""
    g = cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY)
    H, W = g.shape
    # the paper just below, column by column: the lamp is brighter on one side than on the other
    under = np.percentile(g[H // 8: H // 4], 85, axis=0).astype(np.float32)
    under = cv2.blur(under.reshape(1, -1), (max(3, W // 8) | 1, 1))[0]
    top = cv2.medianBlur(g[: H // 8], 5).astype(np.float32) / np.maximum(under, 60.0)[None, :]
    limit = 0.87                                                                  # darker than paper ...
    first = top[: max(3, H // 40)]
    grey = first[(first < limit) & (first > 0.3)]
    if grey.size >= 0.5 * first.size:                                             # a band runs along the head: halfway between its own tone and the paper, or the
        limit = min(limit, 0.5 * (float(np.median(grey)) + 0.97))                 # other side of the leaf showing through joins it to the text below, and both are taken for a picture
    band = ((top < limit) & (top > 0.3)).astype(np.uint8)                         # ... and lighter than the mat
    raw = band
    band = cv2.morphologyEx(band, cv2.MORPH_CLOSE, np.ones((max(3, H // 90), max(3, W // 20)), np.uint8))   # the letters in it
    band = cv2.morphologyEx(band, cv2.MORPH_OPEN, np.ones((max(3, H // 160), max(3, W // 8)), np.uint8))
    band &= (cv2.medianBlur((top > 0.3).astype(np.uint8), 9))                    # the mat above the page is not it
    n, lab, st, _ = cv2.connectedComponentsWithStats(band)
    for i in range(1, n):
        # goes on downwards and is narrow or starts below the head edge: a picture (a band under which a chapter number
        # hangs runs along the whole head)
        deep = st[i, cv2.CC_STAT_TOP] + st[i, cv2.CC_STAT_HEIGHT] >= H // 8 - 1 and (st[i, cv2.CC_STAT_TOP] > H // 16 or st[i, cv2.CC_STAT_WIDTH] < 0.75 * W)
        if deep or raw[lab == i].mean() < 0.6:  # a band is grey all over (but for its letters); a line of print is mostly paper
            band[lab == i] = 0
    out = np.zeros_like(g)
    out[: H // 8] = band * 255
    return out


def printed_band(strip: np.ndarray) -> np.ndarray:
    """What of `strip` (see head_strip) is a printed band for certain: it runs over at least half the page and is as high as a line of print
    with its margins. A rest of the mat's ruler is as wide but only a third as high, the shadow at the fold is short (measured on 1432 pages of
    four books: bands from 0.020 of the page height, rulers up to 0.009)."""
    H, W = strip.shape
    _n, lab, st, _ = cv2.connectedComponentsWithStats((strip > 0).astype(np.uint8))
    wide = (st[:, cv2.CC_STAT_WIDTH] >= 0.5 * W) & (st[:, cv2.CC_STAT_AREA] >= 0.013 * H * st[:, cv2.CC_STAT_WIDTH])
    wide[0] = False
    for i in np.nonzero(wide)[0]:                # it is the first thing on the page: bands begin above 0.062 of the height, the title bar of a pictured
        x, w = st[i, cv2.CC_STAT_LEFT], st[i, cv2.CC_STAT_WIDTH]             # window or a grey box below the running head from 0.074
        part = lab[:, x: x + w] == i
        wide[i] = np.median(part.argmax(axis=0)[part.any(axis=0)]) <= 0.068 * H
    return wide[lab]


def printed_head(flat: np.ndarray) -> np.ndarray:
    """The printed band along the head and what hangs from it: the box with the number of the chapter. True where it is printed.

    `head_strip` ends at an eighth of the page and looks for something long and flat: of a box it takes stripes, and the lines of the title beside it with
    them. So the band ends where it ends in most columns, and the box is looked for by itself: solid, with straight sides, grown to the band.
    """
    H, W = flat.shape[:2]
    band = printed_band(head_strip(flat))
    if not band.any():
        return band
    cols = band.any(axis=0)
    run, best, low = np.zeros(W, int), np.zeros(W, int), np.zeros(W, int)
    for y in range(H // 8 + 1):                                   # the longest stretch of each column: lines of the mat above the page are thin, a title below it is not high
        run = np.where(band[y], run + 1, 0)
        low = np.where(run > best, y + 1, low)
        best = np.maximum(best, run)
    deep = int(np.median(low[cols]))                              # the band's lower edge: a box or a title below it is in few columns
    near = np.abs(low - deep) <= 0.012 * H
    line = np.where(near, low, deep)
    rows = np.arange(H)[:, None]
    band &= rows < line[None, :]
    g = cv2.medianBlur(cv2.cvtColor(flat[: H // 4], cv2.COLOR_BGR2GRAY), 5).astype(np.float32)
    tone = float(np.median(g[band[: H // 4]]))
    paper = float(np.percentile(cv2.cvtColor(flat[H // 8: H // 3, W // 5: W * 4 // 5], cv2.COLOR_BGR2GRAY), 80))
    solid = ((g < 0.5 * (tone + paper)) & (g > 0.45 * tone)).astype(np.uint8)
    solid[: max(0, deep - int(0.004 * H))] = 0
    solid = cv2.morphologyEx(solid, cv2.MORPH_OPEN, np.ones((max(3, H // 200),) * 2, np.uint8))      # (what is left of letters does not hang together)
    cs, _ = cv2.findContours(solid, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    for c in cs:
        x, y, w, h = cv2.boundingRect(c)
        if y > deep + 0.01 * H or h < 0.025 * H or y + h >= H // 4 - 1 or not 0.06 * W <= w <= 0.4 * W:
            continue                                              # does not hang from the band, is only its rough edge, or goes on down: a picture
        full = np.nonzero(solid[y + int(0.8 * h): y + h, x: x + w].any(axis=0))[0]        # a rest of the band beside it does not reach down
        x, w = x + int(full[0]), int(full[-1] - full[0]) + 1
        m = solid[y: y + h, x: x + w] > 0
        k = max(2, int(0.012 * W))
        sides = (m[:, :k].any(axis=1).mean(), m[:, -k:].any(axis=1).mean(), m[-k:].any(axis=0).mean())
        if min(sides) > 0.85 and m.mean() > 0.4:                  # closed on the three sides that show; inside stands the white number
            box = np.zeros(solid.shape, np.uint8)
            cv2.fillConvexPoly(box, cv2.convexHull(c[(c[:, 0, 0] >= x) & (c[:, 0, 0] < x + w)]), 1)
            band[: H // 4] |= box > 0
            band[: y + 2, x: x + w] |= np.cumsum(band[: y + 2, x: x + w], axis=0) > 0      # a tall number reaches up into the band
    return band


def _fill_holes_poly(bg: np.ndarray, hole: np.ndarray, deg: int = 4) -> np.ndarray:
    """Fill picture areas with a smooth 2-D polynomial surface fitted to the paper pixels.

    The polynomial also models the shape of the lamp cones (better than plain inpainting from the border).

    Robust least squares (iterative 3-sigma clipping) keeps leftover ink from bending the fitted surface.
    """
    h, w = hole.shape
    yy, xx = np.mgrid[0:h, 0:w]
    xn, yn = xx / w * 2 - 1, yy / h * 2 - 1
    terms = [xn ** i * yn ** j for i in range(deg + 1) for j in range(deg + 1 - i)]
    A = np.stack([t.ravel() for t in terms], 1)
    paper = hole.ravel() == 0
    if paper.sum() < len(terms) * 5:
        return cv2.inpaint(bg, hole, 7, cv2.INPAINT_TELEA)
    out = bg.astype(np.float32).copy()
    sel = np.nonzero(paper)[0]
    if len(sel) > 20000:
        sel = sel[:: len(sel) // 20000]
    for c in range(bg.shape[2]):
        v = out[..., c].ravel()
        keep = sel
        for _ in range(3):
            coef, *_ = np.linalg.lstsq(A[keep], v[keep], rcond=None)
            r = v[keep] - A[keep] @ coef
            s = 1.4826 * np.median(np.abs(r)) + 1e-3
            keep = keep[np.abs(r) < 3 * s]
        fit = (A @ coef).reshape(h, w)
        ch = out[..., c]
        # soft transition: distance to the hole
        dist = cv2.distanceTransform((hole > 0).astype(np.uint8), cv2.DIST_L2, 3)
        wgt = np.clip(dist / 4.0, 0, 1)
        ch[:] = ch * (1 - wgt) + fit * wgt
    return np.clip(out, 0, 255).astype(np.uint8)


def correct(img: np.ndarray, illum: np.ndarray, white: float = 245.0, keep_tone: bool = False) -> np.ndarray:
    """Image / illumination -> evenly lit paper. The colour cast of the paper is neutralised."""
    out = img.astype(np.float32) / illum
    if keep_tone:
        tone = np.median(illum.reshape(-1, 3), axis=0)
        tone = tone / tone.max()
        out = out * tone[None, None, :]
    out = out * white
    # denoise where there was strong shadow before (amplified noise)
    gain = (white / illum.mean(axis=2))
    strong = gain > 1.8
    if strong.any():
        den = cv2.bilateralFilter(np.clip(out, 0, 255).astype(np.uint8), 5, 25, 5).astype(np.float32)
        w = np.clip((gain - 1.8) / 1.5, 0, 1)[..., None]
        out = out * (1 - w) + den * w
    return np.clip(out, 0, 255).astype(np.uint8)


def glare_fraction(img: np.ndarray) -> float:
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return float((g >= 252).mean())


# ------------------------------------------------ Lamp profile (calibration, raw-image level)

def build_lamp_profile(frames: list[np.ndarray]) -> np.ndarray:
    """Build a smooth, normalised profile (small, 3 channels) from captures of a white sheet."""
    acc = None
    for f in frames:
        sm = cv2.resize(f, (288, 216), interpolation=cv2.INTER_AREA).astype(np.float32)
        acc = sm if acc is None else acc + sm
    prof = acc / len(frames)
    prof = cv2.GaussianBlur(prof, (0, 0), 6)
    prof = prof / np.percentile(prof.reshape(-1, 3), 99, axis=0)[None, None, :]
    return prof


def save_profile(path: Path, prof: np.ndarray, level: str):
    np.savez_compressed(path, profile=prof, level=level)


def load_profiles(cal_dir: Path) -> dict[str, np.ndarray]:
    out = {}
    for f in sorted(Path(cal_dir).glob("lamp_*.npz")):
        d = np.load(f)
        out[str(d["level"])] = d["profile"]
    return out


def match_profile(img: np.ndarray, profiles: dict[str, np.ndarray]) -> str | None:
    """Pick the profile whose brightness pattern best matches the capture (correlation)."""
    if not profiles:
        return None
    sm = cv2.resize(img, (288, 216), interpolation=cv2.INTER_AREA).astype(np.float32).mean(axis=2)
    sm = cv2.GaussianBlur(sm, (0, 0), 6)
    best, best_c = None, -2.0
    for lvl, p in profiles.items():
        c = np.corrcoef(sm.ravel(), p.mean(axis=2).ravel())[0, 1]
        if c > best_c:
            best, best_c = lvl, c
    return best


def apply_profile(img: np.ndarray, prof: np.ndarray) -> np.ndarray:
    H, W = img.shape[:2]
    p = cv2.resize(prof, (W, H), interpolation=cv2.INTER_CUBIC)
    return np.clip(img.astype(np.float32) / np.maximum(p, 0.05), 0, 255).astype(np.uint8)
