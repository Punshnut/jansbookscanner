"""Unaltered photo scans (setting `unaltered`): the finished page is the photograph of the page and nothing else. It is straightened, cropped, set on the page of the
book, and its exposure, contrast and sharpness are adjusted, each with one rule for the whole page. Nothing is taken out, filled in, evened out in places, coloured,
drawn or put together from several shots, neither by the program nor by what was edited by hand. What cannot be left out (black areas, a fold-out made of
several shots) is said in every file. A renderer of its own instead of switches in render.py: what is not written here cannot happen."""
from __future__ import annotations

import threading

import cv2
import numpy as np
from PIL import Image

from . import covershot

VERSION = 1                                                  # raise it when the pictures come out differently: they are made again
# what the setting puts in place of the other settings
FORCED = {"keep_original": True, "paper_clean": "off", "denoise": 0, "watermark": "off", "crop_to": "paper", "notes_in_pdf": False, "skip_empty_pages": False}
ALLOWED = ("bright", "contrast", "blackpt", "tilt", "corners", "picture")          # by hand, and still a photograph: exposure and position (picture: only how black and white is made)
JOINED = ("spine", "foldout", "flap")                        # made of several shots where one does not hold them


def apply_to(settings: dict) -> dict:
    if settings.get("unaltered"):
        settings.update(FORCED)
    return settings


def by_hand(overrides: dict | None, kinds) -> dict:
    """What was set by hand on a page, without what would change its content."""
    return {k: overrides[k] for k in kinds if k in ALLOWED and (overrides or {}).get(k)}


def geometry(overrides: dict) -> dict:
    """Second shots against reflections are left out, except where the page is put together from several shots anyway."""
    return {key: ov if (ov or {}).get("mode") in JOINED else {k: v for k, v in (ov or {}).items() if k != "glare_with"} for key, ov in overrides.items()}


def light_of(img: np.ndarray, spine: str | None = None) -> np.ndarray:
    """The light on a page as one smooth surface: how lamps shine, and nothing else. Unlike light.estimate_illumination it does not follow the paper closely, which
    would brighten large stains until they are gone. Towards the spine ("left", "right") the paper bends away from the lamp along its whole height: a profile
    across the page, the median of all rows, so that a stain in some of them does not count. The same factor for all three colours: a tint of the paper stays."""
    h, w = img.shape[:2]
    cell = cv2.cvtColor(cv2.resize(img, (480, 640), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    small = np.percentile(cell.reshape(160, 4, 120, 4).transpose(0, 2, 1, 3).reshape(160, 120, 16), 90, axis=2).astype(np.float32)      # the paper between the letters
    small = cv2.dilate(small, np.ones((5, 5), np.uint8))
    yy, xx = np.mgrid[-1:1:160j, -1:1:120j]
    A = np.stack([(xx ** i * yy ** j).ravel() for i in range(4) for j in range(4 - i)], 1)
    v = np.log(np.maximum(small, 8.0)).ravel()
    keep = v > np.log(0.6 * np.percentile(small, 90))
    for _ in range(8):                                        # what is darker than the light around it is print, stain or picture
        coef, *_ = np.linalg.lstsq(A[keep], v[keep], rcond=None)
        r = v - A @ coef
        new = (r > -0.03) & (r < 0.06)
        if new.sum() < 0.15 * v.size or (new == keep).all():
            break
        keep = new
    log = np.clip((A @ coef).reshape(160, 120), np.log(0.4 * np.percentile(small, 90)), np.log(255.0))
    if spine:
        bend = np.minimum(np.median(np.log(np.maximum(small, 8.0)) - log, axis=0), 0.0)
        near = np.arange(120) < 24
        near = near if spine == "left" else near[::-1]
        log += cv2.GaussianBlur(np.where(near, np.maximum(bend, np.log(0.5)), 0.0).astype(np.float32).reshape(1, -1), (0, 0), 1.0)
    return cv2.resize(np.exp(log).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)


def even_light(img: np.ndarray, keep_tone: bool, spine: str | None = None) -> np.ndarray:
    lit = np.clip(img.astype(np.float32) * (245.0 / np.maximum(light_of(img, spine), 8.0))[..., None], 0, 400)
    if not keep_tone:                                         # the white balance: one for the whole page
        paper = lit[lit.mean(axis=2) > 215]
        if len(paper):
            tone = np.median(paper[:: max(1, len(paper) // 50000)], axis=0)
            lit *= np.clip(tone.max() / np.maximum(tone, 1.0), 1.0, 1.35)
    return np.clip(lit, 0, 255).astype(np.uint8)


def _page(m, flat, pm, skew, settings: dict) -> list:
    """The counterpart of pipeline._faithful_page with this light."""
    from . import light as Lt
    _, imask, lst = Lt.estimate_illumination(flat)
    keep = bool(settings.get("keep_paper_tone", False))
    corr = even_light(flat, keep, {"L": "right", "R": "left"}.get(m.part))
    if keep:
        paper = np.median(corr[corr.mean(axis=2) > 200].reshape(-1, 3), axis=0) if (corr.mean(axis=2) > 200).any() else np.full(3, 245.0)
        lst["tone"] = [round(float(x), 4) for x in paper / paper.max()]
    lst.update({"faithful": True, "kept_back": False, "print_lost": 0.0, "core_without_hands": 0.0})
    return [m, flat, np.zeros(flat.shape[:2], np.uint8), imask, lst, corr, skew]


class _Light:
    """light.py for single sheets, with the light of this module."""
    def __getattr__(self, name):
        from . import light as Lt
        return getattr(Lt, name)

    def correct(self, img, illum, white=245.0, keep_tone=False):
        return even_light(img, keep_tone)


_one = threading.Lock()


def straighten(*args) -> list[dict]:
    """In the place of pipeline.process_capture: the same straightening, with the steps of the paper pages put in from here. They are exchanged for the
    duration of the call (it has a worker process to itself): writing the choice into process_capture would make the pages of every other book again."""
    from . import pipeline as P
    if covershot.is_cover(args[3], args[7]):
        return covershot.straighten(*args)
    mine = {"_faithful_page": _page, "Lt": _Light(), "wipe_ruler_sides": lambda img, *a, **k: (img, 0), "wipe_ruler_strips": lambda img, *a, **k: (img, 0)}
    with _one:
        theirs = {k: getattr(P, k) for k in mine}
        try:
            for k, v in mine.items():
                setattr(P, k, v)
            return P.process_capture(*args)
        finally:
            for k, v in theirs.items():
                setattr(P, k, v)


def render(flat_path: str, imask_path: str, canvas: tuple[int, int], pl: dict, out_base: str, black: float, keep_tone: bool, q: dict, tone_gain=None) -> dict:
    """The counterpart of render.render_page, with the same arguments and results."""
    from .render import binarize, tilt_flat, unsharp, warp_corners
    cv2.setNumThreads(2)
    page = cv2.imread(flat_path, cv2.IMREAD_COLOR)
    solid = np.zeros(page.shape[:2], np.uint8)
    for x0, y0, x1, y1 in pl.get("redact") or []:
        solid[max(0, int(y0 * page.shape[0])): int(np.ceil(y1 * page.shape[0])), max(0, int(x0 * page.shape[1])): int(np.ceil(x1 * page.shape[1]))] = 255
    paper = np.array([245, 245, 245], np.uint8)
    if keep_tone and (page.mean(axis=2) > 200).any():
        paper = np.median(page[page.mean(axis=2) > 200].reshape(-1, 3), axis=0).astype(np.uint8)
    page[solid > 0] = 0
    # exposure: one curve for the whole page
    curve = np.arange(256, dtype=np.float32)
    if not q.get("picture") and pl.get("anchor") != "fullbleed":
        gray = cv2.cvtColor(cv2.resize(page, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        seen = gray[cv2.resize(solid, gray.shape[1::-1], interpolation=cv2.INTER_NEAREST) == 0]
        low, high = min(float(black), float(np.percentile(seen, 0.2))) if seen.size else float(black), 245.0
        if seen.size and 228.0 <= float(np.percentile(seen, 90)) <= 252.0:
            high = float(np.percentile(seen, 90))
        curve = (curve - low) / max(1.0, high - low) * 240.0 + 12.0
    if pl.get("bright"):
        curve = 255.0 * (np.clip(curve, 0, 255) / 255.0) ** (1.6 ** (-float(pl["bright"]) / 2.0))
    if pl.get("blackpt") or pl.get("contrast"):
        bp, c = float(pl.get("blackpt") or 0), float(pl.get("contrast") or 0) * 0.35
        y = np.clip((curve - bp) / max(1.0, 255.0 - bp), 0, 1)
        curve = 255.0 * np.clip(0.5 + (y - 0.5) * (1 + c) if c > 0 else 0.5 + (y - 0.5) / (1 - c), 0, 1)
    lut = np.clip(curve, 0, 255).round().astype(np.uint8)
    if tone_gain:                                             # the tone of the light, the same for the whole page
        page = np.clip(page.astype(np.float32) * np.array(tone_gain, np.float32), 0, 255).astype(np.uint8)
    page, paper = cv2.LUT(page, lut), lut[paper]
    # position
    for step, value in ((warp_corners, pl.get("corners")), (tilt_flat, pl.get("tilt"))):
        if value:
            page, solid = step(page, value), step(cv2.merge([solid] * 3), value)[..., 0]
    solid[page.min(axis=2) > 60] = 0                          # (what turning brings in at the rim is no black area)
    cw, ch = canvas
    sc = float(pl["scale"])
    sy = float(pl.get("scale_y", sc))
    cap = lambda up, limit: max(1.0, min(up, (limit / max(1, cw * ch)) ** 0.5))  # noqa: E731
    out = {}

    def placed(img, up: float, fill, how):
        """The page at its place on the page of the book, in one step from the straightened picture: resampled once, not twice."""
        M = np.float32([[sc * up, 0, round(pl["dx"]) * up], [0, sy * up, round(pl["dy"]) * up]])
        return cv2.warpAffine(img, M, (int(round(cw * up)), int(round(ch * up))), flags=how, borderMode=cv2.BORDER_CONSTANT, borderValue=fill)

    if sc < 0.95:                                             # made smaller: averaged first, else fine lines break up
        page = cv2.resize(page, None, fx=sc, fy=sy, interpolation=cv2.INTER_AREA)
        solid = cv2.resize(solid, page.shape[1::-1], interpolation=cv2.INTER_NEAREST)
        sc = sy = 1.0
    up_c, up_b = cap(q["up_color"], 90e6), cap(q["up_bw"], 120e6)
    color = unsharp(placed(page, up_c, tuple(int(v) for v in paper), cv2.INTER_LANCZOS4), 1.0 * up_c, q["sharpen"] * (0.4 if q.get("picture") else 1.0))
    dark = placed(solid, up_c, 0, cv2.INTER_NEAREST) > 0
    color[dark] = 0
    gray = cv2.cvtColor(color, cv2.COLOR_BGR2GRAY)
    for name, img in (("color", color), ("gray", gray)):
        out[name] = f"{out_base}_{name}.jpg"
        cv2.imwrite(out[name], img, [cv2.IMWRITE_JPEG_QUALITY, q["jpeg"], cv2.IMWRITE_JPEG_OPTIMIZE, 1])
    # black and white: one threshold rule, no specks taken out; pictures become dots
    small = cv2.cvtColor(page, cv2.COLOR_BGR2GRAY)
    big = placed(small, up_b, int(paper.mean()), cv2.INTER_LANCZOS4)
    bw = binarize(cv2.GaussianBlur(big, (0, 0), 0.6 * up_b), q.get("bw_method", "adaptive"), int(0.12 * q["dpi_bw"]) | 1)
    bw = np.where(big < 100, 0, bw).astype(np.uint8)
    dots, mask = np.zeros(bw.shape, bool), cv2.imread(imask_path, cv2.IMREAD_GRAYSCALE)
    if pl.get("anchor") == "fullbleed" or q.get("picture"):
        dots[:] = True
    elif mask is not None and mask.any():
        dots |= placed(cv2.resize(mask, small.shape[1::-1], interpolation=cv2.INTER_NEAREST), up_b, 0, cv2.INTER_NEAREST) > 0
    H, W = bw.shape
    for x0, y0, x1, y1 in pl.get("picture") or []:
        dots[int(y0 * H): int(np.ceil(y1 * H)), int(x0 * W): int(np.ceil(x1 * W))] = True
    if dots.any():
        bw = np.where(dots, np.asarray(Image.fromarray(big).convert("1"), dtype=np.uint8) * 255, bw).astype(np.uint8)
    bw[placed(solid, up_b, 0, cv2.INTER_NEAREST) > 0] = 0
    out["bw"] = out_base + "_bw.png"
    Image.fromarray(bw).convert("1").save(out["bw"], optimize=True)
    out["thumb"] = out_base + "_thumb.jpg"
    cv2.imwrite(out["thumb"], cv2.resize(gray, (max(1, cw // 6), max(1, ch // 6)), interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 80])
    out["dpi_color"] = out["dpi_gray"] = q["dpi"] * up_c
    out["dpi_bw"] = q["dpi"] * up_b
    return out
