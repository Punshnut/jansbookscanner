"""Per-page cleanup: outer edge, stray fragments, page-mode detection, clamp removal, crops for special pages."""
from __future__ import annotations

import cv2
import numpy as np

from .layout import measure_page  # noqa: F401  (re-exported for callers)


def clean_outer_edge(img: np.ndarray, meas: dict, part: str) -> np.ndarray:
    """Clean the outer edge: page edge of the book block (grey stripes), table remnants, edge shadow beyond the text box.

    Only if the page has text and no picture reaches the border. The area starts well beyond the text
    (75 % of the way between text and page edge), i.e. where normally only blank paper is.
    """
    tb = meas.get("text_box")
    if not tb or meas.get("ptype") not in ("text", "chapter", "mixed") or meas.get("image_frac", 0) > 0.2:
        return img
    H, W = img.shape[:2]
    if part == "R":
        edge = tb[2] + 0.30 * (W - tb[2])
        ramp = np.clip((np.arange(W) - edge) / max(8.0, 0.06 * W), 0, 1)
    elif part == "L":
        edge = tb[0] - 0.30 * tb[0]
        ramp = np.clip((edge - np.arange(W)) / max(8.0, 0.06 * W), 0, 1)
    else:
        return img
    if ramp.max() <= 0:
        return img
    w = (ramp * ramp * (3 - 2 * ramp))[None, :, None].astype(np.float32)
    paper = np.array([245.0, 245.0, 245.0], np.float32)
    # only blend bright/smooth pixels so that nothing dark (print, picture) vanishes
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    keep_dark = (g < 90)[..., None]
    out = img.astype(np.float32) * (1 - w) + paper * w
    return np.where(keep_dark & (w < 0.999), img, out).astype(np.uint8)


def edge_ink(flat: np.ndarray, strip: float = 0.015) -> dict:
    """Share of non-white pixels in the four border strips (full-bleed detection) and at the gutter edge."""
    g = cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY)
    H, W = g.shape
    sw, sh = max(3, int(W * strip)), max(3, int(H * strip))
    m = g < 215
    r0, r1, c0, c1 = int(H * 0.15), int(H * 0.85), int(W * 0.15), int(W * 0.85)
    return {"left": float(m[r0:r1, :sw].mean()), "right": float(m[r0:r1, W - sw:].mean()),
            "top": float(m[:sh, c0:c1].mean()), "bottom": float(m[H - sh:, c0:c1].mean())}


def detect_mode(meas: dict, ei: dict, part: str, colorful: bool = False) -> tuple[str, str]:
    """Automatic classification: normal | fullbleed (full page/poster) | spread (picture across the gutter)."""
    sides = sum(1 for v in ei.values() if v > 0.55)
    gut = ei["right"] if part == "L" else ei["left"] if part == "R" else 0.0
    if colorful:
        meas["ptype"] = "image"
        meas["image_frac"] = max(meas.get("image_frac", 0), 0.9)
        if part in ("L", "R") and gut > 0.6:
            return "spread?", "coloured page runs up to the gutter"
        return "fullbleed", "colour-printed full-bleed page"
    if meas["ptype"] == "image" and meas["image_frac"] > 0.55 and sides >= 2:
        return "fullbleed", "picture reaches the borders"
    if sides >= 3 and meas["ptype"] != "text":
        return "fullbleed", "content reaches several borders"
    if part in ("L", "R") and gut > 0.6 and meas["ptype"] in ("image", "mixed"):
        return "spread?", "picture runs up to the gutter"
    return "normal", ""


def clean_fragments(img: np.ndarray, meas: dict) -> tuple[np.ndarray, dict]:
    """Double check of the finished page: remove dark fragments outside text, header/footer, folio and pictures.

    Protected (with tolerance): text box, running head, folio, picture areas. Any other dark spot is a remnant
    of objects, shadows or the book edge. Small remnants are removed, large ones are only reported.
    Returns (image, {"removed": n, "removed_area": share, "left": n, "left_area": share, "boxes": [...]})
    """
    H, W = img.shape[:2]
    info = {"removed": 0, "removed_area": 0.0, "left": 0, "left_area": 0.0, "boxes": []}
    tb = meas.get("text_box")
    if meas.get("ptype") in ("image", "blank") or meas.get("mode") in ("fullbleed", "spread") or not tb:
        return img, info
    f = 2
    g = cv2.cvtColor(cv2.resize(img, (W // f, H // f), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    h, w = g.shape
    prot = np.zeros((h, w), np.uint8)
    mx, my = int(0.03 * w), int(0.02 * h)

    def add(box, px=mx, py=my):
        x0, y0, x1, y1 = [int(v / f) for v in box]
        prot[max(0, y0 - py): min(h, y1 + py), max(0, x0 - px): min(w, x1 + px)] = 1

    add(tb, int(0.05 * w), int(0.03 * h))
    # running-head/folio bands at top and bottom, as wide as the text box (even if not detected individually)
    x0b, x1b = max(0, int(tb[0] / f - 0.05 * w)), min(w, int(tb[2] / f + 0.05 * w))
    prot[int(0.03 * h): int(0.12 * h), x0b:x1b] = 1
    prot[int(0.88 * h): int(0.97 * h), x0b:x1b] = 1
    for key in ("header", "folio"):
        if meas.get(key):
            add(meas[key], int(0.06 * w), int(0.015 * h))
    for b in meas.get("image_boxes") or []:
        add(b, mx, my)
    dark = (g < 150).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(dark, connectivity=8)
    rm = np.zeros((h, w), np.uint8)
    # print hangs together along the line: whatever touches the protected text across a letter or word gap is print
    _, words = cv2.connectedComponents(cv2.dilate(dark, np.ones((1, max(3, int(0.022 * w)) | 1), np.uint8)))
    printed = set(np.unique(words[(prot > 0) & (dark > 0)])) - {0}
    for i in range(1, n):
        x, y, bw, bh, a = st[i]
        if bh < 0.025 * h and bw < 0.08 * w and words[lab == i][0] in printed:
            continue
        if a < 14:
            continue
        sub = prot[y:y + bh, x:x + bw]
        inside = float(sub.mean())
        if inside > 0.5:
            continue
        frac = a / (h * w)
        box = [int(x * f), int(y * f), int((x + bw) * f), int((y + bh) * f)]
        if frac < 0.012:
            rm[lab == i] = 1
            info["removed"] += 1
            info["removed_area"] += frac
        else:
            info["left"] += 1
            info["left_area"] += frac
            info["boxes"].append(box)
    if info["removed"]:
        m = cv2.dilate(rm, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
        m = cv2.resize(m, (W, H), interpolation=cv2.INTER_NEAREST)
        out = cv2.inpaint(img, m, 5, cv2.INPAINT_TELEA) if m.mean() < 0.004 else np.where(m[..., None] > 0, 245, img).astype(np.uint8)
        # soft edge so that no contours remain visible
        soft = cv2.GaussianBlur(m.astype(np.float32), (0, 0), 2.0)[..., None]
        out = (img * (1 - soft) + out * soft).astype(np.uint8)
        return out, info
    return img, info


def intruding_only(obj: np.ndarray, reach: float = 0.015, small: float = 0.004) -> np.ndarray:
    """Weights, clamps and fingers reach into a page from outside. Anything surrounded by paper on all sides is part
    of the page (a picture, a drawing, a frame) and must never be painted over. Only tiny specks near the edge stay."""
    if obj is None or not obj.any():
        return obj
    H, W = obj.shape[:2]
    m = max(2, int(W * reach))
    n, lab, st, _ = cv2.connectedComponentsWithStats((obj > 0).astype(np.uint8), 8)
    out = np.zeros_like(obj)
    for i in range(1, n):
        x, y, w, h, a = st[i]
        outside = x <= m or y <= m or x + w >= W - m or y + h >= H - m
        speck = a < small * H * W and (x < 0.08 * W or x + w > 0.92 * W or y < 0.06 * H or y + h > 0.94 * H)
        if outside or speck:
            out[lab == i] = obj[lab == i]
    return out


MOST_AN_OBJECT_COVERS = 0.12     # of the page inside its margins; weights and clamps are far smaller


def limit_removal(obj: np.ndarray) -> tuple[np.ndarray, bool]:
    """Safety net: if "objects" cover a large part of the page, the detector has swallowed content (a hand merged
    with a picture, a dark photo). Then only the outer border zone may be painted; the rest stays as photographed.
    Returns (mask, True if the net was needed)."""
    if obj is None or not obj.any():
        return obj, False
    H, W = obj.shape[:2]
    bx, by = int(W * 0.08), int(H * 0.08)
    if float((obj[by: H - by, bx: W - bx] > 0).mean()) <= MOST_AN_OBJECT_COVERS:
        return obj, False
    out = obj.copy()
    out[by: H - by, bx: W - bx] = 0
    return out, True


def prune_interior(obj: np.ndarray, inset: float = 0.12) -> tuple[np.ndarray, int]:
    """Weights/clamps/fingers sit at the edge, never in the middle of text or a picture: candidates lying completely in
    the interior (distance to the page edge > inset) are very probably picture content and are not masked."""
    if obj is None or not obj.any():
        return obj, 0
    H, W = obj.shape[:2]
    n, lab, st, _ = cv2.connectedComponentsWithStats((obj > 0).astype(np.uint8), 8)
    out = obj.copy()
    dropped = 0
    mx, my = W * inset, H * inset
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if x > mx and y > my and x + w < W - mx and y + h < H - my:
            out[lab == i] = 0
            dropped += 1
    return out, dropped


def trim_paper_strip(flat: np.ndarray, side: str, max_frac: float = 0.10) -> np.ndarray:
    """Remove a strip of blank neighbour-page paper (low chroma, bright) at the gutter side of a coloured page."""
    H, W = flat.shape[:2]
    sm = cv2.resize(flat, None, fx=0.2, fy=0.2, interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(sm, cv2.COLOR_BGR2LAB).astype(np.float32)
    colored = (np.hypot(lab[..., 1] - 128, lab[..., 2] - 128) > 18).mean(axis=0)
    w = colored.shape[0]
    lim = int(w * max_frac)
    cols = colored[::-1] if side == "right" else colored
    n = 0
    while n < lim and cols[n] < 0.04:
        n += 1
    if n < 2:
        return flat
    cut = int((n + 1) / 0.2)
    return flat[:, :W - cut] if side == "right" else flat[:, cut:]


CROP_GENEROUS = 0.015       # share of the page that stays beyond the detected page area


def crop_to_pagemask(flat: np.ndarray, pm: np.ndarray, max_cut: float = 0.15) -> tuple[np.ndarray, np.ndarray]:
    """Full-bleed/map: cut off table/mat at the border - only rows/columns that are mostly page area, limited."""
    H, W = flat.shape[:2]
    if pm is None or pm.shape[:2] != (H, W) or not pm.any():
        return flat, pm
    cols = (pm > 0).mean(axis=0) > 0.6
    rows = (pm > 0).mean(axis=1) > 0.6
    if not cols.any() or not rows.any():
        return flat, pm
    x0, x1 = np.where(cols)[0][[0, -1]]
    y0, y1 = np.where(rows)[0][[0, -1]]
    x0, x1 = min(x0, int(W * max_cut)), max(x1, int(W * (1 - max_cut)))
    y0, y1 = min(y0, int(H * max_cut)), max(y1, int(H * (1 - max_cut)))
    gx, gy = int(W * CROP_GENEROUS), int(H * CROP_GENEROUS)      # a little of the margin stays: nothing of a map is cut off
    x0, x1, y0, y1 = max(0, x0 - gx), min(W - 1, x1 + gx), max(0, y0 - gy), min(H - 1, y1 + gy)
    return flat[y0:y1 + 1, x0:x1 + 1], pm[y0:y1 + 1, x0:x1 + 1]


def remove_edge_clamps(flat: np.ndarray) -> tuple[np.ndarray, int]:
    """Clamps/weights at the border of a coloured page: strongly red or almost black blobs touching the image border."""
    H, W = flat.shape[:2]
    f = 4
    sm = cv2.resize(flat, (W // f, H // f), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(sm, cv2.COLOR_BGR2HSV)
    h, s_, v = hsv[..., 0].astype(int), hsv[..., 1].astype(int), hsv[..., 2].astype(int)
    red = ((h < 8) | (h > 172)) & (s_ > 150) & (v > 90)
    dark = v < 55
    cand = (red | dark).astype(np.uint8)
    cand = cv2.morphologyEx(cand, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(cand, 8)
    hh, ww = cand.shape
    zone = np.zeros_like(cand)
    kill = np.zeros_like(cand)
    cnt = 0
    for i in range(1, n):
        x, y, w, hgt, a = st[i]
        if a > 0.12 * hh * ww:
            continue
        near = x < 0.04 * ww or y < 0.04 * hh or x + w > 0.96 * ww or y + hgt > 0.96 * hh
        fill = a / max(1, w * hgt)
        touching = x <= 1 or y <= 1 or x + w >= ww - 1 or y + hgt >= hh - 1
        # the visible rest of a clamp that is mostly outside the picture: small, compact, red, on the border
        rest = touching and fill >= 0.6 and a >= 0.0008 * hh * ww and float(red[lab == i].mean()) >= 0.5
        if a < 0.002 * hh * ww and not rest:
            continue
        if not near or (fill < 0.35):
            continue
        kill[lab == i] = 1
        cnt += 1
    if not cnt:
        return flat, 0
    kill = cv2.dilate(kill, np.ones((11, 11), np.uint8))             # the glow around a clamp goes too
    filled = cv2.inpaint(sm, kill * 255, 9, cv2.INPAINT_TELEA)        # on the small copy: smooth, no light smudge
    up = cv2.resize(filled, (W, H), interpolation=cv2.INTER_CUBIC)
    km = cv2.resize(kill, (W, H), interpolation=cv2.INTER_NEAREST) > 0
    out = flat.copy()
    out[km] = up[km]
    return out, cnt


def fill_empty_corners(img: np.ndarray) -> np.ndarray:
    """Stitching leaves black wedges at the border where the frames do not overlap: fill them from their surroundings."""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    hole = (g <= 8).astype(np.uint8)
    if hole.mean() < 1e-4:
        return img
    hole = cv2.dilate(cv2.morphologyEx(hole, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8)), np.ones((9, 9), np.uint8))
    f = 4
    sm = cv2.resize(img, None, fx=1 / f, fy=1 / f, interpolation=cv2.INTER_AREA)
    hm = cv2.resize(hole, (sm.shape[1], sm.shape[0]), interpolation=cv2.INTER_NEAREST)
    filled = cv2.inpaint(sm, hm * 255, 7, cv2.INPAINT_TELEA)
    up = cv2.resize(filled, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_LINEAR)
    out = img.copy()
    out[hole > 0] = up[hole > 0]
    return out


def band_cover(obj: np.ndarray, band: float = 0.09, window: float = 0.2) -> float:
    """How much of the header or footer strip an object mask covers (best stretch, 0..1): the place of the page number."""
    H, W = obj.shape[:2]
    best = 0.0
    for strip in (obj[: int(H * band)], obj[H - int(H * band):]):
        if strip.size == 0:
            continue
        cols = (strip > 0).mean(axis=0)
        w = max(1, int(W * window))
        if len(cols) >= w:
            best = max(best, float(np.convolve(cols, np.ones(w) / w, "valid").max()))
    return best
