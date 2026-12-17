"""Final rendering: place a page on its canvas and produce the three variants (color, gray, bw)."""
from __future__ import annotations

import cv2
import numpy as np
from PIL import Image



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
    if solid.any():                             # the loose pieces beside such a bar belong to the same rest
        near = cv2.dilate(solid[blab].astype(np.uint8), np.ones((int(0.02 * H) | 1, int(0.12 * W) | 1), np.uint8)) > 0
        solid[np.unique(blab[near & (inside & band > 0)])] = True
        solid[0] = False
    n, lab, st, _ = cv2.connectedComponentsWithStats(cv2.dilate(dark, np.ones((3, 3), np.uint8)), connectivity=8)
    w, h, area = st[:, cv2.CC_STAT_WIDTH], st[:, cv2.CC_STAT_HEIGHT], st[:, cv2.CC_STAT_AREA]
    junk = (h > 0.05 * H) | (w > 0.12 * W) | ((area > 0.0006 * H * W) & (area > 0.45 * w * h))
    junk[0] = False
    if not junk.any() and not solid.any():
        return flat
    mask = cv2.dilate(junk[lab].astype(np.uint8), np.ones((9, 9), np.uint8))
    mask[max(0, y0 - pad_y): y1 + pad_y, max(0, x0 - pad_x): x1 + pad_x] = 0
    tone = np.median(flat[g > 0.9 * paper].reshape(-1, 3), axis=0) if (g > 0.9 * paper).any() else (245, 245, 245)
    out = flat.copy()
    out[(mask > 0) | (cv2.dilate(solid[blab].astype(np.uint8), np.ones((9, 9), np.uint8)) > 0)] = tone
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
    sc = pl["scale"]
    if abs(sc - 1.0) > 1e-3:
        flat = cv2.resize(flat, (int(round(flat.shape[1] * sc)), int(round(flat.shape[0] * sc))), interpolation=cv2.INTER_AREA if sc < 1 else cv2.INTER_CUBIC)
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
        im = cv2.resize(im, (int(round(im.shape[1] * 4 * sc)), int(round(im.shape[0] * 4 * sc))), interpolation=cv2.INTER_NEAREST)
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
    return enhance_and_save(canvas_img, mcan, out_base, black, q)


def unsharp(img: np.ndarray, sigma: float, amount: float, thresh: float = 2.0) -> np.ndarray:
    """Unsharp mask with a threshold (noise is not amplified)."""
    f = img.astype(np.float32)
    bl = cv2.GaussianBlur(f, (0, 0), sigma)
    d = f - bl
    d = np.where(np.abs(d) > thresh, d, 0)
    return np.clip(f + amount * d, 0, 255).astype(np.uint8)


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
    f = den.astype(np.float32)
    if not q.get("picture"):                        # covers, maps, posters keep their own tones
        f = np.clip((f - black) / (245.0 - black), 0, 1.1) * 240.0 + 12.0
    # picture areas: a little more colour
    if imgmask.any():
        hsv = cv2.cvtColor(np.clip(f, 0, 255).astype(np.uint8), cv2.COLOR_BGR2HSV).astype(np.float32)
        mm = cv2.GaussianBlur((imgmask > 0).astype(np.float32), (0, 0), 4)
        hsv[..., 1] = np.clip(hsv[..., 1] * (1 + 0.12 * mm), 0, 255)
        f = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR).astype(np.float32)
    col = np.clip(f, 0, 255).astype(np.uint8)
    W2, H2 = int(round(cw * up_c)), int(round(ch * up_c))
    col_up = cv2.resize(col, (W2, H2), interpolation=cv2.INTER_LANCZOS4) if up_c != 1 else col
    col_up = unsharp(col_up, 1.0 * up_c, q["sharpen"] * (0.4 if q.get("picture") else 1.0))
    p_color = out_base + "_color.jpg"
    cv2.imwrite(p_color, col_up, [cv2.IMWRITE_JPEG_QUALITY, q["jpeg"], cv2.IMWRITE_JPEG_OPTIMIZE, 1])
    out["color"] = p_color
    # grayscale
    g = cv2.cvtColor(col, cv2.COLOR_BGR2GRAY).astype(np.float32)
    g = 255.0 * (np.clip(g, 0, 255) / 255.0) ** 1.08
    g8 = g.astype(np.uint8)
    g_up = cv2.resize(g8, (W2, H2), interpolation=cv2.INTER_LANCZOS4) if up_c != 1 else g8
    g_up = unsharp(g_up, 1.0 * up_c, q["sharpen"] * 1.3)
    p_gray = out_base + "_gray.jpg"
    cv2.imwrite(p_gray, g_up, [cv2.IMWRITE_JPEG_QUALITY, q["jpeg"], cv2.IMWRITE_JPEG_OPTIMIZE, 1])
    out["gray"] = p_gray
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
    Image.fromarray(bw).convert("1").save(p_bw, optimize=True)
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
            **({"bw_method": s["bw_method"]} if s.get("bw_method", "adaptive") != "adaptive" else {})}
