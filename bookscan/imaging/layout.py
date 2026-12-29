"""Page measurement (type text box, header, folio) and the book-wide target layout."""
from __future__ import annotations

import cv2
import numpy as np

from ..core.project import Page


def _with_head_and_foot(text: np.ndarray, segs: list, tb: list) -> list:
    """The column, widened by the page number and running head where they hang out of it. They must stay on the page,
    but they do not say where the column is."""
    h, w = text.shape
    out = list(tb)
    for a, b in segs[:2] + segs[-2:]:
        if not (b < h * 0.15 or a > h * 0.85):
            continue
        cols = np.nonzero(text[a:b].sum(axis=0))[0]
        cols = cols[(cols > tb[0] - 0.12 * w) & (cols < tb[2] + 0.12 * w)]
        if len(cols) > 12:
            out = [min(out[0], int(cols[0])), min(out[1], a), max(out[2], int(cols[-1])), max(out[3], b)]
    return out


def _line_sides(text: np.ndarray, segs: list, tb: list) -> tuple[int, int] | None:
    """Left and right edge of the column as the lines of print show it. A speck, a sliver of the page stack or a rest of a
    finger in one corner must not count: it would move the whole text on the finished page, far enough to cut it off.
    Per line only the stretches of print count that carry a fair share of its ink; the edges are those most lines reach."""
    w = text.shape[1]
    lefts, rights = [], []
    for a, b in segs:
        if b <= tb[1] or a >= tb[3]:
            continue
        cols = text[a:b].sum(axis=0)
        on = np.nonzero(cols)[0]
        if not len(on):
            continue
        runs = np.split(on, np.nonzero(np.diff(on) > 0.06 * w)[0] + 1)
        ink = [int(cols[r].sum()) for r in runs]
        keep = [r for r, n in zip(runs, ink) if n >= 0.06 * sum(ink) and r[-1] - r[0] > 0.01 * w]
        if keep and keep[-1][-1] - keep[0][0] > 0.25 * w:
            lefts.append(int(keep[0][0]))
            rights.append(int(keep[-1][-1]))
    if len(lefts) < 8:                    # too few full lines (a title, a list): the outline of all print says it
        return None
    return int(np.percentile(lefts, 8)), int(np.percentile(rights, 94))


def _edge_to_edge(rows: np.ndarray) -> bool:
    """Ink from one side of the picture to the other: print leaves a margin on both sides, a strip of the underlay does not. A line of print with a
    speck beside it on the page edge leaves the margin between the two."""
    cols = np.nonzero(rows.sum(axis=0))[0]
    return len(cols) > 1 and cols[-1] - cols[0] > 0.9 * rows.shape[1] and int(np.diff(cols).max()) < 0.06 * rows.shape[1]


BAND_DARK = 170                # grey level below which a row of the band counts as dark
BAND_SHARE = 0.55              # of the width
BAND_MAX = 0.07                # a dark stretch taller than this share of the page is a picture, not a band


def _head_band(g: np.ndarray) -> tuple[int, int] | None:
    """(first row, last row) of a printed head band at the top: rows dark over most of the width, a thin stretch in the top sixth. Looked
    at on the whole grey picture (not only below the border that is ignored), so that the page edge cutting into the band changes nothing."""
    h, w = g.shape
    top = int(h * 0.17)
    if top < 4 or w < 4:
        return None
    dark = (g[:top] < BAND_DARK).mean(axis=1) > BAND_SHARE
    ys = np.nonzero(np.convolve(dark.astype(float), np.ones(3), mode="same") >= 2)[0]
    if not len(ys):
        return None
    runs, start = [], ys[0]
    for a, b in zip(ys, ys[1:]):
        if b - a > 3:
            runs.append((start, a))
            start = b
    runs.append((start, ys[-1]))
    a, b = max(runs, key=lambda r: r[1] - r[0])
    return (int(a), int(b)) if max(4, 0.01 * h) <= b - a + 1 <= BAND_MAX * h else None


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
    band = _head_band(g)
    if band:                                     # a printed head band (grey bar with the running head) is no text, whether or not the page edge cuts into it
        text[: band[1] + 2] = 0
    rows = text.sum(axis=1)
    # a bar of the mat (ruler, clamp) that the retouching left stands out as rows dark over most of their width: print never is
    bars = np.convolve((bw > 0).mean(axis=1) > 0.45, np.ones(5), mode="same") > 0
    bars[: h // 2] = False                       # the lower half only: a dark running head belongs to the page
    rows_on = (rows > max(2, 0.004 * w)) & ~bars
    res = {"W": W, "H": H, "ink": ink, "image_frac": img_frac, "text_box": None, "folio": None,
           "header": None, "junk_top": None, "pitch": None, "ptype": "blank",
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
    segs = [sg for sg in segs if not (sg[0] > 0.8 * h and _edge_to_edge(text[sg[0]:sg[1]]))]      # rests of the mat at the foot
    if not segs:
        res["ptype"] = "blank" if img_frac < 0.2 else "image"
        return res
    heights = [b - a for a, b in segs]
    pitch = float(np.median(np.diff([a for a, _ in segs]))) if len(segs) > 2 else float(np.median(heights) * 2)
    res["pitch"] = pitch * f
    if len(segs) >= 10 and pitch > 4:                       # where the lines stand within their spacing: the baseline grid of the page
        ang = 2 * np.pi * (np.array([a for a, _ in segs], float) % pitch) / pitch
        c, sn = float(np.cos(ang).mean()), float(np.sin(ang).mean())
        if np.hypot(c, sn) > 0.45:                           # the lines keep a regular spacing
            res["phase"] = float((np.arctan2(sn, c) % (2 * np.pi)) / (2 * np.pi) * pitch * f)
    # folio: first/last line, narrow and in the header/footer area
    top_folio = None
    for seg in (segs[-1], segs[0]):
        sub = text[seg[0]:seg[1]]
        cols = np.nonzero(sub.sum(axis=0))[0]
        if len(cols) and (cols.max() - cols.min()) < w * 0.12 and (seg[0] > h * 0.85 or seg[1] < h * 0.12):
            res["folio"] = [int(cols.min() * f), int(seg[0] * f), int(cols.max() * f), int(seg[1] * f)]
            top_folio = seg if seg is segs[0] else None
            segs = [x for x in segs if x is not seg]
            break
    if res["header"] is None and len(segs) > 8:
        # a running head: one line near the top with the title at one end and the page number at the other, so a wide gap inside it - found even where
        # the body starts right below it (no gap to set it apart) or a picture follows
        for k in range(len(segs)):
            a, b = segs[k]
            if a >= h * 0.17:
                break
            if k and a - segs[k - 1][1] <= 2.5 * pitch:      # marks above count as junk (the mat's ruler above the page) only when well apart from the head
                continue
            if a < h * 0.17 and (b - a) < pitch * 1.8:
                cols = np.nonzero(text[a:b].sum(axis=0))[0]
                rest = np.nonzero(text[segs[k + 1][0]:segs[-1][1]].sum(axis=0))[0] if k + 1 < len(segs) else cols
                span = cols.max() - cols.min() if len(cols) else 0
                pw = max(w * 0.5, rest.max() - rest.min() if len(rest) else 0)     # the page is as wide as the text below it where the flat shows more than the page
                if len(cols) > 1 and np.diff(cols).max() > 0.22 * pw and span > 0.7 * pw and span > 0.35 * w:
                    res["header"] = [int(cols.min() * f), int(a * f), int(cols.max() * f), int(b * f)]
                    if k:                                           # what stands well above the head is no part of the page (the graduated ruler of the cutting mat): where it ends
                        res["junk_top"] = int(segs[k - 1][1] * f)
                    segs = segs[k + 1:]
                    break
    if res["header"] is None and top_folio is not None and len(segs) > 8 and segs[0][0] - top_folio[1] > 1.5 * pitch:
        # a short line at the top that stands apart from the body (page number with the short title of the chapter: "296 | EPILOG") is the head of the
        # book as much as a wide one: where it stands, the page is held (the layout asks that the gap between head and body be the same on every page)
        res["header"] = list(res["folio"])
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
    for k, (b, x) in enumerate(items):
        bwid = x[2] - x[0]
        if k and k == len(items) - 1 and x[3] > h * 0.88 and b[1] - b[0] < pitch * 1.8 and b[0] - items[k - 1][0][1] > 3 * pitch:
            continue                      # one lone line far below the text: a foot line or a rest of the underlay; print_box keeps it on the page
        bh = b[1] - b[0]
        is_edge = x[1] < h * 0.12 or x[3] > h * 0.88
        if is_edge and bwid < w * 0.2 and bh < pitch * 1.8:
            # folio
            if res["folio"] is None:
                res["folio"] = [v * f for v in x]
            continue
        wide = max(xx[2] - xx[0] for _, xx in items[1:]) if len(items) > 1 else 0
        # a running head runs about as wide as the body, a heading is short; a page that sits lower in its flat (a tilted book) has its head below 10 %
        low_head = k == 0 and x[1] < h * 0.17 and bh < pitch * 1.8 and len(items) > 2 and bwid >= 0.6 * wide and res["header"] is None
        if (x[1] < h * 0.1 and bh < pitch * 1.8 and len(items) > 2) or low_head:
            res["header"] = [v * f for v in x]
            continue
        body.append(x)
    if body and len(body) <= 2 and all(x[3] < 0.14 * h or x[1] > 0.88 * h for x in body) and img_frac < 0.05:
        res["edge_only"] = True
        body = []                         # only a strip at the very top or foot (the ruler of the mat, a rest of the underlay): the page itself is empty
    if not body:
        res["ptype"] = "blank" if img_frac < 0.2 else "image"
        return res
    tb = [min(b[0] for b in body), min(b[1] for b in body), max(b[2] for b in body), max(b[3] for b in body)]
    sides = _line_sides(text, segs, tb)
    if sides:
        tb[0], tb[2] = sides
    res["body_box"] = [v * f for v in tb]               # the column without the running head: what the lines of print stand on
    if res["header"]:
        # the running head belongs to the text box (stable anchor, whether or not it was detected as its own block)
        tb[1] = min(tb[1], res["header"][1] // f)
    res["text_box"] = [v * f for v in tb]
    res["print_box"] = [v * f for v in _with_head_and_foot(text, segs, tb)]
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


FORMATS = {                      # trim sizes in mm (width, height), portrait
    "a4": (210.0, 297.0), "a5": (148.0, 210.0), "a6": (105.0, 148.0), "b5": (176.0, 250.0), "b6": (125.0, 176.0),
    "letter": (215.9, 279.4), "half-letter": (139.7, 215.9), "legal": (215.9, 355.6), "digest": (139.7, 215.9),
    "17x24": (170.0, 240.0), "15.5x23.5": (155.0, 235.0), "13.5x21.5": (135.0, 215.0), "12.5x19": (125.0, 190.0), "12x19": (120.0, 190.0),
    "16x24": (160.0, 240.0), "14x22": (140.0, 220.0), "11.5x18.5": (115.0, 185.0)}
SNAP_TOLERANCE = 0.03            # of the size: a sheet this close to a common format is that format


def snap_format(ok: list, feats: dict, place: dict, cw: int, ch: int, dpi: float, which: str) -> tuple[int, int, str]:
    """The canvas set to the size of the common book format it is nearest to (within SNAP_TOLERANCE), at the same pixels per mm, so
    nothing is stretched: margin is added, or taken away where the print leaves it. Returns (width, height, name); the original size
    and "" if no format fits or taking margin away would touch the print. `which` is "auto" or the name of one format."""
    names = list(FORMATS) if which == "auto" else [which] if which in FORMATS else []
    mm = 25.4 / dpi
    best = None
    for name in names:
        fw, fh = FORMATS[name]
        err = max(abs(cw * mm / fw - 1), abs(ch * mm / fh - 1))
        if err <= SNAP_TOLERANCE and (best is None or err < best[0]):
            best = (err, name, fw, fh)
    if best is None:
        return cw, ch, ""
    _, name, fw, fh = best
    nw, nh = int(round(fw / mm)), int(round(fh / mm))
    dx, dy = (nw - cw) / 2.0, (nh - ch) / 2.0
    if dx < 0 or dy < 0:                      # margin goes: only as far as the print leaves room (a thin strip stays)
        boxes = []
        for p in ok:
            m, pl = feats[p.key]["measure"], place.get(p.key)
            tb = m.get("print_box") or m.get("text_box")
            if tb and pl and m["ptype"] in ("text", "mixed", "chapter"):
                boxes.append(_on_sheet(pl, tb))
        if boxes:
            B = np.array(boxes)
            room = (float(np.percentile(B[:, 0], 1)), float(np.percentile(B[:, 1], 1)), cw - float(np.percentile(B[:, 2], 99)), ch - float(np.percentile(B[:, 3], 99)))
            safe = 0.01 * cw
            if (dx < 0 and (room[0] + dx < safe or room[2] + dx < safe)) or (dy < 0 and (room[1] + dy < safe or room[3] + dy < safe)):
                return cw, ch, ""
    for pl in place.values():
        if "canvas" not in pl:
            pl["dx"] += dx
            pl["dy"] += dy
    return nw, nh, name


def baseline_grid(ok: list, feats: dict, place: dict) -> int:
    """The lines of every page onto one baseline grid. The pages are placed by their text block, which is right to a line or less; what
    is left is a fraction of the line spacing, and when the pages are flipped through the lines jump by it. Each page with a regular
    grid of its own is moved (up or down, less than half a line spacing) so that its lines stand where the lines of the book stand.
    Returns the number of pages moved."""
    rows = []
    for p in ok:
        m, pl = feats[p.key]["measure"], place.get(p.key)
        if pl and m["ptype"] == "text" and m.get("mode", "normal") == "normal" and m.get("pitch") and m.get("phase") is not None and "canvas" not in pl:
            rows.append((p.key, m["pitch"] * pl["scale"], pl["dy"] + m["phase"] * pl["scale"]))
    if len(rows) < 8:
        return 0
    pitch = float(np.median([r[1] for r in rows]))
    use = [r for r in rows if abs(r[1] / pitch - 1) < 0.04]               # a page set in another size has a grid of its own
    if len(use) < 8:
        return 0
    ang = 2 * np.pi * (np.array([r[2] for r in use]) % pitch) / pitch
    target = (np.arctan2(np.sin(ang).mean(), np.cos(ang).mean()) % (2 * np.pi)) / (2 * np.pi) * pitch
    moved = 0
    for key, pg_pitch, y in use:
        delta = ((target - y % pitch) + pitch / 2) % pitch - pitch / 2
        if 0.03 * pitch <= abs(delta) < 0.48 * pitch:
            place[key]["dy"] += float(delta)
            moved += 1
    return moved


SAME_SIZE = 0.03         # two measures of the size of a page that differ by less say the same
FLUSH = 0.02             # share of the page width: a block this close to the side of the column stands on it
PAGE_TO_TEXT = 1.33      # page width over the usual width of the text lines
MIN_TEXT_PAGES = 12      # fewer text pages do not say how wide the type area is


def _on_sheet(pl: dict, box) -> tuple[float, float, float, float]:
    """A box of the straightened page where it stands on the sheet."""
    sc, sy = pl["scale"], pl.get("scale_y", pl["scale"])
    return pl["dx"] + box[0] * sc, pl["dy"] + box[1] * sy, pl["dx"] + box[2] * sc, pl["dy"] + box[3] * sy


def _rolling_median(vals: list, idx: int, radius: int = 6):
    lo, hi = max(0, idx - radius), min(len(vals), idx + radius + 1)
    w = [v for v in vals[lo:hi] if v is not None]
    return float(np.median(w)) if w else None


RULE_SHARE = 0.5          # share of the text pages of every side on which the line under the running head must be found, to hold the book by it
RULE_NEAR = 0.03          # a line whose length lies this close to that of its neighbours is the whole line; a shorter one is broken, a longer one something else
TALL_MOST, TALL_LEAST = 0.08, 0.002      # a page is that much too tall or too low at the most (more is a wrong reading); less than the least is left alone
TYPE_SIZE = (0.7, 1.45)   # how much a page may be brought to the size of the others: a thick book comes nearer to the camera, or sinks away from it, by a good tenth while it is turned


def _densest(values: list) -> float:
    """The middle of the closest third of the values: the usual one, however far the others stray to one side."""
    v = np.sort(np.array(values, float))
    k = max(2, len(v) // 3)
    i = int(np.argmin(v[k - 1:] - v[: len(v) - k + 1]))
    return float(np.median(v[i:i + k]))


def _rule_of(m: dict) -> list | None:
    """The line under the running head: long, thin (a line of the mat above the page is thicker), near the top. [x0, y0, x1, y1] on the straightened page."""
    boxes = m.get("image_boxes") or []
    found = [b for b in boxes if b[3] - b[1] < 0.012 * m["H"] and b[2] - b[0] > 0.4 * m["W"] and b[1] < 0.2 * m["H"]
             and not any(c[3] - c[1] > 0.03 * m["H"] and -2 <= c[1] - b[3] < 0.006 * m["H"] and min(b[2], c[2]) - max(b[0], c[0]) > 0.8 * (b[2] - b[0]) for c in boxes)]      # (the upper edge of a figure)
    return min(found, key=lambda b: b[1]) if found else None


def _heights(plist_all: list, feats: dict, place: dict, seen: dict, paper, paper_high: float | None) -> None:
    """The height of a page for itself. The line under the running head sets its width; the straightening makes some pages too tall or too low for that by a few percent, and then the page number
    slides over the foot of the sheet although the head stands right. Two things tell the true height, the distance from the line to the page number and the height of the paper. The spacing
    of the lines of print is the witness: it stretches with the page. A witness that is missing or says otherwise leaves the page as it is; a wrongly read page number stretches nothing."""
    down, pitch = {}, {}
    for p in plist_all:
        m, sc, (b, whole, _) = feats[p.key]["measure"], place[p.key]["scale"], seen[p.key]
        fo = m.get("folio")
        if b and whole and fo and fo[1] > 0.8 * m["H"] and 0 <= fo[0] < m["W"]:
            down[p.key] = (fo[1] - b[1]) * sc
        if m.get("pitch") and m["ptype"] in ("text", "mixed"):
            pitch[p.key] = m["pitch"] * sc
    usual_down = _densest(list(down.values())) if len(down) >= 16 else None
    if usual_down and np.median(np.abs(np.array(list(down.values())) / usual_down - 1)) > 0.015:
        usual_down = None                                           # not one place for the page number (or something else taken for it)
    usual_pitch = _densest(list(pitch.values())) if len(pitch) >= 16 else None
    for p in plist_all:
        k, sc = p.key, place[p.key]["scale"]
        says = [v for v in (down[k] / usual_down if usual_down and k in down else None, paper(p) * sc / paper_high if paper_high and paper(p) else None) if v and abs(v - 1) < TALL_MOST]
        if not says:
            continue
        line = min((pitch[k] * n / usual_pitch for n in (0.5, 1, 2)), key=lambda v: abs(v - 1)) if usual_pitch and k in pitch else None      # (read as half or double the spacing now and then)
        line = line if line and abs(line - 1) < TALL_MOST else None
        tall = float(np.mean(says)) if max(says) - min(says) < 0.01 else min(says, key=lambda v: abs(v - (line or 1.0)))
        agreed = len(says) == 2 and max(says) - min(says) < 0.01
        if not agreed and abs(tall - 1) > 0.01 and (line is None or abs(line - tall) > 0.02):
            continue
        if abs(tall - 1) >= TALL_LEAST:
            place[k]["scale_y"] = sc / tall


def _hold_by_rule(groups: dict, feats: dict) -> tuple | None:
    """Places a book by the line under its running head: ({key: {scale, dx, dy, anchor}}, height of the sheet, height of the line on it), None for a
    book that has no such line. dx counts from the middle of the column, dy from the line.

    It is the same line on every page, left and right: its length tells the size of the type (the pages of a thick book lie at another distance from the
    camera from the first to the last), its ends the column, its height the height. The text itself says none of this as surely: whether the running head was
    recognised differs from page to page and from side to side, and the top of the text jumps by the gap between head and body with it.
    A page without the line (a chapter opening, a figure) takes its size from the height of its paper: line and paper have the same proportion on every page.
    Its height it takes from the paper edge as well, else from the page number at the foot."""
    def paper(p):                                                  # height of the paper, where both its edges were found
        e = feats[p.key]["model"]["edges"]
        return feats[p.key]["measure"]["H"] if e.get("top") and e.get("bottom") else None

    every = [p for plist in groups.values() for p in plist]
    share = [(b[2] - b[0]) / paper(p) for p in every if paper(p) and (b := _rule_of(feats[p.key]["measure"]))]
    of_paper = _densest(share) if len(share) >= 16 else None          # (not the median: where the mat was taken for paper on many pages, the value of the others counts)
    # is the height of the paper to be believed in this book? With a mat of nearly the colour of the paper it holds mat on many a page
    trusted = bool(of_paper) and float(np.mean(np.abs(np.array(share) / of_paper - 1) < RULE_NEAR)) > 0.8
    seen: dict[str, tuple] = {}                                    # key -> (rule, usual length of it around this page)
    for plist in groups.values():
        n_text = sum(feats[p.key]["measure"]["ptype"] in ("text", "mixed") for p in plist)
        rules = [_rule_of(feats[p.key]["measure"]) for p in plist]
        long = [b[2] - b[0] if b else None for b in rules]
        lines = [(tb[2] - tb[0]) if (tb := feats[p.key]["measure"].get("text_box")) and feats[p.key]["measure"]["ptype"] in ("text", "mixed") else None for p in plist]
        # how long the line is around this page: the value on which the lines and the widths of the print of the neighbours agree (many a line is found only in part, dirt widens many a print)
        around = []
        for i in range(len(plist)):
            some, both = ([v for vals in of for v in vals[max(0, i - 8): i + 9] if v] for of in ((long,), (long, lines)))
            mid = float(np.median(some)) if len(some) >= 6 else 0.0
            clear = mid and np.mean(np.abs(np.array(some) / mid - 1) < 2 * RULE_NEAR) > 0.7                # nearly every line is found whole: they alone say it
            around.append(mid if clear else _densest(both) if len(both) >= 4 else None)
        by_paper = [of_paper * paper(p) if of_paper and paper(p) else None for p in plist]
        usual = []                                                 # as long the line should be on this page: what the neighbours, the paper and the page's own lines of print say
        for i, p in enumerate(plist):
            says = [v for v in ((by_paper[i], around[i]) if trusted else (around[i], by_paper[i])) if v]
            usual.append(min(says, key=lambda v: abs(v / lines[i] - 1)) if says and lines[i] and abs(says[0] / says[-1] - 1) > 2 * RULE_NEAR else says[0] if says else None)
        whole = [bool(b and any(v and abs((b[2] - b[0]) / v - 1) < near for v, near in ((usual[i], RULE_NEAR), (lines[i], 0.04), (by_paper[i] if trusted else None, RULE_NEAR)))) for i, b in enumerate(rules)]
        if n_text < 8 or sum(whole) < RULE_SHARE * n_text:
            return None
        any_of = float(np.median([v for v, ok in zip(long, whole) if ok]))
        for i, p in enumerate(plist):
            seen[p.key] = (rules[i], whole[i], usual[i] or any_of)
    column = float(np.median([b[2] - b[0] for b, ok, _ in seen.values() if ok]))          # as long is the line on every finished page
    place: dict = {}
    pitches = [feats[p.key]["measure"]["pitch"] * column / (seen[p.key][0][2] - seen[p.key][0][0]) for p in every if seen[p.key][1] and feats[p.key]["measure"].get("pitch") and feats[p.key]["measure"]["ptype"] == "text"]
    pitch = _densest(pitches) if len(pitches) >= 16 else None
    for p in every:                                                # no whole line on the page: the width of its print tells the size, where the spacing of its lines says the same
        m, (b, ok, near) = feats[p.key]["measure"], seen[p.key]
        tb = m.get("text_box")
        if not ok and pitch and tb and m["ptype"] in ("text", "mixed") and m.get("pitch") and 0.92 < (tb[2] - tb[0]) / near < 1.25 \
                and abs(m["pitch"] * column / (tb[2] - tb[0]) / pitch - 1) < min(0.035, abs(m["pitch"] * column / near / pitch - 1) + 0.01):
            seen[p.key] = (b, ok, float(tb[2] - tb[0]))
    for p in every:
        b, ok, near = seen[p.key]
        place[p.key] = {"scale": float(np.clip(column / (b[2] - b[0] if ok else near), *TYPE_SIZE)), "dx": 0.0, "dy": 0.0, "anchor": "text"}
    _heights(every, feats, place, seen, paper, column / of_paper if of_paper else None)
    for plist in groups.values():
        shift_x, shift_y = [None] * len(plist), [None] * len(plist)
        for i, p in enumerate(plist):
            m, (b, ok, near) = feats[p.key]["measure"], seen[p.key]
            sc = place[p.key]["scale"]
            if b and (ok or (b[2] - b[0]) < 1.2 * near):                # also a broken line, or one that runs on into a shadow, stands at the right height
                shift_y[i] = -b[1] * place[p.key].get("scale_y", sc)
                if ok:
                    shift_x[i] = -(b[0] + b[2]) / 2 * sc
                else:                                          # one end is missing: the other one holds the page, and it is the one that leaves the text inside the column
                    tb = m.get("text_box") or b
                    ends = (-b[0] * sc - column / 2, -b[2] * sc + column / 2)
                    shift_x[i] = min(ends, key=lambda d: max(0.0, -column / 2 - (tb[0] * sc + d)) + max(0.0, tb[2] * sc + d - column / 2))
        # the edge of the paper, and the page number at the foot: where they stand to the line
        top = lambda p: feats[p.key]["model"]["edges"].get("top")      # noqa: E731
        foot = lambda p: (feats[p.key]["measure"].get("folio") or [0, 0])[1]      # noqa: E731
        held = [i for i, v in enumerate(shift_y) if v is not None]
        edge = [shift_y[i] for i in held if top(plist[i])]
        feet = [foot(plist[i]) * place[plist[i].key].get("scale_y", place[plist[i].key]["scale"]) + shift_y[i] for i in held if foot(plist[i]) > 0.8 * feats[plist[i].key]["measure"]["H"]]
        for i, p in enumerate(plist):
            m, sc = feats[p.key]["measure"], place[p.key]["scale"]
            sy = place[p.key].get("scale_y", sc)
            if shift_y[i] is None:
                if top(p) and len(edge) >= 8:
                    shift_y[i] = float(np.median(edge))
                elif foot(p) > 0.8 * m["H"] and len(feet) >= 8:
                    shift_y[i] = float(np.median(feet)) - foot(p) * sy
                else:
                    shift_y[i] = _rolling_median(shift_y, i, 8) or -0.05 * m["H"] * sy
                    place[p.key]["anchor"] = "neighbors"
            if shift_x[i] is None:
                tb = m.get("text_box")
                near_x = _rolling_median(shift_x, i, 8)
                near_x = near_x if near_x is not None else -m["W"] * sc / 2
                if tb and m["ptype"] in ("text", "mixed", "chapter"):
                    wide = (tb[2] - tb[0]) * sc
                    if abs(wide / column - 1) < 0.04:           # full lines: they are the column
                        near_x = -(tb[0] + tb[2]) / 2 * sc
                    elif wide < column:                          # short lines or a list: at least they stand inside it
                        near_x += max(0.0, -column / 2 - (tb[0] * sc + near_x)) - max(0.0, tb[2] * sc + near_x - column / 2)
                shift_x[i] = near_x
            place[p.key].update(dx=float(shift_x[i]), dy=float(shift_y[i]))
    # the sheet is the paper itself: as high as the paper of the book, the line as far below its edge as in the book
    true = {p.key for p in every if paper(p) and (not of_paper or abs(paper(p) * place[p.key]["scale"] * of_paper / column - 1) < RULE_NEAR)}      # paper, not the mat around it
    heights = [paper(p) * place[p.key].get("scale_y", place[p.key]["scale"]) for p in every if p.key in true] or [feats[p.key]["measure"]["H"] * place[p.key]["scale"] for p in every]
    above = [-place[p.key]["dy"] for p in every if _rule_of(feats[p.key]["measure"]) and p.key in true]
    high = float(np.median(heights))
    return place, high, float(np.median(above)) if len(above) >= 8 else 0.055 * high


def _level_sides(groups: dict, feats: dict, place: dict) -> None:
    """Left and right pages at the same height. Every side is placed for itself; what both show (the line under the running head, the head itself, the page number, the foot of the full pages) then says
    how far one lies above the other. The top of the text does not: it is the head on one page and the first line below it on the next."""
    if not {"L", "R"} <= set(groups):
        return
    at: dict[str, dict[str, list]] = {}
    for part in "LR":
        rows = at.setdefault(part, {"rule": [], "folio": [], "head": [], "foot": []})
        for p in groups[part]:
            m, pl = feats[p.key]["measure"], place[p.key]
            if m["ptype"] not in ("text", "mixed") or not m.get("text_box"):
                continue
            put = lambda y: pl["dy"] + y * pl["scale"]      # noqa: E731, B023
            if (b := _rule_of(m)):
                rows["rule"].append(put(b[1]))
            if m.get("header"):
                rows["head"].append(put(m["header"][1]))
            if m.get("folio"):
                rows["folio"].append(put(m["folio"][1]))
            rows["foot"].append(put(m["text_box"][3]))
    for what in ("rule", "folio", "head", "foot"):
        a, b = at["L"][what], at["R"][what]
        if min(len(a), len(b)) < max(8, 0.2 * min(len(groups["L"]), len(groups["R"]))):
            continue
        ya, yb = (np.percentile(a, 80), np.percentile(b, 80)) if what == "foot" else (np.median(a), np.median(b))
        if what != "foot" and max(np.median(np.abs(np.array(a) - ya)), np.median(np.abs(np.array(b) - yb))) > 0.01 * np.median([m for m in (feats[p.key]["measure"]["H"] for p in groups["L"])]):
            continue                                          # not one place (page numbers at the head and at the foot): it says nothing
        for part, way in (("L", -0.5), ("R", 0.5)):
            for p in groups[part]:
                place[p.key]["dy"] += way * float(ya - yb)
        return


def _anchor_side(plist: list[Page], feats: dict, cw: int, ch: int) -> dict:
    """Scale and shift of every page of one side (left, right or single), so that the text blocks lie on one another."""
    place: dict = {}
    n = len(plist)
    scale, base_scale, tx, ty, ty2 = [], [], [], [], []
    # what the type area measures on the pages whose paper height is known: the others are brought to it where they deviate (they were
    # dewarped at a scale that follows from a guessed paper height; the width of the lines is the same on every page of a book)
    known = [(feats[p.key]["measure"]["text_box"][2] - feats[p.key]["measure"]["text_box"][0]) * ch / max(1, feats[p.key]["measure"]["H"])
             for p in plist if feats[p.key]["model"]["edges"].get("top") and feats[p.key]["model"]["edges"].get("bottom")
             and feats[p.key]["measure"]["ptype"] == "text" and feats[p.key]["measure"].get("text_box") and feats[p.key]["measure"].get("mode", "normal") == "normal"]
    ref_w = float(np.median(known)) if len(known) >= 8 else 0.0
    column = [tb[2] - tb[0] for p in plist if feats[p.key]["measure"]["ptype"] == "text" and (tb := feats[p.key]["measure"].get("text_box"))]
    column = ref_w or (float(np.median(column)) if len(column) >= 8 else 0.0)
    # A page taken from nearer or farther away (the arm was moved, the book grew thinner) is as much larger or smaller as it is. The height of its paper
    # says how much; where the width of its lines says the same, or the pages beside it do, it is followed all the way, otherwise only a little.
    by_paper = [ch / max(1, feats[p.key]["measure"]["H"]) if feats[p.key]["model"]["edges"].get("top") and feats[p.key]["model"]["edges"].get("bottom") else None
                for p in plist]
    sure = [bool(ref_w and r and 0.7 < r < 1.4 and (m := feats[p.key]["measure"])["ptype"] == "text" and m.get("text_box") and m.get("mode", "normal") == "normal"
                 and abs(ref_w / max(1.0, m["text_box"][2] - m["text_box"][0]) / r - 1) < SAME_SIZE) for p, r in zip(plist, by_paper)]
    for i, p in enumerate(plist):
        m = feats[p.key]["measure"]
        edges = feats[p.key]["model"]["edges"]
        sc = 1.0
        if by_paper[i]:
            sc = by_paper[i]
            if not sure[i] and not any(sure[j] and abs(by_paper[j] / sc - 1) < SAME_SIZE for j in range(max(0, i - 4), min(n, i + 5))):
                sc = float(np.clip(sc, 0.94, 1.06))
        elif ref_w and m["ptype"] == "text" and m.get("text_box") and m.get("mode", "normal") == "normal":
            r = ref_w / max(1.0, m["text_box"][2] - m["text_box"][0])
            if 1.025 < r < 1.09 or 0.92 < r < 0.975:
                sc = float(np.clip(r, 0.94, 1.06))
        base = sc
        # both halves of a double page are set with the same line spacing: a smaller one was dewarped too small
        other = feats.get(p.key[:-1] + {"L": "R", "R": "L"}.get(p.part, "?"), {}).get("measure", {})
        if m["ptype"] == "text" and other.get("ptype") == "text" and m.get("pitch") and other.get("pitch"):
            ratio = other["pitch"] / m["pitch"]
            if 1.05 < ratio < 1.25:
                sc *= ratio
                if column and m.get("text_box"):                # but never past the width of the column: a page as wide as the others already is not small, its lines were only counted closer
                    sc = max(base, min(sc, 1.02 * column / max(1.0, m["text_box"][2] - m["text_box"][0])))
        scale.append(sc)
        base_scale.append(base)
        tb = m.get("text_box")
        if tb and m["ptype"] in ("text", "mixed"):
            tx.append(tb[0] * sc)
            bb = m.get("body_box")
            ty.append((bb[1] if bb and bb[1] >= tb[1] else tb[1]) * sc)      # the lines of print stand on one grid: held by the body, whether or not a running head was found above it
            ty2.append(tb[3] * sc)
        else:
            tx.append(None)
            ty.append(None)
            ty2.append(None)
    # The line-spacing match may enlarge a page, but never beyond the usual height of the type area: a contents page or a
    # page of small type has its own spacing, and a page blown up 20 % would stretch the canvas of the whole book.
    heights = [(feats[p.key]["measure"]["text_box"][3] - feats[p.key]["measure"]["text_box"][1]) * base_scale[i]
               for i, p in enumerate(plist) if feats[p.key]["measure"].get("text_box") and feats[p.key]["measure"]["ptype"] == "text"]
    if len(heights) >= 5:
        top = 1.04 * float(np.median(heights))
        for i, p in enumerate(plist):
            tb = feats[p.key]["measure"].get("text_box")
            if tb and scale[i] > base_scale[i] and (tb[3] - tb[1]) * scale[i] > top:
                scale[i] = max(base_scale[i], top / max(1, tb[3] - tb[1]))
                if tx[i] is not None:
                    tx[i], ty[i], ty2[i] = tb[0] * scale[i], tb[1] * scale[i], tb[3] * scale[i]
    # target = rolling median (slow trends allowed, outliers ignored)
    gx = [v for v in tx if v is not None]
    gy = [v for v in ty if v is not None]
    if gx:
        medx, medy = float(np.median(gx)), float(np.median(gy))
        madx = float(np.median(np.abs(np.array(gx) - medx))) + 1
        mady = float(np.median(np.abs(np.array(gy) - medy))) + 1
    offs_x, offs_y, kinds = [None] * n, [None] * n, [None] * n
    ty_h = float(np.median([ty2[j] - ty[j] for j in range(n) if ty[j] is not None])) if gy else 0.0
    widths = [(tb[2] - tb[0]) * scale[i] for i, tb in enumerate(feats[p.key]["measure"].get("text_box") for p in plist) if tb and tx[i] is not None]
    medw = float(np.median(widths)) if widths else 0.0
    widths_at = [(tb[2] - tb[0]) * scale[i] if tb else 0.0 for i, tb in enumerate(feats[p.key]["measure"].get("text_box") for p in plist)]
    by = [v for v in ty2 if v is not None]
    medy2 = float(np.median(by)) if by else 0.0
    # pass 1: text pages (anchor = top-left of the text box)
    for i, p in enumerate(plist):
        if tx[i] is None:
            continue
        box = feats[p.key]["measure"]["text_box"]
        full = medw and abs((box[2] - box[0]) * scale[i] - medw) < 0.06 * medw
        # do not use outliers (e.g. a short page, an indented block) as anchor; a column of the usual width is none
        if not full and abs(tx[i] - medx) > 6 * madx + 0.03 * cw:
            continue
        Ty = _rolling_median([v if v is None or abs(v - medy) < 6 * mady + 0.03 * ch else None for v in ty], i)
        target_x = medx        # one place for the column: how much margin the crop left beside it is chance, not a trend
        target_y = float(np.median(gy)) if Ty is None else 0.5 * (Ty + medy)
        offs_x[i] = target_x - tx[i]
        line = feats[p.key]["measure"].get("pitch") or 0.02 * ch
        if abs(ty[i] - medy) < max(0.8 * line, 0.01 * ch) or (not feats[p.key]["model"]["edges"].get("top") and abs(ty[i] - medy) < 3.2 * line
                                                               and feats[p.key]["measure"]["ptype"] == "text"):
            offs_y[i] = target_y - ty[i]           # (no top edge: the text is all there is to go by, a few lines off are normal)
        elif abs(ty2[i] - medy2) < max(0.8 * line, 0.01 * ch):    # the top line is off (head line missed, a heading) but the
            offs_y[i] = target_y + (medy2 - medy) - ty2[i]        # foot is where it always is: hold the page by its foot
        elif (feats[p.key]["measure"]["ptype"] == "text" and ty_h and abs((ty[i] - medy) - (ty2[i] - medy2)) < 0.6 * line
              and abs((ty2[i] - ty[i]) - ty_h) < 0.06 * ty_h and abs(ty[i] - medy) < 0.12 * ch):
            offs_y[i] = target_y - ty[i]       # the whole block of print stands higher or lower by the same amount, with the usual height: the page (a tilted book) is held by its text
        kinds[i] = "text"
    # A narrow block (a table, an exercise, a short passage) says where the column begins only if it is flush with one of its sides. How far the page itself
    # is moved is known from the full pages around it: the side that agrees with them holds the page, and if none does, the page goes with them. Moving
    # an indented block to the edge of the column pushed the page number off the sheet.
    # (Counted from the side of the picture that is steadier in this book: the one a hand or the page block widens now and then is no measure.)
    full_at = [i for i in range(n) if offs_x[i] is not None and medw and abs(widths_at[i] - medw) < 0.06 * medw]
    wide = [feats[p.key]["measure"]["W"] * scale[i] for i, p in enumerate(plist)]

    def unsteady(add):
        v = np.array([offs_x[i] + add[i] for i in full_at])
        return float(np.median(np.abs(v - np.median(v)))) if len(v) else np.inf
    fold = min(([0.0] * n, wide), key=unsteady)
    steady = unsteady(fold) < FLUSH * cw                          # (a book whose cut wanders says nothing about a single page)
    near = [offs_x[i] + fold[i] if i in full_at else None for i in range(n)]
    for i, p in enumerate(plist):
        if offs_x[i] is None or near[i] is not None or not steady:
            continue
        usual = _rolling_median(near, i, 8)
        if usual is None or abs(offs_x[i] - (usual := usual - fold[i])) < FLUSH * cw:
            continue
        right = medx + medw - feats[p.key]["measure"]["text_box"][2] * scale[i]
        offs_x[i] = right if abs(right - usual) < FLUSH * cw else usual
    # The running head stands on the same place of every page of a book. Where one was found, the page is held by it, not by the
    # top of its body (a first line, a heading or a figure there varies from page to page by a few millimetres).
    hy = [feats[p.key]["measure"]["header"][1] * scale[i] if feats[p.key]["measure"].get("header") and ty[i] is not None else None for i, p in enumerate(plist)]
    gaps = [ty[i] - hy[i] for i in range(n) if hy[i] is not None and ty[i] > hy[i]]
    heads = [v for v in hy if v is not None]
    if len(heads) >= 6 and len(gaps) >= 6:
        med_head, med_gap = float(np.median(heads)), float(np.median(gaps))
        # a head the page analysis missed (a page of figures, few lines): its first line then is the head itself and stands where the
        # heads of this book stand, clearly higher than a body starts - so it is held like the heads that were found
        for i, p in enumerate(plist):
            m = feats[p.key]["measure"]
            if hy[i] is None and ty[i] is not None and m.get("ptype") in ("text", "mixed") and m.get("text_box") and not m.get("header"):
                top = m["text_box"][1] * scale[i]
                if abs(top - med_head) < 0.012 * ch and med_gap > 0.03 * ch:     # (the body of the other pages starts clearly lower)
                    hy[i] = top
        for i, p in enumerate(plist):
            # (a book that lies lower or higher in the picture for a stretch has its heads there: what counts is the usual gap between head and body)
            if hy[i] is not None and offs_x[i] is not None and (abs(hy[i] - med_head) < 0.03 * ch or abs(ty[i] - hy[i] - med_gap) < 0.012 * ch):
                offs_y[i] = float(np.median(gy)) - med_gap - hy[i]
    # A page whose text top is far from the usual (a heading, a figure at the top, a guessed flat edge) cannot be held by its text. Where
    # the top edge of the paper was found, the paper itself is the anchor: the print stands on the same place of every sheet (to a
    # millimetre or two). The place is chosen so that the usual text top lands where the text-anchored pages put it.
    pitches = [feats[p.key]["measure"].get("pitch") for p in plist if feats[p.key]["measure"].get("pitch")]
    line_ = float(np.median(pitches)) if pitches else 0.02 * ch
    edge_ty = [ty[i] for i, p in enumerate(plist) if ty[i] is not None and feats[p.key]["model"]["edges"].get("top")
               and feats[p.key]["measure"]["ptype"] == "text" and abs(ty[i] - medy) < 1.5 * line_]
    if gx and len(edge_ty) >= 6:
        paper_top = float(np.median(gy)) - float(np.median(edge_ty))
        for i, p in enumerate(plist):
            if offs_y[i] is None and feats[p.key]["model"]["edges"].get("top") and feats[p.key]["measure"]["ptype"] in ("text", "mixed", "chapter"):
                offs_y[i] = paper_top
                kinds[i] = kinds[i] or "text"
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
        limit = 0.45 * cw if kinds[i] == "text" else 0.15 * cw
        offs_x[i] = float(np.clip(offs_x[i], -limit, limit))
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
            ext.append(_on_sheet(pl, tb))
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


def _centre(ok: list[Page], groups: dict, feats: dict, place: dict, cw: int, ch: int, by_rule: bool = False) -> None:
    """Puts the type area in the middle of the sheet and keeps every text block on it."""
    # centre the common text block on the sheet: one shift per side for all its pages, so their relation stays
    for plist in groups.values():
        boxes = []
        for p in plist:
            m = feats[p.key]["measure"]
            tb, pl = m.get("text_box"), place[p.key]
            if tb and m["ptype"] == "text":
                boxes.append(_on_sheet(pl, tb))
        if not boxes:
            continue
        B = np.array(boxes)
        # the usual width, not the right edges: a few boxes widened by a page stack or a thumb must not push a whole side over
        sx = cw / 2 - float(np.median(B[:, 0])) - float(np.median(B[:, 2] - B[:, 0])) / 2
        sy = 0.0 if by_rule else ch / 2 - (float(np.median(B[:, 1])) + float(np.percentile(B[:, 3], 80))) / 2      # (held by the line, the height is that of the book)
        for p in plist:
            place[p.key]["dx"] += sx
            place[p.key]["dy"] += sy
    # no page loses print to the common width: a text block that would reach over an edge is moved inwards
    for p in ok:
        m = feats[p.key]["measure"]
        tb, pl = m.get("print_box") or m.get("text_box"), place.get(p.key)
        if tb and pl and (feats[p.key]["measure"]["ptype"] in ("text", "mixed", "chapter") or by_rule):
            lo, hi = pl["dx"] + tb[0] * pl["scale"], pl["dx"] + tb[2] * pl["scale"]
            edge = 0.02 * cw
            if hi - lo <= cw - 2 * edge:
                pl["dx"] += max(0.0, edge - lo) - max(0.0, hi - (cw - edge))


def _place_turned(lay: dict, turned: list, feats: dict) -> dict:
    """Turned content: a landscape page of the book's own paper size, the content in its middle."""
    for p in turned:
        W, H = feats[p.key]["measure"]["W"], feats[p.key]["measure"]["H"]
        cw, ch = lay["canvas"]
        size = [max(ch, W), max(cw, H)] if cw and ch else [W, H]
        lay["place"][p.key] = {"scale": 1.0, "dx": float((size[0] - W) / 2), "dy": float((size[1] - H) / 2), "anchor": "paper", "canvas": size}
    return lay


def book_layout(pages: list[Page], feats: dict[str, dict], dpi: float, frozen: list | None = None, crop_to: str = "text", snap: str = "off") -> dict:
    """Compute target size and placement (scale, offset) of all pages so that nothing jumps.
    crop_to "text": the text blocks lie on the same place on every page (the type area stays put - the default).
    crop_to "paper": the pages follow their paper edges instead: the inner edge of a double page's halves sits on the gutter side of the sheet,
    the outer edge falls where the paper falls (nothing is cut away, the margin may vary by the real margin of the print).

    Book-wide layout: one canvas for all pages, then a placement per page.
    Sizes come from medians over reliably detected pages, so single outliers cannot distort the whole book.
    """
    special = [p for p in pages if feats.get(p.key, {}).get("ok") and feats[p.key]["measure"].get("mode") in ("fullbleed", "spread")]
    turned = [p for p in pages if feats.get(p.key, {}).get("ok") and feats[p.key]["measure"].get("turned") in (90, 270) and p not in special]
    sp_keys = {p.key for p in special + turned}
    ok = [p for p in pages if feats.get(p.key, {}).get("ok") and p.key not in sp_keys]
    if not ok:
        place0 = {p.key: {"scale": 1.0, "dx": 0.0, "dy": 0.0, "anchor": feats[p.key]["measure"]["mode"],
                          "canvas": [feats[p.key]["measure"]["W"], feats[p.key]["measure"]["H"]]} for p in special}
        big = max((pl["canvas"] for pl in place0.values()), key=lambda c: c[0] * c[1], default=[0, 0])
        return _place_turned({"canvas": list(big), "place": place0}, turned, feats)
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
        return _place_turned(_paper_layout(ok, special, feats, cw, ch, dpi, frozen), turned, feats)
    by_rule = _hold_by_rule(groups, feats)
    if by_rule:
        place, high, line_at = by_rule
        cw, ch = int(np.median([feats[p.key]["measure"]["W"] * place[p.key]["scale"] for p in ok])), int(round(high))
        for pl in place.values():
            pl["dx"] += cw / 2
            pl["dy"] += line_at
    else:
        for plist in groups.values():
            place.update(_anchor_side(plist, feats, cw, ch))
    cw, high_ = _fit_canvas(ok, feats, {k: dict(v) for k, v in place.items()} if by_rule else place, cw, ch)
    ch = ch if by_rule else high_
    frozen_used = False
    if frozen:           # a canvas fixed earlier (while scanning) keeps the renders valid, as long as everything fits
        fw, fh = int(frozen[0]), int(frozen[1])
        low = 0.97 if snap != "off" else 1.0           # a canvas set to a book format may be a little smaller than the measured one
        if low * cw <= fw <= 1.02 * cw / low and low * ch <= fh <= 1.02 * ch / low:
            cw, ch, frozen_used = fw, fh, True
    _centre(ok, groups, feats, place, cw, ch, bool(by_rule))
    if not by_rule:
        _level_sides(groups, feats, place)
    format_name = ""
    if frozen_used and snap != "off":
        fmt = next((n for n, (a, b) in FORMATS.items() if abs(cw * 25.4 / dpi - a) < 0.6 and abs(ch * 25.4 / dpi - b) < 0.6), "")
        format_name = fmt
    if snap != "off" and not frozen_used:
        cw, ch, format_name = snap_format(ok, feats, place, cw, ch, dpi, snap)
    if not by_rule:
        baseline_grid(ok, feats, place)
    # jitter (deviation of the text box from the group median, in mm)
    px_mm = dpi / 25.4
    jit = []
    for part, plist in groups.items():
        pos = []
        for p in plist:
            tb = feats[p.key]["measure"].get("text_box")
            if tb and feats[p.key]["measure"]["ptype"] == "text":
                pl = place[p.key]
                pos.append((p.key, pl["dx"] + tb[0] * pl["scale"], _on_sheet(pl, tb)[1]))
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
    for p in special:
        if feats[p.key]["measure"].get("mode_reason") in ("cover", "flap"):
            place[p.key]["cover"] = True
    for p in special:            # picture pages (not the covers and the spine) are cleared around their print
        if feats[p.key]["measure"].get("mode_reason") not in ("cover", "spine", "flap", "foldout") and (p.overrides or {}).get("mode") is None:
            place[p.key]["plate"] = True
    for p in ok:                 # outside this area a page of print holds only margin: rests of the mat or a hand go there
        m = feats[p.key]["measure"]
        if m.get("text_box") and m["ptype"] in ("text", "chapter"):
            place[p.key]["keep"] = m.get("print_box") or m["text_box"]
        elif m.get("ptype") == "blank" and m.get("edge_only"):
            place[p.key]["empty"] = True               # an empty page with rests of the mat or a clamp: they become paper
    return _place_turned({"canvas": [cw, ch], "place": place, "dpi": dpi, "frozen": frozen_used, "format": format_name,
            "jitter_median_mm": float(np.median(jit)) if jit else None,
            "jitter_p95_mm": float(np.percentile(jit, 95)) if jit else None}, turned, feats)
