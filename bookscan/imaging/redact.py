"""Blacking out (redaction) so that nothing can be brought back from what is exported.

The pixels of the straightened page are overwritten, at the one place everything else is made from: the page pictures of
every PDF and other format, and the text recognition. So there is no text under the black, neither visible nor hidden.
Areas are given as shares of the dewarped page. The raw pictures are untouched (they stay with the project, never go
into an export, and removing the area brings the page back).

The straightened page can come out differently later: another setting, a better program, a better shot of the same page. So
a small picture of the page with its black areas is kept (`redact/` in the book) as it was when they were marked; on a page
made anew the areas are looked for by the print around them and move with it."""
from __future__ import annotations

import shutil
from pathlib import Path

import cv2
import numpy as np

from .samepage import features, match

SPARE = 2                 # pixels added around an area
FOLDER = "redact"         # in the book: the pages as they were when their areas were marked
SIDE = 2200               # longer side of these pictures
SAME_GRAIN = 0.9          # likeness (correlation) of the paper grain from which a page lies where it lay (measured: 0.94 and more, one pixel beside 0.77)
STAY = 3.0                # pixels of the straightened page: an area that moved less than that stays as it is


def blacken(path: Path, rects: list) -> bool:
    """Paints the areas black in a page file; True if anything changed (the file is then written anew)."""
    img = cv2.imread(str(path))
    if img is None:
        raise RuntimeError(f"Cannot black out, page picture missing: {path}")
    H, W = img.shape[:2]
    changed = False
    for x0, y0, x1, y1 in rects:
        area = np.s_[max(0, int(y0 * H) - SPARE): min(H, int(np.ceil(y1 * H)) + SPARE),
                     max(0, int(x0 * W) - SPARE): min(W, int(np.ceil(x1 * W)) + SPARE)]
        if img[area].size and img[area].max() > 24:          # already black: leave the file alone
            img[area] = 0
            changed = True
    if changed:
        cv2.imwrite(str(path), img, [cv2.IMWRITE_JPEG_QUALITY, 93])
    return changed


def _black(img: np.ndarray, rects: list) -> bool:
    H, W = img.shape[:2]
    parts = [img[int(y0 * H):int(np.ceil(y1 * H)), int(x0 * W):int(np.ceil(x1 * W))] for x0, y0, x1, y1 in rects]
    return all(not a.size or np.percentile(a, 99) <= 24 for a in parts)


def remember(root: Path, key: str, flat: Path) -> None:
    """Keeps how the page looks now, with its black areas in place."""
    img = cv2.imread(str(flat))
    if img is None:
        return
    k = min(1.0, SIDE / max(img.shape[:2]))
    folder = Path(root) / FOLDER
    folder.mkdir(exist_ok=True)
    tmp = folder / f"{key}.tmp.jpg"
    cv2.imwrite(str(tmp), cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 85])
    tmp.replace(folder / f"{key}.jpg")
    (folder / f"{key}.lost").unlink(missing_ok=True)


def before(root: Path, pages: list) -> None:
    """Called before pages are straightened: a page whose areas were marked by an older version has no picture yet; it is made from the page that is still there."""
    marked = {p.key: p.overrides["redact"] for p in pages if (p.overrides or {}).get("redact")}
    folder = Path(root) / FOLDER
    if folder.is_dir():
        for f in folder.iterdir():                          # areas that were taken back
            if f.name.split(".")[0] not in marked:
                f.unlink(missing_ok=True)
    for key, rects in marked.items():
        flat = Path(root) / "cache" / "processed" / f"{key}_flat.jpg"
        if not (folder / f"{key}.jpg").is_file() and flat.is_file():
            img = cv2.imread(str(flat))
            if img is not None and _black(img, rects):
                remember(root, key, flat)


def hand_over(root: Path, old: str, new: str) -> None:
    """Another shot takes the place of a page with everything set by hand: its areas are found again on the new one."""
    f = Path(root) / FOLDER / f"{old}.jpg"
    if f.is_file():
        shutil.copy2(f, f.with_name(f"{new}.jpg"))


def _grain(img: np.ndarray, free: np.ndarray) -> np.ndarray:
    """The texture of paper and print without light and colour, nothing where it is not `free`."""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32) if img.ndim == 3 else img.astype(np.float32)
    g = cv2.GaussianBlur(g, (0, 0), 1.0) - cv2.GaussianBlur(g, (0, 0), 4.0)
    return np.clip(g, -12, 12) * free


def unmoved(was: np.ndarray, now: np.ndarray, rects: list) -> bool:
    """Whether the page made anew lies exactly as it did: the grain of its paper is the same in every part of it. That needs no print, so it also answers for an
    empty page with a label on it; one pixel beside, and the grain no longer fits."""
    h, w = was.shape[:2]
    if abs(now.shape[1] * h / now.shape[0] - w) > 1.0:
        return False
    now = cv2.resize(now, (w, h), interpolation=cv2.INTER_AREA)
    free = np.ones((h, w), np.float32)
    for x0, y0, x1, y1 in rects:
        free[max(0, int(y0 * h) - 16):int(y1 * h) + 17, max(0, int(x0 * w) - 16):int(x1 * w) + 17] = 0
    a, b, fits = _grain(was, free), _grain(now, free), []
    for ys in np.array_split(np.arange(h), 6):
        for xs in np.array_split(np.arange(w), 4):
            part = np.s_[ys[0]:ys[-1] + 1, xs[0]:xs[-1] + 1]
            if free[part].mean() < 0.25:
                continue
            x, y = a[part].ravel(), b[part].ravel()
            if min(x.std(), y.std()) < 0.15:               # a bare part (white added at the rim) says nothing
                continue
            fits.append(float(np.corrcoef(x, y)[0, 1]))
    return len(fits) >= 8 and float(np.percentile(fits, 10)) >= SAME_GRAIN


def find_again(was: np.ndarray, now: np.ndarray, rects: list) -> list | None:
    """The areas marked on the page `was` as areas of the page `now`; None if they cannot be found for sure."""
    m = match(features(was, SIDE), features(now, SIDE))
    if m is None or m["to"] is None or m["n"] < 40:
        return None
    (h, w), (H, W) = was.shape[:2], now.shape[:2]
    src, dst = m["src"], m["to"](m["src"])
    A = np.c_[src, np.ones(len(src))]
    flat = np.linalg.lstsq(A, dst, rcond=None)[0]
    even = float(np.percentile(np.linalg.norm(A @ flat - dst, axis=1), 90))      # how far the page is bent between the two
    out = []
    for x0, y0, x1, y1 in rects:
        xs, ys = np.linspace(x0 * w, x1 * w, 9), np.linspace(y0 * h, y1 * h, 9)
        edge = np.float32([(x, y) for y in ys for x in xs])
        reach = 0.2 * h
        near = (np.abs(src[:, 0] - np.clip(src[:, 0], xs[0], xs[-1])) < reach) & (np.abs(src[:, 1] - np.clip(src[:, 1], ys[0], ys[-1])) < reach)
        if near.sum() >= 8 and m["error"] < 0.003 * H:
            local = np.linalg.lstsq(A[near], dst[near], rcond=None)[0] if near.sum() >= 30 else flat
            to = np.c_[edge, np.ones(len(edge))] @ local                # (the print around it, not the bent fit: that one runs away beyond the last letters)
        elif even < 0.004 * H:                                         # nothing printed around it, but the whole page only moved evenly
            to = np.c_[edge, np.ones(len(edge))] @ flat
        else:
            return None
        a, b = to.min(axis=0), to.max(axis=0)
        old = np.array([x0 * W, y0 * H, x1 * W, y1 * H])
        new = np.array([a[0], a[1], b[0], b[1]])
        if np.abs(new - old).max() <= STAY:
            out.append([x0, y0, x1, y1])
            continue
        g = 1 + 2 * m["error"]
        new = np.clip((new + [-g, -g, g, g]) / [W, H, W, H], 0, 1)
        if new[2] - new[0] < 0.5 * min(x1 - x0, 1) * w / W or new[3] - new[1] < 1e-4:      # pushed off the page or shrunk away: not to be trusted
            return None
        out.append([round(float(v), 5) for v in new])
    return out


def _follow(root: Path, p, flat: Path, change) -> bool:
    """The areas of a page that was made anew are moved to where they belong. False: they could not be found again."""
    folder = Path(root) / FOLDER
    kept, now, rects = folder / f"{p.key}.jpg", cv2.imread(str(flat)), p.overrides["redact"]
    lost = folder / f"{p.key}.lost"
    if lost.exists():
        was = cv2.imread(str(kept)) if kept.is_file() else None
        if was is None or now is None or not unmoved(was, now, rects):
            return False
        lost.unlink(missing_ok=True)                        # it lies where it lay after all
    if now is None or not kept.is_file() or _black(now, rects):
        return True
    was = cv2.imread(str(kept))
    found = None if was is None else rects if unmoved(was, now, rects) else find_again(was, now, rects)
    if found is None:
        (folder / f"{p.key}.lost").touch()
        return False
    if found != rects:
        ov = dict(p.overrides, redact=found)
        if ov.get("burned"):
            ov["burned"] = [found[rects.index(r)] if r in rects else r for r in ov["burned"]]
        p.overrides = ov
        change(p.id, overrides=ov)
        kept.unlink(missing_ok=True)                        # taken anew below, once the black is in place
    return True


def apply(pages: list, feats: dict, root: Path | None = None, change=None) -> int:
    """Blacks out every page that has areas; returns how many pages have them. A page that should be blacked out but
    cannot be stops the run: rather no export than one that shows what must not be shown."""
    n, lost = 0, []
    for p in pages:
        rects = (p.overrides or {}).get("redact")
        if not rects:
            continue
        f = feats.get(p.key)
        if not f or not f.get("ok"):
            continue                                        # a page that was not made is not exported either
        if Path(f["flat"]).name != f"{p.key}_flat.jpg":      # a joined double page has other coordinates than what was marked
            raise RuntimeError(f"Blacking out works on single pages: set the mode of scan {p.capture_id} to normal first")
        flat = Path(f["flat"])
        if root is not None and not _follow(root, p, flat, change):
            lost.append(p.capture_id)
        blacken(flat, p.overrides["redact"])
        if root is not None and p.capture_id not in lost and not (Path(root) / FOLDER / f"{p.key}.jpg").is_file():
            remember(root, p.key, flat)
        n += 1
    if lost:
        raise RuntimeError(f"Straightened anew, and the place of a blacked-out area was not found again: open the page of scan {', '.join(map(str, lost))}, take the area back and mark it again")
    return n


def leaks(pages: list, hocrs: dict) -> list[str]:
    """The last look before files are written: no recognised word may lie under a blacked-out area. Returns page keys."""
    bad = []
    for p in pages:
        h = hocrs.get(p.key)
        rects = (p.overrides or {}).get("redact")
        if h is None or not rects:
            continue
        _, _, W, H = h.page
        for text, conf, x0, y0, x1, y1 in h.words:
            cx, cy = (x0 + x1) / 2 / W, (y0 + y1) / 2 / H
            if conf >= 40 and sum(c.isalnum() for c in text) >= 2 and any(a <= cx <= c and b <= cy <= d for a, b, c, d in rects):
                bad.append(p.key)
                break
    return bad
