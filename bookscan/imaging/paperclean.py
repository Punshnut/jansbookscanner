"""Paper refinement: stains, tints, shading and the light halos around letters are smoothed, the print and the grain of the paper stay.

The way a photographer retouches a skin: split the picture into the slowly changing veil (light, tint, stains, shadows) and the fine texture (fibres, grain). Only the veil is
evened out, the texture is laid back on, and everything that is print is left alone. Concept, measures and the reasons for every number: internal/papier-veredelung.md.

    scan = veil(x, y) * paper-and-print(x, y)

The veil is estimated from the paper far from any print (normalised convolution on a reduced picture); a pixel next to a letter that is only a faint edge response of the
sharpening (a light halo, a faint dark ring) becomes paper; a pixel that is print keeps its own value. Pictures and coloured marks (stamps, pencil) are protected.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

# strength per level: the share of the coarse veil (shading, tint) and of the mid band (stains) that is evened out, the weight of the fine texture that is laid back on
LEVELS: dict[str, dict] = {
    "off": {},
    "light": {"coarse": 0.5, "mid": 0.0, "tex": 1.0},
    "normal": {"coarse": 0.7, "mid": 0.5, "tex": 1.0},
    "strong": {"coarse": 0.9, "mid": 0.8, "tex": 1.0},
}
WORK = 900             # the veil is worked out on a picture of about this width
A_NEAR = (0.02, 0.06)  # share of print below which a pixel is paper and from which it is print, directly beside strong print (the faint edges and hairlines of letters belong to them)
A_FAR = (0.08, 0.24)   # the same farther away from print: a faint response there is a halo or a ring of the sharpening, not a letter
CORE = 0.4             # share of print from which a pixel is a core of print
VEIL = (10.0, 22.0)    # grey levels of deviation up to which something is a veil (full correction) and from which it is design (none)
MAX_SHIFT = 30.0       # the veil is never moved by more than this many grey levels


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


def prepare(col: np.ndarray, imgmask: np.ndarray | None, level: str, target: tuple[float, float, float] | None = None) -> Field | None:
    """The veil of a page picture (BGR uint8): None if the level is off or there is too little paper to see. `target`: the paper colour the veil is led to (book-wide);
    without it the light end of the page (its 95th percentile) is the target."""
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
        prot |= (cv2.resize(imgmask, (w, h), interpolation=cv2.INTER_NEAREST) > 0).astype(np.uint8)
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
    band = mid - coarse                                                    # stains, rims, finger marks
    t = np.array(target if target is not None else [np.percentile(coarse[..., c], 95) for c in range(3)], np.float32)
    # what is far from the paper tone or steps sharply is the design of the page (a tinted box, a band of colour), not a stain or a shadow: the less a deviation looks
    # like a veil (a few per cent), the less it is touched
    shift = -cfg["coarse"] * (coarse - t) * _veil_like(coarse - t) - cfg["mid"] * band * _veil_like(band)
    shift = np.clip(shift, -MAX_SHIFT, MAX_SHIFT)
    gi = float(np.percentile(g[ink > 0], 3)) if (ink > 0).any() else 0.0
    return Field(mid=mid, new=mid + shift, ink_level=gi, size=(H, W), protect=prot * 255)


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
        a0 = A_FAR[0] + (A_NEAR[0] - A_FAR[0]) * nf
        a1 = A_FAR[1] + (A_NEAR[1] - A_FAR[1]) * nf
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
