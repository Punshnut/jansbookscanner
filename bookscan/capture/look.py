"""What lies under the camera, thing by thing: the two pages, the gutter, the lines of print, and everything that does not belong to the book.

For the live picture only (the finished pages are measured anew from the full picture): the page draws what stands here and names it. All places are
shares of the picture (0..1), all sizes centimetres, known only while the grid of a mat can be seen beside the book.
"""
from __future__ import annotations

import time

import cv2
import numpy as np

from ..imaging import geometry as G
from ..imaging import objects as O
from .look_closed import closed_book, things_at
from .outline import book_outline
from .presence import HAND_ISLAND, hand_look

SMALLEST = 0.0008         # share of the picture: anything smaller is not worth an outline
ON_PRINT = 0.12           # share of a thing that lies on print: from here on it hides text
RIM_REACH = 0.018         # share of the width: a dark strip that gets no further onto the paper is the shadow or the mat beside the book
SLEEVE = 0.2              # a bright patch smaller than this share of the largest one is a sleeve or a slip of paper, not a page
BODY = 0.031              # share of the width: outside the paper only what is at least this thick is a thing (a clamp is, the dark rim beside the book is not)
NECK = 0.045              # share of the width: a sleeve that touches the page hangs on it by less than this
FOLD_KEPT_S = 4.0         # a gutter found is good for so long,
FOLD_MOVED = 0.004        # as long as no side of the book moved by more than this share of the picture
OPEN = (0.95, 0.25, 0.8)  # paper that is wider than high by this, takes this share of the picture and fills its frame by this is an open book: no need to look for a cover
KINDS = {"skin": "object", "colored": "coloured", "dark": "dark", "strip": "strip"}      # a small patch in skin colour that belongs to no hand is a thing like any other


def clip(poly: np.ndarray, a: float, b: float, left: bool) -> np.ndarray:
    """The part of the closed outline on one side of the line x = a*y + b."""
    out, sign = [], 1.0 if left else -1.0
    far = [sign * (a * y + b - x) for x, y in poly]
    for i, p in enumerate(poly):
        q, d, e = poly[(i + 1) % len(poly)], far[i], far[(i + 1) % len(poly)]
        if d >= 0:
            out.append(p)
        if d * e < 0:
            out.append(p + (q - p) * (d / (d - e)))
    return np.array(out, np.float32).reshape(-1, 2)


def _size(points: np.ndarray, cell: float | None) -> list | None:
    """The two sides of the smallest rectangle around the points, in cm (longer side last)."""
    if not cell or len(points) < 3:
        return None
    (_, _), (w, h), _ = cv2.minAreaRect(points.astype(np.float32))
    return [round(min(w, h) / cell, 1), round(max(w, h) / cell, 1)]


def _line_count(lines: np.ndarray) -> int:
    """About how many lines of print stand on top of each other: counted down many columns, the well filled ones decide."""
    if not lines.any():
        return 0
    m = (lines[:, ::6] > 0).astype(np.int8)
    return int(np.percentile((np.diff(m, axis=0, prepend=0) == 1).sum(axis=0), 85))


def _things(small: np.ndarray, paper: np.ndarray, hull: np.ndarray, seen: dict, cell: float | None) -> list:
    """Hands (whole, as far as they are in the picture) and the other things on or at the book, with their kind and what they lie on."""
    H, W = paper.shape
    debug: dict = {}
    mask = O.detect_objects(small, paper, debug)
    hand = cv2.resize(seen["skin"], (W, H), interpolation=cv2.INTER_LINEAR) if seen["skin"].any() else np.zeros_like(paper)
    hand = (hand > 0).astype(np.uint8)
    inner = cv2.erode(hull, np.ones((int(2 * RIM_REACH * W) | 1,) * 2, np.uint8))
    body = cv2.morphologyEx(mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(BODY * W) | 1,) * 2))
    mask = np.where((inner > 0) | (body > 0), mask, 0).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(mask, 8)
    rest = []
    for i in range(1, n):
        x, y, w, h, area = (int(v) for v in st[i])
        if area < SMALLEST * H * W:
            continue
        comp = lab == i
        votes: dict = {}
        for o in debug.get("objects", []):                       # what the detector took it for: the largest find inside it decides
            ox, oy, ow, oh = o["bbox"]
            if ox < x + w and x < ox + ow and oy < y + h and y < oy + oh:
                votes[o["reason"]] = votes.get(o["reason"], 0) + o["area"]
        reason = max(votes, key=votes.get) if votes else "dark"
        if reason == "skin" and ((comp & (hand > 0)).any() or area > HAND_ISLAND * H * W):
            hand[comp] = 1                                       # fingers in the shade, or a hand whose arm comes in a sleeve
            continue
        rest.append((comp & (hand == 0), reason))
    found = []
    hand = cv2.morphologyEx(hand, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13)))
    n, lab, st, _ = cv2.connectedComponentsWithStats(hand, 8)
    found += [((lab == i), "hand") for i in range(1, n)]
    for comp, reason in rest:
        if (comp & (inner > 0)).sum() < 0.15 * comp.sum():       # beside the paper: the mat, a shadow or the cover showing (long and thin), not something laid down
            pts = cv2.findNonZero(comp.astype(np.uint8))
            (_, _), (w, h), _ = cv2.minAreaRect(pts) if pts is not None else ((0, 0), (0, 0), 0)
            if reason != "colored" or max(w, h) > 2.5 * max(1.0, min(w, h)):
                continue
        found.append((comp, KINDS[reason]))
    hands = [float((comp & (inner > 0)).sum()) for comp, kind in found if kind == "hand"]
    out = []
    for comp, kind in found:
        cs, _ = cv2.findContours(comp.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        c = max(cs, key=cv2.contourArea, default=None)
        if c is None or cv2.contourArea(c) < SMALLEST * H * W:
            continue
        printed = float((comp & (seen["area"] > 0)).sum() / max(1, comp.sum()))
        within = float((comp & (inner > 0)).sum())
        if kind == "hand":                                       # the scan's own verdict, so that the picture and the scan never disagree: it means the hand furthest on the book
            hides = seen["blocks"] and within == max(hands)
        else:
            hides = printed > ON_PRINT
        on = "print" if hides else "page" if within > 0.15 * comp.sum() else "edge"
        line = cv2.approxPolyDP(c, 0.003 * cv2.arcLength(c, True), True).reshape(-1, 2)
        out.append({"kind": kind, "on": on, "poly": (line / [W, H]).round(4).tolist(), "cm": _size(c.reshape(-1, 2), cell),
                    "share": round(100 * float((comp & (hull > 0)).sum() / max(1, (hull > 0).sum())), 1)})
    return sorted(out, key=lambda o: (o["on"] != "print", -o["share"]))[:12]


def _closed(c: dict, small: np.ndarray, objects: bool, before: dict) -> dict:
    """The same answer as `look` for a closed book: one page with four sides, no gutter, no lines."""
    H, W = c["on"].shape
    cell = O.mat_grid_period(small, cv2.resize(c["on"].astype(np.uint8) * 255, small.shape[1::-1], interpolation=cv2.INTER_NEAREST))
    cell = cell or (before.get("cell") or 0) * small.shape[1] or None      # clamps lying about can hide the grid for a while: the camera hangs where it hung
    per = cell / small.shape[1] * W if cell else None
    poly = (np.clip(c["quad"], 0, [W - 1, H - 1]) / [W, H]).round(4).tolist()
    out = {"book": poly, "closed": c["kind"], "cut": c["cut"], "tilt": c["tilt"], "cell": round(cell / small.shape[1], 6) if cell else None,
           "pages": [{"part": "F", "poly": poly, "cm": _size(c["quad"], per) if c["kind"] == "cover" else None, "lines": 0}]}      # (a standing book is so much nearer to the camera that its size would be wrong by a third)
    if objects:
        out["things"] = things_at(c, per)
        out["objects"] = [o["poly"] for o in out["things"]]
        out["object_frac"] = round(sum(o["share"] for o in out["things"]) / 100 * float(c["on"].mean()), 3)
    return out


def look(small: np.ndarray, objects: bool = True, spine: bool = True, details: bool = False, before: dict | None = None, lies: str = "double") -> dict:
    """{book, cell, spine, tilt, things, objects, object_frac, pages, lines}: what can be told apart in the small colour picture.

    details: also the single lines of print (only the look that shows them asks for it). `cell` is the width of one centimetre as a share of the
    picture's width; the caller knows how many pixels the camera has. before: what the last look found; while the book lies where it lay, its gutter
    is taken over (looking for it is nearly half of the work), for FOLD_KEPT_S at most.
    lies: what the user says lies there: "double" (an open book; a closed one is recognised all the same), "single" (sheets), "cover" or "spine".
    For a closed book the answer has `closed` ("cover" or "spine") and `cut` (it reaches out of the picture).
    """
    H, W = small.shape[:2]
    out: dict = {}
    paper = G.paper_mask(small)
    spine = spine and lies == "double"
    if lies in ("cover", "spine"):
        c = closed_book(small, sure=True)
    else:
        x, y, w, h = cv2.boundingRect(paper)
        c = closed_book(small) if lies == "double" and not (w > OPEN[0] * h and paper.mean() > 255 * OPEN[1] and (paper > 0).sum() > OPEN[2] * w * h) else None
    if c:
        return _closed({**c, "kind": lies} if lies in ("cover", "spine") else c, small, objects, before or {})
    if paper.mean() <= 255 * 0.04:
        return out
    seen = hand_look(small)
    bare = paper.copy()
    if seen["skin"].any():                                       # a bright hand at the edge is no paper
        bare[cv2.resize(seen["skin"], (W, H), interpolation=cv2.INTER_NEAREST) > 0] = 0
    neck = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(NECK * W / 2) | 1,) * 2)      # (at half the size: four times less work)
    filled = cv2.morphologyEx(bare, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))[::2, ::2]  # (print leaves holes in the paper)
    n, lab, st, _ = cv2.connectedComponentsWithStats(cv2.erode(filled, neck), 8)
    if n < 2:
        return out
    keep = [i for i in range(1, n) if st[i, 4] > SLEEVE * st[1:, 4].max()]
    core = cv2.dilate(cv2.dilate(np.isin(lab, keep).astype(np.uint8), neck), np.ones((5, 5), np.uint8))
    core = cv2.resize(core, (W, H), interpolation=cv2.INTER_NEAREST)
    cs, _ = cv2.findContours(((bare > 0) & (core > 0)).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    big = [c for c in cs if cv2.contourArea(c) > 0.012 * H * W]
    if not big:
        return out
    book = cv2.convexHull(np.vstack(big)).reshape(-1, 2).astype(np.float32)
    hull = np.zeros_like(paper)
    cv2.fillConvexPoly(hull, book.astype(np.int32), 1)
    fold = None
    if spine:
        now = time.time()
        box = [round(float(v), 4) for v in (*(book.min(axis=0) / [W, H]), *(book.max(axis=0) / [W, H]))]
        last = (before or {}).get("fold")
        if last and now - last["t"] < FOLD_KEPT_S and max(abs(x - y) for x, y in zip(box, last["box"])) < FOLD_MOVED:
            out["fold"] = last
        else:
            a, b, strength = G.find_spine(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), paper)
            out["fold"] = {"t": now, "box": box, "line": (a, b) if strength > 3 else None}
        fold = out["fold"]["line"]
        if fold:
            a, b = fold
            out["spine"] = [round(float(v), 4) for v in (b / W, 0.0, (a * H + b) / W, 1.0)]
            out["tilt"] = round(float(np.degrees(np.arctan(a))), 1)
    body = ((bare > 0) & (core > 0)).astype(np.uint8)
    clear = book_outline(small, bare, body, cv2.resize(seen["skin"].astype(np.uint8), (W, H), interpolation=cv2.INTER_NEAREST), fold)
    book = book if clear is None else clear                      # (edges that are not clear enough: at least the rubber band around the paper)
    hull = np.zeros_like(paper)
    cv2.fillPoly(hull, [book.astype(np.int32)], 1)
    out["book"] = (book / [W, H]).round(4).tolist()
    cell = O.mat_grid_period(small, paper)
    out["cell"] = round(cell / W, 6) if cell else None
    if details:
        lines = seen["lines"] * hull
        sides = [("L", clip(book, *fold, True)), ("R", clip(book, *fold, False))] if fold else [("F", book)]
        out["pages"] = []
        for part, side in sides:
            if len(side) < 3:
                continue
            on = np.zeros_like(paper)
            cv2.fillPoly(on, [side.astype(np.int32)], 1)
            out["pages"].append({"part": part, "poly": (side / [W, H]).round(4).tolist(), "cm": _size(side, cell), "lines": _line_count(lines * on)})
        n, _, st, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(lines, cv2.MORPH_CLOSE, np.ones((1, 25), np.uint8)), 8)
        out["lines"] = [[round(x / W, 4), round((y + h) / H, 4), round(w / W, 4)] for x, y, w, h, _ in st[1:].tolist() if h <= 30][:240]
    if objects:
        out["things"] = _things(small, paper, hull, seen, cell)
        out["objects"] = [o["poly"] for o in out["things"]]
        out["object_frac"] = round(sum(o["share"] for o in out["things"]) / 100 * float(hull.mean()), 3)
    return out
