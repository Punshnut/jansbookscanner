"""What the book needs and has already: before a page is asked for again, the bin is looked through.

- a gap in the printed numbers that a shot in the bin fills: the shot comes back into its place;
- a shot in the bin of which one half is a page of the book and the other half shows something no shot of the book shows (a map folded out beside a
  page that was photographed again): that half comes back, next to the page it stood beside;
- a sheet much wider than the pages of the book and as tall as they are is one that folds out: it is treated as such.

Each shot is brought back once. Who puts it into the bin again has decided, and the check leaves it there.
"""
from __future__ import annotations

import json
import re

import cv2
import numpy as np

from ..core import progress as PG
from ..core.log import swallowed
from ..core.project import is_extra
from . import fill, folio_watch
from .identity import FingerprintStore, fingerprint, half_repeat, halves
from .survey import ALIKE, HAND_FAR, hand_of

WIDE = 1.5               # a sheet this much wider than the middle page of the book folds out. Measured 2026-12-29 on four books: fold-out 1.6, widest page (with the block of pages or a hand beside it) 1.4
ELSEWHERE = 0.08         # share of its features another page of a long book shows by chance (0.05 over 177 shots); a half known from somewhere shows more
NARROW = 0.75            # beside a sheet that folds out: the same side of the shot before or after it, narrower than this, is the sheet folded in, with the flap on top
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
    for gap in found:
        for left in sorted({n - n % 2 for n in gap["numbers"]}):
            fits = [s for s in shots if left in offers[s["scan"]]]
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


def fold_outs(project, res) -> list[str]:
    """Marks the sheets that fold out: much wider than the middle page of the book and as tall. A page somebody gave a kind keeps it, and
    one that was marked here and set back by hand is not marked again. Returns the keys of the pages marked now."""
    got = []
    try:
        shape = {}
        for p in res.pages:
            m = (res.feats.get(p.key) or {}).get("measure") or {}
            if p.part in ("L", "R") and m.get("W") and not is_extra(p):
                shape[p.key] = m
        if len(shape) < 20:                                     # too few pages to know how wide a page of this book is
            return got
        middle, tall = (float(np.median([m[k] for m in shape.values()])) for k in ("W", "H"))
        for p in res.pages:
            m = shape.get(p.key)
            if not m or (p.overrides or {}).get("mode") or m["W"] < WIDE * middle or m["H"] < TALL * tall:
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
