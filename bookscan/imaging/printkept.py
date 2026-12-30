"""Is every word that was read on the straightened page still there on the finished one? The recognition reads a page before its margins are cleaned, so its
words are the witness: where one of them was printed, the finished picture must show print as well. A page that lost words is drawn once more without the
cleaning of its margins (`heal`); what stays away then is a finding of the check ("words_removed").

What stands above the line of a running head is wiped as a rest of the cutting mat (`pipeline.auto_erase`); where surely read words stand there it is the
head itself (`heads`), and it stays.

Print can also be eaten into without being gone: on a page that came out pale (a blurred shot, grey letters) the strokes are no darker than what shows
through from the other side of a sheet, and are taken for it. `eaten` compares the strokes of every read word before and after; such a page is drawn as a
pale one (`pale`; render: `pale_print`), and so is the other page of the same shot, when a word of it is eaten as well.

Kept in cache/kept.json: "pages" {page key: [mark of the files, [words], [eaten words]]} so that a page is only looked at again when its files change, and "gentle"
{page key: true} for the pages whose margins are left alone (false: tried, and it brought nothing back), "heads" {page key: true} for the pages with print above that line, and "pale" {page key: true or false} like "gentle"."""
from __future__ import annotations

import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from ..core import governor as GV
from ..core import progress as PG
from ..core.log import swallowed
from .render import hand_transform

VERSION = 2               # one more when the look changes
SURE = 80                 # only words read this surely are a witness
CONTRAST = 45             # between the darkest and the lightest point of the place where the word stood
LEAST, LETTERS = 2, 8     # one word alone, or two scraps, may be misread dirt or the print of the other side
FAINT = (20, 110)         # strokes this much darker than their paper can be taken for show-through; darker ones never are
EATEN = 0.3               # share of its strokes from which a word is eaten into (over six books, 200,000 words: none on a sharp page)
PALE_LEAST = 3            # so many eaten words make a pale page
TELLING = re.compile(r"[^\W\d_]{3,}|\d{3,}")      # (one or two figures: the ruler of a mat)
CLEANED = ("keep", "plate")                       # what tells the renderer to clean the margins


def _load(root: Path) -> dict:
    try:
        d = json.loads((Path(root) / "cache" / "kept.json").read_text(encoding="utf-8"))
        return d if isinstance(d.get("pages"), dict) and isinstance(d.get("gentle"), dict) else {"pages": {}, "gentle": {}}
    except (OSError, ValueError, AttributeError):
        return {"pages": {}, "gentle": {}}


def _save(root: Path, d: dict) -> None:
    f = Path(root) / "cache" / "kept.json"
    try:
        part = f.with_suffix(".tmp")
        part.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        os.replace(part, f)
    except OSError:
        swallowed("printkept._save")                          # only a memory: looked at again next time


def gentle(root: Path) -> set[str]:
    """The pages whose margins are left as they are, because cleaning them took print away."""
    return {k for k, v in _load(root)["gentle"].items() if v}


def pale(root: Path) -> set[str]:
    """The pages whose own print is so pale that it was taken for the print of the other side."""
    return {k for k, v in (_load(root).get("pale") or {}).items() if v}


def placer(root: Path):
    """(page key, placement) -> the placement with what is known about the print of the page."""
    faint, soft = pale(root), gentle(root)
    return lambda key, pl: {**spare(pl), "pale": True} if key in faint else spare(pl) if key in soft else pl


def heads(root: Path) -> set[str]:
    """The pages with print above the line of their head: nothing is wiped there."""
    return set(_load(root).get("heads") or {})


def printed_heads(pages: list, feats: dict, hocrs: dict) -> set[str]:
    """The pages on which the strip that would be wiped as a rest of the mat holds surely read words (one is enough: "Index")."""
    out = set()
    for p in pages:
        me, h = (feats.get(p.key) or {}).get("measure") or {}, hocrs.get(p.key)
        if not me.get("junk_top") or h is None or not h.page[3]:
            continue
        end = float(me["junk_top"]) / me["H"] * h.page[3]
        if any(conf >= SURE and re.search(r"[^\W\d_]{4,}", text) and (y0 + y1) / 2 < end for text, conf, _x0, y0, _x1, y1 in h.words):
            out.add(p.key)
    return out


def spare(pl: dict) -> dict:
    """The placement of a page without the orders to clean its margins."""
    return {**{k: v for k, v in pl.items() if k not in CLEANED}, "gentle": True}


def _by_hand(pl: dict, x: float, y: float) -> bool:
    """Does somebody's own work on the page (rubbed out, cut off, set anew, painted over, blacked out) explain that nothing stands here?"""
    if any(a <= x <= c and b <= y <= d for a, b, c, d in pl.get("erase") or []):
        return True
    if pl.get("crop") and not (pl["crop"][0] <= x <= pl["crop"][2] and pl["crop"][1] <= y <= pl["crop"][3]):
        return True
    return any(abs(x - px) < 0.05 and abs(y - py) < 0.03 for s in pl.get("spots") or [] for px, py in s["pts"])


def missing_words(picture: np.ndarray, hocr, size: tuple[int, int], pl: dict, canvas) -> list[str]:
    """The surely read words of a page whose place on the finished picture (grey, any size) is bare paper. `size`: of the straightened page."""
    _, _, pw, ph = hocr.page
    if not pw or not ph or picture is None:
        return []
    (W, H), (cw, ch), (h, w) = size, canvas, picture.shape[:2]
    m, sx = hand_transform(W, H, pl), float(pl.get("scale", 1.0))
    sy, out = float(pl.get("scale_y", sx)), []
    for text, conf, x0, y0, x1, y1 in hocr.words:
        if conf < SURE or not TELLING.search(text):
            continue
        a, b, c, d = x0 / pw * W, y0 / ph * H, x1 / pw * W, y1 / ph * H
        if m is not None:
            pts = np.array([[a, b, 1], [c, b, 1], [c, d, 1], [a, d, 1]], np.float64) @ m.T
            pts = pts[:, :2] / pts[:, 2:3]
            a, b, c, d = pts[:, 0].min(), pts[:, 1].min(), pts[:, 0].max(), pts[:, 1].max()
        a, b, c, d = ((pl.get("dx", 0.0) + a * sx) / cw, (pl.get("dy", 0.0) + b * sy) / ch, (pl.get("dx", 0.0) + c * sx) / cw, (pl.get("dy", 0.0) + d * sy) / ch)
        if a < 0 or b < 0 or c > 1 or d > 1 or _by_hand(pl, (a + c) / 2, (b + d) / 2):      # (beyond the sheet: "print_outside" tells that)
            continue
        spot = picture[int(b * h): int(d * h) + 1, int(a * w): int(c * w) + 1]
        if spot.size >= 12 and int(spot.max()) - int(spot.min()) < CONTRAST and int(spot.max()) > 150:      # (evenly black: blacked out)
            out.append(text)
    return out if len(out) >= LEAST and sum(map(len, out)) >= LETTERS else []


def eaten(flat: np.ndarray, picture: np.ndarray, hocr, pl: dict, canvas) -> list[str]:
    """The read words with pale strokes of which a good part is missing on the finished picture. `flat`, `picture`: the straightened and the finished page, grey."""
    _, _, pw, ph = hocr.page
    if not pw or not ph or flat is None or picture is None:
        return []
    (H, W), (h, w), (cw, ch) = flat.shape[:2], picture.shape[:2], canvas
    sx = float(pl.get("scale", 1.0))
    m = np.array([[sx * w / cw, 0, pl.get("dx", 0.0) * w / cw], [0, float(pl.get("scale_y", sx)) * h / ch, pl.get("dy", 0.0) * h / ch], [0, 0, 1]], np.float64)
    by_hand = hand_transform(W, H, pl)
    if by_hand is not None:
        m = m @ (by_hand if by_hand.shape[0] == 3 else np.vstack([by_hand, [0, 0, 1]]))
    was, out = cv2.warpPerspective(flat, m, (w, h), flags=cv2.INTER_LINEAR, borderValue=255), []
    for text, conf, x0, y0, x1, y1 in hocr.words:
        if conf < 50 or sum(c.isalnum() for c in text) < 3:
            continue
        pts = np.array([[x, y, 1.0] for x in (x0 / pw * W, x1 / pw * W) for y in (y0 / ph * H, y1 / ph * H)]) @ m.T
        pts = pts[:, :2] / pts[:, 2:3]
        (a, b), (c, d) = pts.min(axis=0).astype(int), pts.max(axis=0).astype(int) + 1
        if a < 0 or b < 0 or c > w or d > h or _by_hand(pl, (a + c) / 2 / w, (b + d) / 2 / h):
            continue
        s, q = was[b:d, a:c].astype(np.float32), picture[b:d, a:c]
        if s.size < 50:
            continue
        depth = np.percentile(s, 90) - s
        top = float(np.percentile(depth, 97))
        if not FAINT[0] <= top <= FAINT[1]:
            continue
        strokes = depth > 0.6 * top
        now = np.percentile(q, 95) - cv2.erode(q, np.ones((3, 3), np.uint8)).astype(np.float32)
        if float((now[strokes] < 0.3 * depth[strokes]).mean()) > EATEN:
            out.append(text)
    return out


def look(project, res, hocrs: dict) -> dict[str, list[str]]:
    """page key -> the words that are gone from the finished page or badly eaten into, for every page that has a finished picture that is still right and has been read."""
    return {k: gone or bitten for k, (gone, bitten) in _seen(project, res, hocrs).items() if gone or len(bitten) >= PALE_LEAST}


def _seen(project, res, hocrs: dict, tell=None) -> dict[str, tuple[list[str], list[str]]]:
    """page key -> (words that are gone, words that are eaten into). tell(done, total) hears of every page; what it raises (a cancelled job) stops the look."""
    from .pipeline import HAND_KEYS
    root, place = project.root, (res.layout or {}).get("place") or {}
    if project.setting("unaltered") or not place:
        return {}
    known = _load(root)

    def one(p):
        f, pl, files = res.feats.get(p.key), place.get(p.key), res.renders.get(p.key)
        if p.key not in hocrs or not f or not f.get("ok") or not pl or not isinstance(files, dict) or not files.get("gray"):
            return None
        try:
            pl = {**pl, **{k: p.overrides[k] for k in HAND_KEYS if (p.overrides or {}).get(k)}}
            st, read = Path(files["gray"]).stat(), (Path(root) / "cache" / "ocr" / f"{p.key}.hocr").stat()
            mark = [VERSION, st.st_size, st.st_mtime_ns, read.st_mtime_ns]
            old = known["pages"].get(p.key)
            if old and old[0] == mark:
                return p.key, old
            pic, canvas = cv2.imread(files["gray"], cv2.IMREAD_REDUCED_GRAYSCALE_2), pl.get("canvas") or res.layout["canvas"]
            flat = cv2.imread(f["flat"], cv2.IMREAD_GRAYSCALE) if f.get("flat") else None
            small = None if pic is None else cv2.resize(pic, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
            return p.key, [mark, missing_words(small, hocrs[p.key], (f["measure"]["W"], f["measure"]["H"]), pl, canvas), eaten(flat, pic, hocrs[p.key], pl, canvas)]
        except Exception:  # noqa: BLE001
            swallowed("printkept.look")
            return None
    with ThreadPoolExecutor(max(1, GV.allowed(4))) as ex:
        got, total = {}, len(res.pages)
        try:
            for n, x in enumerate(ex.map(one, res.pages), 1):
                got.update([x] if x else [])
                if tell:
                    tell(n, total)
        except BaseException:
            ex.shutdown(wait=False, cancel_futures=True)
            raise
    if any(known["pages"].get(k) != v for k, v in got.items()):
        now = _load(root)
        now["pages"] = {**now["pages"], **got}
        _save(root, now)
    return {k: (v[1], v[2]) for k, v in got.items() if v[1] or v[2]}


def _pale_pages(seen: dict, tried) -> dict[str, int]:
    """The pages to draw as pale ones, with the number of their eaten words: those with several, and the other page of the same shot with any."""
    bitten = {k: len(b) for k, (_gone, b) in seen.items() if b}
    shots = {k.rsplit("_", 1)[0] for k, n in bitten.items() if n >= PALE_LEAST}
    return {k: n for k, n in bitten.items() if k.rsplit("_", 1)[0] in shots and k not in tried}


def heal(project, res, hocrs: dict, draw) -> dict[str, list[str]]:
    """Draws the pages that lost words once more with their margins left alone and puts the new pictures into `res.renders`. `draw()` processes the book and
    returns the result. Where that brings nothing back, the page is cleaned as before. Returns the pages that got words back, with the words."""
    new = printed_heads(res.pages, res.feats, hocrs) - heads(project.root)
    if new:
        d = _load(project.root)
        d["heads"] = {**(d.get("heads") or {}), **{k: True for k in new}}
        d["gentle"] = {k: v for k, v in d["gentle"].items() if k not in new}      # what was tried before was tried with the head wiped
        _save(project.root, d)
        res.renders.update({k: v for k, v in draw().renders.items() if k in new})

    def say(keys, on: bool, what: str = "gentle"):
        d = _load(project.root)
        d[what] = {**(d.get(what) or {}), **{k: on for k in keys}}
        _save(project.root, d)
        res.renders.update({k: v for k, v in draw().renders.items() if k in keys})
    seen = _seen(project, res, hocrs, lambda n, total: PG.report("Looking at the finished pages", n, total))
    faint = _pale_pages(seen, _load(project.root).get("pale") or {})
    if faint:
        say(set(faint), True, "pale")
        now = _seen(project, res, hocrs)
        worse = {k for k, n in faint.items() if len(now.get(k, ((), ()))[1]) >= n}
        if worse:
            say(worse, False, "pale")
        new |= set(faint) - worse
    lost, tried = look(project, res, hocrs), _load(project.root)["gentle"]
    todo = {k: v for k, v in lost.items() if k not in tried and k not in pale(project.root)}
    if not todo:
        return {k: [] for k in new}
    say(set(todo), True)
    still = look(project, res, hocrs)
    vain = {k for k in todo if len(still.get(k, ())) >= len(todo[k])}
    if vain:
        say(vain, False)
    return {**{k: [] for k in new}, **{k: v for k, v in todo.items() if k not in vain}}
