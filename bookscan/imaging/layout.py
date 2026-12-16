"""Page measurement (type text box, header, folio) and the book-wide target layout."""
from __future__ import annotations

import cv2
import numpy as np

from ..core.project import Page


def measure_page(flat: np.ndarray) -> dict:
    """Text box, header/footer, folio area and page type of a flat, corrected page.

    Page analysis on a half-size grayscale copy: connected components are split into glyph sized ink and large blobs
    (pictures), which drives text box, folio and page type.
    """
    H, W = flat.shape[:2]
    f = 2
    g = cv2.cvtColor(cv2.resize(flat, (W // f, H // f), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    h, w = g.shape
    # ignore the border (cut edges, residual shadow)
    mx, my = int(w * 0.025), int(h * 0.02)
    bw = (g < 150).astype(np.uint8) * 255
    bw[:my] = 0
    bw[-my:] = 0
    bw[:, :mx] = 0
    bw[:, -mx:] = 0
    n, lab, st, _ = cv2.connectedComponentsWithStats(bw, connectivity=8)
    area = st[:, cv2.CC_STAT_AREA]
    hh, ww = st[:, cv2.CC_STAT_HEIGHT], st[:, cv2.CC_STAT_WIDTH]
    big = (hh > h * 0.05) | (ww > w * 0.3) | (area > h * w * 0.003)
    big[0] = False
    small = (area >= 6) & (hh >= 3) & ~big
    small[0] = False
    ink = float(area[small].sum() / (h * w))
    img_frac = float(area[big].sum() / (h * w))
    # picture areas as boxes (for a rough area estimate)
    img_box_area = 0.0
    for i in np.nonzero(big)[0]:
        img_box_area += ww[i] * hh[i]
    img_frac = max(img_frac, float(img_box_area / (h * w)) * 0.8)
    text = np.isin(lab, np.nonzero(small)[0]).astype(np.uint8)
    rows = text.sum(axis=1)
    rows_on = rows > max(2, 0.004 * w)
    res = {"W": W, "H": H, "ink": ink, "image_frac": img_frac, "text_box": None, "folio": None,
           "header": None, "pitch": None, "ptype": "blank",
           "image_boxes": [[int(st[i, 0] * f), int(st[i, 1] * f), int((st[i, 0] + st[i, 2]) * f), int((st[i, 1] + st[i, 3]) * f)]
                           for i in np.nonzero(big)[0] if area[i] > 0.0004 * h * w][:40]}
    if rows_on.sum() < 3 or ink < 0.0015:
        res["ptype"] = "image" if img_frac > 0.2 else "blank"
        if img_frac > 0.05:
            ys, xs = np.nonzero(np.isin(lab, np.nonzero(big)[0]))
            res["image_box"] = [int(xs.min() * f), int(ys.min() * f), int(xs.max() * f), int(ys.max() * f)]
        return res
    # line segments
    segs, start = [], None
    for y, on in enumerate(rows_on):
        if on and start is None:
            start = y
        elif not on and start is not None:
            segs.append([start, y])
            start = None
    if start is not None:
        segs.append([start, len(rows_on)])
    # discard disturbances (single dots, dirt): too flat or too little ink
    segs = [sg for sg in segs if sg[1] - sg[0] >= 3 and text[sg[0]:sg[1]].sum() >= 0.01 * w]
    if not segs:
        res["ptype"] = "blank" if img_frac < 0.2 else "image"
        return res
    heights = [b - a for a, b in segs]
    pitch = float(np.median(np.diff([a for a, _ in segs]))) if len(segs) > 2 else float(np.median(heights) * 2)
    res["pitch"] = pitch * f
    # folio: first/last line, narrow and in the header/footer area
    for seg in (segs[-1], segs[0]):
        sub = text[seg[0]:seg[1]]
        cols = np.nonzero(sub.sum(axis=0))[0]
        if len(cols) and (cols.max() - cols.min()) < w * 0.12 and (seg[0] > h * 0.85 or seg[1] < h * 0.12):
            res["folio"] = [int(cols.min() * f), int(seg[0] * f), int(cols.max() * f), int(seg[1] * f)]
            segs = [x for x in segs if x is not seg]
            break
    if not segs:
        return res
    # blocks (gap > 2.2 lines)
    blocks = []
    cur = [segs[0][0], segs[0][1]]
    for a, b in segs[1:]:
        if a - cur[1] > 2.2 * pitch:
            blocks.append(cur)
            cur = [a, b]
        else:
            cur[1] = b
    blocks.append(cur)

    def bx(block):
        sub = text[block[0]:block[1]]
        cols = np.nonzero(sub.sum(axis=0))[0]
        return [int(cols.min()), int(block[0]), int(cols.max()), int(block[1])] if len(cols) else None

    boxes = [bx(b) for b in blocks]
    items = [(b, x) for b, x in zip(blocks, boxes) if x]
    body = []
    for b, x in items:
        bwid = x[2] - x[0]
        bh = b[1] - b[0]
        is_edge = x[1] < h * 0.12 or x[3] > h * 0.88
        if is_edge and bwid < w * 0.2 and bh < pitch * 1.8:
            # folio
            if res["folio"] is None:
                res["folio"] = [v * f for v in x]
            continue
        if x[1] < h * 0.1 and bh < pitch * 1.8 and len(items) > 2:
            res["header"] = [v * f for v in x]
            continue
        body.append(x)
    if not body:
        res["ptype"] = "blank" if img_frac < 0.2 else "image"
        return res
    tb = [min(b[0] for b in body), min(b[1] for b in body), max(b[2] for b in body), max(b[3] for b in body)]
    if res["header"]:
        # the running head belongs to the text box (stable anchor, whether or not it was detected as its own block)
        tb[1] = min(tb[1], res["header"][1] // f)
    res["text_box"] = [v * f for v in tb]
    # width of the main lines (robust): median of the right edges of wide lines
    if img_frac > 0.35:
        res["ptype"] = "image"
    elif img_frac > 0.06:
        res["ptype"] = "mixed"
    elif tb[1] > h * 0.18:
        res["ptype"] = "chapter"
    else:
        res["ptype"] = "text"
    return res


def _paper_layout(ok: list, special: list, feats: dict, cw: int, ch: int, dpi: float, frozen: list | None) -> dict:
    """Pages placed by their paper edges (see book_layout, crop_to "paper")."""
    scale = {}
    for p in ok:
        m, edges = feats[p.key]["measure"], feats[p.key]["model"]["edges"]
        scale[p.key] = float(np.clip(ch / max(1, m["H"]), 0.94, 1.06)) if edges.get("top") and edges.get("bottom") else 1.0
    ws = [feats[p.key]["measure"]["W"] * scale[p.key] for p in ok]
    hs = [feats[p.key]["measure"]["H"] * scale[p.key] for p in ok]
    cw2, ch2 = int(np.ceil(np.percentile(ws, 98))), int(np.ceil(np.percentile(hs, 98)))
    if frozen and cw2 <= int(frozen[0]) <= 1.02 * cw2 and ch2 <= int(frozen[1]) <= 1.02 * ch2:
        cw2, ch2 = int(frozen[0]), int(frozen[1])
    place = {}
    for p in ok:
        m, sc = feats[p.key]["measure"], scale[p.key]
        w, h = m["W"] * sc, m["H"] * sc
        dx = cw2 - w if p.part == "L" else 0.0 if p.part == "R" else (cw2 - w) / 2        # the inner edge lies on the gutter side
        place[p.key] = {"scale": sc, "dx": float(dx), "dy": float((ch2 - h) / 2), "anchor": "paper"}
    for p in special:
        place[p.key] = {"scale": 1.0, "dx": 0.0, "dy": 0.0, "anchor": feats[p.key]["measure"]["mode"],
                        "canvas": [feats[p.key]["measure"]["W"], feats[p.key]["measure"]["H"]]}
    return {"canvas": [cw2, ch2], "place": place, "dpi": dpi, "frozen": bool(frozen and [cw2, ch2] == [int(frozen[0]), int(frozen[1])]),
            "jitter_median_mm": None, "jitter_p95_mm": None, "crop_to": "paper"}


PAGE_TO_TEXT = 1.33      # page width over the usual width of the text lines
MIN_TEXT_PAGES = 12      # fewer text pages do not say how wide the type area is


def _rolling_median(vals: list, idx: int, radius: int = 6):
    lo, hi = max(0, idx - radius), min(len(vals), idx + radius + 1)
    w = [v for v in vals[lo:hi] if v is not None]
    return float(np.median(w)) if w else None


def _anchor_side(plist: list[Page], feats: dict, cw: int, ch: int) -> dict:
    """Scale and shift of every page of one side (left, right or single), so that the text blocks lie on one another."""
    place: dict = {}
    n = len(plist)
    scale, tx, ty, ty2 = [], [], [], []
    for p in plist:
        m = feats[p.key]["measure"]
        edges = feats[p.key]["model"]["edges"]
        sc = 1.0
        if edges.get("top") and edges.get("bottom"):
            sc = float(np.clip(ch / max(1, m["H"]), 0.94, 1.06))
        # both halves of a double page are set with the same line spacing: a smaller one was dewarped too small
        other = feats.get(p.key[:-1] + {"L": "R", "R": "L"}.get(p.part, "?"), {}).get("measure", {})
        if m["ptype"] == "text" and other.get("ptype") == "text" and m.get("pitch") and other.get("pitch"):
            ratio = other["pitch"] / m["pitch"]
            if 1.05 < ratio < 1.25:
                sc *= ratio
        scale.append(sc)
        tb = m.get("text_box")
        if tb and m["ptype"] in ("text", "mixed"):
            tx.append(tb[0] * sc)
            ty.append(tb[1] * sc)
            ty2.append(tb[3] * sc)
        else:
            tx.append(None)
            ty.append(None)
            ty2.append(None)
    # target = rolling median (slow trends allowed, outliers ignored)
    gx = [v for v in tx if v is not None]
    gy = [v for v in ty if v is not None]
    if gx:
        medx, medy = float(np.median(gx)), float(np.median(gy))
        madx = float(np.median(np.abs(np.array(gx) - medx))) + 1
        mady = float(np.median(np.abs(np.array(gy) - medy))) + 1
    offs_x, offs_y, kinds = [None] * n, [None] * n, [None] * n
    # pass 1: text pages (anchor = top-left of the text box)
    for i, p in enumerate(plist):
        if tx[i] is None:
            continue
        # do not use outliers (e.g. a short page, an indented block) as anchor
        if abs(tx[i] - medx) > 6 * madx + 0.03 * cw:
            continue
        Tx = _rolling_median([v if v is None or abs(v - medx) < 6 * madx + 0.03 * cw else None for v in tx], i)
        Ty = _rolling_median([v if v is None or abs(v - medy) < 6 * mady + 0.03 * ch else None for v in ty], i)
        target_x = float(np.median(gx)) if Tx is None else 0.5 * (Tx + medx)
        target_y = float(np.median(gy)) if Ty is None else 0.5 * (Ty + medy)
        offs_x[i] = target_x - tx[i]
        if abs(ty[i] - medy) < 6 * mady + 0.03 * ch:
            offs_y[i] = target_y - ty[i]
        kinds[i] = "text"
    # pass 2: all others take over the offset of their neighbours (page-edge anchor)
    for i, p in enumerate(plist):
        m = feats[p.key]["measure"]
        sc = scale[i]
        if offs_x[i] is None:
            offs_x[i] = _rolling_median(offs_x, i, 8)
            kinds[i] = kinds[i] or "neighbors"
        if offs_y[i] is None:
            if m["ptype"] == "chapter" and m.get("folio") and False:
                pass
            offs_y[i] = _rolling_median(offs_y, i, 8)
        if offs_x[i] is None:
            offs_x[i] = (cw - m["W"] * sc) / 2
            kinds[i] = "center"
        if offs_y[i] is None:
            offs_y[i] = (ch - m["H"] * sc) / 2
        # clamp
        offs_x[i] = float(np.clip(offs_x[i], -0.15 * cw, 0.15 * cw))
        offs_y[i] = float(np.clip(offs_y[i], -0.15 * ch, 0.15 * ch))
        place[p.key] = {"scale": sc, "dx": offs_x[i], "dy": offs_y[i], "anchor": kinds[i]}
    return place


def _fit_canvas(ok: list[Page], feats: dict, place: dict, cw: int, ch: int) -> tuple[int, int]:
    """The common page size: large enough for the text of nearly every page, never wider than a page of this type area."""
    # choose the canvas large enough that no text is cut off (pages with a wider crop)
    ext = []
    for p in ok:
        tb = feats[p.key]["measure"].get("text_box")
        pl = place.get(p.key)
        if tb and pl:
            sc = pl["scale"]
            ext.append((pl["dx"] + tb[0] * sc, pl["dy"] + tb[1] * sc, pl["dx"] + tb[2] * sc, pl["dy"] + tb[3] * sc))
    if ext:
        E = np.array(ext)
        mx, my = 0.06 * cw, 0.04 * ch
        sx = max(0.0, mx - float(np.percentile(E[:, 0], 2)))
        sy = max(0.0, my - float(np.percentile(E[:, 1], 2)))
        for pl in place.values():
            pl["dx"] += sx
            pl["dy"] += sy
        cw = int(max(cw, np.percentile(E[:, 2], 98) + sx + mx))
        ch = int(max(ch, np.percentile(E[:, 3], 98) + sy + my))
    # a few odd pages (a finger or the page stack taken for print) must not widen the whole book: the width of a book
    # page follows from its type area, which leaves about an eighth of its width as margin on either side
    widths = [(feats[p.key]["measure"]["text_box"][2] - feats[p.key]["measure"]["text_box"][0]) * place[p.key]["scale"]
              for p in ok if feats[p.key]["measure"].get("text_box") and feats[p.key]["measure"]["ptype"] == "text"]
    if len(widths) >= MIN_TEXT_PAGES:
        cw = min(cw, int(np.median(widths) * PAGE_TO_TEXT))
    return cw, ch


def _centre(ok: list[Page], groups: dict, feats: dict, place: dict, cw: int, ch: int) -> None:
    """Puts the type area in the middle of the sheet and keeps every text block on it."""
    # centre the common text block on the sheet: one shift per side for all its pages, so their relation stays
    for plist in groups.values():
        boxes = []
        for p in plist:
            m = feats[p.key]["measure"]
            tb, pl = m.get("text_box"), place[p.key]
            if tb and m["ptype"] == "text":
                sc = pl["scale"]
                boxes.append((pl["dx"] + tb[0] * sc, pl["dy"] + tb[1] * sc, pl["dx"] + tb[2] * sc, pl["dy"] + tb[3] * sc))
        if not boxes:
            continue
        B = np.array(boxes)
        sx = cw / 2 - (float(np.median(B[:, 0])) + float(np.percentile(B[:, 2], 80))) / 2
        sy = ch / 2 - (float(np.median(B[:, 1])) + float(np.percentile(B[:, 3], 80))) / 2
        for p in plist:
            place[p.key]["dx"] += sx
            place[p.key]["dy"] += sy
    # no page loses print to the common width: a text block that would reach over an edge is moved inwards
    for p in ok:
        tb, pl = feats[p.key]["measure"].get("text_box"), place.get(p.key)
        if tb and pl and feats[p.key]["measure"]["ptype"] in ("text", "mixed", "chapter"):
            lo, hi = pl["dx"] + tb[0] * pl["scale"], pl["dx"] + tb[2] * pl["scale"]
            edge = 0.02 * cw
            if hi - lo <= cw - 2 * edge:
                pl["dx"] += max(0.0, edge - lo) - max(0.0, hi - (cw - edge))


def book_layout(pages: list[Page], feats: dict[str, dict], dpi: float, frozen: list | None = None, crop_to: str = "text") -> dict:
    """Compute target size and placement (scale, offset) of all pages so that nothing jumps.
    crop_to "text": the text blocks lie on the same place on every page (the type area stays put - the default).
    crop_to "paper": the pages follow their paper edges instead: the inner edge of a double page's halves sits on the gutter side of the sheet,
    the outer edge falls where the paper falls (nothing is cut away, the margin may vary by the real margin of the print).

    Book-wide layout: one canvas for all pages, then a placement per page.
    Sizes come from medians over reliably detected pages, so single outliers cannot distort the whole book.
    """
    special = [p for p in pages if feats.get(p.key, {}).get("ok") and feats[p.key]["measure"].get("mode") in ("fullbleed", "spread")]
    sp_keys = {p.key for p in special}
    ok = [p for p in pages if feats.get(p.key, {}).get("ok") and p.key not in sp_keys]
    if not ok:
        place0 = {p.key: {"scale": 1.0, "dx": 0.0, "dy": 0.0, "anchor": feats[p.key]["measure"]["mode"],
                          "canvas": [feats[p.key]["measure"]["W"], feats[p.key]["measure"]["H"]]} for p in special}
        big = max((pl["canvas"] for pl in place0.values()), key=lambda c: c[0] * c[1], default=[0, 0])
        return {"canvas": list(big), "place": place0}
    sizes = [(feats[p.key]["measure"]["W"], feats[p.key]["measure"]["H"]) for p in ok]
    good_sizes = [sz for p, sz in zip(ok, sizes)
                  if feats[p.key]["model"]["edges"].get("top") and feats[p.key]["model"]["edges"].get("bottom")]
    base = good_sizes if len(good_sizes) >= max(1, len(ok) // 4) else sizes
    cw = int(np.median([s[0] for s in base]))
    ch = int(np.median([s[1] for s in base]))
    place = {}
    groups: dict[str, list[Page]] = {}
    for p in ok:
        groups.setdefault(p.part, []).append(p)
    if crop_to == "paper":
        return _paper_layout(ok, special, feats, cw, ch, dpi, frozen)
    for plist in groups.values():
        place.update(_anchor_side(plist, feats, cw, ch))
    cw, ch = _fit_canvas(ok, feats, place, cw, ch)
    frozen_used = False
    if frozen:           # a canvas fixed earlier (while scanning) keeps the renders valid, as long as everything fits
        fw, fh = int(frozen[0]), int(frozen[1])
        if cw <= fw <= 1.02 * cw and ch <= fh <= 1.02 * ch:
            cw, ch, frozen_used = fw, fh, True
    _centre(ok, groups, feats, place, cw, ch)
    # jitter (deviation of the text box from the group median, in mm)
    px_mm = dpi / 25.4
    jit = []
    for part, plist in groups.items():
        pos = []
        for p in plist:
            tb = feats[p.key]["measure"].get("text_box")
            if tb and feats[p.key]["measure"]["ptype"] == "text":
                pl = place[p.key]
                pos.append((p.key, pl["dx"] + tb[0] * pl["scale"], pl["dy"] + tb[1] * pl["scale"]))
        if pos:
            mx = np.median([q[1] for q in pos])
            my = np.median([q[2] for q in pos])
            for k, x, y in pos:
                j = float(np.hypot(x - mx, y - my) / px_mm)
                place[k]["jitter_mm"] = j
                jit.append(j)
    for p in special:   # full-bleed/double page: own size, no shift, not part of the text-box statistics
        place[p.key] = {"scale": 1.0, "dx": 0.0, "dy": 0.0, "anchor": feats[p.key]["measure"]["mode"],
                        "canvas": [feats[p.key]["measure"]["W"], feats[p.key]["measure"]["H"]]}
    return {"canvas": [cw, ch], "place": place, "dpi": dpi, "frozen": frozen_used,
            "jitter_median_mm": float(np.median(jit)) if jit else None,
            "jitter_p95_mm": float(np.percentile(jit, 95)) if jit else None}
