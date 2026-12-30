"""Bookmarks and marked passages of a book: what a reader puts into it, on the computer or on the phone. They are kept with the book (reading.json) and are nobody
else's business: no page picture and no finished file changes because of them.

A marked passage is a run of words of a page. It is remembered by its words, not only by its place: when a page is straightened or read anew, the passage is
looked for again and the colour stays on the words."""
from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

from ..core import workplace as WORK
from ..core.log import swallowed
from . import corrections as CO
from . import ocr as O

FILE = "reading.json"
COLOURS = ("yellow", "green", "blue", "pink")
MOST = 5000                          # marks in one book
LONGEST = 600                        # words in one mark
KEPT = 30                            # removed ones that can still be brought back
_lock = threading.Lock()
_pages: dict[str, tuple] = {}        # words of the marked pages: file -> (its time, the words)


def _plain(s: str) -> str:
    return re.sub(r"[\W_]+", "", s).casefold()


def _load(root: Path) -> dict:
    try:
        d = json.loads((Path(root) / FILE).read_text(encoding="utf-8"))
        return {k: [m for m in d.get(k) or [] if isinstance(m, dict) and m.get("id") and m.get("key")] for k in ("marks", "gone")}
    except FileNotFoundError:
        return {"marks": [], "gone": []}


def _save(root: Path, d: dict) -> None:
    f = Path(root) / FILE
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, f)


def forget(root: Path, key: str) -> None:
    """Every mark of a page goes, also the removed ones that could be brought back: the page was blacked out for good, and marks repeat its words."""
    with _lock:
        if (Path(root) / FILE).is_file():
            _save(root, {k: [m for m in ms if m["key"] != key] for k, ms in _load(root).items()})


def words(p, key: str) -> list[tuple]:
    """The words of a page in the order they were read: (text, line, x0, y0, x1, y1), the box in shares of the straightened page."""
    f = p.root / "cache" / "ocr" / f"{key}.hocr"
    try:
        st, fixed = f.stat().st_mtime_ns, p.root / "corrections.json"
        stamp = (st, fixed.stat().st_mtime_ns if fixed.is_file() else 0)
    except OSError:
        return []
    had = _pages.get(str(f))
    if had and had[0] == stamp:
        return had[1]
    h = O.parse_hocr(f)
    _, _, W, H = h.page
    W, H = max(1, W), max(1, H)
    fixes, line = CO.placed(CO.load(p)["pages"].get(key, {}), [w[0] for w in h.words]), {}
    for n, ln in enumerate(h.lines):
        for i in range(ln.get("at", 0), ln.get("at", 0) + len(ln["words"])):
            line[i] = n
    out = []
    for i, w in enumerate(h.words):
        out.append((fixes[i][1] if i in fixes else w[0], line.get(i, -1), round(w[2] / W, 4), round(w[3] / H, 4), round(w[4] / W, 4), round(w[5] / H, 4)))
    if len(_pages) > 400:
        _pages.clear()
    _pages[str(f)] = (stamp, out)
    return out


def _find(ws: list[tuple], text: str, near: float) -> tuple[int, int] | None:
    """The run of words that reads like `text` (hyphens at line ends and punctuation do not count); of several the one nearest to `near` (share of the page's words)."""
    want = _plain(text)
    if not want:
        return None
    whole, at = "", []                                           # at: the word each letter belongs to
    for i, w in enumerate(ws):
        s = _plain(w[0])
        whole += s
        at += [i] * len(s)
    hits, k = [], whole.find(want)
    while k >= 0:
        hits.append((at[k], at[k + len(want) - 1]))
        k = whole.find(want, k + 1)
    return min(hits, key=lambda h: abs(h[0] - near * len(ws))) if hits else None


def _boxes(ws: list[tuple], a: int, b: int) -> list[list[float]]:
    """One box for each printed line of the passage, without gaps between the words."""
    out, last = [], None
    for _, line, x0, y0, x1, y1 in ws[a:b + 1]:
        if out and line == last:
            r = out[-1]
            out[-1] = [min(r[0], x0), min(r[1], y0), max(r[2], x1), max(r[3], y1)]
        else:
            out.append([x0, y0, x1, y1])
        last = line
    return out


def _placed(p, m: dict) -> dict:
    """A mark with the place it has now."""
    if m["kind"] == "page":
        return {**m, "boxes": []}
    ws, a, b = words(p, m["key"]), int(m.get("from", 0)), int(m.get("to", 0))
    if not ws:
        return m                                                 # not read at the moment: the place it had
    if not (0 <= a <= b < len(ws) and _plain(" ".join(w[0] for w in ws[a:b + 1])) == _plain(m.get("text", ""))):
        run = _find(ws, m.get("text", ""), a / len(ws))
        if run is None:
            return m
        a, b = run
    return {**m, "from": a, "to": b, "boxes": _boxes(ws, a, b)}


def listed(p, ordered: list | None = None) -> list[dict]:
    """All bookmarks and marks in the order of the book: {id, kind: page|text, key, label, text, note, color, boxes, t}. Those of a page that is in the bin wait
    with it."""
    pages = {pg.key: (i, pg.label) for i, pg in enumerate(ordered if ordered is not None else p.pages())}
    try:
        marks = _load(p.root)["marks"]
    except ValueError:                                           # a damaged file must not keep anybody from reading; it stays as it is
        swallowed("reading.listed")
        return []
    out = [{**_placed(p, m), "label": pages[m["key"]][1]} for m in marks if m["key"] in pages]
    return sorted(out, key=lambda m: (pages[m["key"]][0], m["kind"] != "page", m.get("from", 0), m["t"]))


def change(p, b: dict) -> dict:
    """{action: "add", kind: "page", key} a bookmark; {action: "add", key, from, to} or {action: "add", key, text, near} marked words; {action: "set", id, color?, note?};
    {action: "remove", id}; {action: "restore", id} brings a removed one back. Answers {id}."""
    WORK.need(p.root)
    act = b.get("action")
    with _lock:
        d = _load(p.root)
        mine = next((m for m in d["marks"] if m["id"] == b.get("id")), None)
        if act == "add":
            key = str(b.get("key") or "")
            if key not in {pg.key for pg in p.pages()}:
                raise KeyError("Page not found")
            if len(d["marks"]) >= MOST:
                raise ValueError("Too many marks in this book")
            ws = words(p, key)
            if b.get("kind") == "page":
                had = next((m for m in d["marks"] if m["kind"] == "page" and m["key"] == key), None)
                if had:
                    return {"id": had["id"]}
                new = {"kind": "page", "key": key, "text": " ".join(w[0] for w in ws[:14])[:120], "note": ""}
            else:
                if b.get("text"):
                    run = _find(ws, str(b["text"]), float(b.get("near") or 0))
                else:
                    run = tuple(sorted((int(b.get("from", -1)), int(b.get("to", -1)))))
                if not run or not (0 <= run[0] <= run[1] < len(ws)) or run[1] - run[0] >= LONGEST:
                    raise ValueError("These words cannot be marked")
                new = {"kind": "text", "key": key, "from": run[0], "to": run[1], "text": " ".join(w[0] for w in ws[run[0]:run[1] + 1]), "note": "", "boxes": _boxes(ws, *run)}
                had = next((m for m in d["marks"] if m["kind"] == "text" and m["key"] == key and (m["from"], m["to"]) == run), None)
                if had:                                          # the same words again: another colour
                    mine, act = had, "set"
                    b = {"color": b.get("color")}
        elif mine is None and act != "restore":
            raise KeyError("Mark not found")
        if act == "add":
            mine = {"id": secrets.token_hex(5), **new, "color": b["color"] if b.get("color") in COLOURS else COLOURS[0], "t": round(time.time())}
            d["marks"].append(mine)
        elif act == "set":
            if b.get("color") in COLOURS:
                mine["color"] = b["color"]
            if b.get("note") is not None:
                mine["note"] = " ".join(str(b["note"]).split())[:500]
        elif act == "remove":
            d["marks"].remove(mine)
            d["gone"] = [mine, *d["gone"]][:KEPT]
        elif act == "restore":
            mine = next((m for m in d["gone"] if m["id"] == b.get("id")), None)
            if mine is None:
                raise KeyError("Mark not found")
            d["gone"].remove(mine)
            d["marks"].append(mine)
        else:
            raise ValueError("Unknown action")
        _save(p.root, d)
    return {"id": mine["id"]}
