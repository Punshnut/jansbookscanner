"""Setting a word or a few words into the finished page picture, in the look of the book (the editor's Text tool, "Set into the picture").

Two ways, both aligned to the line the words stand in (baseline, height of the small letters, colour of the ink, gap between words):
- "glyphs": the letters are cut out of other words of the same page (single letters found by their ink blobs) and set together; a letter the
  page does not have comes from the closest-looking shipped font. The look is the one of the scan: the same ink, the same softness.
- "font": the text is set in the shipped font that looks closest (found by comparing the old word with each font) and sized to the line.
The old words are rubbed out to the paper first. Nothing here touches the raw picture; the zone is kept as a page override and shown in the report.
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FONTS = Path(__file__).resolve().parent.parent / "fonts"
CANDIDATES = ("LibertinusSerif-Regular.ttf", "LibertinusSerif-Italic.ttf", "LibertinusSerif-Bold.ttf",
              "LibertinusSans-Regular.ttf", "LibertinusSans-Italic.ttf", "LibertinusSans-Bold.ttf")


def ink_alpha(gray: np.ndarray, paper_lum: float) -> np.ndarray:
    """How much ink each pixel carries, 0..1 (its darkness against the paper)."""
    return np.clip((paper_lum - gray.astype(np.float32)) / max(1.0, paper_lum - 30.0), 0, 1)


def body_band(alpha: np.ndarray) -> tuple[int, int] | None:
    """(top, bottom) rows of the small letters: the rows that carry at least 45 % of the ink of the busiest row (ascenders and descenders are fewer)."""
    rows = (alpha > 0.35).sum(axis=1)
    if rows.size == 0 or rows.max() == 0:
        return None
    ys = np.where(rows >= 0.45 * rows.max())[0]
    return int(ys.min()), int(ys.max())


def _px(rect, W, H, pad=0):
    x0, y0, x1, y1 = rect
    return max(0, int(x0 * W) - pad), max(0, int(y0 * H) - pad), min(W, int(np.ceil(x1 * W)) + pad), min(H, int(np.ceil(y1 * H)) + pad)


def _overlap(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    area = max(1e-9, (b[2] - b[0]) * (b[3] - b[1]))
    return ix * iy / area


def line_metrics(img: np.ndarray, rect, words: list, paper_lum: float) -> dict:
    """Baseline, height of the small letters and gap between words, from the words on the same line as `rect` (the median of the nearest ones)."""
    H, W = img.shape[:2]
    cy = (rect[1] + rect[3]) / 2
    near = [w for w in words if w[2] < cy < w[4] and _overlap(rect, w[1:5]) < 0.5]
    near.sort(key=lambda w: abs((w[1] + w[3]) / 2 - (rect[0] + rect[2]) / 2))
    xh, base, gaps = [], [], []
    for w in near[:8]:
        x0, y0, x1, y1 = _px(w[1:5], W, H)
        if x1 - x0 < 3 or y1 - y0 < 3:
            continue
        band = body_band(ink_alpha(cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY), paper_lum))
        if band:
            xh.append(band[1] - band[0] + 1); base.append(y0 + band[1])
    line = sorted([w for w in words if w[2] < cy < w[4]], key=lambda w: w[1])
    for a, b in zip(line, line[1:]):
        g = (b[1] - a[3]) * W
        if 0 < g < 0.08 * W:
            gaps.append(g)
    return {"xh": float(np.median(xh)) if xh else None, "base": float(np.median(base)) if base else None, "gap": float(np.median(gaps)) if gaps else None}


def _font_glyphs(text: str, font_file: str, xh: float, scale: int = 4) -> tuple[np.ndarray, int]:
    """The text set in a font, sized so that its small letters are `xh` pixels high: (alpha 0..1, baseline row)."""
    probe = ImageFont.truetype(str(FONTS / font_file), 200)
    bx = probe.getbbox("x", anchor="ls")
    size = max(6.0, 200.0 * xh / max(1, bx[3] - bx[1]))
    f = ImageFont.truetype(str(FONTS / font_file), int(round(size * scale)))
    l, t, r, b = f.getbbox(text or " ", anchor="ls")
    pad = 4 * scale
    im = Image.new("L", (r - l + 2 * pad, b - t + 2 * pad), 0)
    ImageDraw.Draw(im).text((pad - l, pad - t), text, font=f, fill=255, anchor="ls")
    a = np.asarray(im, np.float32) / 255.0
    small = cv2.resize(a, (max(1, a.shape[1] // scale), max(1, a.shape[0] // scale)), interpolation=cv2.INTER_AREA)
    return small, int(round((pad - t) / scale))


def best_font(old_alpha: np.ndarray, old_text: str, xh: float) -> str:
    """The shipped font that fits the old word best (normalised correlation of the two ink pictures at the same size)."""
    if not old_text or old_alpha.size == 0:
        return CANDIDATES[0]
    best, score = CANDIDATES[0], -1.0
    ys, xs = np.where(old_alpha > 0.2)
    if xs.size == 0:
        return best
    crop = old_alpha[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    for ff in CANDIDATES:
        a, _ = _font_glyphs(old_text, ff, xh)
        yy, xx = np.where(a > 0.2)
        if xx.size == 0:
            continue
        a = a[yy.min():yy.max() + 1, xx.min():xx.max() + 1]
        a = cv2.resize(a, (crop.shape[1], crop.shape[0]), interpolation=cv2.INTER_AREA)
        u, v = a - a.mean(), crop - crop.mean()
        s = float((u * v).sum() / (np.sqrt((u * u).sum() * (v * v).sum()) + 1e-6))
        if s > score:
            best, score = ff, s
    return best


def harvest(img: np.ndarray, words: list, skip, paper_lum: float) -> tuple[dict, float | None]:
    """Single letters cut out of the words of the page: {letter: (alpha, rows above the baseline of its bottom, height of the small letters of its word)}
    and the median gap between two letters. A word gives its letters only when its ink blobs (after joining dots and accents) are as many as its letters."""
    H, W = img.shape[:2]
    found: dict[str, list] = {}
    gaps: list[float] = []
    for text, *rect in words:
        letters = [c for c in text if c.isalpha()]
        if len(letters) != len(text) or not 2 <= len(text) <= 16 or _overlap(skip, rect) > 0:
            continue
        x0, y0, x1, y1 = _px(rect, W, H, 1)
        if x1 - x0 < 6 or y1 - y0 < 6:
            continue
        al = ink_alpha(cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY), paper_lum)
        band = body_band(al)
        if not band:
            continue
        n, lab, st, _ = cv2.connectedComponentsWithStats((al > 0.35).astype(np.uint8), connectivity=8)
        comps = sorted([list(st[i][:4]) for i in range(1, n) if st[i][4] >= 4], key=lambda c: c[0])
        merged: list[list] = []
        for c in comps:                                   # a dot, an accent or the two halves of a broken letter stand over/in the same columns
            if merged:
                m = merged[-1]; ov = min(m[0] + m[2], c[0] + c[2]) - max(m[0], c[0])
                if ov > 0.4 * min(m[2], c[2]):
                    nx0, ny0 = min(m[0], c[0]), min(m[1], c[1]); nx1, ny1 = max(m[0] + m[2], c[0] + c[2]), max(m[1] + m[3], c[1] + c[3])
                    merged[-1] = [nx0, ny0, nx1 - nx0, ny1 - ny0]
                    continue
            merged.append(c)
        if len(merged) != len(letters):
            continue
        xh = band[1] - band[0] + 1
        for ch, (cx, cy, cw, chh) in zip(text, merged):
            found.setdefault(ch, []).append((al[max(0, cy - 1):cy + chh + 1, max(0, cx - 1):cx + cw + 1].copy(), band[1] - (cy + chh - 1), xh))
        gaps += [merged[i + 1][0] - (merged[i][0] + merged[i][2]) for i in range(len(merged) - 1)]
    best = {}
    for ch, lst in found.items():                         # of several, the one of median height (neither a smudge nor a broken one)
        hs = sorted(a.shape[0] / max(1, xh) for a, _, xh in lst)
        mid = hs[len(hs) // 2]
        best[ch] = min(lst, key=lambda e: abs(e[0].shape[0] / max(1, e[2]) - mid))
    return best, (float(np.median(gaps)) if gaps else None)


def set_text(text: str, mode: str, xh: float, gap: float | None, word_gap: float | None, glyphs: dict, font_file: str) -> tuple[np.ndarray, int]:
    """The new text as an ink picture 0..1 and the row of its baseline."""
    if mode != "glyphs" or not glyphs:
        return _font_glyphs(text, font_file, xh)
    parts, asc, desc = [], 0, 0
    sp = word_gap or 0.9 * xh
    g = max(0.0, (gap if gap is not None else 0.12 * xh + 2.0) - 2.0)          # the cut-outs carry a pixel of margin on both sides
    for ch in text:
        if ch == " ":
            parts.append((None, sp)); continue
        if ch in glyphs:
            a, up, gxh = glyphs[ch]
            k = xh / max(1.0, gxh)
            a2 = cv2.resize(a, (max(1, int(round(a.shape[1] * k))), max(1, int(round(a.shape[0] * k)))), interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
            above = int(round(up * k)); parts.append((a2, above, g * k))
        else:
            a2, base = _font_glyphs(ch, font_file, xh)
            yy, xx = np.where(a2 > 0.05)
            if xx.size == 0:
                parts.append((None, 0.5 * xh)); continue
            a2 = a2[:, xx.min():xx.max() + 1]
            parts.append((a2, 0 - 0, g)); parts[-1] = (a2, ("font", base), g)
    # vertical extent
    tops, bots = [], []
    for p in parts:
        if p[0] is None:
            continue
        a, above, _ = p
        if isinstance(above, tuple):                        # a font letter: its own baseline row
            tops.append(above[1]); bots.append(a.shape[0] - above[1])
        else:                                               # a cut-out letter: its bottom sits `above` rows over the baseline
            tops.append(a.shape[0] + above); bots.append(-above if above < 0 else 0)
    asc, desc = int(max(tops, default=int(xh))) + 2, int(max(bots, default=0)) + 2
    width = int(sum((p[1] if p[0] is None else p[0].shape[1] + p[2]) for p in parts)) + 4
    out = np.zeros((asc + desc, max(4, width)), np.float32)
    x = 2.0
    for p in parts:
        if p[0] is None:
            x += p[1]; continue
        a, above, adv = p
        base = asc
        top = base - above[1] if isinstance(above, tuple) else base - above - a.shape[0]
        top = max(0, top); xi = int(round(x))
        h = min(a.shape[0], out.shape[0] - top); w = min(a.shape[1], out.shape[1] - xi)
        if h > 0 and w > 0:
            out[top:top + h, xi:xi + w] = np.maximum(out[top:top + h, xi:xi + w], a[:h, :w])
        x += a.shape[1] + adv
    return out, asc


def apply(img: np.ndarray, zones: list, words: list, paper: np.ndarray) -> None:
    """Sets every zone into `img` (in place). `words`: [text, x0, y0, x1, y1] of the page's recognised words as shares of the picture."""
    H, W = img.shape[:2]
    paper_lum = float(np.mean(paper))
    for z in zones:
        rect = z["rect"]; text = str(z.get("text", ""))
        x0, y0, x1, y1 = _px(rect, W, H, 1)
        if x1 - x0 < 4 or y1 - y0 < 4:
            continue
        orig = img[y0:y1, x0:x1].copy()
        al0 = ink_alpha(cv2.cvtColor(orig, cv2.COLOR_BGR2GRAY), paper_lum)
        ink = np.median(orig[al0 > 0.8].reshape(-1, 3), axis=0) if (al0 > 0.8).sum() > 3 else np.array([40, 40, 40])
        lm = line_metrics(img, rect, words, paper_lum)
        band = body_band(al0)
        xh = lm["xh"] or ((band[1] - band[0] + 1) if band else 0.5 * (y1 - y0))
        base_row = lm["base"] if lm["base"] is not None else (y0 + band[1] if band else y1 - 0.25 * (y1 - y0))
        old_text = max(((w[0], _overlap(rect, w[1:5])) for w in words), key=lambda t: t[1], default=("", 0))[0]
        font_file = z.get("font") if z.get("font") in CANDIDATES else best_font(al0, old_text, xh)
        glyphs, gap = harvest(img, words, rect, paper_lum) if z.get("mode") == "glyphs" else ({}, None)
        new, asc = set_text(text, z.get("mode", "font"), xh, gap, lm["gap"], glyphs, font_file)
        # it must not run into the next word on the line: a little narrower when it would (down to 85 %)
        right = [w[1] * W for w in words if w[1] * W > x1 and w[2] < (rect[1] + rect[3]) / 2 < w[4]]
        room = (min(right) - x0 - 0.3 * xh) if right else None
        if room and new.shape[1] > room > 8:
            k = max(0.85, room / new.shape[1])
            new = cv2.resize(new, (max(1, int(new.shape[1] * k)), new.shape[0]), interpolation=cv2.INTER_AREA)
        # rub out the old words: plain paper (the ring around the zone gives the local paper)
        ring = np.concatenate([img[max(0, y0 - 3):y0, x0:x1].reshape(-1, 3), img[y1:min(H, y1 + 3), x0:x1].reshape(-1, 3)]) if y1 + 1 < H and y0 > 3 else np.array([paper])
        local = np.median(ring, axis=0) if ring.size else paper
        img[y0:y1, x0:x1] = local.astype(np.uint8)
        # set the new ones: left edge of the zone, baseline of the line
        ty = int(round(base_row)) - asc; tx = x0
        ya, yb = max(0, ty), min(H, ty + new.shape[0]); xa, xb = max(0, tx), min(W, tx + new.shape[1])
        if yb > ya and xb > xa:
            a = np.clip(new[ya - ty:yb - ty, xa - tx:xb - tx][..., None] ** 0.85, 0, 1)        # a little firmer: the page is sharpened after this and the neighbours get that too
            reg = img[ya:yb, xa:xb].astype(np.float32)
            img[ya:yb, xa:xb] = np.clip(reg * (1 - a) + ink.astype(np.float32) * a, 0, 255).astype(np.uint8)
