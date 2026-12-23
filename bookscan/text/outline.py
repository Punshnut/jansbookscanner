"""The headings of a book as one list, used by the PDF bookmarks, the reader's contents and the command line (the full text marks the same
headings in its paragraphs). `detect` finds them (see ocr.mark_headings), `effective` applies the corrections made by hand
(heading_edits.json), `apply_to_pdf` writes them as nested bookmarks."""
from __future__ import annotations

import json
from pathlib import Path

from . import ocr as O


def detect(pages: list, hocrs: dict, labels: list, toc) -> list[dict]:
    """[{level, text, label, pos}] before any correction; pos is the 1-based place of the page in the book."""
    keys, pg, at = [], [], {}
    for i, p in enumerate(pages, 1):
        if p.key in hocrs:
            at[p.key] = i
            keys.append(p.key)
            pg.append((labels[i - 1] if i - 1 < len(labels) else "", O.page_paragraphs(hocrs[p.key])))
    by_key: dict = {}
    for e in getattr(toc, "entries", []) or []:
        if e.target is not None and 0 <= e.target < len(pages):
            by_key.setdefault(pages[e.target].key, []).append(e)
    skip = {pages[i].key for i in (getattr(toc, "pages", None) or []) if 0 <= i < len(pages)}
    pg = O.mark_headings(pg, keys, by_key, skip, O.build_vocab(hocrs.values()))
    return [{"level": q["level"], "text": q["text"], "label": lab, "pos": at[k]} for (lab, ps), k in zip(pg, keys) for q in ps if q["kind"] == "heading"]


def effective(rows: list[dict], edits: dict | None) -> list[dict]:
    """The rows after the corrections: dropped ones gone, others with the depth that was set."""
    edits = edits or {}
    drop, level = set(edits.get("drop", [])), edits.get("level", {})
    return [{**r, "level": level.get(r["text"], r["level"])} for r in rows if r["text"] not in drop]


def save(root: Path, rows: list[dict]) -> None:
    (Path(root) / "cache").mkdir(exist_ok=True)
    (Path(root) / "cache" / "outline.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")


def load(root: Path) -> list[dict]:
    try:
        return json.loads((Path(root) / "cache" / "outline.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def apply_to_pdf(pdf, rows: list[dict], first: tuple[str, int] | None = None) -> int:
    """Nested bookmarks from the headings (a chapter holds its sections ...). `first` = (title, page index) puts the printed table of contents
    in front as a bookmark of its own. Returns the number of bookmarks."""
    import pikepdf
    n = 0
    n_pages = len(pdf.pages)
    with pdf.open_outline() as ol:
        if first and 0 <= first[1] < n_pages:
            ol.root.append(pikepdf.OutlineItem(first[0], first[1]))
            n += 1
        stack: list[tuple[int, pikepdf.OutlineItem]] = []
        for r in rows:
            if not r.get("pos") or not 1 <= r["pos"] <= n_pages:
                continue
            item = pikepdf.OutlineItem(r["text"][:120], r["pos"] - 1)
            while stack and stack[-1][0] >= r["level"]:
                stack.pop()
            (stack[-1][1].children if stack else ol.root).append(item)
            stack.append((r["level"], item))
            n += 1
    return n
