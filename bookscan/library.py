"""Library features across projects: full-text search and EPUB export from the OCR full text."""
from __future__ import annotations

import html
import re
import uuid
import zipfile
from pathlib import Path

from .config import SCANS_ROOT

PAGE_MARK = re.compile(r"^<!-- (?:Page|Seite) (.*?) -->$")


def _pages_of_markdown(md: str) -> list[tuple[str, str]]:
    """Split the full-text markdown into (printed page label, text) pairs."""
    pages, label, buf = [], None, []
    for line in md.splitlines():
        m = PAGE_MARK.match(line.strip())
        if m:
            if label is not None:
                pages.append((label, "\n".join(buf).strip()))
            label, buf = m.group(1), []
        elif label is not None and not line.startswith("<!--"):
            buf.append(line)
    if label is not None:
        pages.append((label, "\n".join(buf).strip()))
    return pages


def search(query: str, base: Path | None = None, limit: int = 200, context: int = 70) -> list[dict]:
    """Case-insensitive search over all `<project>/pdf/*_fulltext.md` files. Returns hits with a snippet."""
    q = query.strip()
    if len(q) < 2:
        raise ValueError("query too short (minimum 2 characters)")
    root = (base or SCANS_ROOT).expanduser()
    rx = re.compile(re.escape(q), re.IGNORECASE)
    hits: list[dict] = []
    for proj in sorted(root.glob("*/pdf/*_fulltext.md")):
        name = proj.parent.parent.name
        for label, text in _pages_of_markdown(proj.read_text(errors="replace")):
            for m in rx.finditer(text):
                a, b = max(0, m.start() - context), min(len(text), m.end() + context)
                hits.append({"project": name, "page": label, "snippet": text[a:b].replace("\n", " ")})
                if len(hits) >= limit:
                    return hits
    return hits


def export_epub(fulltext_md: Path, out: Path, meta: dict) -> Path:
    """Write a simple reflowable EPUB 3 (one XHTML file, page anchors as page-list) from the full-text markdown."""
    title = meta.get("title") or fulltext_md.stem
    lang = (meta.get("language") or "de")[:2]
    pages = _pages_of_markdown(fulltext_md.read_text(errors="replace"))
    body, nav_pages = [], []
    for i, (label, text) in enumerate(pages):
        pid = f"p{i + 1}"
        body.append(f'<span epub:type="pagebreak" id="{pid}" title="{html.escape(label)}"></span>')
        nav_pages.append(f'<li><a href="text.xhtml#{pid}">{html.escape(label)}</a></li>')
        for para in (t.strip() for t in text.split("\n\n")):
            if para:
                body.append(f"<p>{html.escape(para)}</p>")
    ns = 'xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"'
    text_xhtml = (f'<?xml version="1.0" encoding="utf-8"?>\n<html {ns} lang="{lang}"><head><title>{html.escape(title)}</title></head>'
                  f'<body><h1>{html.escape(title)}</h1>\n' + "\n".join(body) + "</body></html>")
    nav = (f'<?xml version="1.0" encoding="utf-8"?>\n<html {ns} lang="{lang}"><head><title>Navigation</title></head><body>'
           f'<nav epub:type="toc"><ol><li><a href="text.xhtml">{html.escape(title)}</a></li></ol></nav>'
           f'<nav epub:type="page-list" hidden="hidden"><ol>{"".join(nav_pages)}</ol></nav></body></html>')
    uid = f"urn:uuid:{uuid.uuid4()}"
    opf = (f'<?xml version="1.0" encoding="utf-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">'
           f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="id">{uid}</dc:identifier>'
           f'<dc:title>{html.escape(title)}</dc:title><dc:language>{lang}</dc:language>'
           + (f'<dc:creator>{html.escape(meta["author"])}</dc:creator>' if meta.get("author") else "")
           + '<meta property="dcterms:modified">2000-01-01T00:00:00Z</meta></metadata>'
           '<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
           '<item id="text" href="text.xhtml" media-type="application/xhtml+xml"/></manifest>'
           '<spine><itemref idref="text"/></spine></package>')
    container = ('<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                 '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)   # must be first and uncompressed
        z.writestr("META-INF/container.xml", container, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/content.opf", opf, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/nav.xhtml", nav, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/text.xhtml", text_xhtml, compress_type=zipfile.ZIP_DEFLATED)
    return out
