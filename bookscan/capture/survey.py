"""The survey: before anything is checked or exported, every shot of the book is looked at - the active ones, the ones in the bin and the
replaced ones - and the shots of the same page are put together into a group. Then each group is settled on its own:

- one shot is free (no hand over the print) and about as sharp: the sharpest free shot stays as it was taken (never a calculated picture in its place), the others leave (they go to the bin, which can be undone);
  a shot that lay in the bin comes back if it is the one that stays;
- a page photographed while it was being turned (its outer edge in the air) counts like one with a hand over it;
- no shot is free, or the sharp one has a hand over it: the shots are calculated into one (`mend`), the hand area of the sharpest shot
  is taken from the others where they show the print free; the result is kept beside the raw pictures (core/mended.py).

Nothing is deleted; the raw pictures stay as they were taken. The result of every run is written to cache/survey.json for the report.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

import cv2
import numpy as np

from ..core import mended as MD
from ..core import progress as PG
from ..core.log import swallowed
from .identity import SAME, SURE, FingerprintStore, fingerprint, match
from .presence import _skin_from_outside, hand_blocks

NEAR = 10                # shots this close in the order of capture are compared (a retake comes right after)
HAND_FAR = 0.05          # share of the frame a hand covers from which a shot counts as covered (a thumb at the edge is 1 %)
AS_SHARP = 0.75          # a free shot at least this sharp, beside the sharpest one with a hand over it, is taken whole; only a clearly softer one just lends the hand area
LIFTED = 1.15            # a page whose outer edge is this much larger than in another shot of it, measured against its inner edge, was in the air (being turned). Measured 2026-12-29: turned pages 1.25 to 1.28, lying ones 0.94 to 1.03
HALF_INLIERS = 30        # matches that must agree on each of the two pages
ALIKE = 0.6              # share of the words two readings have in common where both pages lie over each other too: a page in the air reads badly (0.76), other pages stay under 0.3
FILLED = 0.85            # share of the hand area that other shots must show free for the mend to count
COVER_SAME = 0.35        # covers share colours and a design: only a clear likeness makes two cover shots one
AGREES = 0.7             # print_agrees from which two shots without surer proof are calculated together. Measured 2026-12-29: the same page 0.75 to 1.0, other pages with the same windows up to 0.59
MIN_INLIERS = 40         # matches that must agree before two shots are laid over each other


def _info(raw) -> dict:
    try:
        return json.loads(raw or "{}")
    except ValueError:
        return {}


def groups(project, near: int = NEAR) -> list[list[dict]]:
    """Shots that show the same page(s), every status: [{id, file, status, parts, sharp, score}], earliest first; singles are left out."""
    rows = project.db.execute("SELECT id, file, status, info FROM captures ORDER BY id").fetchall()
    parts: dict[int, tuple] = {}
    for cid, part in project.db.execute("SELECT capture_id, part FROM pages ORDER BY id"):
        parts.setdefault(cid, set()).add(part)
    special: set[int] = set()                  # second shots for glare, covers, spines, spreads: more shots of a page on purpose
    files = {cid: file for cid, file, _s, _i in rows}
    heads = {}                                 # keys of the pages that really carry a stitch: a stitch_into without one is a leftover
    for key, ov in project.db.execute("SELECT 's' || printf('%06d', capture_id) || '_' || part, overrides FROM pages"):
        if _info(ov).get("stitch"):
            heads[key] = True
    kind: dict[int, tuple] = {}                # what a capture was set to: a cover, its spine and its back are different pictures
    for cid, ov in project.db.execute("SELECT capture_id, overrides FROM pages"):
        o = _info(ov)
        mode = o.get("mode") or ""
        if mode in ("cover", "spine", "fullbleed"):
            kind[cid] = (mode, o.get("cover_side") or "")
        more = o.get("glare_with") or []
        if o.get("stitch_into") and o["stitch_into"] not in heads:
            o = {k: v for k, v in o.items() if k != "stitch_into"}
        if (o.get("mode") or "auto") not in ("auto", "normal", "cover", "fullbleed", "spine") or more or o.get("stitch_into") or o.get("stitch"):
            special.add(cid)
        for f in ([more] if isinstance(more, str) else more):
            special.update(c for c, file in files.items() if file == f)
    store = FingerprintStore(project.root)
    shots = []
    for cid, file, status, info in rows:
        path = project.root / file
        if not path.is_file() or cid not in parts or cid in special:
            continue
        rep = _info(info).get("report") or {}
        shots.append({"id": cid, "file": file, "status": status, "parts": tuple(sorted(parts[cid])), "kind": kind.get(cid),
                      "sharp": float(rep.get("sharpness") or 0.0), "score": float(rep.get("score") or 0.0)})
    parent = {s["id"]: s["id"] for s in shots}
    cover_fp: dict[int, dict | None] = {}

    def root_of(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for n, s in enumerate(shots):
        for o in shots[max(0, n - near): n]:
            ks, ko = kind.get(s["id"]), kind.get(o["id"])
            if ks and ko and ("fullbleed" not in (ks[0], ko[0])) and (ks[0] != ko[0] or (ks[1] and ko[1] and ks[1] != ko[1])):
                continue
            if s["parts"] != o["parts"] and not ({"F"} & (set(s["parts"]) | set(o["parts"]))):
                continue                                       # a cover shot may have been split as a spread: still the same picture
            covers = bool(kind.get(s["id"]) or kind.get(o["id"]))
            for x in (s, o):
                if covers and x["id"] not in cover_fp:                  # a coloured cover has features only when asked; kept here, not in the book's store
                    img = cv2.imread(str(project.root / x["file"]))
                    cover_fp[x["id"]] = fingerprint(img, colour=True) if img is not None else None
                elif not covers and store.get(x["id"]) is None:
                    img = cv2.imread(str(project.root / x["file"]))
                    if img is not None:
                        store.put(x["id"], fingerprint(img))
            m = match(cover_fp[s["id"]], cover_fp[o["id"]]) if covers else store.pair(s["id"], o["id"], store.get(s["id"]), store.get(o["id"]))
            if m >= (COVER_SAME if (kind.get(s["id"]) or kind.get(o["id"])) else SAME):   # other pages stay under 0.03: a half soft shot still reaches this
                parent[root_of(s["id"])] = root_of(o["id"])
                s.setdefault("links", {})[o["id"]] = m        # how surely this shot is the page of an earlier one
    store.flush()
    by: dict[int, list[dict]] = {}
    for s in shots:
        by.setdefault(root_of(s["id"]), []).append(s)
    out = []
    for g in by.values():
        if any(x.get("kind") for x in g):               # covers are chosen by hand (front, back, spine): only shots in the book are compared,
            g = [x for x in g if x["status"] == "ok"]   # nothing is taken out of the bin, and a bin shot never replaces the one that stands
        if len(g) > 1:
            out.append(sorted(g, key=lambda x: x["id"]))
    return out


def hand_of(img: np.ndarray) -> tuple[bool, float]:
    blocked, on_page, _ = hand_blocks(img)
    return bool(blocked) or on_page >= HAND_FAR, float(on_page)


def _hand_on_cover(img: np.ndarray) -> tuple[bool, float]:
    """A closed book is held by its edge: only what the hand hides of the cover itself counts."""
    from ..imaging.gloss import cover_quad
    q = cover_quad(img)
    if q is None:
        return hand_of(img)
    on = np.zeros(img.shape[:2], np.uint8)
    cv2.fillConvexPoly(on, np.rint(q).astype(np.int32), 1)
    share = float(_hand_mask(img)[on > 0].mean()) if on.any() else 0.0
    return share > HAND_FAR, share


def _hand_mask(img: np.ndarray) -> np.ndarray:
    """Skin that reaches in from outside, at full size, grown a little (the shadow and the sleeve edge belong to the hand)."""
    small = _skin_from_outside(img)
    k = max(3, small.shape[1] // 22) | 1                           # bracelet, cuff and the shadow of the hand are part of it
    grown = cv2.morphologyEx(small, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    grown = cv2.dilate(grown, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    return cv2.resize(grown, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_LINEAR) > 0


def _colour_mask(x: np.ndarray) -> np.ndarray:
    """What is bright and coloured (a cover): the mat is dark, and paper_mask takes a coloured cover for no paper."""
    hsv = cv2.cvtColor(x, cv2.COLOR_BGR2HSV)
    m = ((hsv[..., 1] > 70) & (hsv[..., 2] > 90)).astype(np.uint8)
    return cv2.erode(cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8)), np.ones((15, 15), np.uint8)) * 255


def _align(a: np.ndarray, b: np.ndarray):
    """Homography taking `b` onto `a` (SIFT and RANSAC on the paper only; on the coloured parts when it is a cover), or None."""
    from ..imaging.geometry import paper_mask
    sc = 1600 / a.shape[1]
    small = [cv2.resize(x, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA) for x in (a, b)]
    ga, gb = (cv2.cvtColor(x, cv2.COLOR_BGR2GRAY) for x in small)
    sift = cv2.SIFT_create(5000)
    for how in ("paper", "colour"):
        if how == "paper":
            masks = [cv2.erode(paper_mask(cv2.cvtColor(x, cv2.COLOR_GRAY2BGR)), np.ones((15, 15), np.uint8)) for x in (ga, gb)]
        else:
            masks = [_colour_mask(x) for x in small]
            if min(float(m.mean()) for m in masks) < 255 * 0.05:
                break
        (ka, da), (kb, db) = sift.detectAndCompute(ga, masks[0]), sift.detectAndCompute(gb, masks[1])
        if da is None or db is None:
            continue
        pairs = [m for m, n in (p for p in cv2.BFMatcher().knnMatch(da, db, k=2) if len(p) == 2) if m.distance < 0.75 * n.distance]
        if len(pairs) < MIN_INLIERS:
            continue
        pa, pb = (np.float32([k[i].pt for i in idx]) / sc for k, idx in ((ka, [m.queryIdx for m in pairs]), (kb, [m.trainIdx for m in pairs])))
        H, inl = cv2.findHomography(pb, pa, cv2.RANSAC, 6.0)
        if H is not None and int(inl.sum()) >= MIN_INLIERS:
            return H
    return None


def print_agrees(a: np.ndarray, b: np.ndarray) -> float:
    """How well the print of `b`, laid over `a`, agrees with it: the middle correlation (-1..1) over all small blocks where one of the two has print and
    neither a hand. Two shots of a page agree nearly everywhere, two pages with the same window only inside that window. 0 where there is too little to tell."""
    from ..imaging.geometry import paper_mask
    H = _align(a, b)
    if H is None:
        return 0.0
    size, small = (a.shape[1], a.shape[0]), (1200, round(a.shape[0] * 1200 / a.shape[1]))
    over = lambda x: cv2.warpPerspective(x, H, size)  # noqa: E731
    clear = (over(np.full(b.shape[:2], 255, np.uint8)) > 250) & ~_hand_mask(a) & ~(over(_hand_mask(b).astype(np.uint8) * 255) > 0) & (paper_mask(a) > 0)
    clear = cv2.resize(clear.astype(np.uint8) * 255, small, interpolation=cv2.INTER_AREA) > 250

    def ink(x):
        g = cv2.cvtColor(cv2.resize(x, small, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        return cv2.GaussianBlur(cv2.morphologyEx(g, cv2.MORPH_BLACKHAT, np.ones((25, 25), np.uint8)).astype(np.float32), (0, 0), 5)

    ia, ib, n, got = ink(a), ink(over(b)), 60, []
    for y in range(0, small[1] - n + 1, n):
        for x in range(0, small[0] - n + 1, n):
            at = np.s_[y:y + n, x:x + n]
            sa, sb = float(ia[at].std()), float(ib[at].std())
            if clear[at].mean() < 0.8 or max(sa, sb) < 4:
                continue
            got.append(float(np.corrcoef(ia[at].ravel(), ib[at].ravel())[0, 1]) if min(sa, sb) > 0.3 else 0.0)
    return float(np.median(got)) if len(got) >= 10 else 0.0


def _refine(base: np.ndarray, wd: np.ndarray, reliable: np.ndarray) -> np.ndarray:
    """`wd` (the other shot, laid over `base` by one homography) bent a little further: a cover is never quite flat, and a patch cut from a
    shot that sits a few pixels off shows doubled letters. The flow between the two is smoothed hard (over a few lines of print) so it follows
    the curl of the paper and never the shape of a letter; where the shots cannot be compared (`reliable` False) it is carried in from around."""
    f = 1400 / base.shape[1]
    sa, sb = (cv2.resize(x, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) for x in (base, wd))

    def prep(x):
        g = cv2.GaussianBlur(cv2.cvtColor(x, cv2.COLOR_BGR2GRAY).astype(np.float32), (0, 0), 1.0)
        return cv2.normalize(g - cv2.GaussianBlur(g, (0, 0), 8), None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)

    flow = cv2.calcOpticalFlowFarneback(prep(sa), prep(sb), None, 0.5, 4, 41, 5, 7, 1.5, 0)
    ok = (cv2.resize(reliable.astype(np.uint8), (sa.shape[1], sa.shape[0]), interpolation=cv2.INTER_NEAREST) > 0).astype(np.float32)
    if ok.sum() < 2000:
        return wd
    sig = 20.0
    den = np.maximum(cv2.GaussianBlur(ok, (0, 0), sig), 1e-3)
    fl = np.stack([cv2.GaussianBlur(flow[..., i] * ok, (0, 0), sig) / den for i in (0, 1)], -1)
    fl = np.clip(fl, -40, 40)
    h, w = wd.shape[:2]
    big = cv2.resize(fl, (w, h), interpolation=cv2.INTER_LINEAR) / f
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    return cv2.remap(wd, gx + big[..., 0].astype(np.float32), gy + big[..., 1].astype(np.float32), cv2.INTER_CUBIC)


def _fill_glare(cur: np.ndarray, dn: np.ndarray, usable: np.ndarray) -> tuple[np.ndarray, float]:
    """The reflections of `cur` replaced by what `dn` (the other shot, laid over it) shows there. The reflection reaches further than its blown-out
    core: everything clearly brighter than in the other shot and connected to it goes. Returns (picture, share of the reflection replaced)."""
    from ..imaging.gloss import glare_map
    glare = glare_map(cur) > 0
    if not glare.any():
        return cur, 0.0
    k = max(5, cur.shape[1] // 150) | 1
    gray = lambda x: cv2.GaussianBlur(cv2.cvtColor(x, cv2.COLOR_BGR2GRAY), (k, k), 0).astype(np.float32)  # noqa: E731
    la, lb = gray(cur), gray(dn)
    reach = cv2.dilate(glare.astype(np.uint8), np.ones((8 * k + 1,) * 2, np.uint8)) > 0
    far = usable & ~reach
    off = float(np.median((la - lb)[far])) if far.any() else 0.0
    brighter = (((la - lb - off) > 14) & usable) | glare
    _, lab = cv2.connectedComponents(brighter.astype(np.uint8))
    hit = np.unique(lab[glare])
    halo = np.isin(lab, hit[hit > 0]) & reach
    halo = cv2.dilate(halo.astype(np.uint8), np.ones((k // 2 * 2 + 1,) * 2, np.uint8)) > 0       # only what the reflection really changed: print that agrees stays
    use = halo & usable & (glare_map(dn) == 0)
    if not use.any():
        return cur, 0.0
    ring = (cv2.dilate(halo.astype(np.uint8), np.ones((6 * k + 1,) * 2, np.uint8)) > 0) & ~halo & usable & ~glare
    d = dn.astype(np.float32)
    if ring.sum() > 500:                                    # the light of the other shot right around the patch, so that no block shows
        d = np.clip(d * np.median(cur[ring].astype(np.float32) / np.maximum(d[ring], 1.0), axis=0), 0, 255)
    w = cv2.GaussianBlur(use.astype(np.float32), (k, k), 0)[..., None] * usable[..., None]
    out = cur.astype(np.float32) * (1 - w) + d * w
    return np.clip(out, 0, 255).astype(np.uint8), float((use & glare).sum() / max(1, glare.sum()))


def _soft_zones(a: np.ndarray, b: np.ndarray, ok: np.ndarray) -> tuple[np.ndarray, float]:
    """Where `b` (aligned to `a`) is clearly sharper than `a`: a weight 0..1 over the picture and the share of the area it covers. Measured by how
    strong the edges of the print are over a stretch of a few lines, so a blank part (no edges in either) is never chosen."""
    sc = 1200 / a.shape[1]
    small = lambda x: cv2.cvtColor(cv2.resize(x, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32)  # noqa: E731
    ga, gb = small(a), small(b)
    edge = lambda g: cv2.GaussianBlur(np.abs(cv2.Laplacian(cv2.GaussianBlur(g, (0, 0), 0.8), cv2.CV_32F, ksize=3)), (0, 0), 14)  # noqa: E731
    ea, eb = edge(ga), edge(gb)
    okk = cv2.resize(ok.astype(np.uint8), (ga.shape[1], ga.shape[0]), interpolation=cv2.INTER_NEAREST) > 0
    okk = cv2.erode(okk.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
    if okk.sum() < 2000:
        return np.zeros(a.shape[:2], np.float32), 0.0
    floor = 0.25 * float(np.percentile(eb[okk], 90))
    # only where the base has print of its own: on blank paper the only edges are the shadow and the rim of a hand in the other shot
    ink = (cv2.morphologyEx(ga, cv2.MORPH_BLACKHAT, np.ones((15, 15), np.uint8)) > 0.12 * float(np.median(ga[okk]))).astype(np.uint8)
    ink = cv2.dilate(cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8)), np.ones((21, 21), np.uint8)) > 0
    soft = okk & ink & (eb > floor) & (eb > 1.6 * (ea + 0.5))
    w = cv2.GaussianBlur(cv2.dilate(soft.astype(np.uint8), np.ones((7, 7), np.uint8)).astype(np.float32), (0, 0), 3.0)
    w = cv2.resize(np.clip(w * 1.3, 0, 1), (a.shape[1], a.shape[0]), interpolation=cv2.INTER_LINEAR)
    return w, float(soft.sum()) / float(okk.sum())


def mend(base: np.ndarray, donors: list[np.ndarray], soft: bool = True) -> tuple[np.ndarray, float | None, float, float] | None:
    """The best of several shots of one page in one picture: the hand area of `base` is taken from the other shots where they show the print
    free, and the zones where another shot is clearly sharper are taken from it. Returns (picture, share of the hand area filled or None when
    there was no hand, share of the page that came from a sharper shot) or None when nothing could be laid over the base."""
    need = _hand_mask(base)
    out = base.astype(np.float32)
    open_ = need.copy()
    size = (base.shape[1], base.shape[0])
    k = max(5, base.shape[1] // 120) | 1
    used, sharpened = 0, 0.0
    from ..imaging.gloss import glare_map
    glare0 = int((glare_map(base) > 0).sum())
    if glare0 < GLARE_MIN * base.shape[0] * base.shape[1]:
        glare0 = 0                                                      # a few specks are no reflection
    glare_zone = cv2.dilate((glare_map(base) > 0).astype(np.uint8), np.ones((max(15, base.shape[1] // 60) | 1,) * 2, np.uint8)) > 0 if glare0 else np.zeros(base.shape[:2], bool)
    for d in donors:
        H = _align(base, d)
        if H is None:
            continue
        wd = cv2.warpPerspective(d, H, size, flags=cv2.INTER_CUBIC)
        seen = cv2.warpPerspective(np.full(d.shape[:2], 255, np.uint8), H, size) > 250
        dh = cv2.warpPerspective(_hand_mask(d).astype(np.uint8) * 255, H, size) > 0
        gd = cv2.GaussianBlur(cv2.cvtColor(wd, cv2.COLOR_BGR2GRAY), (0, 0), max(4.0, base.shape[1] / 300)).astype(np.float32)
        gb = cv2.GaussianBlur(cv2.cvtColor(base, cv2.COLOR_BGR2GRAY), (0, 0), max(4.0, base.shape[1] / 300)).astype(np.float32)
        # a cat, a sleeve or a mat in the other shot must not be taken over as "sharper print": where both shots show the page, they must agree
        both = seen & ~need
        ratio = gd / np.maximum(gb, 1.0)
        med = float(np.median(ratio[both])) if both.any() else 1.0
        cast = lambda x: cv2.GaussianBlur(x[..., 2].astype(np.float32) - x[..., 0].astype(np.float32), (0, 0), 6.0)  # noqa: E731  (red minus blue)
        cd = cast(wd) - cast(base)
        cd_med = float(np.median(cd[both])) if both.any() else 0.0
        differs = both & ((np.abs(ratio / max(med, 0.1) - 1.0) > 0.3) | (np.abs(cd - cd_med) > 12.0))   # the same page looks the same in both shots
        differs &= ~glare_zone                                           # where the base shows a reflection the shots are meant to differ
        grow = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * (base.shape[1] // 150) + 1,) * 2)
        elsewhere = dh | (cv2.dilate(differs.astype(np.uint8), grow) > 0)     # and where only sharpness is taken, the pages must agree
        ok = seen & ~dh & ~need
        if ok.sum() < 1000:
            continue
        gain = np.median(base[ok].reshape(-1, 3).astype(np.float32) / np.maximum(wd[ok].reshape(-1, 3).astype(np.float32), 1.0), axis=0)   # the light of the other shot
        donor = np.clip(wd.astype(np.float32) * gain, 0, 255)
        take = open_ & seen & ~dh
        if take.sum() >= 0.02 * max(1, open_.sum()) and open_.any():
            w = cv2.GaussianBlur(cv2.dilate(take.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(np.float32), (0, 0), k / 2)[..., None]
            w = np.clip(w * 1.4, 0.0, 1.0) * (seen & ~dh)[..., None]
            out = out * (1 - w) + donor * w
            open_ &= ~take
            used += 1
        if soft:
            sw, share = _soft_zones(np.clip(out, 0, 255).astype(np.uint8), np.clip(donor, 0, 255).astype(np.uint8), ok & ~elsewhere)
            if share >= 0.02:
                w = (sw * (seen & ~elsewhere & ~need))[..., None]
                tone = lambda x: cv2.GaussianBlur(x, (0, 0), base.shape[1] / 100)  # noqa: E731
                out = out * (1 - w) + np.clip(donor * (tone(out) / np.maximum(tone(donor), 1.0)), 0, 255) * w      # the sharper print in the light of the base: no shadow of the other shot comes along
                sharpened += share
                used += 1
        if glare0 > 0:                                                  # a reflection on the base: what the other shot shows there, tone carried in smoothly
            cur = np.clip(out, 0, 255).astype(np.uint8)
            dn = _refine(cur, np.clip(donor, 0, 255).astype(np.uint8), seen & ~dh & ~need & ~glare_zone)
            fixed, got = _fill_glare(cur, dn, seen & ~dh & ~need)
            if got > 0:
                out = fixed.astype(np.float32)
                used += 1
    if not used:
        return None
    filled = None if not need.any() else 1.0 - float(open_.sum()) / float(need.sum())
    deglared = 0.0
    if glare0 > 0:
        left = int((glare_map(np.clip(out, 0, 255).astype(np.uint8)) > 0).sum())
        deglared = max(0.0, 1.0 - left / glare0)
    return np.clip(out, 0, 255).astype(np.uint8), filled, min(1.0, sharpened), deglared


MEND_VERSION = 4         # 4: only shots whose print agrees are calculated together, and only print is sharpened; 2: parts of the other shot that do not look like the page (a cat on the book) are never taken over
MAX_SHOTS = 5             # shots of one page that are calculated into one (the base and the best four; the rest only count as duplicates)
GLARE_MIN = 0.0008        # share of the picture blown out by a reflection from which another shot is asked to fill it
GLARE_FIXED = 0.5         # share of the reflection that must be gone for the calculation to count
SOFT_MIN = 0.08          # share of the page that must come from a sharper shot before a picture is calculated for that alone


def key_of(group: list[dict]) -> str:
    return "-".join(str(x) for x in sorted(s["id"] for s in group))


def _snapshot(project, ids: list[int]) -> dict:
    """What undo needs: the status of the shots and the place, numbers and settings of their pages."""
    caps = {cid: st for cid, st in project.db.execute(f"SELECT id, status FROM captures WHERE id IN ({','.join('?' * len(ids))})", ids)}
    pages = [{"id": r[0], "capture": r[1], "status": r[2], "sort_key": r[3], "overrides": r[4], "label": r[5]} for r in
             project.db.execute(f"SELECT id, capture_id, status, sort_key, overrides, label FROM pages WHERE capture_id IN ({','.join('?' * len(ids))})", ids)]
    return {"captures": caps, "pages": pages}


def _memo_path(project, capture_id: int) -> Path:
    return MD.dir_of(project.root) / f"s{capture_id:06d}.nomend.json"


def _signature(project, files: list[str]) -> list:
    out = []
    for f in files:
        try:
            st = (project.root / f).stat()
            out.append([f, st.st_size, int(st.st_mtime)])
        except OSError:
            out.append([f, 0, 0])
    return out


def _memo_valid(project, memo: Path, files: list[str]) -> bool:
    try:
        d = json.loads(memo.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return d.get("v") == MEND_VERSION and d.get("sig") == _signature(project, files)


def _memo_write(project, memo: Path, files: list[str]) -> None:
    try:
        memo.parent.mkdir(parents=True, exist_ok=True)
        memo.write_text(json.dumps({"v": MEND_VERSION, "sig": _signature(project, files)}), encoding="utf-8")
    except OSError:
        pass


def _halves_over(project, a: dict, b: dict) -> list:
    """For the left and the right page of two shots of a double page: how much larger the outer edge of the page is in `b` than in `a`, measured against
    the inner edge (above 1: there the page rose towards the camera), or None where the two cannot be laid over each other. Remembered by file."""
    memo = project.root / "cache" / "lifted.json"
    try:
        known = json.loads(memo.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        known = {}
    key, back = f"{a['file']}|{b['file']}", f"{b['file']}|{a['file']}"
    if key in known:
        return known[key]
    if back in known:
        return [None if v is None else round(1 / v, 3) for v in known[back]]
    out = [None, None]
    imgs = [cv2.imread(str(project.root / x["file"])) for x in (a, b)]
    if all(x is not None for x in imgs):
        out = _outer_growth(*imgs)
    known[key] = out
    memo.parent.mkdir(parents=True, exist_ok=True)
    memo.write_text(json.dumps(known), encoding="utf-8")
    return out


def _outer_growth(a: np.ndarray, b: np.ndarray) -> list:
    from ..imaging.geometry import paper_mask
    small = [cv2.resize(x, (1600, round(x.shape[0] * 1600 / x.shape[1])), interpolation=cv2.INTER_AREA) for x in (a, b)]
    sift = cv2.SIFT_create(5000)
    (ka, da), (kb, db) = (sift.detectAndCompute(cv2.cvtColor(x, cv2.COLOR_BGR2GRAY), cv2.erode(paper_mask(x), np.ones((15, 15), np.uint8))) for x in small)
    if da is None or db is None or len(db) < 2:
        return [None, None]
    pairs = [m for m, n in (p for p in cv2.BFMatcher().knnMatch(da, db, k=2) if len(p) == 2) if m.distance < 0.75 * n.distance]
    if len(pairs) < 2 * HALF_INLIERS:
        return [None, None]
    pa, pb = np.float32([ka[m.queryIdx].pt for m in pairs]), np.float32([kb[m.trainIdx].pt for m in pairs])
    x0, x1 = np.percentile(pa[:, 0], [1, 99])
    mid, out = (x0 + x1) / 2, []
    for outer, inner in ((x0, mid), (x1, mid)):
        on = (pa[:, 0] >= min(outer, inner)) & (pa[:, 0] <= max(outer, inner))
        H, agree = cv2.findHomography(pa[on], pb[on], cv2.RANSAC, 6.0) if on.sum() >= HALF_INLIERS else (None, None)
        if H is None or int(agree.sum()) < HALF_INLIERS:
            out.append(None)
            continue
        y = float(np.median(pa[on][:, 1]))

        def tall(x):                                            # how tall 20 px of `a` are in `b` at this place
            p = cv2.perspectiveTransform(np.float32([[[x, y - 10]], [[x, y + 10]]]), H)[:, 0]
            return float(np.linalg.norm(p[1] - p[0]))

        edge, fold = tall(outer + 0.1 * (inner - outer)), tall(inner + 0.1 * (outer - inner))
        out.append(round(edge / fold, 3) if fold > 1 and edge > 1 else None)
    return out


def _surely_same(project, a: dict, b: dict) -> bool:
    """Two shots that may trade places: the pictures say so, or the text does, or both pages lie over each other and most words agree."""
    link = max(a.get("links", {}).get(b["id"], 0.0), b.get("links", {}).get(a["id"], 0.0))
    if link >= SURE or _same_text(project, a["id"], b["id"]):
        return True
    if link < SAME or a.get("kind") or b.get("kind"):
        return False
    wa, wb = _words_of(project, a["id"]), _words_of(project, b["id"])
    return min(len(wa), len(wb)) >= 40 and len(wa & wb) >= ALIKE * min(len(wa), len(wb)) and None not in _halves_over(project, a, b)


def _sure_part(project, group: list[dict]) -> list[dict]:
    """The shots of the group that are surely the page of the shot in the book (one leads to the next)."""
    start = next((s for s in group if s["status"] == "ok"), group[0])
    part, rest, grew = [start], [s for s in group if s is not start], True
    while grew and rest:
        more = [s for s in rest if any(_surely_same(project, s, o) for o in part)]
        part, rest, grew = part + more, [s for s in rest if s not in more], bool(more)
    return sorted(part, key=lambda s: s["id"])


def settle(project, group: list[dict], act: bool = True, drop: bool = True) -> dict:
    """One group: look at every shot, decide, and (when `act`) do it. Returns what was found and done."""
    part = _sure_part(project, group)
    sure = len(part) == len(group)
    if not sure and len(part) > 1:                                          # one doubtful shot does not keep the others from being settled: it is left as it is
        group, sure = part, True
    for s in group:
        img = cv2.imread(str(project.root / s["file"]))
        s["covered"], s["hand"] = (False, 0.0) if img is None else _hand_on_cover(img) if s.get("kind") else hand_of(img)
    if sure and not any(s.get("kind") for s in group):                       # a page that was still in the air counts like one with a hand over it: any shot of it lying flat is better
        for s in group:
            s["lifted"] = any((v or 0) >= LIFTED for o in group if o is not s and not s["covered"] for v in _halves_over(project, o, s))
        for s in group:
            s["covered"] = s["covered"] or s["lifted"]
    ids = [s["id"] for s in group]
    # the shot that is in the book keeps its seat unless another is clearly sharper (a few percent is no reason to shuffle)
    ranked = sorted(group, key=lambda s: -(s["sharp"] or s["score"]) * (1.15 if s["status"] == "ok" else 1.0))
    base = ranked[0]
    res = {"key": key_of(group), "shots": [{k: s[k] for k in ("id", "status", "covered", "hand", "sharp")} for s in group],
           "keep": base["id"], "mended": None, "restored": False, "set_aside": []}
    free = [s for s in ranked if not s["covered"]]
    keep = free[0] if (base["covered"] and free) else base
    # shots are put aside or taken out of the bin only where they are surely the same page. After a weaker likeness they may still be calculated together, but only
    # those whose print agrees all over: that two pictures can be laid over each other is no proof, a manual shows the same window on page after page
    drop = drop and sure
    sharp = lambda s: s["sharp"] or s["score"] or 0.0  # noqa: E731
    if sure and base["covered"] and free and sharp(free[0]) >= AS_SHARP * sharp(base):
        base = keep                                          # nothing to calculate: this page was photographed properly once
        res["keep"] = keep["id"]
    done = MD.path_for(project.root, base["id"], project.root / base["file"])
    meta = json.loads(done.with_suffix(".json").read_text(encoding="utf-8")) if done else {}
    fresh = bool(done and meta.get("shots") == ids and meta.get("v") == MEND_VERSION)
    if fresh:                                                               # made before from these very shots: not calculated again
        made = (None, meta.get("filled"), float(meta.get("sharpened") or 0.0), float(meta.get("deglared") or 0.0))
    else:
        others = sorted((s for s in group if s is not base), key=lambda s: (s["covered"], -(s["sharp"] or s["score"])))     # the freest, sharpest shot fills first, the rest what is left
        files = [base["file"]] + [s["file"] for s in others[:MAX_SHOTS - 1]]
        memo = _memo_path(project, base["id"])
        if _memo_valid(project, memo, files):                               # looked at before, these very pictures, and nothing was worth calculating: not tried again
            made = None
        else:
            base_img = cv2.imread(str(project.root / base["file"]))
            donors = [d for s in others[:MAX_SHOTS - 1] if (d := cv2.imread(str(project.root / s["file"]))) is not None] if base_img is not None else []
            if not sure and not any(s.get("kind") for s in group):          # (a cover has little print; its likeness is asked for more strictly above)
                donors = [d for d in donors if print_agrees(base_img, d) >= AGREES]
            made = mend(base_img, donors) if donors else None
            worthless = (not made) or not ((made[1] is None or made[1] >= FILLED) and (made[1] is not None if base["covered"] else (made[2] >= SOFT_MIN or made[3] >= GLARE_FIXED)))
            if worthless and act:
                _memo_write(project, memo, files)
    if made:
        hand_ok = made[1] is None or made[1] >= FILLED
        worth = made[1] is not None if base["covered"] else (made[2] >= SOFT_MIN or made[3] >= GLARE_FIXED)   # a covered base must be mended; a free one only for the zones or a reflection
        if hand_ok and worth:
            keep = base
            res["mended"] = {"filled": None if made[1] is None else round(made[1], 2), "sharpened": round(made[2], 2), "deglared": round(made[3], 2), "from": [s["id"] for s in group if s is not base]}
            if act and made[0] is not None:
                _write_mend(project, base, made[0], ids, made[1], made[2], made[3])
    res["keep"] = keep["id"]
    if act and done and not fresh and res["mended"] is None:                # an older calculation that no longer stands (see MEND_VERSION)
        done.unlink(missing_ok=True)
        done.with_suffix(".json").unlink(missing_ok=True)
    if not act:
        return res
    res["before"] = _snapshot(project, ids)
    kept = next(s for s in group if s["id"] == res["keep"])
    if not sure:
        return res                                           # nothing is calculated, moved, taken out or put aside
    if kept["status"] != "ok":
        project.restore_capture(kept["id"])
        res["restored"] = True
    if drop:
        active = [s for s in group if s["status"] == "ok" and s["id"] != kept["id"]]
        if active and (res["restored"] or kept["status"] == "ok"):
            _take_place(project, kept, active)
        for s in group:
            if s["id"] != kept["id"] and s["status"] in ("ok",):
                two = {p.capture_id: p for p in project.pages() if p.part == "F" and p.capture_id in (s["id"], kept["id"])} if s.get("kind") else {}
                if len(two) == 2 and (two[kept["id"]].overrides or {}).get("mode") == "cover":       # another shot of a cover still helps where the lamp stood in the better one
                    from ..imaging.closed import lend
                    lend(project, two[kept["id"]], two[s["id"]])
                else:
                    project.trash_capture(s["id"])
                res["set_aside"].append(s["id"])
    return res


def _words_of(project, cid: int) -> set[str]:
    """The words of the text read for a capture (the background reads every shot while it is scanned)."""
    out: set[str] = set()
    for f in (project.root / "cache" / "ocr").glob(f"s{cid:06d}_*.txt"):
        try:
            out |= {w for w in re.findall(r"[^\W\d_]{4,}", f.read_text(encoding="utf-8").lower())}
        except OSError:
            continue
    return out


def _same_text(project, a: int, b: int) -> bool:
    """Two shots read the same words: the same page, even where the pictures are too different for the features to say it surely (a page turned a little, a hand)."""
    wa, wb = _words_of(project, a), _words_of(project, b)
    if len(wa) < 40 or len(wb) < 40:
        return False
    both = len(wa & wb)
    return both / min(len(wa), len(wb)) >= 0.85 and both / len(wa | wb) >= 0.6       # reading noise differs between two shots, so judged by the smaller reading


def _take_place(project, kept: dict, others: list[dict]) -> None:
    """The shot that stays takes over the place, the numbers and what was set by hand of the first active shot of the page."""
    pages = project.pages()
    first = next((s for s in others if any(p.capture_id == s["id"] for p in pages)), None)
    if first is None:
        return
    theirs = [p for p in pages if p.capture_id == first["id"]]
    standing = [p.sort_key for p in pages if p.capture_id == kept["id"]]
    if standing and min(standing) <= min(p.sort_key for p in theirs):
        return                    # the shot that stays already stands at the place of the page (or before it): it keeps its own place, numbers and settings
    mine = project.db.execute("SELECT id, overrides FROM pages WHERE capture_id=? ORDER BY id", (kept["id"],)).fetchall()
    for (pid, own), gone in zip(mine, sorted(theirs, key=lambda p: p.part)):
        own, ov = _info(own), dict(gone.overrides or {})
        if own.get("mode") in ("cover", "spine") and not ov.get("mode"):      # it was told to be a cover, the shot that goes was not: it stays one
            ov |= {k: v for k, v in own.items() if k == "mode" or k.startswith("cover_")}
        project.db.execute("UPDATE pages SET sort_key=?, overrides=?, label=? WHERE id=?", (gone.sort_key, json.dumps(ov), gone.label, pid))


def _write_mend(project, base: dict, img: np.ndarray, ids: list[int], filled: float | None, sharpened: float, deglared: float = 0.0) -> None:
    d = MD.dir_of(project.root)
    d.mkdir(parents=True, exist_ok=True)
    out = d / f"s{base['id']:06d}.jpg"
    cv2.imwrite(str(out), img, [cv2.IMWRITE_JPEG_QUALITY, 95])
    st = (project.root / base["file"]).stat()
    meta = {"base_size": st.st_size, "base_mtime": int(st.st_mtime), "shots": ids, "made": time.time(),
            "filled": None if filled is None else round(filled, 3), "sharpened": round(sharpened, 3), "deglared": round(deglared, 3), "v": MEND_VERSION}
    out.with_suffix(".json").write_text(json.dumps(meta), encoding="utf-8")


def _load(project) -> dict:
    try:
        return json.loads((project.root / "cache" / "survey.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(project, data: dict) -> None:
    f = project.root / "cache" / "survey.json"
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, f)


def _locks(project) -> set[str]:
    try:
        return set(json.loads((project.root / "cache" / "survey_locks.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return set()


def _lost_covers(project) -> None:
    """Covers that an earlier version took the word "cover" from when it put another shot of them aside: they get it back, and the shot is looked at again."""
    for g in _load(project).get("groups", []):
        for was in (g.get("before") or {}).get("pages", []) if g.get("set_aside") and not g.get("undone") else []:
            old = _info(was.get("overrides"))
            now = project.db.execute("SELECT status, overrides FROM pages WHERE id=?", (was["id"],)).fetchone()
            if was["status"] != "ok" or old.get("mode") not in ("cover", "spine") or now is None or now["status"] != "ok" or now["overrides"] != "{}":
                continue
            project.db.execute("UPDATE pages SET overrides=? WHERE id=?", (json.dumps(old), was["id"]))
            for cid in g["set_aside"]:
                project.restore_capture(cid)


def run(project, act: bool = True) -> dict:
    """The survey of the whole book (cache/survey.json). With `act` False only looks and writes the map. Duplicates are put aside only
    when the project setting `drop_duplicates` is on; restoring and mending always happen, they lose nothing. A group the user took back
    (`undo`) is left as it is."""
    out = {"groups": [], "restored": 0, "mended": 0, "set_aside": 0}
    try:
        drop = bool(project.setting("drop_duplicates"))
        if not project.setting("page_identity"):                  # look-alike sheets (forms, receipts) must never be taken for the same page
            out["acted"], out["skipped"] = False, "page identity is off for this project"
            _save(project, out)
            return out
        if project.setting("repair_mode") == "ask":              # the user wants to be asked before anything is changed: the map only
            act = False
        out["acted"] = act
        if act and project.setting("layout") == "double":         # what is a closed book is told first: a cover is compared with covers, and the hand that holds it does not count
            from ..imaging.closed import mark_covers
            _lost_covers(project)
            mark_covers(project)
        prev = {g["key"]: g for g in _load(project).get("groups", []) if g.get("key")}
        locked = _locks(project)
        moved = False
        for g in groups(project):
            if moved and PG.stopped():                            # between two groups everything stands: what was done and the way back are saved
                project.rebuild_pages_dir()
            PG.checkpoint()
            key = key_of(g)
            r = settle(project, g, act=act and key not in locked, drop=drop)
            if key in locked:
                r["locked"] = True
            old = prev.get(key)
            if act and old and old.get("before") and not r["restored"] and not r["set_aside"] and not old.get("undone"):
                r["before"], r["restored"], r["set_aside"] = old["before"], old["restored"], old["set_aside"]      # done in an earlier run: the way back stays
            if old and old.get("undone"):
                r["undone"] = True
            out["groups"].append(r)
            out["restored"] += int(r["restored"])
            out["mended"] += int(bool(r["mended"]))
            out["set_aside"] += len(r["set_aside"])
            if act and (r["restored"] or r["set_aside"]):         # shots changed their place: the way back is kept at once, whatever happens to the rest
                moved, done = True, {x["key"] for x in out["groups"]}
                _save(project, {**out, "groups": out["groups"] + [g_ for k, g_ in prev.items() if k not in done]})
        if act:
            _clear_old(project, out["groups"], locked)
        if act and (out["restored"] or out["set_aside"]):
            project.rebuild_pages_dir()
        _save(project, out)
    except Exception:  # noqa: BLE001 - the survey helps, it never stops a run
        swallowed("survey.run")
    return out


def _clear_old(project, found: list[dict], locked: set[str]) -> None:
    """Calculated pictures nobody stands behind any more (their shots are no longer taken for one page) go, else the page would be made from them for ever."""
    stay = {g["keep"] for g in found if g["mended"]} | {int(x) for k in locked for x in k.split("-")}
    for meta in MD.dir_of(project.root).glob("s*.json"):
        if meta.name.count(".") == 1 and int(meta.stem[1:]) not in stay:
            meta.with_suffix(".jpg").unlink(missing_ok=True)
            meta.unlink(missing_ok=True)


def undo(project, key: str) -> dict:
    """Takes one group back as it was before the survey touched it (status of the shots, place and numbers of the pages) and removes the
    calculated picture; the group is left alone from then on."""
    data = _load(project)
    g = next((x for x in data.get("groups", []) if x.get("key") == key), None)
    if g is None or not g.get("before"):
        raise ValueError("Nothing to take back for this page")
    before = g["before"]
    for cid, status in before["captures"].items():
        project.db.execute("UPDATE captures SET status=? WHERE id=?", (status, int(cid)))
    for pg in before["pages"]:
        project.db.execute("UPDATE pages SET status=?, sort_key=?, overrides=?, label=? WHERE id=?", (pg["status"], pg["sort_key"], pg["overrides"], pg["label"], pg["id"]))
    for f in MD.dir_of(project.root).glob(f"s{g['keep']:06d}.*"):
        f.unlink(missing_ok=True)
    for cid in before["captures"]:                       # what was straightened under the settings of the survey is made again (the cover thumbnail follows)
        for f in (project.root / "cache" / "processed").glob(f"s{int(cid):06d}_*"):
            f.unlink(missing_ok=True)
        for f in (project.root / "cache" / "render").glob(f"s{int(cid):06d}_*"):
            f.unlink(missing_ok=True)
    project.rebuild_pages_dir()
    g.update(undone=True, restored=False, set_aside=[], mended=None)
    data["restored"] = sum(int(x["restored"]) for x in data["groups"])
    data["set_aside"] = sum(len(x["set_aside"]) for x in data["groups"])
    data["mended"] = sum(int(bool(x["mended"])) for x in data["groups"])
    _save(project, data)
    (project.root / "cache" / "survey_locks.json").write_text(json.dumps(sorted(_locks(project) | {key})), encoding="utf-8")
    return g


def lines(root: Path) -> list[str]:
    """For the quality report."""
    try:
        d = json.loads((Path(root) / "cache" / "survey.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not d.get("groups"):
        return []
    if d.get("acted") is False:
        return [f"- Survey of the shots: {len(d['groups'])} pages were photographed more than once; nothing was changed (repair mode ask: `jbs repair` shows them)"]
    md = [f"- Survey of the shots: {len(d['groups'])} pages were photographed more than once; "
          f"{d['restored']} better shot(s) taken out of the bin, {d['set_aside']} put aside, {d['mended']} calculated from several shots"]
    for g in d["groups"]:
        if g.get("mended") or g.get("restored"):
            m = g.get("mended")
            what = ", ".join(x for x in (f"hand area filled to {m['filled'] * 100:.0f} %" if m and m.get("filled") is not None else "",
                                         f"{m['sharpened'] * 100:.0f} % of the page taken from a sharper shot" if m and m.get("sharpened") else "",
                                         f"reflection filled from another shot ({m['deglared'] * 100:.0f} %)" if m and m.get("deglared") else "") if x)
            md.append(f"  - shots {', '.join(str(s['id']) for s in g['shots'])}: "
                      + (f"calculated into one ({what})" if m else f"shot {g['keep']} taken out of the bin (the others had a hand over the print or were softer)"))
    return md
