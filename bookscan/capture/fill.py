"""Filling gaps: pages that turn out to be missing are scanned afterwards, in any order, and find their place by the
printed page number. What is missing follows from the numbers in the book; a capture taken for a gap waits at the end
until its number is read (or somebody says where it belongs), then it is moved between its neighbours."""
from __future__ import annotations

import json

import cv2
import os
import threading
from functools import wraps

from ..core.project import EXTRA, OUTSIDE, is_extra
from ..imaging import redact
from ..text import ocr as O
from .identity import SURE, FingerprintStore, fingerprint, half_repeat, match, other_view

MAX_GAP = 60          # a longer jump is a misread number or a new numbering, not a stretch of lost pages
_LOCK = threading.RLock()


def _locked(fn):
    """The web request and the background worker may both look at the gaps at the same moment."""
    @wraps(fn)
    def run(*a, **k):
        with _LOCK:
            return fn(*a, **k)
    return run




def _info(row) -> dict:
    try:
        return json.loads(row or "{}")
    except (ValueError, TypeError):
        return {}


def _infos(p) -> dict[int, dict]:
    return {r[0]: _info(r[1]) for r in p.db.execute("SELECT id, info FROM captures WHERE status='ok'")}


def _sane_limit(p) -> int:
    """The highest number a page of this book can carry: twice the highest known one (or the page count), plus a little.
    A year from a head line ("1976") is above it."""
    pages = p.pages()
    return 2 * max([int(x.label) for x in pages if x.label and x.label.isdigit()] + [len(pages)]) + 20


def _numbers(p, pages, infos) -> list[int | None]:
    """The printed number of every page: what was settled for a filled-in capture, else the label, else the live reading."""
    live = p.root / "cache" / "live_labels.json"
    try:
        live = json.loads(live.read_text()) if live.exists() else {}
    except (OSError, ValueError):            # half written: the next look has it
        live = {}
    out, checked = [], {pg.capture_id for pg in pages if pg.label}
    limit = _sane_limit(p)
    # up to the last page the book-wide numbering has seen, a live reading is stale (and often only extrapolated)
    last = max((i for i, pg in enumerate(pages) if pg.label), default=-1)
    for i, pg in enumerate(pages):
        fixed = {k: v for k, v in (infos.get(pg.capture_id, {}).get("fill_numbers") or {}).items() if v <= limit}
        # a live reading only counts where the book-wide numbering has not been done yet: it is the better of the two
        lab = fixed.get(pg.part) or (pg.overrides or {}).get("label") or pg.label or (None if pg.capture_id in checked or i <= last else live.get(pg.key))
        out.append(int(lab) if str(lab or "").isdigit() else None)
    # the halves of one double page follow each other; where they do not, one was guessed: keep the one that fits its neighbour
    for i in range(len(pages) - 1):
        a, b = out[i], out[i + 1]
        if pages[i].capture_id == pages[i + 1].capture_id and a is not None and b is not None and b != a + 1:
            if i and out[i - 1] == a - 1 or not (i + 2 < len(out) and out[i + 2] == b + 1):
                out[i + 1] = a + 1
            else:
                out[i] = b - 1
    return out


def _waiting(infos: dict[int, dict]) -> set[int]:
    return {cid for cid, i in infos.items() if i.get("fill") == "waiting"}


def gaps(p, without: set[int] | None = None) -> list[dict]:
    """Stretches of missing pages: {numbers, after (page id), before (page id), after_key, before_key, after_number,
    before_number}. Captures still waiting for their place do not count, nor those in `without`."""
    infos = _infos(p)
    waiting = _waiting(infos) | (without or set())
    pages = [pg for pg in p.pages() if pg.capture_id not in waiting and not is_extra(pg)]          # a flap or a fold-out is no page of the count
    nums = _numbers(p, pages, infos)
    out, prev = [], None
    for i, n in enumerate(nums):
        if n is None:
            continue
        if prev is not None:
            j, a = prev
            if i - j < n - a <= MAX_GAP:
                have = set(nums)                                          # a page that is in the book, only not in its place (caught up later, at the end)
                missing = [x for x in range(a + 1, n) if x not in have]      # is not missing; "Sort by page numbers" puts it right
                if missing:
                    out.append({"numbers": missing, "after": pages[j].id, "before": pages[j + 1].id,
                                "after_key": pages[j].key, "before_key": pages[i].key, "after_number": a, "before_number": n})
        prev = (i, n)
    return _add_wanted(p, out, pages, nums)


def wanted_pages(p) -> list[int]:
    f = p.root / "fill_wanted.json"
    try:
        return json.loads(f.read_text()) if f.exists() else []
    except (OSError, ValueError):
        return []


def parse_numbers(text: str) -> list[int]:
    """"84-85, 156" -> [84, 85, 156]"""
    out: list[int] = []
    for part in text.replace(";", ",").split(","):
        if not part.strip():
            continue
        a, _, b = part.strip().partition("-")
        if not a.strip().isdigit() or (b and not b.strip().isdigit()):
            raise ValueError("Give page numbers like 84-85, 156")
        a, b = int(a), int(b or a)
        if not 0 <= b - a <= MAX_GAP:
            raise ValueError("Give page numbers like 84-85, 156")
        out += range(a, b + 1)
    return sorted(set(out))


@_locked
def set_wanted(p, text: str):
    """Pages said by hand to be missing, beside those the numbering shows."""
    tmp = p.root / "fill_wanted.tmp"
    tmp.write_text(json.dumps(parse_numbers(text)))
    os.replace(tmp, p.root / "fill_wanted.json")


def _spot(pages, nums, number: int) -> int | None:
    """Index of the last page whose number is smaller: the new page goes right behind it."""
    return max((i for i, n in enumerate(nums) if n is not None and n < number), key=lambda i: (nums[i], i), default=None)


def _add_wanted(p, out: list[dict], pages, nums) -> list[dict]:
    have = set(nums) | {x for g in out for x in g["numbers"]}
    for n in wanted_pages(p):
        i = None if n in have else _spot(pages, nums, n)
        if i is None:
            continue
        nxt = pages[i + 1] if i + 1 < len(pages) else pages[i]
        same = next((g for g in out if g["after"] == pages[i].id), None)
        if same:
            same["numbers"] = sorted(same["numbers"] + [n])
        else:
            out.append({"numbers": [n], "after": pages[i].id, "before": nxt.id, "after_key": pages[i].key, "before_key": nxt.key,
                        "after_number": nums[i], "before_number": nums[i + 1] if i + 1 < len(nums) else None})
    return sorted(out, key=lambda g: g["numbers"])


@_locked
def place_by_number(p, capture_id: int, text: str):
    """Said by hand which printed pages a capture shows: it goes behind the page with the next smaller number."""
    numbers = parse_numbers(text)
    mine = [pg for pg in p.pages() if pg.capture_id == capture_id]
    if not numbers or not mine:
        raise ValueError("Give page numbers like 84-85, 156")
    infos = _infos(p)
    skip = _waiting(infos) | {capture_id}
    pages = [pg for pg in p.pages() if pg.capture_id not in skip]
    i = _spot(pages, _numbers(p, pages, infos), numbers[0])
    if i is None:
        raise ValueError("No page with a smaller number is in the book yet")
    place(p, capture_id, {"after": pages[i].id, "numbers": numbers},
          {pg.part: numbers[0] + n for n, pg in enumerate(mine)})


@_locked
def settle_doubles(p) -> list[dict]:
    """Two captures that read as the same page numbers and show the same print: the better one stays in the earlier one's
    place, the other goes to the trash. Only numbers read on the page itself count, never ones filled in from the sequence."""
    seen: dict[tuple, int] = {}
    done = []
    for cid in dict.fromkeys(pg.capture_id for pg in p.pages()):
        numbers = read_numbers(p, cid)
        if not numbers:
            continue
        key = tuple(sorted(numbers.values()))
        if key not in seen:
            seen[key] = cid
            continue
        kept = _settle_duplicate(p, cid, numbers, other=seen[key])
        if kept:
            seen[key] = kept[0]
            done.append({"kept": kept[0], "dropped": kept[1], "numbers": list(key)})
    return done


def summary(data: dict) -> dict:
    """Counts for the one message after a filling round."""
    by = {s: [c for c in data["captures"] if c["state"] == s] for s in ("placed", "unsure", "duplicate", "reading")}
    missing = [n for g in data["gaps"] for n in g["numbers"]]
    return {"placed": len(by["placed"]), "unsure": len(by["unsure"]), "duplicate": len(by["duplicate"]), "reading": len(by["reading"]),
            "doubles": len(data.get("replaced", [])),
            "missing": missing, "stamp": f"{[c['capture'] for c in by['placed']]}{[c['capture'] for c in by['unsure'] + by['duplicate']]}{missing}"}


def _wanted_in_margin(hocr, part: str, wanted: set[int]) -> str | None:
    """A missing number standing by itself in the top or bottom strip; a left page is even, a right page odd."""
    height = hocr.page[3]
    for text, _conf, _x0, y0, _x1, y1 in hocr.words:
        token = text.strip("|[]().,:;·-—– ")
        if token.isdigit() and int(token) in wanted and (y1 < 0.12 * height or y0 > 0.88 * height):
            if part not in ("L", "R") or int(token) % 2 == (part == "R"):
                return token
    return None


def binned(p) -> list[dict]:
    """The captures in the bin, newest first: [{scan, status, file}]."""
    return [dict(r) for r in p.db.execute("SELECT id AS scan, status, file FROM captures WHERE status IN ('trash','replaced') ORDER BY id DESC") if (p.root / r["file"]).is_file()]


def in_bin(p, found: list[dict]) -> dict[int, dict]:
    """Missing pages that need no new scan: a capture in the bin shows them (a retake of another page had pushed it out). By the page id of the
    gap (`after`): {scan, numbers}. Read from the text of the capture; the sharpest one wins."""
    out: dict[int, dict] = {}
    if not found:
        return out
    where = {n: g for g in found for n in g["numbers"]}
    for row in binned(p):
        numbers = {}
        for part in ("L", "R", "F"):
            f = p.root / "cache" / "ocr" / f"s{row['scan']:06d}_{part}.hocr"
            try:
                got = _wanted_in_margin(O.parse_hocr(f), part, set(where)) if f.exists() else None
            except Exception:  # noqa: BLE001
                got = None
            if got:
                numbers[part] = int(got)
        if not numbers:
            continue
        gap = where[next(iter(numbers.values()))]
        if "L" in numbers and "R" in numbers and numbers["R"] != numbers["L"] + 1:
            continue
        both = {numbers["L"], numbers["L"] + 1} if "L" in numbers else {numbers["R"] - 1, numbers["R"]} if "R" in numbers else {numbers["F"]}
        old, score = out.get(gap["after"]), _quality(p, row["scan"])
        if old is None or score > old["score"]:
            out[gap["after"]] = {"scan": row["scan"], "numbers": sorted(both & set(gap["numbers"])), "score": score}
    return out


@_locked
def take_out(p, capture_id: int):
    """A capture comes out of the bin: into its gap if it shows missing pages; if a capture in the book shows the same pages the two change
    places (that one goes into the bin); else behind the capture that was taken before it."""
    found = gaps(p)
    hit = next((v for v in in_bin(p, found).items() if v[1]["scan"] == capture_id), None)
    p.restore_capture(capture_id)
    p.rebuild_pages_dir()
    if hit:
        gap = next(g for g in found if g["after"] == hit[0])
        mine = [pg for pg in p.pages() if pg.capture_id == capture_id]
        place(p, capture_id, gap, {pg.part: n for pg, n in zip(mine, hit[1]["numbers"])} if len(mine) == len(hit[1]["numbers"]) else None)
        return
    outer = {pg.capture_id for pg in p.pages() if (pg.overrides or {}).get("mode") in (*OUTSIDE, *EXTRA)}
    mine = [pg for pg in p.pages() if pg.capture_id == capture_id]
    order = [pg for pg in p.pages() if pg.capture_id != capture_id]
    if capture_id in outer or not mine or not order:
        return
    twin = _shown_by(p, capture_id, sorted({pg.capture_id for pg in order} - outer))
    if twin is not None:
        at = [i for i, pg in enumerate(order) if pg.capture_id == twin]
        lo, hi = (order[at[0] - 1].sort_key if at[0] else order[0].sort_key - 1.0), (order[at[-1] + 1].sort_key if at[-1] + 1 < len(order) else order[-1].sort_key + 1.0)
        p.db.execute("UPDATE pages SET status='trash' WHERE capture_id=?", (twin,))
        p.db.execute("UPDATE captures SET status='replaced' WHERE id=?", (twin,))
    else:
        inner = [i for i, pg in enumerate(order) if pg.capture_id not in outer]
        before = [i for i in inner if order[i].capture_id < capture_id]
        near = max((order[i].capture_id for i in before), default=None)
        i = max(i for i in before if order[i].capture_id == near) if before else (inner[0] - 1 if inner else len(order) - 1)
        lo = order[i].sort_key if i >= 0 else order[0].sort_key - 1.0
        hi = order[i + 1].sort_key if i + 1 < len(order) else lo + 1.0
    for n, pg in enumerate(mine, 1):
        p.db.execute("UPDATE pages SET sort_key=? WHERE id=?", (lo + (hi - lo) * n / (len(mine) + 1), pg.id))
    p.rebuild_pages_dir()


def _shown_by(p, capture_id: int, others: list[int]) -> int | None:
    """The capture of the book that shows the same pages as this one."""
    import cv2
    store = FingerprintStore(p.root)
    mine = store.get(capture_id)
    if mine is None:
        row = p.db.execute("SELECT file FROM captures WHERE id=?", (capture_id,)).fetchone()
        img = cv2.imread(str(p.root / row[0])) if row else None
        mine = fingerprint(img) if img is not None else None
    other, score = store.find(mine, cids=others)
    if other is None or score < SURE or half_repeat(mine, store.get(other)):
        return None
    report = lambda c: (_info(p.db.execute("SELECT info FROM captures WHERE id=?", (c,)).fetchone()[0]).get("report") or {}).get("coverage")      # noqa: E731
    return None if other_view(report(capture_id), report(other)) else other          # a map folded out and the same flap closed are two views, both stay


def read_numbers(p, capture_id: int, wanted: set[int] | None = None) -> dict[str, int] | None:
    """The page numbers read from a new capture, by part ("L"/"R"/"F"); None while its text has not been read yet."""
    parts = [pg for pg in p.pages() if pg.capture_id == capture_id]
    found, read = {}, 0
    every = p.pages()
    top = max([int(x.label) for x in every if x.label and x.label.isdigit()] + [len(every)])
    sane = 2 * top + 20                               # a year in the head line ("1976") is no page number of this book
    for pg in parts:
        f = p.root / "cache" / "ocr" / f"{pg.key}.hocr"
        if not f.exists():
            continue
        try:
            hocr = O.parse_hocr(f)
        except Exception:  # noqa: BLE001
            continue                                  # not complete yet
        read += 1
        # what is being looked for is known: one of those numbers in the head or foot line settles it
        label, conf = _wanted_in_margin(hocr, pg.part, wanted or set()), 1.0
        if label is None:
            label, conf = O.page_label_candidate(hocr)
        if label and label.isdigit() and conf >= 0.5 and (int(label) <= sane or (wanted and int(label) in wanted)):
            found[pg.part] = int(label)
    if read < len(parts):
        return None
    # the two halves of a double page are neighbours: one number gives the other, two that do not fit give none
    if "L" in found and "R" in found and found["R"] != found["L"] + 1:
        return {}
    if "L" in found:
        found["R"] = found["L"] + 1
    elif "R" in found:
        found["L"] = found["R"] - 1
    return {pg.part: found[pg.part] for pg in parts if pg.part in found}


def _set_info(p, capture_id: int, **values):
    row = p.db.execute("SELECT info FROM captures WHERE id=?", (capture_id,)).fetchone()
    info = _info(row[0])
    info.update(values)
    p.db.execute("UPDATE captures SET info=? WHERE id=?", (json.dumps(info), capture_id))


@_locked
def place(p, capture_id: int, gap: dict | None, numbers: dict[str, int] | None = None):
    """Moves the pages of a waiting capture into the gap (None: they stay where they are, at the end)."""
    mine = [pg for pg in p.pages() if pg.capture_id == capture_id]
    if not mine:
        raise KeyError("Capture not found")
    if gap is None:
        _set_info(p, capture_id, fill="end")
        return
    if not numbers:                                        # said by hand: the first missing numbers of the gap
        numbers = {pg.part: gap["numbers"][min(i, len(gap["numbers"]) - 1)] for i, pg in enumerate(mine)}
    order = [pg for pg in p.pages() if pg.capture_id != capture_id]
    at = next(i for i, pg in enumerate(order) if pg.id == gap["after"])
    lo = order[at].sort_key
    hi = order[at + 1].sort_key if at + 1 < len(order) else lo + 1.0
    for i, pg in enumerate(mine, 1):
        p.db.execute("UPDATE pages SET sort_key=? WHERE id=?", (lo + (hi - lo) * i / (len(mine) + 1), pg.id))
    _set_info(p, capture_id, fill="placed", fill_numbers=numbers)


DEFECTS = ("hand_in_picture", "object_on_text", "glare", "cropped", "text_at_gutter", "number_covered", "gutter_tight", "wavy_lines", "lines_tilted", "print_outside")


def _quality(p, capture_id: int) -> float:
    """Sharpness score of the shot less what was found wrong with its pages."""
    row = p.db.execute("SELECT info FROM captures WHERE id=?", (capture_id,)).fetchone()
    score = float((_info(row[0]).get("report") or {}).get("score") or 0) if row else 0.0
    found = p.db.execute(f"SELECT COUNT(*) FROM advice WHERE capture_id=? AND kind IN ('page','text') AND code IN ({','.join('?' * len(DEFECTS))})",
                         (capture_id, *DEFECTS)).fetchone()[0]
    return score - 8.0 * found


HAND_FAR = 0.05          # share of the frame covered by a hand that reaches in from outside, from which a shot of a page counts as covered


def _covered(p, capture_id: int) -> bool:
    """A hand lies over the print in this shot (a hand holding the book at its side does not count)."""
    from .presence import hand_blocks
    file = next((pg.file for pg in p.pages() if pg.capture_id == capture_id), None)
    img = cv2.imread(str(p.root / file)) if file else None
    if img is None:
        return False
    blocked, on_page, _ = hand_blocks(img)
    return bool(blocked) or on_page >= HAND_FAR                  # a whole hand lying on the page (a thumb at the edge is 1 %): this shot is the worse one


def same_print(p, a: int, b: int) -> float:
    """How alike the pictures of two captures are (0 when one cannot be read); SURE and more means the same page."""
    store, pages = FingerprintStore(p.root), p.pages()
    for cid in (a, b):
        if store.get(cid) is None:
            file = next((pg.file for pg in pages if pg.capture_id == cid), None)
            img = cv2.imread(str(p.root / file)) if file else None
            if img is None:
                return 0.0
            store.put(cid, fingerprint(img))
    return match(store.get(a), store.get(b))


@_locked
def settle_pair(p, capture_id: int, numbers: dict[str, int], other: int, by_text: bool = False) -> tuple[int, int] | None:
    """One pair of doubles (see _settle_duplicate), for the repair run: (kept, dropped) or None when the pictures differ.
    `by_text`: the pair was found by its text (the pictures may differ in tilt and straightening), so the pictures are not asked again."""
    return _settle_duplicate(p, capture_id, numbers, other=other, by_text=by_text)


def better_shot(p, new: int, old: int) -> bool:
    """Is shot `new` the better one of the same page than `old`? A shot with a hand over the print never beats a free one, however
    sharp it is (the contents page of a book was lost this way)."""
    mine_hand, old_hand = _covered(p, new), _covered(p, old)
    return (not mine_hand) if mine_hand != old_hand else _quality(p, new) > _quality(p, old) + 1.0


def verdict_of_pair(p, new: int, old: int) -> dict:
    """Which of two shots of the same page stays and which goes to the bin - the same decision as settle_pair, without acting."""
    keep, drop = (new, old) if better_shot(p, new, old) else (old, new)
    return {"keep": keep, "drop": drop}


def _settle_duplicate(p, capture_id: int, numbers: dict[str, int], other: int | None = None, by_text: bool = False) -> tuple[int, int] | None:
    """The same pages twice: the better shot stays at the pages' place, the other goes to the trash (from where it can be
    taken back). Only when the pictures themselves agree as well - a misread number alone removes nothing.
    Returns (kept, dropped) capture ids."""
    pages = p.pages()
    infos = _infos(p)
    others = [pg for pg in pages if pg.capture_id != capture_id and pg.capture_id not in _waiting(infos)]
    nums = _numbers(p, others, infos)
    old = {other} if other else {pg.capture_id for pg, n in zip(others, nums) if n in numbers.values()}
    if len(old) != 1:
        return None
    old = old.pop()
    if not by_text and same_print(p, capture_id, old) < SURE:
        return None
    if better_shot(p, capture_id, old):
        mine = [pg for pg in pages if pg.capture_id == capture_id]
        theirs = [pg for pg in pages if pg.capture_id == old]
        if [x.part for x in mine] != [x.part for x in theirs]:
            return None
        for new, gone in zip(mine, theirs):               # the better shot takes over place and what was set by hand
            p.db.execute("UPDATE pages SET sort_key=?, overrides=?, label=? WHERE id=?", (gone.sort_key, json.dumps(gone.overrides), gone.label, new.id))
            if (gone.overrides or {}).get("redact"):
                redact.before(p.root, theirs)
                redact.hand_over(p.root, gone.key, new.key)
        p.trash_capture(old)
        _set_info(p, capture_id, fill="placed", fill_numbers=numbers)
        return capture_id, old
    p.trash_capture(capture_id)
    return old, capture_id


@_locked
def settle(p) -> dict:
    """One look at the state of the gap filling: captures whose number is read and fits a gap are moved there.

    Returns {gaps, captures}; a capture is "reading" (text not read yet), "placed" or "unsure" (no number, or one that
    is in no gap: somebody has to say where it belongs)."""
    captures, replaced = [], []
    for cid, info in sorted(_infos(p).items()):
        state = info.get("fill")
        if state not in ("waiting", "placed"):
            continue
        numbers = info.get("fill_numbers")
        if state == "placed" and numbers and max(numbers.values()) > _sane_limit(p):
            _set_info(p, cid, fill="end", fill_numbers=None)      # settled earlier on a year read as a page number: its place is where it stands
            continue
        if state == "waiting" and all((pg.overrides or {}).get("mode") in (*OUTSIDE, *EXTRA) for pg in p.pages() if pg.capture_id == cid):
            _set_info(p, cid, fill="end")                 # a cover or the spine: it has no page number and its place is known
            continue
        if state == "waiting":
            open_gaps = gaps(p)
            numbers = read_numbers(p, cid, {n for g in open_gaps for n in g["numbers"]})
            gap = next((g for g in open_gaps if numbers and set(numbers.values()) <= set(g["numbers"])), None)
            if gap:
                place(p, cid, gap, numbers)
                state = "placed"
            elif numbers is None:
                state = "reading"
            else:
                others = [pg for pg in p.pages() if pg.capture_id not in _waiting(_infos(p))]
                have = set(_numbers(p, others, _infos(p)))
                state = "duplicate" if numbers and set(numbers.values()) <= have else "unsure"
                if state == "duplicate":
                    kept = _settle_duplicate(p, cid, numbers)
                    if kept:
                        replaced.append({"kept": kept[0], "dropped": kept[1], "numbers": sorted(numbers.values())})
                        continue
        pos, key = next(((i, pg.key) for i, pg in enumerate(p.pages(), 1) if pg.capture_id == cid), (None, None))
        if key:
            captures.append({"capture": cid, "key": key, "pos": pos, "state": state, "numbers": sorted((numbers or {}).values())})
    left = gaps(p)
    bin_ = in_bin(p, left)
    for g in left:
        g["bin"] = bin_.get(g["after"])
    return {"gaps": left, "binned": len(binned(p)), "captures": captures, "wanted": wanted_pages(p), "replaced": replaced}
