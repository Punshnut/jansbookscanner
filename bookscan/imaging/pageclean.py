"""Per-page cleanup: outer edge, stray fragments, page-mode detection, clamp removal, crops for special pages."""
from __future__ import annotations

import cv2
import numpy as np

from .figures import print_mask

from .layout import measure_page  # noqa: F401  (re-exported for callers)


def _with_sparse_print(img: np.ndarray, near: list, box: list) -> list:
    """`near`, the box of the dense columns of print, widened again (within `box`) to print that stands thinly beside them: the page numbers of a contents
    page, the last columns of a table, the end of a title. Print goes on in the lines of the page: most of its marks stand level with marks of the same size
    inside the box. A remnant in the margin (the ruler of the mat, the cut edge of the book) does not."""
    H, W = img.shape[:2]
    if near[0] - box[0] < 0.01 * W and box[2] - near[2] < 0.01 * W:
        return near
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    bw = cv2.adaptiveThreshold(cv2.GaussianBlur(g, (3, 3), 0), 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 51, 18)
    n, _, st, _ = cv2.connectedComponentsWithStats(bw, connectivity=8)
    x, y, w, h, area = st[1:].T
    glyph = (h >= 0.005 * H) & (h <= 0.04 * H) & (w <= 0.08 * W) & (w >= 0.1 * h) & (area >= 0.12 * w * h) & (y > 0.02 * H) & (y + h < 0.98 * H)
    x, y, w, h = x[glyph], y[glyph], w[glyph], h[glyph]
    mid = y + h / 2
    word = np.zeros(len(x), bool)                             # marks that stand close together in a row make a word, whatever it stands level with (a caption beside a table, also one set sideways)
    for across in (True, False):
        rows = np.zeros((H, W), np.uint8)
        for a, b, c, d in zip(x, y, w, h):
            r = int(0.35 * max(c, d))
            cv2.rectangle(rows, (int(a) - (r if across else 0), int(b) - (0 if across else r)), (int(a + c) + (r if across else 0), int(b + d) + (0 if across else r)), 255, -1)
        lab = cv2.connectedComponents(rows, connectivity=4)[1][(y + h // 2), (x + w // 2)]
        long = np.zeros(len(x), bool)
        for i in np.unique(lab):
            own = lab == i
            if own.sum() >= 5:
                size, depth = (h[own], np.ptp(mid[own])) if across else (w[own], np.ptp(x[own] + w[own] / 2))
                long |= own & (depth < 1.2 * np.median(size))
        word |= long
    out = list(near)
    for side in (0, 1):
        beyond = (x + w / 2 < near[0]) & (x >= box[0] - 3) if side == 0 else (x + w / 2 > near[2]) & (x + w <= box[2] + 3)
        if not beyond.any():
            continue
        within = (x + w > near[0]) & (x < near[2])
        level = np.array([bool(((np.abs(mid[within] - mid[i]) < 0.35 * h[i]) & (h[within] > 0.6 * h[i]) & (h[within] < 1.7 * h[i])).any()) for i in np.flatnonzero(beyond)])
        if level.sum() < 3 or level.mean() < 0.6:
            level[:] = False
        level |= word[beyond]
        if not level.any():
            continue
        marks = np.flatnonzero(beyond)[level]
        out[2 * side] = int(x[marks].min()) if side == 0 else int((x + w)[marks].max())
    return out


def clean_outer_edge(img: np.ndarray, meas: dict, part: str) -> np.ndarray:
    """Clean the outer edge: page edge of the book block (grey stripes), table remnants, edge shadow beyond the text box.

    Only if the page has text and no picture reaches the border. The area starts well beyond the text
    (75 % of the way between text and page edge), i.e. where normally only blank paper is.
    """
    tb = meas.get("text_box")
    if not tb or meas.get("ptype") not in ("text", "chapter", "mixed") or meas.get("image_frac", 0) > 0.2:
        return img
    H, W = img.shape[:2]
    # the text box can take a remnant in the margin for print: where lines of print really stand is what counts
    columns = np.nonzero((print_mask(img) > 0).mean(axis=0) > 0.03)[0]
    if len(columns):
        near = [max(tb[0], int(columns[0])), tb[1], min(tb[2], int(columns[-1])), tb[3]]
        tb = _with_sparse_print(img, near, [min(tb[0], int(0.01 * W)), tb[1], max(tb[2], int(0.99 * W)), tb[3]])      # (up to the edge of the sheet: in a column of short lines the few long ones run past the measured box)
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
    out = np.where(keep_dark & (w < 0.999), img, out).astype(np.uint8)       # far out (w = 1) nothing is print: the grid of the mat goes too
    # skin, clamp or cover showing in the blank margin of a text page: colour has no business there, so it goes entirely
    colour = (cv2.cvtColor(img, cv2.COLOR_BGR2HSV)[..., 1] > 55).astype(np.uint8)
    colour[:, :] &= (w[0, :, 0] > 0).astype(np.uint8)[None, :]
    colour = cv2.dilate(colour, np.ones((15, 15), np.uint8))
    out[colour > 0] = 245
    return out


def wipe_mat_strips(img: np.ndarray, pictures: np.ndarray | None = None) -> tuple[np.ndarray, int]:
    """Wipe a wide, dark, bluish strip: the cutting mat showing where the page ends short of the picture's edge.

    Print is neutral grey; the mat is dark blue with a grid, a solid bar that is wide and a few lines high. Nothing that
    overlaps a picture is touched. Returns the image and how many strips were wiped.
    """
    H, W = img.shape[:2]
    f = 4
    small = cv2.resize(img, (W // f, H // f), interpolation=cv2.INTER_AREA)
    g = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    h, w = g.shape
    dark = cv2.morphologyEx((g < 95).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 9), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(dark)
    out, wiped = img.copy(), 0
    for i in range(1, n):
        x, y, bw, bh, a = st[i]
        if bw < 0.3 * w or bh < 0.015 * h or bh > 0.15 * h or a / (bw * bh) < 0.5:
            continue
        m = lab[y:y + bh, x:x + bw] == i
        reg = small[y:y + bh, x:x + bw].astype(np.float32)
        if reg[..., 0][m].mean() - reg[..., 2][m].mean() < 8:
            continue                                                     # neutral: print or a printed band
        if pictures is not None:
            pic = cv2.resize(pictures, (w, h), interpolation=cv2.INTER_NEAREST)[y:y + bh, x:x + bw]
            if (pic > 0).mean() > 0.2:
                continue
        pad = int(0.006 * H)
        y0, y1 = max(0, y * f - pad), min(H, (y + bh) * f + pad)
        x0, x1 = max(0, x * f - pad), min(W, (x + bw) * f + pad)
        ring = img[max(0, y0 - 4 * pad): min(H, y1 + 4 * pad), x0:x1].reshape(-1, 3)
        ring = ring[ring.min(axis=1) > 170]                              # the paper around it, not print or mat
        out[y0:y1, x0:x1] = np.median(ring, axis=0) if len(ring) > 50 else 245
        wiped += 1
    return out, wiped


def has_words(gray: np.ndarray, page_height: int, share: float = 0.0) -> bool:
    """Do words stand in this piece of the page? Letters of about the same height side by side, four and more without a wider gap. The mat's ruler has numbers of
    one or two digits far apart, and ticks. Asked before a strip at the head or the foot is wiped as a rest of the mat: print there (the running head, the
    imprint under the first page of a chapter, a footnote) always stays. share: how much of the ink has to be letters."""
    if min(gray.shape[:2]) < 4:
        return False
    n, _lab, st, _ = cv2.connectedComponentsWithStats((gray < 140).astype(np.uint8), connectivity=8)
    low, high = 0.003 * page_height, 0.014 * page_height
    small = [(x, y + h, w, h, a) for x, y, w, h, a in st[1:] if low <= h <= high and 0.25 * h <= w <= 2.5 * h]
    if sum(m[4] for m in small) < share * float(st[1:, cv2.CC_STAT_AREA].sum()):
        return False
    marks = sorted(m[:4] for m in small)
    letters, used = 0, set()
    if len(marks) >= 6 and float(np.median([h for *_x, h in marks])) < 0.004 * page_height:       # lower than the smallest print: the row of ticks along a ruler
        return False
    for i, (x, foot, w, h) in enumerate(marks):
        if i in used:
            continue
        chain, end, k = 1, x + w, i + 1
        while k < len(marks) and marks[k][0] - end <= 0.7 * high:
            x2, foot2, w2, h2 = marks[k]
            if k not in used and abs(foot2 - foot) <= 0.4 * max(h, h2) and x2 - end <= 0.45 * max(h, h2):      # (on one line, close by; lines may slope)
                used.add(k)
                chain, end, foot, h = chain + 1, max(end, x2 + w2), foot2, max(h, h2)
            k += 1
        letters += chain if chain >= 4 else 0
    return letters >= 6


def is_rule(marks: np.ndarray, page_height: int) -> bool:
    """Are these dark marks one printed line (under the running head, the lower side of a frame or table)? It is thin, just as thick all along and
    unbroken; a ruler of the mat has ticks, teeth or gaps. Only asked inside the print of the page."""
    thick = marks.astype(np.uint8).sum(axis=0)
    drawn = thick[thick > 0]
    if len(drawn) < 0.9 * len(thick):
        return False
    middle = float(np.median(drawn))
    return middle < 0.004 * page_height and float((drawn <= 2 * middle + 1).mean()) > 0.93


def _ends_in_rule(run: np.ndarray, page_height: int) -> bool:
    """Is the lowest mark of this strip one printed line over at least half the page (see is_rule)?"""
    n, lab, st, _ = cv2.connectedComponentsWithStats(run.astype(np.uint8), connectivity=8)
    if n < 2:
        return False
    i = 1 + int(np.argmax(st[1:, cv2.CC_STAT_WIDTH]))
    x, y, bw, bh = st[i, :4]
    lowest = y + bh >= st[1:, cv2.CC_STAT_TOP].max()                              # nothing but specks starts below it
    return bool(lowest and bw >= 0.5 * run.shape[1] and is_rule(lab[y:y + bh, x:x + bw] == i, page_height))


def wipe_ruler_strips(img: np.ndarray, gap_min: float = 0.02, join: float = 0.004, strict: bool = False) -> tuple[np.ndarray, int]:
    """Wipe what the cutting mat's ruler left above or below the page: a tall, wide run of ink at the border, then a gap.

    A running head or folio is a line or two of text (under 2.5 % of the page height) and a folio is narrow, so a run that is
    taller than 2.8 %, spans over half of the width, starts within 7 % of the border and is followed by blank paper is
    not print. The caller protects printed head bands and pictures.
    """
    H, W = img.shape[:2]
    f = 2
    g = cv2.cvtColor(cv2.resize(img, (W // f, H // f), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    h, w = g.shape
    band = int(0.14 * h)
    out, wiped = img.copy(), 0
    for top in (True, False):
        part = g[:band] if top else g[h - band:]
        ink = part < 130
        rows = ink.mean(axis=1) > 0.004
        runs, cur = [], None
        for y, on in enumerate(rows):
            if on:
                cur = [y, y] if cur is None else [cur[0], y]
            elif cur is not None and y - cur[1] > join * h:
                runs.append(tuple(cur))
                cur = None
        if cur is not None:
            runs.append(tuple(cur))
        if not runs:
            continue
        a, b = runs[0] if top else runs[-1]
        near = a if top else band - 1 - b                                   # distance of the run from the page border
        gap = (runs[1][0] - b if top else a - runs[-2][1]) if len(runs) > 1 else ((band - 1 - b) if top else a)        # (a run that reaches the end of the band is not followed by paper: a picture)
        xs = np.nonzero(ink[a:b + 1].any(axis=0))[0]
        narrow_ok = len(xs) > 0 and (xs[-1] - xs[0]) >= 0.15 * w and near <= 0.012 * h and (b - a + 1) <= 0.012 * h and gap >= gap_min * h      # a few dashes right at the border: rests of the mat's grid
        if len(xs) == 0 or gap < gap_min * h or ((xs[-1] - xs[0]) < 0.5 * w and not narrow_ok):
            continue
        if float(ink[a:b + 1, xs[0]:xs[-1] + 1].mean()) > 0.6:                 # a solid dark bar is no ruler (numerals and ticks leave most of it light)
            continue
        if strict and ((b - a + 1) > 0.07 * h or float(ink[a:b + 1, xs[0]:xs[-1] + 1].mean()) > 0.4):      # on a page of pictures only what is clearly a strip of marks: low, and sparse
            continue
        tall, at_border = (b - a + 1) >= 0.028 * h and near <= 0.07 * h, near <= 0.015 * h
        if top and tall and not at_border and _ends_in_rule(ink[a:b + 1], h):
            continue                                                            # a running head with its line below it is as high as a ruler
        if not (tall or at_border or narrow_ok):                                         # or a thin row of ticks right at the border
            continue
        if has_words(cv2.cvtColor(img[a * f: (b + 1) * f] if top else img[(h - band + a) * f: (h - band + b + 1) * f], cv2.COLOR_BGR2GRAY), H, share=0.6):      # (a ruler is mostly its long line)
            continue
        edge = (b + int(0.006 * h)) * f if top else (h - band + a - int(0.006 * h)) * f
        paper = np.array([245, 245, 245])
        ring = img[edge: edge + int(0.04 * H)] if top else img[max(0, edge - int(0.04 * H)): edge]
        ring = ring.reshape(-1, 3)
        ring = ring[ring.min(axis=1) > 170]
        tone = np.median(ring, axis=0) if len(ring) > 200 else paper
        if top:
            out[:edge] = tone
        else:
            out[edge:] = tone
        wiped += 1
    return out, wiped


def outside_to_paper(corr: np.ndarray, pm: np.ndarray | None, flat: np.ndarray | None = None, zone: float = 0.25, black: float = 55.0) -> np.ndarray:
    """What lies outside the page (the mat with its ruler and numbers, the table) at the border of the straightened picture becomes paper. The page mask says where the
    page ends; the filling of objects works only a little way in from it and leaves the white marks of the ruler (numerals, ticks on black). Only parts of the outside that
    reach the border of the picture count, and only in a zone of `zone` of the picture along each side: a gap inside the page mask is never touched. Only what is black
    (the mat: grey under `black` in `flat`, with the marks standing in it) goes; a printed grey band at the head of the page looks like the mat to the mask and stays."""
    if pm is None or pm.shape[:2] != corr.shape[:2] or not pm.any():
        return corr
    H, W = pm.shape[:2]
    out = (pm == 0).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(out, connectivity=4)
    keep = np.zeros_like(out)
    grey = cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY) if flat is not None and flat.shape[:2] == pm.shape[:2] else None
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if (x == 0 or y == 0 or x + w >= W or y + h >= H) and a >= 0.0005 * H * W:
            keep[lab == i] = 1
    near = np.zeros_like(keep)
    bx, by = int(W * zone), int(H * zone)
    near[:by] = near[H - by:] = 1
    near[:, :bx] = near[:, W - bx:] = 1
    keep &= near
    if grey is not None:                                          # only the black of the mat and what stands in it (the white numerals and ticks of the ruler): a printed grey band, also where the mask
        blk = ((grey < black) & (keep > 0)).astype(np.uint8)      # counts it as outside, is lighter than that and stays
        n, lab, st, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(blk, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13))), connectivity=8)
        big = np.zeros(n, np.uint8)
        for i in range(1, n):                                     # the mat is an area at the border; dark specks along white letters in a grey band are not (they became holes in the print)
            x, y, w, h, a = st[i]
            big[i] = a >= 0.0005 * H * W or (a >= 0.00002 * H * W and (x == 0 or y == 0 or x + w >= W or y + h >= H))
        keep &= big[lab]
    if grey is not None and keep.any():                           # the soft rim between the mat and the paper, a few pixels, goes with it: left alone it stood as a hairline along the page, and the
        k9 = np.ones((9, 9), np.uint8)                            # steps after this one no longer knew it for a strip of the mat. Only where paper follows at once: a printed band keeps its edge
        light = corr.mean(axis=2) > 190                           # (opened: the white letters of a band are no paper)
        rim = cv2.dilate(keep, k9) & cv2.dilate(cv2.morphologyEx(light.astype(np.uint8), cv2.MORPH_OPEN, k9), k9) & ~light
        keep |= (rim & (cv2.erode((pm > 0).astype(np.uint8), np.ones((7, 7), np.uint8)) == 0)).astype(np.uint8)
    keep = cv2.dilate(keep, np.ones((3, 3), np.uint8))
    if not keep.any():
        return corr
    paper = corr[(pm > 0) & (corr.mean(axis=2) > 190)]
    tone = np.median(paper, axis=0) if len(paper) > 500 else np.array([245, 245, 245])
    out_img = corr.copy()
    out_img[keep > 0] = tone.astype(np.uint8)
    return out_img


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

    Safety net after rendering. Works as an allow list: everything outside the protected boxes is suspect.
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
    strong = prot.copy()                                          # what is surely content: the text box
    # running-head/folio bands at top and bottom, as wide as the text box (even if not detected individually)
    x0b, x1b = max(0, int(tb[0] / f - 0.05 * w)), min(w, int(tb[2] / f + 0.05 * w))
    prot[int(0.03 * h): int(0.12 * h), x0b:x1b] = 1
    prot[int(0.88 * h): int(0.97 * h), x0b:x1b] = 1
    for key in ("header", "folio"):
        if meas.get(key):
            add(meas[key], int(0.06 * w), int(0.015 * h))
    for b in meas.get("image_boxes") or []:
        add(b, mx, my)
    for key in ("header", "folio"):
        if meas.get(key):
            x0, y0, x1, y1 = [int(v / f) for v in meas[key]]
            strong[max(0, y0 - int(0.015 * h)): min(h, y1 + int(0.015 * h)), max(0, x0 - int(0.06 * w)): min(w, x1 + int(0.06 * w))] = 1
    dark = (g < 150).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(dark, connectivity=8)
    rm = np.zeros((h, w), np.uint8)
    # print hangs together along the line: whatever touches the protected text across a letter or word gap is print
    _, words = cv2.connectedComponents(cv2.dilate(dark, np.ones((1, max(3, int(0.022 * w)) | 1), np.uint8)))
    printed = set(np.unique(words[(prot > 0) & (dark > 0)])) - {0}
    # per component, the word it belongs to and how many marks (and background) the word holds: worked out once for all
    # components (a look at the whole picture for each of the hundreds of components made this the slowest step)
    first = np.unique(lab.ravel(), return_index=True)[1]
    word_of = np.zeros(n, np.int64)
    word_of[np.unique(lab.ravel())] = words.ravel()[first]
    inw = words.ravel() > 0
    codes = np.unique(words.ravel()[inw].astype(np.int64) * (n + 1) + lab.ravel()[inw])
    per_word = np.bincount(codes // (n + 1))                       # distinct values of lab (the background counts) in each word
    ends = [tb] + [meas[key] for key in ("header", "folio", "print_box") if meas.get(key)]
    top, foot = min(b[1] for b in ends) / f, max(b[3] for b in ends) / f
    drop = []
    for i in range(1, n):
        x, y, bw, bh, a = st[i]
        w_i = int(word_of[i])
        if bw > 0.2 * w and bh < 0.03 * h and y >= top and y + bh <= foot and x >= x0b - 0.03 * w and x + bw <= x1b + 0.03 * w \
                and is_rule(lab[y:y + bh, x:x + bw] == i, h):
            continue                                          # the line under the running head stands alone, but between print
        in_band_only = float(strong[y:y + bh, x:x + bw].mean()) < 0.5       # in the generic header/footer band, not in text
        loner = in_band_only and int(per_word[w_i]) < 4      # fewer than 3 marks around it: no word
        if bh < 0.025 * h and bw < 0.08 * w and w_i in printed and not loner:
            continue
        if a < 14:
            continue
        sub = prot[y:y + bh, x:x + bw]
        inside = float(sub.mean())
        if inside > 0.5 and not loner:
            continue
        frac = a / (h * w)
        box = [int(x * f), int(y * f), int((x + bw) * f), int((y + bh) * f)]
        if frac < 0.012:
            drop.append(i)
            info["removed"] += 1
            info["removed_area"] += frac
        else:
            info["left"] += 1
            info["left_area"] += frac
            info["boxes"].append(box)
    if drop:
        rm[np.isin(lab, drop)] = 1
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
    # a clamp or a weight is small and stands at the border: it goes even when something else made the total large (the ruler and the
    # mat at the sides of a page turned sideways)
    n, lab, st, _ = cv2.connectedComponentsWithStats((obj > 0).astype(np.uint8), 8)
    m = max(2, int(0.03 * W))
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if w * h <= 0.06 * H * W and a >= 0.5 * w * h and (x <= m or y <= m or x + w >= W - m or y + h >= H - m) and w < 0.3 * W and h < 0.4 * H:
            out[lab == i] = obj[lab == i]
    return out, True


def _clamp_like(flat: np.ndarray, lab: np.ndarray, i: int, x: int, y: int, w: int, h: int, area: int) -> bool:
    """An object that is black with red or orange in it, long and thin, or small with a good deal of both: a clamp or a weight, whatever it is
    attached to. Print and pictures are not like that."""
    H, W = lab.shape[:2]
    if area > 0.04 * H * W:
        return False
    thin = max(w, h) >= 2.5 * min(w, h)
    hsv = cv2.cvtColor(flat[y:y + h, x:x + w], cv2.COLOR_BGR2HSV)
    m = lab[y:y + h, x:x + w] == i
    if int(m.sum()) < 400:
        return False
    hh, ss, vv = hsv[..., 0][m], hsv[..., 1][m], hsv[..., 2][m]
    red = float(((ss > 140) & (vv > 110) & ((hh < 12) | (hh > 168))).mean())
    dark = float((vv < 70).mean())
    return (thin and red >= 0.03 and dark >= 0.2) or (area <= 0.02 * H * W and red >= 0.15 and dark >= 0.15)     # the arm, or the red head with its black


def clamp_mask(obj: np.ndarray, flat: np.ndarray) -> np.ndarray:
    """The objects of the mask that are clamps or weights by their looks (see `_clamp_like`): later steps that protect pictures must not give
    them back (a red and black clamp looks like a coloured picture to them)."""
    out = np.zeros(obj.shape[:2], np.uint8)
    if obj is None or not obj.any() or flat.shape[:2] != obj.shape[:2]:
        return out
    n, lab, st, _ = cv2.connectedComponentsWithStats((obj > 0).astype(np.uint8), 8)
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if _clamp_like(flat, lab, i, x, y, w, h, a):
            out[lab == i] = 255
    return out


def prune_interior(obj: np.ndarray, inset: float = 0.12, flat: np.ndarray | None = None) -> tuple[np.ndarray, int]:
    """Weights/clamps/fingers sit at the edge, never in the middle of text or a picture: candidates lying completely in
    the interior (distance to the page edge > inset) are very probably picture content and are not masked. Except a long thin black
    object with red in it (`flat` given): that is a clamp that hangs into the page from the mat."""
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
            if flat is not None and flat.shape[:2] == (H, W) and _clamp_like(flat, lab, i, x, y, w, h, a):
                continue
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
    ink = (cv2.cvtColor(sm, cv2.COLOR_BGR2GRAY) < 110).mean(axis=0)     # a line of print crosses a column here and there
    printed = (ink > 0.004) & (ink < 0.4)                                # (a shadow or mat fills it)
    cols, printed = (colored[::-1], printed[::-1]) if side == "right" else (colored, printed)
    n = 0
    while n < lim and cols[n] < 0.04 and not printed[n: n + 3].all():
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
    """Clamps/weights at the border of a coloured page: strongly red or almost black blobs touching the image border.

    Blob filter for clamp remnants: only compact red or near-black shapes close to the border qualify.
    """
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
        # a clamp seen from the side: a narrow strip along the border, black handles with a red tip
        side = (x <= 1 or x + w >= ww - 1) and w < 0.07 * ww and float(red[lab == i].mean()) >= 0.1
        if not near or (fill < 0.35 and not side):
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


def attached_to_outside(obj: np.ndarray, page_mask: np.ndarray) -> np.ndarray:
    """The parts of the object mask that are connected to something outside the page (a clamp whose arm lies on the mat):
    after the part outside the page is cut off, such an object looks like an island on the page and would be taken for
    content. This mask keeps it known."""
    if obj is None or page_mask is None or obj.shape[:2] != page_mask.shape[:2] or not obj.any():
        return np.zeros(obj.shape[:2], np.uint8)
    n, lab = cv2.connectedComponents((obj > 0).astype(np.uint8), connectivity=8)
    outside = cv2.dilate((page_mask == 0).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    touching = np.unique(lab[outside & (obj > 0)])
    touching = touching[touching > 0]
    return (np.isin(lab, touching).astype(np.uint8)) * 255


def gutter_squeeze(flat: np.ndarray, part: str) -> float | None:
    """How much the letters are compressed towards the gutter after dewarping: median letter width in the last 12 % of the
    page (gutter side) divided by the middle of the page. 1.0 = even; a book opened very wide leaves the letters at the
    fold squeezed (the dewarping cannot undo a very steep page). None if there is too little text to say."""
    if part not in ("L", "R"):
        return None
    g = cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY)
    H, W = g.shape
    f = 2
    sm = cv2.resize(g, (W // f, H // f), interpolation=cv2.INTER_AREA)
    h, w = sm.shape
    ink = cv2.adaptiveThreshold(sm, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 15)
    n, lab, st, cen = cv2.connectedComponentsWithStats(ink, 8)
    ok = (st[:, cv2.CC_STAT_HEIGHT] > 0.006 * h) & (st[:, cv2.CC_STAT_HEIGHT] < 0.03 * h) & (st[:, cv2.CC_STAT_WIDTH] < 0.05 * w) & (st[:, cv2.CC_STAT_AREA] > 6)
    ok[0] = False
    x = cen[:, 0] / w
    gutter = x > 0.88 if part == "L" else x < 0.12
    middle = (x > 0.35) & (x < 0.65)
    a, b = ok & gutter, ok & middle
    if a.sum() < 25 or b.sum() < 60:
        return None
    return float(np.median(st[a, cv2.CC_STAT_WIDTH]) / max(1.0, np.median(st[b, cv2.CC_STAT_WIDTH])))


def text_columns(flat: np.ndarray) -> dict:
    """Is the text set in one or two columns? Looks for a vertical gap in the middle of the page that stays free of print over
    most text rows. Returns {"columns": 1|2, "gap": [x0, x1] (share of the width) or None}. Only the print counts, not pictures.

    Column detection via the vertical projection profile of glyph sized components in the middle of the page.
    """
    g = cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY)
    H, W = g.shape
    f = 3
    sm = cv2.resize(g, (W // f, H // f), interpolation=cv2.INTER_AREA)
    h, w = sm.shape
    ink = cv2.adaptiveThreshold(sm, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 25, 14) > 0
    n, lab, st, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8), 8)
    ok = (st[:, cv2.CC_STAT_HEIGHT] > 0.004 * h) & (st[:, cv2.CC_STAT_HEIGHT] < 0.03 * h) & (st[:, cv2.CC_STAT_WIDTH] < 0.05 * w)
    ok[0] = False
    ink = np.isin(lab, np.nonzero(ok)[0])
    body = ink[int(h * 0.08): int(h * 0.92)]
    rows = body.sum(axis=1) > 3
    if rows.sum() < 0.25 * body.shape[0]:
        return {"columns": 1, "gap": None}
    prof = body[rows].mean(axis=0)                                 # ink share per column over the text rows
    prof = np.convolve(prof, np.ones(3) / 3, "same")
    x0, x1 = int(w * 0.30), int(w * 0.70)
    free = prof[x0:x1] < 0.012
    best, cur = None, None
    for i, v in enumerate(free):
        if v:
            cur = [i, i] if cur is None else [cur[0], i]
        elif cur is not None:
            if best is None or cur[1] - cur[0] > best[1] - best[0]:
                best = cur
            cur = None
    if cur is not None and (best is None or cur[1] - cur[0] > best[1] - best[0]):
        best = cur
    if best is None or (best[1] - best[0]) < 0.025 * w:
        return {"columns": 1, "gap": None}
    a, b = x0 + best[0], x0 + best[1]
    left, right = prof[:a].sum(), prof[b:].sum()
    if min(left, right) < 0.3 * max(left, right):                  # one side is empty: a margin, not a column gap
        return {"columns": 1, "gap": None}
    return {"columns": 2, "gap": [round(a / w, 3), round(b / w, 3)]}


def gutter_ink(flat: np.ndarray, part: str) -> float:
    """Share of dark print in the outermost 0.4 % of the page at the gutter side (middle rows): letters that touch the cut."""
    g = cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY)
    H, W = g.shape
    sw = max(2, int(W * 0.004))
    strip = g[int(H * 0.15): int(H * 0.85), W - sw:] if part == "L" else g[int(H * 0.15): int(H * 0.85), :sw]
    return float((strip < 120).mean())


def wipe_ruler_sides(img: np.ndarray) -> tuple[np.ndarray, int]:
    """The same for the left and right border of a page that was turned as a whole (a table printed sideways): the mat's
    ruler then lies beside the page, often slanted and close to the running head, so a smaller gap is enough."""
    r, n = wipe_ruler_strips(cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE), gap_min=0.012, join=0.018)       # left and right come to top and bottom
    return cv2.rotate(r, cv2.ROTATE_90_COUNTERCLOCKWISE), n


def wipe_above_band(img: np.ndarray) -> tuple[np.ndarray, int]:
    """A printed dark band across the top of the page (a chapter opening, a bibliography head) is part of the book, but what
    lies above it never is: the mat's ruler with its numbers. Everything above the band's upper edge is paper."""
    H, W = img.shape[:2]
    g = cv2.cvtColor(img[: int(0.12 * H)], cv2.COLOR_BGR2GRAY)
    dark = (g < 110).mean(axis=1) > 0.6
    need = max(4, int(0.012 * H))
    y0 = next((y for y in range(len(dark) - need) if dark[y:y + need].all()), None)
    if y0 is None or y0 < 0.004 * H:
        return img, 0
    above = cv2.cvtColor(img[: y0 - 1], cv2.COLOR_BGR2GRAY)
    if (above < 150).mean() < 0.003 or has_words(above, H):      # nothing there but paper, or the running head: then the dark thing below it is a picture
        return img, 0
    pix = img[g.shape[0]:].reshape(-1, 3)[:: 97]
    pix = pix[pix.min(axis=1) > 170]
    tone = np.median(pix, axis=0) if len(pix) > 200 else np.array([245, 245, 245])
    out = img.copy()
    out[: y0 - 1] = tone
    return out, 1


def wipe_foot_streaks(img: np.ndarray) -> tuple[np.ndarray, int]:
    """Thin dark dashes along the foot of the page, below the last print and with nothing above them: the edge of the sheet or of the mat
    that the straightening left in the picture (Kryptographie 116_R, 127_R). Only long, thin, isolated lines in the lowest 12 % go; a rule
    that belongs to the print (a table's bottom line, a footnote rule) has print above or right below it and stays."""
    H, W = img.shape[:2]
    top = int(0.88 * H)
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    dark = (g[top:] < 110).astype(np.uint8)
    lines = cv2.morphologyEx(dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(15, int(0.03 * W)), 1)))
    if not lines.any():
        return img, 0
    n, lab, st, _ = cv2.connectedComponentsWithStats(lines, connectivity=8)
    out, removed = img, 0
    pix = img[: int(0.6 * H)].reshape(-1, 3)[:: 211]
    pix = pix[pix.min(axis=1) > 170]
    tone = np.median(pix, axis=0) if len(pix) > 200 else np.array([245, 245, 245])
    for i in range(1, n):
        x, y, w, h, _a = st[i]
        if w < 0.03 * W or h > 0.012 * H:
            continue
        y += top
        above = (g[max(0, y - int(0.05 * H)): max(0, y - int(0.008 * H)), max(0, x - int(0.05 * W)): x + w + int(0.05 * W)] < 110).mean()
        if above > 0.002 or has_words(g[min(H, y + h + 2): y + h + int(0.05 * H), max(0, x - int(0.05 * W)): x + w + int(0.3 * W)], H):      # print stands above it, or right below it (a footnote, the caption of a framed picture): the line belongs to the page
            continue
        if out is img:
            out = img.copy()
        pad = max(2, int(0.004 * H))
        out[max(0, y - pad): y + h + pad, max(0, x - 2): x + w + 2] = tone
        removed += 1
    return out, removed
