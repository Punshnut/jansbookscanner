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
from .spine import SPINE_AUTO_SCORE, spine_candidate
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


def stand_up(img: np.ndarray) -> np.ndarray:
    """A picture of a spine that lies across it: the book alone, turned so that the spine stands and its title reads upwards. Any other picture as it is."""
    found = spine_candidate(img)
    if found is not None and found["score"] >= SPINE_AUTO_SCORE:
        return img
    c = look(img, sure=True)
    if c is None or not spine_across(c):
        return img
    h, w = img.shape[:2]
    seen = np.vstack([c["quad"], c["box"]])          # (four sides cannot follow a cover that falls away behind its spine)
    x0, y0 = np.maximum(seen.min(axis=0) - 0.015 * w, 0).astype(int)
    x1, y1 = np.minimum(seen.max(axis=0) + 0.015 * w, (w, h)).astype(int)
    return cv2.rotate(img[y0:y1, x0:x1], cv2.ROTATE_90_COUNTERCLOCKWISE)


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
        return [cover_page(crop_to_colour(stitch([stand_up(x) for x in (img, *others)])), Path(out_dir), keys[0], flat_already=True, reason="spine")]
    return [cover_page(together([img, *others], ov.get("cover_ratio")), Path(out_dir), keys[0], flat_already=True)]


def is_cover(layout: str, overrides: dict) -> bool:
    """A cover or a spine: made here, not with the pages."""
    return layout != "double" and any((o or {}).get("mode") in ("cover", "spine") for o in overrides.values())
