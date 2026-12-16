"""OCR results for other tools: the hOCR of every page in one zip (Transkribus, Kraken, OCR4all and archives read hOCR),
and a text file with one block per page and a separator line, the layout that proofreading projects such as Distributed
Proofreaders work with ("-----File: 0001.png-----")."""
from __future__ import annotations

import zipfile
from pathlib import Path

from ..text import ocr as O


def _safe(label: str | None) -> str:
    return "".join(c for c in (label or "") if c.isalnum() or c in "-_") or "x"


def hocr_zip(out: Path, pages: list, ocr_out: dict[str, Path], labels: list) -> Path | None:
    """hocr/0001_<label>.hocr for every page that was read; the order of the book is the order of the numbers."""
    n = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for i, p in enumerate(pages):
            f = ocr_out.get(p.key)
            if f is None or not f.with_suffix(".hocr").is_file():
                continue
            lab = labels[i][0] if i < len(labels) and labels[i] else None
            z.write(f.with_suffix(".hocr"), f"hocr/{i + 1:04d}_{_safe(lab)}.hocr")
            n += 1
        z.writestr("README.txt", "hOCR of every page, in book order (the number in the name). The page images are not part of this zip.\n")
    if not n:
        out.unlink(missing_ok=True)
        return None
    return out


def pages_text(pages: list, hocrs: dict, labels: list, image_ext: str = "png") -> str:
    """The text of the whole book, page by page, each page after a separator line that names the page image."""
    blocks = []
    for i, p in enumerate(pages):
        h = hocrs.get(p.key)
        if h is None:
            continue
        paras = O.page_paragraphs(h, strip_running=False)
        body = "\n\n".join(q["text"] for q in paras)
        blocks.append(f"-----File: {i + 1:04d}.{image_ext}-----\n{body}\n")
    return "\n".join(blocks)


def proof_zip(out: Path, pages: list, entries: list[dict], hocrs: dict, labels: list) -> Path:
    """The correction package for proofreading projects (Distributed Proofreaders, Wikisource) and tools such as Transkribus:
    images/0001.jpg (the page picture) next to text/0001.txt (the recognised text), in book order, and book.txt with all pages.

    Picture and text share one running number, which is how proofreading tools pair them.
    """
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for i, (p, e) in enumerate(zip(pages, entries), 1):
            src = e["renders"].get("gray") or e["renders"].get("color")
            z.write(src, f"images/{i:04d}.jpg")
            h = hocrs.get(p.key)
            body = "\n\n".join(q["text"] for q in O.page_paragraphs(h, strip_running=False)) if h is not None else ""
            z.writestr(f"text/{i:04d}.txt", body + "\n")
        z.writestr("book.txt", pages_text(pages, hocrs, labels, "jpg"))
        z.writestr("README.txt", "Page pictures and recognised text, in book order. book.txt holds the whole text with a -----File: 0001.jpg----- line before every page.\n")
    return out
