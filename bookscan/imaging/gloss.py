"""Glossy pages and book covers: detect glare, remove it with a second capture, straighten a closed book."""
from __future__ import annotations

import cv2
import numpy as np

from .figures import figure_mask
from .geometry import paper_mask
from ..capture.presence import _skin_from_outside
from ..capture.quality import book_mask

GLARE_SHARE = 0.002      # share of a page that is blown out: matte paper under the lamp stays far below
GLARE_WORTH_IT = 0.006   # less than this left over is not worth bothering the user ...
GLARE_MAX_SHOTS = 6      # ... or after this many


def glare_map(img: np.ndarray) -> np.ndarray:
    """Pixels blown out by a reflection. White print is blown out too, but ends sharply; a reflection has a soft
    bright fringe - that is how the two are told apart."""
    low = img.min(axis=2)
    m = (low >= 246).astype(np.uint8)
    k = max(3, img.shape[1] // 600) | 1
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((k, k), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, 8)
    out = np.zeros(m.shape, np.uint8)
    r = max(3, img.shape[1] // 250)
    ring_k = np.ones((2 * r + 1, 2 * r + 1), np.uint8)
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if a < (img.shape[1] / 160) ** 2:                      # specks and single letters
            continue
        x0, y0, x1, y1 = max(0, x - 2 * r), max(0, y - 2 * r), min(img.shape[1], x + w + 2 * r), min(img.shape[0], y + h + 2 * r)
        blob = (lab[y0:y1, x0:x1] == i).astype(np.uint8)
        ring = (cv2.dilate(blob, ring_k) > 0) & (cv2.dilate(blob, np.ones((3, 3), np.uint8)) == 0)
        if ring.any() and np.percentile(low[y0:y1, x0:x1][ring], 40) > 165:
            out[y0:y1, x0:x1][blob > 0] = 255
    return out


def glare_share(img: np.ndarray, layout: str = "double") -> dict:
    """Share of blown-out pixels per page of a capture, e.g. {"L": 0.0, "R": 0.012}."""
    mask, _ = book_mask(img, 960)
    small = cv2.resize(img, (mask.shape[1], mask.shape[0]), interpolation=cv2.INTER_AREA)
    g = glare_map(small) > 0
    _, xs = np.where(mask > 0)
    if len(xs) < 500:
        return {}
    x0, x1 = int(xs.min()), int(xs.max())
    halves = {"L": (x0, (x0 + x1) // 2), "R": ((x0 + x1) // 2, x1)} if layout == "double" else {"F": (x0, x1)}
    out = {}
    for part, (a, b) in halves.items():
        area = mask[:, a:b] > 0
        if area.sum() > 500:
            out[part] = round(float(g[:, a:b][area].mean()), 4)
    return out


def same_print(a: np.ndarray, wb: np.ndarray, covered: np.ndarray) -> np.ndarray | None:
    """Where the aligned second shot shows the same print as the first (share 0..1 per place), None if it does not at all.
    A turned page or a page that bulged differently would otherwise come through as a second, faint text."""
    k = 1600 / a.shape[1]
    ga, gb = (cv2.resize(cv2.cvtColor(x, cv2.COLOR_BGR2GRAY), None, fx=k, fy=k, interpolation=cv2.INTER_AREA) for x in (a, wb))
    seen = cv2.resize((covered > 0).astype(np.uint8), (ga.shape[1], ga.shape[0]), interpolation=cv2.INTER_NEAREST)
    # where light has washed the print out of one shot, the two cannot be compared: that is what gets repaired
    lum_a, lum_b = (cv2.GaussianBlur(x, (0, 0), 9).astype(np.float32) for x in (ga, gb))
    washed = (np.abs(lum_a - lum_b - np.median((lum_a - lum_b)[seen > 0])) > 18).astype(np.uint8)
    seen = seen & (1 - cv2.dilate(washed, np.ones((21, 21), np.uint8)))
    ia, ib = (cv2.adaptiveThreshold(x, 1, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 25, 18) & seen for x in (ga, gb))
    near_a, near_b = (cv2.dilate(x, np.ones((5, 5), np.uint8)) for x in (ia, ib))
    found = (ia & near_b).astype(np.float32) + (ib & near_a)          # print of one that the other has too
    total = ia.astype(np.float32) + ib
    if total.sum() < 200:
        return np.ones(a.shape[:2], np.float32)
    # reflections wipe out print in one of the shots, so the whole-page figure is judged generously
    if found.sum() / total.sum() < 0.45:
        return None
    f, t = (cv2.boxFilter(x, -1, (101, 101), normalize=False) for x in (found, total))
    share = np.where(t > 40, f / np.maximum(t, 1), 1.0)
    good = np.clip((share - 0.4) / 0.2, 0, 1).astype(np.float32)
    return cv2.resize(good, (a.shape[1], a.shape[0]), interpolation=cv2.INTER_LINEAR)


def blend_patches(a: np.ndarray, wb: np.ndarray, covered: np.ndarray, width: int | None = None, same: bool = False) -> tuple[np.ndarray, float]:
    """Fill the reflections of `a` with what the aligned picture `wb` shows there, the tone carried in smoothly.
    `covered` marks where `wb` has content, `width` the scale of the spots. Returns (picture, share replaced).

    Glare repair by patching from a second, aligned exposure, with tone matching to avoid visible seams.
    """
    glare = glare_map(a)
    if not glare.any():
        return a, 0.0
    k = max(5, (width or a.shape[1]) // 150) | 1
    # the reflection reaches further than the blown-out core: everything clearly brighter than in the second shot
    # and connected to it
    lum_a = cv2.GaussianBlur(cv2.cvtColor(a, cv2.COLOR_BGR2GRAY), (k, k), 0).astype(np.float32)
    lum_b = cv2.GaussianBlur(cv2.cvtColor(wb, cv2.COLOR_BGR2GRAY), (k, k), 0).astype(np.float32)
    far = (covered > 0) & (cv2.dilate(glare, np.ones((8 * k + 1, 8 * k + 1), np.uint8)) == 0)
    offset = float(np.median((lum_a - lum_b)[far])) if far.any() else 0.0
    brighter = (((lum_a - lum_b - offset) > 14) & (covered > 0)).astype(np.uint8)
    n, lab = cv2.connectedComponents(brighter | (glare > 0).astype(np.uint8))
    hit = np.unique(lab[glare > 0])
    halo = np.isin(lab, hit[hit > 0]).astype(np.uint8) * 255
    halo &= cv2.dilate(glare, np.ones((8 * k + 1, 8 * k + 1), np.uint8))
    halo = cv2.dilate(halo, np.ones((2 * k + 1, 2 * k + 1), np.uint8))
    use = (halo > 0) & (covered > 0) & (glare_map(wb) == 0)
    if not use.any():
        return a, 0.0
    # carry the difference in tone at the border of the patch smoothly into it (no visible patch)
    f = 8
    size_s = (a.shape[1] // f, a.shape[0] // f)
    diff = cv2.resize(a, size_s, interpolation=cv2.INTER_AREA).astype(np.float32) - cv2.resize(wb, size_s, interpolation=cv2.INTER_AREA)
    hole = cv2.resize(((halo > 0) | (covered == 0)).astype(np.uint8) * 255, size_s, interpolation=cv2.INTER_NEAREST)
    hole = cv2.dilate(hole, np.ones((3, 3), np.uint8))
    enc = np.clip(diff + 128, 0, 255).astype(np.uint8)
    smooth = cv2.GaussianBlur(cv2.inpaint(enc, hole, 5, cv2.INPAINT_TELEA), (0, 0), 3).astype(np.float32) - 128
    wb = np.clip(wb.astype(np.float32) + cv2.resize(smooth, (a.shape[1], a.shape[0]), interpolation=cv2.INTER_LINEAR), 0, 255)
    w = cv2.GaussianBlur(use.astype(np.float32), (k, k), 0)[..., None]
    w[covered == 0] = 0
    if same:                                    # two shots of one page (not the next stretch of a spine)
        agree = same_print(a, wb.astype(np.uint8), covered)
        if agree is None:
            return a, 0.0
        w *= agree[..., None]
    out = a.astype(np.float32) * (1 - w) + wb * w
    return np.clip(out, 0, 255).astype(np.uint8), float((use & (glare > 0)).sum() / max(1, (glare > 0).sum()))


def merge_glare(a: np.ndarray, b: np.ndarray, on_book: bool = True) -> tuple[np.ndarray, float]:
    """Capture `a` with its reflections replaced by what capture `b` (book or lamp moved a little) shows there.

    b is aligned to a by image features. Returns (image, share of a's glare that could be replaced).
    """
    glare = glare_map(a)
    if not glare.any():
        return a, 0.0
    sc = 1600 / a.shape[1]
    ga, gb = (cv2.cvtColor(cv2.resize(x, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY) for x in (a, b))
    orb = cv2.ORB_create(6000)
    # align on the book only: the mat stays where it is while the book moves, and would win
    area = []
    for x in (ga, gb):
        area.append(cv2.dilate(paper_mask(cv2.cvtColor(x, cv2.COLOR_GRAY2BGR)), np.ones((15, 15), np.uint8)) if on_book else None)
    ka, da = orb.detectAndCompute(ga, area[0])
    kb, db = orb.detectAndCompute(gb, area[1])
    if da is None or db is None:
        return a, 0.0
    matches = sorted(cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(da, db), key=lambda m: m.distance)[:800]
    if len(matches) < 20:
        return a, 0.0
    pa = np.float32([ka[m.queryIdx].pt for m in matches]) / sc
    pb = np.float32([kb[m.trainIdx].pt for m in matches]) / sc
    H, inliers = cv2.findHomography(pb, pa, cv2.RANSAC, 4.0)
    if H is None or inliers is None or inliers.sum() < 15:
        return a, 0.0
    size = (a.shape[1], a.shape[0])
    wb = cv2.warpPerspective(b, H, size, flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT)
    covered = cv2.warpPerspective(np.full(b.shape[:2], 255, np.uint8), H, size, flags=cv2.INTER_NEAREST)
    return blend_patches(a, wb, covered, same=True)



def combine_glare(images: list[np.ndarray], cover: bool = False) -> tuple[np.ndarray, float]:
    """One picture from several shots of the same page with the reflections in different places.

    The first shot gives the geometry; every further one fills what is still blown out. A closed book (`cover`) is
    straightened shot by shot first. Returns (image, share of it that is still blown out - no shot shows that part).
    """
    if cover:
        images = [flatten_cover(x) for x in images]
    out = images[0]
    for other in images[1:]:
        out, _ = merge_glare(out, other, on_book=not cover)
    return out, float((glare_map(out) > 0).mean())


def _quad_of(mask: np.ndarray) -> tuple[float, np.ndarray] | None:
    """(how rectangular, four corners) of the largest blob."""
    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cnts:
        return None
    c = max(cnts, key=cv2.contourArea)
    if cv2.contourArea(c) < 0.08 * mask.size:
        return None
    # the corners are the outline points reaching furthest into the four diagonals of the book's own axes
    (cx, cy), _, angle = cv2.minAreaRect(c)
    a = np.radians((angle + 45) % 90 - 45)
    pts = c.reshape(-1, 2).astype(np.float32)
    u = (pts[:, 0] - cx) * np.cos(a) + (pts[:, 1] - cy) * np.sin(a)
    v = -(pts[:, 0] - cx) * np.sin(a) + (pts[:, 1] - cy) * np.cos(a)
    q = np.float32([pts[i] for i in ((-u - v).argmax(), (u - v).argmax(), (u + v).argmax(), (-u + v).argmax())])
    sides = [float(np.linalg.norm(q[(k + 1) % 4] - q[k])) for k in range(4)]
    if min(sides) < 10:
        return None
    # a book is a rectangle: the blob fills its quad, and opposite sides are about as long as each other
    fill = cv2.contourArea(c) / max(1.0, cv2.contourArea(q))
    skew = max(abs(sides[0] - sides[2]) / max(sides[0], sides[2]), abs(sides[1] - sides[3]) / max(sides[1], sides[3]))
    return 1.0 - abs(1.0 - fill) - 2.0 * skew, q


def _colour_mask(small: np.ndarray) -> np.ndarray | None:
    """What differs in colour from the surroundings (the ring along the picture's border): the closed book on the mat.
    Grid lines are thinner than the opening and go; clamps and hands that touch the book are cut off by it too."""
    lab = cv2.cvtColor(cv2.morphologyEx(cv2.medianBlur(small, 5), cv2.MORPH_OPEN, np.ones((9, 9), np.uint8)), cv2.COLOR_BGR2LAB).astype(np.float32)
    H, W = lab.shape[:2]
    ring = np.ones((H, W), bool)
    ring[H // 12: -H // 12, W // 12: -W // 12] = False
    around = np.median(lab[ring], axis=0)
    # colour counts more than brightness: a lamp makes the mat lighter, not bluer
    dist = np.sqrt((0.1 * (lab[..., 0] - around[0])) ** 2 + (lab[..., 1] - around[1]) ** 2 + (lab[..., 2] - around[2]) ** 2)
    mask = (dist > 18).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((25, 25), np.uint8))
    n, lab_, st, _ = cv2.connectedComponentsWithStats(mask)
    if n < 2:
        return None
    best = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
    part = (lab_ == best).astype(np.uint8) * 255
    cnt = cv2.findContours(part, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
    cv2.drawContours(part, cnt, -1, 255, -1)          # print of another colour inside the cover belongs to it
    return part


def crop_to_colour(img: np.ndarray) -> np.ndarray:
    """A standing spine cut out of its surroundings: what differs in colour from the mat, without the hands that hold it."""
    sc = 640 / img.shape[1]
    small = cv2.resize(img, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA)
    mask = _colour_mask(small)
    if mask is None:
        return img
    ycc = cv2.cvtColor(small, cv2.COLOR_BGR2YCrCb)
    skin = ((ycc[..., 1] > 138) & (ycc[..., 1] < 180) & (ycc[..., 2] > 80) & (ycc[..., 2] < 135) & (ycc[..., 0] > 60)).astype(np.uint8) * 255
    mask[cv2.dilate(skin, np.ones((7, 7), np.uint8)) > 0] = 0
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((15, 15), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(mask)
    if n < 2:
        return img
    x, y, w, h = st[1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA])), :4]
    # only a clear find counts: tall and narrow, a good part of the picture's height
    if h < 0.45 * small.shape[0] or w > 0.5 * h:
        return img
    return img[int(y / sc): int((y + h) / sc), int(x / sc): int((x + w) / sc)]


def cover_quad(img: np.ndarray, quick: bool = False) -> np.ndarray | None:
    """The four corners of a closed book (any colour) on the mat: top-left, top-right, bottom-right, bottom-left.

    The segmentation is tried with several settings (mat lines and lamp halo mislead single ones); the most
    rectangular result wins.

    Ensemble of GrabCut runs with different settings, because no single one survives both mat lines and lamp halo.
    """
    sc = 640 / img.shape[1]
    small = cv2.resize(img, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA)
    H, W = small.shape[:2]
    best: tuple[float, np.ndarray] | None = None
    # where colours really change (thin mat lines removed): the sides of the book must lie there
    soft = cv2.medianBlur(small, 7)
    edges = np.max([cv2.Canny(soft[..., k], 30, 90) for k in range(3)], axis=0)
    edges = cv2.dilate(edges, np.ones((5, 5), np.uint8))
    tries = ((7, 0.08), (11, 0.15), (15, 0.22), (5, 0.18), (9, 0.25))
    plain = _colour_mask(small)                         # a cover that differs in colour from the mat is found by that alone
    got = _quad_of(plain) if plain is not None else None
    if got and got[0] > 0.75:
        return got[1] / sc
    for thin, mx in tries[:1] if quick else tries:        # quick: an approximation for live decisions
        # an opening removes everything thin and bright: the grid lines and print of a cutting mat
        clean = cv2.morphologyEx(small, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (thin, thin)))
        mask = np.zeros((H, W), np.uint8)
        rect = (int(W * mx), int(H * 0.04), int(W * (1 - 2 * mx)), int(H * 0.92))
        bgd, fgd = np.zeros((1, 65)), np.zeros((1, 65))
        cv2.setRNGSeed(1)
        cv2.grabCut(clean, mask, rect, bgd, fgd, 3 if quick else 8, cv2.GC_INIT_WITH_RECT)
        fg = np.isin(mask, (cv2.GC_FGD, cv2.GC_PR_FGD)).astype(np.uint8) * 255
        # spurs along mat lines must not become corners
        fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, np.ones((31, 31), np.uint8))
        got = _quad_of(fg)
        if got:
            q = got[1]
            support = []
            for k in range(4):
                p = q[k] + (q[(k + 1) % 4] - q[k]) * np.linspace(0.05, 0.95, 80)[:, None]
                p = np.clip(np.rint(p).astype(int), 0, (W - 1, H - 1))
                support.append(float((edges[p[:, 1], p[:, 0]] > 0).mean()))
            score = got[0] + float(np.mean(support)) + min(support)
            if best is None or score > best[0]:
                best = (score, q)
            if score > 2.75:                      # clearly a rectangle with all sides on edges: no more tries
                break
    return best[1] / sc if best else None


def flatten_cover(img: np.ndarray, quick: bool = False) -> np.ndarray:
    """A closed book as one straight page; without a clear outline the capture stays as it is."""
    q = cover_quad(img, quick)
    if q is None:
        return img
    w = int(round((np.linalg.norm(q[1] - q[0]) + np.linalg.norm(q[2] - q[3])) / 2))
    h = int(round((np.linalg.norm(q[3] - q[0]) + np.linalg.norm(q[2] - q[1])) / 2))
    M = cv2.getPerspectiveTransform(q, np.float32([[0, 0], [w, 0], [w, h], [0, h]]))
    return cv2.warpPerspective(img, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


# ---------------------------------------------------------------- lamp cones on glossy picture pages

CONE_WORTH_IT = 0.04       # share of the pictures under a lamp reflection that justifies a second shot


HAZE_ABOVE_PAPER = 35      # grey levels a lamp reflection is brighter than the paper around the picture
PICTURE_WORTH_IT = 0.08    # printed pictures above this share of the book: glossy plates glare, take a second shot


def _book_pictures(img: np.ndarray) -> tuple[np.ndarray, np.ndarray] | None:
    """(the book cut out of a capture, mask of its printed pictures)."""
    small = cv2.resize(img, (1200, int(img.shape[0] * 1200 / img.shape[1])), interpolation=cv2.INTER_AREA)
    ys, xs = np.nonzero(paper_mask(small))
    if len(xs) < 1000:
        return None
    book = small[ys.min():ys.max(), xs.min():xs.max()]
    pictures = figure_mask(book) > 0
    hands = _skin_from_outside(img)                 # a hand holding the pages is no printed picture, and skin is no glare
    if hands.any():
        hands = cv2.dilate(cv2.resize(hands, (small.shape[1], small.shape[0]), interpolation=cv2.INTER_NEAREST), np.ones((31, 31), np.uint8))
        pictures &= hands[ys.min():ys.max(), xs.min():xs.max()] == 0
    return book, pictures


def picture_share(img: np.ndarray) -> float:
    """Share of the book covered by printed pictures."""
    found = _book_pictures(img)
    return float(found[1].mean()) if found else 0.0


def cone_share(img: np.ndarray) -> float:
    """Share of the printed pictures of a capture that is washed out by the lamp reflections."""
    found = _book_pictures(img)
    if not found or found[1].mean() < 0.04:
        return 0.0
    book, pictures = found
    hsv = cv2.cvtColor(book, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(book, cv2.COLOR_BGR2GRAY).astype(np.float32)
    paper = float(np.median(gray[~pictures & (gray > 120)])) if (~pictures & (gray > 120)).any() else 200.0
    # a reflection is brighter than the paper it lies on; the white of a drawing or a screenshot is only as bright as the page itself
    haze = ((book.min(axis=2) > 150) & (hsv[..., 1] < 80) & pictures & (gray > paper + HAZE_ABOVE_PAPER)).astype(np.uint8)
    haze = cv2.morphologyEx(haze, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    haze = cv2.morphologyEx(haze, cv2.MORPH_OPEN, np.ones((25, 25), np.uint8))       # a cone, not bright paint strokes
    return max(float(haze.sum() / max(1, pictures.sum())), 0.4 * stripe_share(img))


STRIPE_BUMP = 30           # grey levels a lamp stripe must stand out from the picture around it (real ones: 40 to 60; drawings and screenshots stay below)


def stripe_share(img: np.ndarray) -> float:
    """Share of the columns of the printed pictures that a vertical lamp stripe washes out: lighter and paler than the picture on both sides of it.
    The haze test above wants the reflection to be brighter than the paper; on a dark photograph (a view from the air) it is only a pale band."""
    found = _book_pictures(img)
    if not found or found[1].mean() < 0.04:
        return 0.0
    from scipy.ndimage import median_filter, uniform_filter1d
    book, pic = found
    g = cv2.cvtColor(book, cv2.COLOR_BGR2GRAY).astype(np.float32)
    sat = cv2.cvtColor(book, cv2.COLOR_BGR2HSV)[..., 1].astype(np.float32)
    w = book.shape[1]
    cnt = pic.sum(axis=0)
    ok = cnt > 0.35 * pic.shape[0]
    if ok.sum() < 0.1 * w:
        return 0.0
    idx = np.nonzero(ok)[0]
    columns = []
    for plane in (g, sat):
        m = (plane * pic).sum(axis=0) / np.maximum(cnt, 1)
        m = np.interp(np.arange(w), idx, m[idx])
        smooth = uniform_filter1d(m, int(0.01 * w) + 1)
        columns.append((smooth, median_filter(smooth, size=int(0.25 * w) | 1, mode="nearest")))
    bump, drop = columns[0][0] - columns[0][1], columns[1][1] - columns[1][0]
    if float(bump[ok].max()) < STRIPE_BUMP:
        return 0.0
    return float((ok & (bump > 14) & (drop > 6)).sum() / max(1, ok.sum()))


def clear_cones(a: np.ndarray, b: np.ndarray, moved: list | None = None) -> np.ndarray:
    """Two shots of a page, the book moved a little in between: where `a` is clearly brighter than the aligned `b`,
    a reflection lies on `a` - take `b` there. The lamp stays put, the page does not.

    Two-shot reflection removal: SIFT features and a RANSAC homography align the shots before pixels are exchanged.
    """
    sc = 1600 / a.shape[1]
    ga, gb = (cv2.cvtColor(cv2.resize(x, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY) for x in (a, b))
    sift = cv2.SIFT_create(5000)
    masks = [cv2.erode(paper_mask(cv2.cvtColor(x, cv2.COLOR_GRAY2BGR)), np.ones((15, 15), np.uint8)) for x in (ga, gb)]
    (ka, da), (kb, db) = sift.detectAndCompute(ga, masks[0]), sift.detectAndCompute(gb, masks[1])
    if da is None or db is None:
        return a
    pairs = [m for m, n in (p for p in cv2.BFMatcher().knnMatch(da, db, k=2) if len(p) == 2) if m.distance < 0.75 * n.distance]
    if len(pairs) < 30:
        return a
    pa = np.float32([ka[m.queryIdx].pt for m in pairs]) / sc
    pb = np.float32([kb[m.trainIdx].pt for m in pairs]) / sc
    H, inliers = cv2.findHomography(pb, pa, cv2.RANSAC, 6.0)
    if H is None or inliers.sum() < 30:
        return a
    if moved is not None:                      # how far the page travelled between the shots, share of the width
        moved.append(float(np.median(np.linalg.norm(pa - pb, axis=1)) / a.shape[1]))
    size = (a.shape[1], a.shape[0])
    wb = cv2.warpPerspective(b, H, size, flags=cv2.INTER_CUBIC)
    covered = cv2.warpPerspective(np.full(b.shape[:2], 255, np.uint8), H, size) > 250
    k = max(5, a.shape[1] // 100) | 1
    la, lb = (cv2.GaussianBlur(cv2.cvtColor(x, cv2.COLOR_BGR2GRAY), (0, 0), k / 2).astype(np.float32) for x in (a, wb))
    if covered.sum() < 1000:
        return a
    offset = float(np.median((la - lb)[covered]))                        # overall exposure difference
    w = np.clip((la - lb - offset - 8) / 18.0, 0, 1) * covered
    w = cv2.GaussianBlur(cv2.erode(w.astype(np.float32), np.ones((3, 3), np.uint8)), (0, 0), k / 2)
    agree = same_print(a, wb, covered)
    if agree is None:
        return a
    # lamp cones matter on printed pictures only; on plain text every difference is movement, not reflection
    k_small = 1600 / a.shape[1]
    pictures = figure_mask(cv2.resize(a, None, fx=k_small, fy=k_small, interpolation=cv2.INTER_AREA))
    pictures = cv2.dilate((pictures > 0).astype(np.uint8), np.ones((25, 25), np.uint8))
    pictures = cv2.resize(pictures.astype(np.float32), (a.shape[1], a.shape[0]), interpolation=cv2.INTER_LINEAR)
    w = (w * agree * pictures)[..., None]
    out = a.astype(np.float32) * (1 - w) + np.clip(wb.astype(np.float32) + offset, 0, 255) * w
    return np.clip(out, 0, 255).astype(np.uint8)
