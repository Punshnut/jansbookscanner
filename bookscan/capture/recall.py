"""What the book needs and has already: before a page is asked for again, the bin is looked through.

- a gap in the printed numbers that a shot in the bin fills: the shot comes back into its place;
- a shot in the bin of which one half is a page of the book and the other half shows something no shot of the book shows (a map folded out beside a
  page that was photographed again): that half comes back, next to the page it stood beside;
- a sheet much wider than the pages of the book and as tall as they are is one that folds out: it is treated as such.
- a page photographed afterwards that stands at the end of the book, or between pages it does not belong to, and fills a gap in the numbers: it moves into the gap.

Each shot is brought back once. Who puts it into the bin again has decided, and the check leaves it there.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

from ..core import progress as PG
from ..core.log import swallowed
from ..core.project import is_extra
from ..core.system import tool
from ..text import ocr as O
from . import fill, folio_watch
from .identity import FingerprintStore, fingerprint, half_repeat, halves
from .survey import ALIKE, HAND_FAR, hand_of

WIDE = 1.5               # a sheet this much wider than the middle page of the book folds out. Measured 2026-12-29 on four books: fold-out 1.6, widest page (with the block of pages or a hand beside it) 1.4
ELSEWHERE = 0.08         # share of its features another page of a long book shows by chance (0.05 over 177 shots); a half known from somewhere shows more
NARROW = 0.75            # beside a sheet that folds out: the same side of the shot before or after it, narrower than this, is the sheet folded in, with the flap on top
READ = 4                 # a number the reading of the whole page is sure of counts as much as all four readings of a corner
TALL = 0.85              # and it is about as tall as they are: a strip that is only wide is a page cut badly


def _image(project, file: str):
    f = project.root / file
    return cv2.imread(str(f)) if f.is_file() else None


def _bin(project) -> list[dict]:
    """The shots in the bin that may come back: not a cover (they are chosen in covers.py), not brought back before."""
    outer = {r[0] for r in project.db.execute("SELECT capture_id, overrides FROM pages") if (json.loads(r[1] or "{}") or {}).get("mode") in ("cover", "spine")}
    out = []
    for b in fill.binned(project):
        info = fill._info(project.db.execute("SELECT info FROM captures WHERE id=?", (b["scan"],)).fetchone()[0])
        if b["scan"] not in outer and not info.get("recalled"):
            out.append(b)
    return out


def _numbers(project, shots: list[dict]) -> dict[int, list[int]]:
    """The numbers of the left page each shot offers in its head and foot, read from the photo; remembered by file."""
    memo = project.root / "cache" / "bin_numbers.json"
    try:
        known = json.loads(memo.read_text())
    except (OSError, ValueError):
        known = {}
    changed = False
    for s in shots:
        if s["file"] not in known:
            PG.checkpoint()
            img = _image(project, s["file"])
            known[s["file"]] = sorted({n for n, _how in folio_watch.candidates(img)}) if img is not None else []
            changed = True
    if changed:
        memo.parent.mkdir(parents=True, exist_ok=True)
        memo.write_text(json.dumps(known))
    return {s["scan"]: known[s["file"]] for s in shots}


def _into_gaps(project) -> list[dict]:
    done = []
    found = fill.gaps(project)
    shots = _bin(project) if found else []
    if not shots:
        return done
    offers = _numbers(project, shots)
    store = FingerprintStore(project.root)
    active = list(dict.fromkeys(pg.capture_id for pg in project.pages()))

    def other(scan: int, left: int) -> bool:
        """The shot shows another page than its margin seemed to say: it was read as another number before, or its pages stand in the book."""
        known = [(r["part"], int(r["label"])) for r in project.db.execute("SELECT part, label FROM pages WHERE capture_id=? AND label_conf >= 0.6", (scan,)) if str(r["label"] or "").isdigit()]
        if any(n != left + (part == "R") for part, n in known):
            return True
        mine = store.get(scan)
        same = store.find(mine, [c for c in active if c != scan])[0] if mine else None
        return same is not None and half_repeat(mine, store.get(same)) is None

    for gap in found:
        for left in sorted({n - n % 2 for n in gap["numbers"]}):
            fits = [s for s in shots if left in offers[s["scan"]] and not other(s["scan"], left)]
            if not fits:
                continue
            free = {s["scan"]: not hand_of(img)[0] for s in fits if (img := _image(project, s["file"])) is not None}
            best = max(fits, key=lambda s: (free.get(s["scan"], False), fill._quality(project, s["scan"])))["scan"]
            parts = {"L": left, "R": left + 1}
            here = next((g for g in fill.gaps(project) if left in g["numbers"] or left + 1 in g["numbers"]), None)
            if here is None:
                continue
            for part, n in parts.items():                       # only the pages that are missing
                if n in here["numbers"]:
                    project.restore_page(best, part)
            wanted = {part: n for part, n in parts.items() if n in here["numbers"]}
            fill._set_info(project, best, recalled=True)
            fill.place(project, best, {**here, "after": _behind(project, here, left, best)}, wanted)
            done.append({"scan": best, "why": "number", "numbers": sorted(wanted.values())})
            shots = [s for s in shots if s["scan"] != best]
    return done


def _at_the_end(project) -> tuple[list[int], dict]:
    """The captures from the last one forward that nobody gave a place yet (at most 60), and what is known about all captures."""
    infos = fill._infos(project)
    order = list(dict.fromkeys(pg.capture_id for pg in project.pages() if not is_extra(pg) and (pg.overrides or {}).get("mode") not in ("cover", "spine")))
    out = []
    for c in reversed(order[-60:]):
        if infos.get(c, {}).get("seated") or infos.get(c, {}).get("fill"):
            break
        out.append(c)
    return out, infos


def _twice(project, infos: dict) -> list[int]:
    """The captures inside the book that share a page number with another one and were not given a place yet. A page caught up later, with more scanned after it,
    stands between pages it does not belong to: the count gives it the number of one of them, so that number is there twice."""
    by: dict[str, set[int]] = {}
    for pg in project.pages():
        if pg.label and pg.label.isdigit() and not is_extra(pg) and (pg.overrides or {}).get("mode") not in ("cover", "spine"):
            by.setdefault(pg.label, set()).add(pg.capture_id)
    found = {c for same in by.values() if len(same) > 1 for c in same}
    return [c for c in sorted(found) if not infos.get(c, {}).get("seated") and not infos.get(c, {}).get("fill")][:60]


def maybe_late(project) -> bool:
    """Whether pages caught up later may stand in the wrong place: the numbers have gaps, and the last capture, or one whose number is there twice, was not given
    its place yet."""
    if project.setting("repair_mode") == "ask":
        return False
    tail, infos = _at_the_end(project)
    return bool(tail or _twice(project, infos)) and bool(fill.gaps(project))


def _digits_in(img) -> list[list[tuple[str, float, float]]]:
    """(digits, confidence 0..100, middle in x as a share) of what Tesseract sees as numbers in a strip, read as a line and as loose words."""
    out = []
    ok, png = cv2.imencode(".png", img)
    for psm in ("7", "11") if ok else ():
        r = subprocess.run([tool("tesseract"), "-", "-", "--psm", psm, "-c", "tessedit_char_whitelist=0123456789", "tsv"], input=png.tobytes(), capture_output=True,
                           env=dict(os.environ, OMP_THREAD_LIMIT="1"))
        seen = [c for line in r.stdout.decode(errors="ignore").splitlines()[1:] if len(c := line.split("\t")) >= 12 and c[11].strip().isdigit()]
        out.append([(c[11].strip(), float(c[10]), (float(c[6]) + float(c[8]) / 2) / img.shape[1]) for c in seen])
    return out


def corner_votes(flat, part: str) -> dict[int, int]:
    """The page number at the outer end of the head and foot line of one straightened page, read several ways: number -> how many readings say so. The whole-page
    reading misses it where it stands light on a grey band; only the outermost number of a strip counts, so that a chapter number in the head line is none."""
    votes: dict[int, int] = {}
    if flat is None:
        return votes
    h, w = flat.shape[:2]
    for strip in (flat[: int(0.055 * h)], flat[h - int(0.055 * h):]):
        x = strip[:, : int(0.3 * w)] if part == "L" else strip[:, int(0.7 * w):] if part == "R" else strip
        if min(x.shape[:2]) < 12 or float(x.std()) < 2:
            continue
        big = cv2.resize(x, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        even = cv2.normalize(big.astype(np.float32) - cv2.GaussianBlur(big, (0, 0), 25), None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
        cut = cv2.threshold(cv2.GaussianBlur(even, (0, 0), 1.2), 0, 255, cv2.THRESH_OTSU)[1]
        for picture in (even, cut):
            for found in _digits_in(picture):
                found = sorted((f for f in found if f[1] >= 60 and len(f[0]) <= 4), key=lambda f: f[2])
                for f in {found[0], found[-1]} if part == "F" and found else found[:1] if part == "L" else found[-1:]:
                    votes[int(f[0])] = votes.get(int(f[0]), 0) + 1
    return votes


def _read_surely(project, key: str) -> int | None:
    file = project.root / "cache" / "ocr" / f"{key}.hocr"
    try:
        label, conf = O.page_label_candidate(O.parse_hocr(file)) if file.is_file() else (None, 0.0)
    except Exception:  # noqa: BLE001 - not complete yet
        return None
    return int(label) if label and label.isdigit() and conf >= 0.9 else None


def printed_numbers(project, scan: int) -> dict[str, int]:
    """The printed numbers of the pages of a capture, by part, or {} where the corners do not say it clearly. The two halves of a double page are read apart and have
    to go together: left even, right one more; at least two readings, and twice as many as for any other pair."""
    parts = sorted({pg.part for pg in project.pages() if pg.capture_id == scan and pg.part in ("L", "R", "F")})
    flats = [cv2.imread(str(project.root / "cache" / "processed" / f"s{scan:06d}_{x}_flat.jpg"), cv2.IMREAD_GRAYSCALE) for x in parts]
    with ThreadPoolExecutor(2) as ex:
        votes = dict(zip(parts, ex.map(corner_votes, flats, parts)))
    for x in parts:                                             # what the reading of the whole page is sure of: where the sheet has a wide rim the number stands below the strip
        n = _read_surely(project, f"s{scan:06d}_{x}")
        if n is not None:
            votes[x][n] = votes[x].get(n, 0) + READ
    if "F" in parts:
        pairs = votes["F"]
    else:
        pairs = {}
        for part, off in (("L", 0), ("R", 1)):
            for n, k in votes.get(part, {}).items():
                if (n - off) % 2 == 0:
                    pairs[n - off] = pairs.get(n - off, 0) + k
    if not pairs:
        return {}
    best = max(pairs, key=pairs.get)
    if pairs[best] < 2 or any(k * 2 > pairs[best] for n, k in pairs.items() if n != best):
        return {}
    return {x: best + (x == "R") for x in parts}


def late(project) -> list[dict]:
    """Pages caught up later stand where the scanning had got to; those whose printed number is missing elsewhere move there. Asked once the pages are straightened
    and the others have their numbers. Looked at are the captures at the end, from the last one forward, up to the first one that is in order, and all whose
    number is there twice; each capture is moved once, so who moves it back has decided."""
    done = []
    if project.setting("repair_mode") == "ask":
        return done
    cands, infos = _at_the_end(project)
    if any(i.get("fill") == "waiting" for i in infos.values()):       # the filling of gaps is at work itself
        return done
    moves: dict[int, dict] = {}
    unread = 0
    for c in cands:
        PG.checkpoint()
        numbers = printed_numbers(project, c)
        if not numbers:                                         # nothing to be read (a picture, a blank page): it stays, those before it are still looked at
            unread += 1
            if unread > 8:
                break
            continue
        open_ = {n for g in fill.gaps(project, without={*moves, c}) for n in g["numbers"]} - {n for m in moves.values() for n in m.values()}
        if not set(numbers.values()) <= open_:
            break
        moves[c] = numbers
    for c in _twice(project, infos):
        if c in moves:
            continue
        PG.checkpoint()
        numbers = printed_numbers(project, c)
        open_ = {n for g in fill.gaps(project, without={*moves, c}) for n in g["numbers"]} - {n for m in moves.values() for n in m.values()}
        if numbers and set(numbers.values()) <= open_:
            moves[c] = numbers
    rest = set(moves)
    for c, numbers in sorted(moves.items(), key=lambda m: min(m[1].values())):
        first = min(numbers.values())
        gap = next((g for g in fill.gaps(project, without=rest) if first in g["numbers"]), None)
        if gap is None:
            continue
        fill.place(project, c, gap, numbers)
        fill._set_info(project, c, seated=True)
        rest.discard(c)
        done.append({"scan": c, "why": "late", "numbers": sorted(numbers.values())})
    if done:
        project.rebuild_pages_dir()
    return done


def _behind(project, gap: dict, left: int, scan: int) -> int:
    """The page a double page of this number goes behind: the last one with a smaller number inside the gap (several may come back into one gap)."""
    pages = [pg for pg in project.pages() if pg.capture_id != scan]
    at = next(i for i, pg in enumerate(pages) if pg.id == gap["after"])
    infos = fill._infos(project)
    for pg in pages[at + 1:]:
        n = (infos.get(pg.capture_id, {}).get("fill_numbers") or {}).get(pg.part)
        if n is None or n >= left:
            break
        at += 1
    return pages[at].id


def _new_halves(project) -> list[dict]:
    done = []
    shots = _bin(project)
    if not shots:
        return done
    store = FingerprintStore(project.root)
    pages = [pg for pg in project.pages() if pg.part in ("L", "R")]
    active = list(dict.fromkeys(pg.capture_id for pg in pages))
    for s in shots:
        PG.checkpoint()
        mine, img = store.get(s["scan"]), None
        if mine is None:
            img = _image(project, s["file"])
            mine = fingerprint(img) if img is not None else None
        if mine is None or not halves(mine, mine):              # too little on one half to tell it from any other
            continue
        near = sorted(active, key=lambda c: abs(c - s["scan"]))
        beside = next(((c, h) for c in near if (h := half_repeat(mine, store.get(c)))), None)
        if beside is None:
            continue
        other, old = beside
        new = 1 if old == "left" else 0                         # the half that is not in the book: shown by no shot at all, not only not by this one
        if any((h := halves(mine, store.get(c))) and h[new] > ELSEWHERE for c in near):
            continue
        img = _image(project, s["file"]) if img is None else img
        if img is None or hand_of(img)[1] >= HAND_FAR:           # (the share of the page under a hand: the brown of a map is taken for skin at the edge)
            continue
        part, twin = ("R", "L") if new else ("L", "R")
        if _text_known(project, s["scan"], part, pages):        # the same page after all, only bent too far for the picture to say so
            continue
        row = project.db.execute("SELECT id FROM pages WHERE capture_id=? AND part=?", (s["scan"], part)).fetchone()
        order = project.pages()
        at = next((i for i, pg in enumerate(order) if pg.capture_id == other and pg.part == twin), None)
        if row is None or at is None:
            continue
        a, b = (at, at + 1) if new else (at - 1, at)            # beside the page it stood beside
        lo = order[a].sort_key if a >= 0 else order[b].sort_key - 1.0
        hi = order[b].sort_key if b < len(order) else lo + 1.0
        project.restore_page(s["scan"], part)
        project.db.execute("UPDATE pages SET sort_key=? WHERE id=?", ((lo + hi) / 2, row["id"]))
        fill._set_info(project, s["scan"], recalled=True)
        done.append({"scan": s["scan"], "why": "half", "part": part, "beside": other})
    return done


def _text_known(project, scan: int, part: str, pages: list) -> bool:
    """Whether a page of the book has most of the words of this one (not the other way round: a flap shows a strip of the map that is folded under it)."""
    def words(cid, side):
        try:
            return {w for w in re.findall(r"[^\W\d_]{4,}", (project.root / "cache" / "ocr" / f"s{cid:06d}_{side}.txt").read_text(encoding="utf-8").lower())}
        except OSError:
            return set()
    mine = words(scan, part)
    return len(mine) >= 20 and any(len(mine & w) >= ALIKE * len(mine) for pg in pages if len(w := words(pg.capture_id, pg.part)) >= 20)


def run(project) -> list[dict]:
    """Everything the bin has for this book: [{scan, why, ...}], what was brought back now."""
    try:
        if project.setting("repair_mode") == "ask" or not project.setting("page_identity"):
            return []
        done = _into_gaps(project) + _new_halves(project)
        if done:
            project.rebuild_pages_dir()
        return done
    except PG.Cancelled:
        raise
    except Exception:  # noqa: BLE001 - it helps, it never stops a check
        swallowed("recall.run")
        return []


def _folded_in(project, pages: list, shape: dict, middle: float, sheet) -> list[str]:
    """The shot of the same sheet still folded in shows the text on the flap: that side is marked as a flap. Its fold is hard to see (three edges beside
    each other), so where the page opposite came out narrow too, it is taken from the shot of the open sheet if that one waits in the bin."""
    got = []
    order = list(dict.fromkeys(pg.capture_id for pg in pages))
    at = order.index(sheet.capture_id)
    for cid in order[max(0, at - 1):at] + order[at + 1:at + 2]:
        side = {pg.part: pg for pg in pages if pg.capture_id == cid}
        q = side.get(sheet.part)
        if q is None or (q.overrides or {}).get("mode") or q.key not in shape or shape[q.key]["W"] >= NARROW * middle:
            continue
        info = fill._info(project.db.execute("SELECT info FROM captures WHERE id=?", (cid,)).fetchone()[0])
        if q.part in (info.get("unfolds") or []):
            continue
        project.db.execute("UPDATE pages SET overrides=? WHERE id=?", (json.dumps({**(q.overrides or {}), "mode": "flap"}), q.id))
        fill._set_info(project, cid, unfolds=[*(info.get("unfolds") or []), q.part])
        got.append(q.key)
        other = "R" if sheet.part == "L" else "L"
        page = side.get(other)
        spare = project.db.execute("SELECT id, status FROM pages WHERE capture_id=? AND part=?", (sheet.capture_id, other)).fetchone()
        if page is not None and spare and spare["status"] == "trash" and page.key in shape and shape[page.key]["W"] < NARROW * middle:
            project.restore_page(sheet.capture_id, other)
            project.db.execute("UPDATE pages SET sort_key=?, label=? WHERE id=?", (page.sort_key, page.label, spare["id"]))
            project.db.execute("UPDATE pages SET status='trash' WHERE id=?", (page.id,))
            got.append(page.key)
    return got


def _set_back_doubles(project, pages: list) -> None:
    """Both halves of one capture were marked as sheets that fold out by an earlier check: it was a picture over the double page. The marks go."""
    by: dict[int, list] = {}
    for p in pages:
        if (p.overrides or {}).get("mode") == "foldout":
            by.setdefault(p.capture_id, []).append(p)
    for cid, two in by.items():
        info = fill._info(project.db.execute("SELECT info FROM captures WHERE id=?", (cid,)).fetchone()[0])
        if len(two) == 2 and {p.part for p in two} == {"L", "R"} == set(info.get("unfolds") or []):
            for p in two:
                p.overrides = {k: v for k, v in p.overrides.items() if k != "mode"}
                project.db.execute("UPDATE pages SET overrides=? WHERE id=?", (json.dumps(p.overrides) if p.overrides else None, p.id))


def fold_outs(project, res) -> list[str]:
    """Marks the sheets that fold out: much wider than the middle page of the book and as tall. A page somebody gave a kind keeps it, and
    one that was marked here and set back by hand is not marked again. Returns the keys of the pages marked now."""
    got = []
    try:
        _set_back_doubles(project, res.pages)
        shape = {}
        for p in res.pages:
            m = (res.feats.get(p.key) or {}).get("measure") or {}
            if p.part in ("L", "R") and m.get("W") and not is_extra(p):
                shape[p.key] = m
        if len(shape) < 20:                                     # too few pages to know how wide a page of this book is
            return got
        wide = [k for k, m in shape.items() if str(m.get("mode_auto") or "").startswith("spread") or m.get("mode") == "spread"]        # one picture over both pages is measured as wide as both
        middle, tall = (float(np.median([m[k] for m in shape.values()])) for k in ("W", "H"))
        for p in res.pages:
            m = shape.get(p.key)
            if not m or (p.overrides or {}).get("mode") or m["W"] < WIDE * middle or m["H"] < TALL * tall:
                continue
            twin = shape.get(f"{p.key[:-1]}{'R' if p.part == 'L' else 'L'}")
            if p.key in wide or (twin and twin["W"] >= WIDE * middle):      # a double page is no sheet that folds out, on both sides at once
                continue
            info = fill._info(project.db.execute("SELECT info FROM captures WHERE id=?", (p.capture_id,)).fetchone()[0])
            if p.part in (info.get("unfolds") or []):
                continue
            project.db.execute("UPDATE pages SET overrides=? WHERE id=?", (json.dumps({**(p.overrides or {}), "mode": "foldout"}), p.id))
            fill._set_info(project, p.capture_id, unfolds=[*(info.get("unfolds") or []), p.part])
            got.append(p.key)
            got += _folded_in(project, res.pages, shape, middle, p)
    except Exception:  # noqa: BLE001
        swallowed("recall.fold_outs")
    return got
