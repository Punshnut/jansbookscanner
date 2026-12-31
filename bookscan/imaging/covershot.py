"""One good picture of a cover from every shot of it there is.

Covers are photographed several times and rarely well: askew, with the lamp in the varnish, cut off at an edge, a dark book on a dark mat. Every shot is cut out along the
outline of the book, the one that shows all of it leads, and what the light has washed out in it is taken from the others.

A job of its own beside `pipeline.process_capture`, with a version of its own: better covers do not straighten the pages of any book again."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from ..capture.look_closed import WIDE, closed_book
from .gloss import GLARE_SHARE, cover_quad, crop_to_colour, glare_map, merge_glare
from .spine import SPINE_AUTO_SCORE, _edges, _long_lines, flatten_spine, spine_candidate
from .spinejoin import stitch
from .turned import turn_of_page
from .upright import TURNS

CLOSED = 1.15             # width over height: the outline of an open book is wider than this, also where its lower part was not seen
NARROWEST = 0.5           # an outline narrower than this is a spine, or not the whole cover
FITS = 60                 # features two shots of one cover must share before one is laid over the other
ASKEW = 0.06              # opposite sides differ this much more in length than in the squarest shot: held up to the lamp at a slant, it does not lead
NO_PAPER = 0.9            # share of the outline that is no white paper: an open book shows some, also with a coloured flap or a map in it (up to 0.86)
LONG = 2.2                # wider than high by this: no open book, a spine lying across the picture
HALF = 0.5
AGREE = 0.05              # two outlines of one cover lie this near to each other (share of its width)
USUAL = 0.7               # width over height of a book, where no other shot of this one tells


def look(img: np.ndarray, sure: bool = False) -> dict | None:
    """The closed book in a camera picture: {quad (in the picture), box (upper left and lower right of all that belongs to it), kind, aspect, cut, coloured (share that is no white paper)}, None if none is seen. sure: a cover is known to lie there."""
    k = WIDE / img.shape[1]
    c = closed_book(cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA), sure=sure)
    return {"quad": np.float32(c["quad"]) / k, "box": c["box"] / k, "kind": c["kind"], "aspect": float(c["aspect"]), "cut": bool(c["cut"]), "coloured": float(c["coloured"])} if c else None


def whole(quad: np.ndarray, ratio: float, size: tuple[int, int]) -> np.ndarray:
    """The outline of a book of which one end was not seen (a dark cover ends in the dark mat), made as high as the shape of the book says: at the end where
    there is room for it in the picture. size: (width, height) of the picture."""
    tl, tr, br, bl = quad
    wide = (np.linalg.norm(tr - tl) + np.linalg.norm(br - bl)) / 2
    more = wide / ratio / max(1.0, (np.linalg.norm(bl - tl) + np.linalg.norm(br - tr)) / 2)
    if more <= 1.03:
        return quad
    down = np.float32([tl, tr, tr + (br - tr) * more, tl + (bl - tl) * more])
    up = np.float32([bl + (tl - bl) * more, br + (tr - br) * more, br, bl])
    out = lambda q: float(np.maximum(0, np.maximum(-q, q - np.float32(size))).max())      # noqa: E731
    best = down if out(down) <= out(up) else up
    return np.clip(best, 0, np.float32(size) - 1)


def widest(quad: np.ndarray, other: np.ndarray | None) -> np.ndarray:
    """Two outlines of one book, found in different ways: where they nearly agree, each side is taken from the one that shows more. A dark band at the edge of
    a cover is easily taken for the dark mat, and a sliver of mat is better than a title cut in half. Outlines that do not agree: the first."""
    if other is None or np.abs(quad - other).max() > AGREE * np.linalg.norm(quad[1] - quad[0]):
        return quad
    out = np.where(np.float32([[1, 1], [-1, 1], [-1, -1], [1, -1]]) > 0, np.minimum(quad, other), np.maximum(quad, other))
    return np.float32(out)


def askew(quad: np.ndarray) -> float:
    """0 for a book lying square under the camera: how far two opposite sides differ in length."""
    s = [float(np.linalg.norm(quad[(k + 1) % 4] - quad[k])) for k in range(4)]
    return 1 - min(min(s[0], s[2]) / max(s[0], s[2], 1.0), min(s[1], s[3]) / max(s[1], s[3], 1.0))


def cut_out(img: np.ndarray, ratio: float | None = None, quick: bool = False) -> tuple[np.ndarray, bool]:
    """(the cover as one straight page, whether all of it is in the picture). ratio: its width over height, where the outline alone does not show all of it."""
    return _cut(img, ratio, quick)[:2]


def _flat(img: np.ndarray, q: np.ndarray) -> np.ndarray:
    w = int(round((np.linalg.norm(q[1] - q[0]) + np.linalg.norm(q[2] - q[3])) / 2))
    h = int(round((np.linalg.norm(q[3] - q[0]) + np.linalg.norm(q[2] - q[1])) / 2))
    M = cv2.getPerspectiveTransform(np.float32(q), np.float32([[0, 0], [w, 0], [w, h], [0, h]]))
    return cv2.warpPerspective(img, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def spine_across(c: dict) -> bool:
    """A spine that lies across the picture, by the outline of the book: far wider than high, or the cover behind it falls away from the camera, so that the
    side of the spine is more than twice as long as the one opposite. c: what `look(sure=True)` found."""
    q = c["quad"]
    top, bottom = float(np.linalg.norm(q[1] - q[0])), float(np.linalg.norm(q[2] - q[3]))
    return c["coloured"] >= NO_PAPER and c["aspect"] >= CLOSED and (c["aspect"] > LONG or min(top, bottom) < HALF * max(top, bottom))


PARALLEL = 0.03           # the two edges of a spine held up to the camera run side by side: they lean this much (dx/dy) apart at most
STEP = 12                 # the colour (Lab) changes this much at least across an edge of the spine; along a line of its title it does not
BOTH = 36                 # and across both edges together this much, in every row between the ends of the spine; beyond them the mat goes on
OTHER = 16                # outside the outer edge lies the mat: its colour is nearer than this to that of the mat elsewhere


def across_spine(img: np.ndarray) -> np.ndarray | None:
    """The spine of a book held or laid across the picture, as an upright strip: from the mat to where the cover begins, from one end of the book to the other.
    The title makes long straight lines too, and the cover behind the spine often has its colour: so an edge is where the colour changes along all of the
    line, and the ends are where the mat begins. None if the picture shows no such spine."""
    found = spine_candidate(img)
    if found is not None and found["score"] >= SPINE_AUTO_SCORE:
        return None                                      # it stands already
    c = look(img, sure=True)
    if c is None or not spine_across(c):
        return None
    book, mat = _book_alone(img, c), _mat(img, c["box"])
    ways = [(found, back) for back in (False, True) if (found := _held(cv2.flip(book, 1) if back else book, mat)) is not None]
    if not ways:
        return None
    (_, strip), back = max(ways, key=lambda t: t[0][0])
    return cv2.flip(strip, 1) if back else strip


def _held(book: np.ndarray, mat: np.ndarray) -> tuple[float, np.ndarray] | None:
    """(how clear its edges are, the upright strip) of a spine at the left side of the book, with the cover falling away to the right of it."""
    k = 960 / book.shape[1]
    small = cv2.resize(book, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    H, W = small.shape[:2]
    lab = cv2.cvtColor(cv2.morphologyEx(small, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8)), cv2.COLOR_BGR2LAB).astype(np.float32)
    ys = np.arange(int(0.2 * H), int(0.8 * H))

    def beside(a: float, x: float, at: np.ndarray) -> np.ndarray:      # the colour `at` (many places) beside the line, row by row
        xs = np.clip((x + a * (ys - H / 2))[:, None] + at, 0, W - 1).astype(int)
        return np.median(lab[ys[:, None], xs], axis=1)

    near = np.arange(5, 24, 3)
    lines = [(a, x, float(np.linalg.norm(np.median(beside(a, x, -near) - beside(a, x, near), axis=0))), beside(a, x, -near), n) for a, x, n in _long_lines(_edges(small))]
    lines = [t for t in lines if t[2] > STEP]
    outer = [t for t in lines if t[1] < 0.4 * W and np.linalg.norm(np.median(t[3], axis=0) - mat) < OTHER]
    if not outer:
        return None
    clear = lambda t: t[2] * t[4]      # noqa: E731
    first = max(outer, key=clear)
    a1, x1 = first[:2]
    inner = [t for t in lines if 0.03 * H < t[1] - x1 < 0.2 * H and abs(t[0] - a1) < PARALLEL]
    if not inner:
        return None
    second = max(inner, key=clear)
    a2, x2 = second[:2]
    rows = np.arange(H)
    left, right = x1 + a1 * (rows - H / 2), x2 + a2 * (rows - H / 2)
    change = sum(np.linalg.norm(np.subtract(*(np.median(lab[rows[:, None], np.clip(edge[:, None] + at, 0, W - 1).astype(int)], axis=1) for at in (near, -near))), axis=1) for edge in (left, right))
    there = (cv2.blur(change[:, None], (1, H // 60)) > BOTH).astype(np.uint8)      # against what lies beside it, not against the mat in general: a dark book on a dark mat, rulers, other light
    there = np.pad(there, ((H, H), (0, 0)))              # (closing gaps must not run to the edge of the picture)
    there = cv2.morphologyEx(cv2.morphologyEx(there, cv2.MORPH_CLOSE, np.ones((H // 30, 1), np.uint8)), cv2.MORPH_OPEN, np.ones((H // 20, 1), np.uint8))[H:-H]
    n, run = cv2.connectedComponents(there)
    if n < 2:
        return None
    on = np.nonzero(run[:, 0] == 1 + int(np.argmax([(run == i).sum() for i in range(1, n)])))[0]
    top, bottom = int(on[0]) + H // 130, int(on[-1]) - H // 130      # (the smoothing reached that far into the mat)
    if bottom - top < 0.6 * H:
        return None
    return clear(first) + clear(second), flatten_spine(book, np.float32([[left[top], top], [right[top], top], [right[bottom], bottom], [left[bottom], bottom]]) / k)


def _mat(img: np.ndarray, box: np.ndarray) -> np.ndarray:
    """The colour (Lab) of what lies around the book, without the thin lines of a cutting mat."""
    k = 480 / img.shape[1]
    lab = cv2.cvtColor(cv2.morphologyEx(cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8)), cv2.COLOR_BGR2LAB)
    free = np.ones(lab.shape[:2], bool)
    (x0, y0), (x1, y1) = (np.maximum(np.asarray(box).reshape(-1, 2) * k, 0)).astype(int)
    free[y0:y1, x0:x1] = False
    return np.median((lab[free] if free.mean() > 0.05 else lab.reshape(-1, 3)).astype(np.float32), axis=0)


def _book_alone(img: np.ndarray, c: dict) -> np.ndarray:
    """The part of the picture with the book, a quarter turn to the left."""
    h, w = img.shape[:2]
    seen = np.vstack([c["quad"], c["box"]])          # (four sides cannot follow a cover that falls away behind its spine)
    x0, y0 = np.maximum(seen.min(axis=0) - 0.015 * w, 0).astype(int)
    x1, y1 = np.minimum(seen.max(axis=0) + 0.015 * w, (w, h)).astype(int)
    return cv2.rotate(img[y0:y1, x0:x1], cv2.ROTATE_90_COUNTERCLOCKWISE)


def stand_up(img: np.ndarray) -> np.ndarray:
    """A picture of a spine that lies across it: the book alone, turned so that the spine stands and its title reads upwards. Any other picture as it is."""
    found = spine_candidate(img)
    if found is not None and found["score"] >= SPINE_AUTO_SCORE:
        return img
    c = look(img, sure=True)
    if c is None or not spine_across(c):
        return img
    return _book_alone(img, c)


def lying(img: np.ndarray, seen: dict | None = None) -> np.ndarray | None:
    """A cover that lies across the picture, straightened and turned upright. It is as wide as an open book; what tells the two apart: no paper to be seen, and
    its print reads clearly better after a quarter turn. None for everything else. seen: what `look(sure=True)` found, if that is known already."""
    c = seen or look(img, sure=True)
    if c is None or c["coloured"] < NO_PAPER or not CLOSED <= c["aspect"] < 1 / NARROWEST:
        return None
    flat = _flat(img, c["quad"])
    turn = turn_of_page(flat)
    return cv2.rotate(flat, TURNS[turn]) if turn else None


def _cut(img: np.ndarray, ratio: float | None = None, quick: bool = False) -> tuple[np.ndarray, bool, float]:
    """`cut_out`, and how askew the book lies."""
    c = look(img)
    if c is None or c["kind"] != "cover":
        c = look(img, sure=True) if ratio else None
        if c is not None and not NARROWEST < c["aspect"] < CLOSED:
            c = None
    if c is None:
        seen = look(img, sure=True)
        across = lying(img, seen) if seen is not None else None
        if across is not None:
            return across, not seen["cut"], askew(seen["quad"])
        q = cover_quad(img, quick)
        if q is None:
            return img, True, 1.0
        seen, cut = q, False
    else:
        seen, cut = c["quad"], c["cut"]
        if not (quick or cut or ratio):
            seen = widest(seen, cover_quad(img))
        q = whole(seen, ratio, (img.shape[1], img.shape[0])) if ratio else seen
    return _flat(img, np.float32(q)), not cut, askew(seen)


def _light(img: np.ndarray) -> float:
    return float((glare_map(img) > 0).mean())


def _over(lead: np.ndarray, clear: np.ndarray) -> np.ndarray | None:
    """`clear`, a shot without the lamp in it, laid into the outline of `lead`, which shows all of the book: around a lamp the varnish is dull far beyond
    what is blown out, so the clear shot gives everything it shows. None if the two do not fit together well enough."""
    k = 1000 / lead.shape[1]
    sift = cv2.SIFT_create(6000)
    (ka, da), (kb, db) = (sift.detectAndCompute(cv2.cvtColor(cv2.resize(x, None, fx=k, fy=k, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY), None) for x in (lead, clear))
    if da is None or db is None or min(len(ka), len(kb)) < FITS:
        return None
    pairs = [p[0] for p in cv2.BFMatcher().knnMatch(db, da, k=2) if len(p) == 2 and p[0].distance < 0.75 * p[1].distance]
    if len(pairs) < FITS:
        return None
    H, same = cv2.findHomography(np.float32([kb[m.queryIdx].pt for m in pairs]), np.float32([ka[m.trainIdx].pt for m in pairs]), cv2.RANSAC, 3.0)
    if H is None or same.sum() < FITS or not (0.6 < H[0, 0] < 1.6 and 0.6 < H[1, 1] < 1.6 and abs(H[0, 1]) < 0.35 and abs(H[1, 0]) < 0.35):
        return None                                      # both are straight pictures of the same book: neither turned nor mirrored against each other
    scale, size = np.diag([k, k, 1.0]), (lead.shape[1], lead.shape[0])
    H = np.linalg.inv(scale) @ H @ scale
    there = cv2.warpPerspective(np.full(clear.shape[:2], 255, np.uint8), H, size, flags=cv2.INTER_NEAREST)
    if (there > 0).mean() < 0.8:
        return None
    laid = cv2.warpPerspective(clear, H, size, flags=cv2.INTER_CUBIC)
    there = cv2.copyMakeBorder(there, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
    edge = 0.02 * lead.shape[1]
    w = np.clip(cv2.distanceTransform(there, cv2.DIST_L2, 5)[1:-1, 1:-1] / edge - 1.0, 0, 1)[..., None]      # its outermost edge is left out, then it fades in
    return (laid * w + lead * (1 - w)).astype(np.uint8)


def together(images: list[np.ndarray], ratio: float | None = None) -> np.ndarray:
    """All shots of one cover as one picture: the one that shows all of it, lying square, gives the frame; what the lamp washed out comes from the others."""
    shots = [_cut(x, ratio) for x in images]
    light, slant = [_light(x[0]) for x in shots], [x[2] for x in shots]
    order = sorted(range(len(shots)), key=lambda i: (not shots[i][1], slant[i] > min(slant) + ASKEW, round(light[i], 2), i))
    out = shots[order[0]][0]
    if light[order[0]] > GLARE_SHARE:
        for i in sorted(order[1:], key=lambda i: light[i])[:2]:
            laid = None
            if light[i] < 0.3 * light[order[0]]:
                laid = _over(out, shots[i][0])
                laid = _over(out, images[i]) if laid is None else laid          # its outline was not found well: the whole camera picture, the print says where it belongs
            if laid is not None:
                out = laid
                break
    for i in order[1:]:
        if _light(out) < GLARE_SHARE:
            break                                                # nothing left to clear
        out, _ = merge_glare(out, shots[i][0], on_book=False)
    return out


def straighten(raw_path: str, out_dir: str, keys: list[str], layout: str, settings: dict, priors: dict | None, lamp: str | None, overrides: dict) -> list[dict]:
    """Runs in a worker process, in the place of `pipeline.process_capture`."""
    from .pipeline import cover_page
    from .upright import upright
    cv2.setNumThreads(2)
    img = cv2.imread(raw_path, cv2.IMREAD_COLOR)
    if img is None:
        raise RuntimeError(f"Raw image not readable: {raw_path}")
    ov = overrides.get(keys[0]) or {}
    more = ov.get("glare_with") or []
    root = Path(raw_path).parents[2]
    others = [x for x in (cv2.imread(str(root / f), cv2.IMREAD_COLOR) for f in ([more] if isinstance(more, str) else more)) if x is not None]
    if settings.get("auto_turn", True):
        img, others = upright(img, sideways=True), [upright(x, sideways=True) for x in others]
    if ov.get("mode") == "spine":
        strip = None if others else across_spine(img)
        if strip is not None:
            return [cover_page(strip, Path(out_dir), keys[0], flat_already=True, reason="spine")]
        return [cover_page(crop_to_colour(stitch([stand_up(x) for x in (img, *others)])), Path(out_dir), keys[0], flat_already=True, reason="spine")]
    return [cover_page(together([img, *others], ov.get("cover_ratio")), Path(out_dir), keys[0], flat_already=True)]


def is_cover(layout: str, overrides: dict) -> bool:
    """A cover or a spine: made here, not with the pages."""
    return layout != "double" and any((o or {}).get("mode") in ("cover", "spine") for o in overrides.values())
