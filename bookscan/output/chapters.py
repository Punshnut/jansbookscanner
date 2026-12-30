"""Chapters as their own PDFs: cut from the finished book PDF (no recomputation, no new OCR), named after the table of contents.

A chapter runs from the page its entry points to, up to the page before the next entry of the same or a higher level. Pages are
1-based book positions; the printed page numbers (labels) are reported too, so a chapter can be cited by them."""
from __future__ import annotations

import json
import re
from pathlib import Path
from . import emptypages
from . import stamp as STAMP
from ..core import persons as PE
from ..core import finished as FIN

MIN_CONFIDENCE = 0.5


def plan(entries: list[dict], n_pages: int, labels: list[str | None] | None = None, level: int | None = None) -> list[dict]:
    """Chapters from table-of-contents entries (dicts with title, level, target). level: which depth makes a chapter (default: the
    shallowest level that has entries with a reliable target)."""
    ok = [e for e in entries if e.get("target") is not None and 0 <= e["target"] < n_pages and (e.get("confidence") or 0) >= MIN_CONFIDENCE]
    if not ok:
        return []
    lvl = min(e.get("level", 0) for e in ok) if level is None else level
    ok.sort(key=lambda e: (e["target"], e.get("level", 0)))
    out = []
    for i, e in enumerate(ok):
        if e.get("level", 0) != lvl:
            continue
        end = n_pages - 1
        for nxt in ok[i + 1:]:
            if nxt.get("level", 0) <= e.get("level", 0) and nxt["target"] > e["target"]:
                end = nxt["target"] - 1
                break
        labs = labels or []
        out.append({"title": e["title"], "from": e["target"] + 1, "to": end + 1, "level": e.get("level", 0),
                    "label_from": labs[e["target"]] if e["target"] < len(labs) else None,
                    "label_to": labs[end] if end < len(labs) else None})
    return out


def of_project(project, level: int | None = None) -> list[dict]:
    f = project.root / "cache" / "toc.json"
    if not f.exists():
        return []
    entries = json.loads(f.read_text()).get("entries", [])
    pages = project.pages()
    return plan(entries, len(pages), [p.label for p in pages], level)


def slug(s: str, n: int = 48) -> str:
    return re.sub(r"[^\w]+", "_", s, flags=re.UNICODE).strip("_")[:n] or "chapter"


def extract(project, first: int, last: int, variant: str = "gray", title: str | None = None, number: int | None = None) -> Path:
    """Pages first..last (1-based) of the book PDF -> pdf/chapters/<nn>_<title>.pdf. The book PDF must exist (export first).

    Copies page objects with pikepdf, so images and text layer stay byte for byte and nothing is recompressed.
    """
    import pikepdf
    src = FIN.need(project.root) / f"{project.name}_{variant}.pdf"
    if not src.exists():
        raise FileNotFoundError(f"The {variant} PDF does not exist yet - create the PDFs first")
    gone = set(emptypages.missing(project, src.name))             # positions of the book the file leaves out
    with pikepdf.open(src) as book:
        n = len(book.pages) + len(gone)
        at = {i: k for k, i in enumerate(i for i in range(n) if i not in gone)}
        if not (1 <= first <= last <= n):
            raise ValueError(f"Pages {first}-{last} do not fit the book (1-{n})")
        out = pikepdf.new()
        for i in range(first - 1, last):
            if i in at:
                out.pages.append(book.pages[at[i]])
        if not len(out.pages):
            raise ValueError(f"Pages {first}-{last} are empty and not in the PDF")
        name = (f"{number:02d}_" if number else "") + slug(title or f"pages_{first}-{last}")
        dest = FIN.folder(project.root) / "chapters" / f"{name}_{variant}.pdf"
        dest.parent.mkdir(parents=True, exist_ok=True)
        with out.open_metadata(set_pikepdf_as_editor=False) as meta:
            meta["dc:title"] = title or f"{project.get_meta('title', project.name)}, pages {first}-{last}"
            meta["dc:creator"] = PE.of(project.metadata()) or [""]
            meta["xmp:CreatorTool"] = STAMP.tool()
            meta["pdf:Producer"] = STAMP.producer("pikepdf")
        out.docinfo["/Creator"] = STAMP.tool()
        out.docinfo["/Producer"] = STAMP.producer("pikepdf")
        out.save(dest)
    return dest
