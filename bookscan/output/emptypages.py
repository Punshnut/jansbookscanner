"""Pages with nothing on them are left out of the PDFs (setting `skip_empty_pages`; the preset Archive keeps them).

A page is left out only when three things agree: it was measured as blank, its finished picture shows no print, and no word was read on it with
confidence. A half title, a dedication, a stamp or a blacked-out area all stay. The book itself keeps the page: the shots, the page view, the count of
the printed numbers and the text files know nothing of this; only the finished PDF is shorter. Which pages are missing in which file is kept
(cache/pdf_empty.json), so that a place in the book still finds its page in the file."""
from __future__ import annotations

import json
import os
from pathlib import Path

import cv2
import numpy as np
import pikepdf

from ..core.log import swallowed

FILE = "pdf_empty.json"
DARKER = 25              # grey values below the paper round about: print is, show-through and uneven light are not
SHARE = 1.0e-4           # of the page: empty pages of seven books stay below 0.8e-4, the shortest dedication ("Für Heike") has 9e-4
EDGE = 0.03              # of the page: the cut of the paper and what the mat left there is no print
PLAIN = {"glare_with", "mark", "label"}      # what may be said about a page without anybody having worked on it


def _nothing_printed(picture: str) -> bool:
    img = cv2.imread(picture, cv2.IMREAD_GRAYSCALE)
    if img is None:
        return False
    small = cv2.resize(img, (600, max(1, int(img.shape[0] * 600 / img.shape[1]))), interpolation=cv2.INTER_AREA)
    h, w = small.shape
    dark = cv2.medianBlur(small, 51).astype(np.int16) - small > DARKER
    return float(dark[int(h * EDGE): int(h * (1 - EDGE)), int(w * EDGE): int(w * (1 - EDGE))].mean()) < SHARE


def _read_something(h) -> bool:
    """A word of three letters or more, read with confidence (on empty paper only scraps are read, with none)."""
    return h is not None and any(w[1] >= 85 and sum(c.isalpha() for c in str(w[0])) >= 3 for w in h.words)


def find(pages: list, entries: list[dict], hocrs: dict, keep: set[str] = frozenset()) -> set[int]:
    """Positions (from 0) of the pages with nothing on them. keep: keys of pages that carry a note."""
    out = set()
    for i, (p, e) in enumerate(zip(pages, entries)):
        if e["measure"].get("ptype") != "blank" or p.key in keep or set(p.overrides or {}) - PLAIN:
            continue
        r = e["renders"]
        picture = r.get("gray") or r.get("color") or r.get("bw")
        if picture and not _read_something(hocrs.get(p.key)) and _nothing_printed(str(picture)):
            out.add(i)
    return out if len(out) < len(pages) else set()


def _dests(pdf: pikepdf.Pdf):
    """Every destination in the file: the arrays whose first element is a page."""
    for page in pdf.pages:
        for a in page.obj.get("/Annots") or []:
            yield from _dest_of(a)
    todo = [pdf.Root["/Outlines"]["/First"]] if "/Outlines" in pdf.Root and "/First" in pdf.Root["/Outlines"] else []
    while todo:
        item = todo.pop()
        while item is not None:
            yield from _dest_of(item)
            if "/First" in item:
                todo.append(item["/First"])
            item = item.get("/Next")


def _dest_of(obj):
    for d in (obj.get("/Dest"), (obj.get("/A") or {}).get("/D") if "/A" in obj else None):
        if isinstance(d, pikepdf.Array) and len(d) and isinstance(d[0], pikepdf.Dictionary):
            yield d


def take_out(pdf: pikepdf.Pdf, gone: set[int]) -> None:
    """Removes the pages from an open PDF; a link or bookmark that led to one of them leads to the next page that stays (after the last one: the one before)."""
    if not gone:
        return
    n = len(pdf.pages)
    stay = [i for i in range(n) if i not in gone]
    to = {}
    for i in sorted(gone):
        j = next((k for k in stay if k > i), stay[-1])
        to[pdf.pages[i].obj.objgen] = pdf.pages[j].obj
    for d in _dests(pdf):
        new = to.get(d[0].objgen)
        if new is not None:
            d[0] = new
    for i in sorted(gone, reverse=True):
        del pdf.pages[i]


def _record(root: Path) -> dict:
    try:
        return json.loads((Path(root) / "cache" / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def note(root: Path, files: list[str], keys: list[str]) -> None:
    """Keeps which pages the files just written do not have."""
    now = {**_record(root), **{f: keys for f in files}}
    try:
        tmp = Path(root) / "cache" / (FILE + ".tmp")
        tmp.write_text(json.dumps(now), encoding="utf-8")
        os.replace(tmp, Path(root) / "cache" / FILE)
    except OSError:
        swallowed("emptypages.note")


def missing(project, file: str) -> list[int]:
    """Positions in the book (from 0) that the finished file `file` leaves out."""
    keys = set(_record(project.root).get(file) or ())
    return [i for i, p in enumerate(project.pages()) if p.key in keys] if keys else []
