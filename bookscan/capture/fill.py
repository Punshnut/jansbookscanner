"""Filling gaps: pages that turn out to be missing are scanned afterwards, in any order, and find their place by the
printed page number. What is missing follows from the numbers in the book; a capture taken for a gap waits at the end
until its number is read (or somebody says where it belongs), then it is moved between its neighbours."""
from __future__ import annotations

import json

from ..text import ocr as O

MAX_GAP = 60          # a longer jump is a misread number or a new numbering, not a stretch of lost pages
NEAR = 8              # pages before and after a jump that are searched for its numbers


def _info(row) -> dict:
    try:
        return json.loads(row or "{}")
    except (ValueError, TypeError):
        return {}


def _infos(p) -> dict[int, dict]:
    return {r[0]: _info(r[1]) for r in p.db.execute("SELECT id, info FROM captures WHERE status='ok'")}


def _numbers(p, pages, infos) -> list[int | None]:
    """The printed number of every page: what was settled for a filled-in capture, else the label, else the live reading."""
    live = p.root / "cache" / "live_labels.json"
    live = json.loads(live.read_text()) if live.exists() else {}
    out, checked = [], {pg.capture_id for pg in pages if pg.label}
    for pg in pages:
        fixed = infos.get(pg.capture_id, {}).get("fill_numbers") or {}
        # a live reading only counts where the book-wide numbering has not been done yet: it is the better of the two
        lab = fixed.get(pg.part) or pg.label or (None if pg.capture_id in checked else live.get(pg.key))
        out.append(int(lab) if str(lab or "").isdigit() else None)
    return out


def _waiting(infos: dict[int, dict]) -> set[int]:
    return {cid for cid, i in infos.items() if i.get("fill") == "waiting"}


def gaps(p) -> list[dict]:
    """Stretches of missing pages: {numbers, after (page id), before (page id), after_key, before_key, after_number,
    before_number}. Captures still waiting for their place do not count."""
    infos = _infos(p)
    waiting = _waiting(infos)
    pages = [pg for pg in p.pages() if pg.capture_id not in waiting]
    nums = _numbers(p, pages, infos)
    out, prev = [], None
    for i, n in enumerate(nums):
        if n is None:
            continue
        if prev is not None:
            j, a = prev
            if i - j < n - a <= MAX_GAP:
                near = set(nums[max(0, j - NEAR): i + NEAR + 1])          # a page that is merely in the wrong order
                missing = [x for x in range(a + 1, n) if x not in near]      # (a misread number far away says nothing)
                if missing:
                    out.append({"numbers": missing, "after": pages[j].id, "before": pages[j + 1].id,
                                "after_key": pages[j].key, "before_key": pages[i].key, "after_number": a, "before_number": n})
        prev = (i, n)
    return out


def _wanted_in_margin(hocr, part: str, wanted: set[int]) -> str | None:
    """A missing number standing by itself in the top or bottom strip; a left page is even, a right page odd."""
    height = hocr.page[3]
    for text, _conf, _x0, y0, _x1, y1 in hocr.words:
        token = text.strip("|[]().,:;·-—– ")
        if token.isdigit() and int(token) in wanted and (y1 < 0.12 * height or y0 > 0.88 * height):
            if part not in ("L", "R") or int(token) % 2 == (part == "R"):
                return token
    return None


def read_numbers(p, capture_id: int, wanted: set[int] | None = None) -> dict[str, int] | None:
    """The page numbers read from a new capture, by part ("L"/"R"/"F"); None while its text has not been read yet."""
    parts = [pg for pg in p.pages() if pg.capture_id == capture_id]
    found, read = {}, 0
    for pg in parts:
        f = p.root / "cache" / "ocr" / f"{pg.key}.hocr"
        if not f.exists():
            continue
        read += 1
        hocr = O.parse_hocr(f)
        # what is being looked for is known: one of those numbers in the head or foot line settles it
        label, conf = _wanted_in_margin(hocr, pg.part, wanted or set()), 1.0
        if label is None:
            label, conf = O.page_label_candidate(hocr)
        if label and label.isdigit() and conf >= 0.5:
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


def settle(p) -> dict:
    """One look at the state of the gap filling: captures whose number is read and fits a gap are moved there.

    Returns {gaps, captures}; a capture is "reading" (text not read yet), "placed" or "unsure" (no number, or one that
    is in no gap: somebody has to say where it belongs)."""
    captures = []
    for cid, info in sorted(_infos(p).items()):
        state = info.get("fill")
        if state not in ("waiting", "placed"):
            continue
        numbers = info.get("fill_numbers")
        if state == "waiting":
            open_gaps = gaps(p)
            numbers = read_numbers(p, cid, {n for g in open_gaps for n in g["numbers"]})
            gap = next((g for g in open_gaps if numbers and set(numbers.values()) <= set(g["numbers"])), None)
            if gap:
                place(p, cid, gap, numbers)
                state = "placed"
            else:
                state = "reading" if numbers is None else "unsure"
        key = next((pg.key for pg in p.pages() if pg.capture_id == cid), None)
        if key:
            captures.append({"capture": cid, "key": key, "state": state, "numbers": sorted((numbers or {}).values())})
    return {"gaps": gaps(p), "captures": captures}
