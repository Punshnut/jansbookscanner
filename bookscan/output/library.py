"""Library features across projects: full-text search and EPUB export from the OCR full text."""
from __future__ import annotations

import html
import json
import re
import uuid
import zipfile
from pathlib import Path

from ..core.config import SCANS_ROOT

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
    """Case-insensitive search over the full text of the exports and over the notes of all projects. Returns hits with a snippet."""
    q = query.strip()
    if len(q) < 2:
        raise ValueError("query too short (minimum 2 characters)")
    root = (base or SCANS_ROOT).expanduser()
    rx = re.compile(re.escape(q), re.IGNORECASE)
    hits: list[dict] = _note_hits(root, rx, limit)
    if len(hits) >= limit:
        return hits
    for proj in sorted(root.glob("*/pdf/*_fulltext.md")):
        name = proj.parent.parent.name
        for label, text in _pages_of_markdown(proj.read_text(errors="replace")):
            for m in rx.finditer(text):
                a, b = max(0, m.start() - context), min(len(text), m.end() + context)
                hits.append({"project": name, "page": label, "snippet": text[a:b].replace("\n", " ")})
                if len(hits) >= limit:
                    return hits
    return hits


def _note_hits(root: Path, rx: re.Pattern, limit: int) -> list[dict]:
    """Hits in notes.json of every project; the page is named by its position in the book."""
    hits: list[dict] = []
    for f in sorted(root.glob("*/notes.json")):
        try:
            found = [n for n in json.loads(f.read_text(encoding="utf-8")) if rx.search(f"{n.get('quote', '')} {n.get('text', '')}")]
        except (OSError, ValueError, AttributeError):
            continue
        for n in found:
            snippet = " - ".join(x for x in (n.get("quote"), n.get("text")) if x).replace("\n", " ")
            hits.append({"project": f.parent.name, "page": "note", "snippet": snippet[:200]})
            if len(hits) >= limit:
                return hits
    return hits


def export_epub(fulltext_md: Path, out: Path, meta: dict, blocks: dict | None = None, cites: list | None = None, nav_items: list | None = None) -> Path:
    """Write a simple reflowable EPUB 3 (one XHTML file, page anchors as page-list) from the full-text markdown.

    Dependency-free EPUB 3 writer: the XHTML, navigation and package files are built by hand and zipped.
    """
    title = meta.get("title") or fulltext_md.stem
    lang = (meta.get("language") or "de")[:2]
    pages = _pages_of_markdown(fulltext_md.read_text(errors="replace"))
    body, nav_pages = [], []
    cite_rx = [(re.compile(r"(" + re.escape(sn) + r")([^<>]{0,22}?)(" + re.escape(yr) + r"[a-z]?\)?)"), anchor) for sn, yr, anchor in (cites or [])]
    for i, (label, text) in enumerate(pages):
        pid = f"p{i + 1}"
        body.append(f'<span epub:type="pagebreak" id="{pid}" title="{html.escape(label)}"></span>')
        nav_pages.append(f'<li><a href="text.xhtml#{pid}">{html.escape(label)}</a></li>')
        if blocks and (i + 1) in blocks:                       # a register or bibliography page: page numbers and entries as links
            body.extend(blocks[i + 1])
            continue
        for para in (t.strip() for t in text.split("\n\n")):
            if para:
                esc = html.escape(para)
                for rx, anchor in cite_rx:                       # a short reference such as "Meier 2011" leads to its entry
                    esc = rx.sub(lambda m, a=anchor: f'<a href="text.xhtml#{a}">{m.group(0)}</a>', esc)
                body.append(f"<p>{esc}</p>")
    ns = 'xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"'
    text_xhtml = (f'<?xml version="1.0" encoding="utf-8"?>\n<html {ns} lang="{lang}"><head><title>{html.escape(title)}</title></head>'
                  f'<body><h1>{html.escape(title)}</h1>\n' + "\n".join(body) + "</body></html>")
    nav = (f'<?xml version="1.0" encoding="utf-8"?>\n<html {ns} lang="{lang}"><head><title>Navigation</title></head><body>'
           f'<nav epub:type="toc"><ol><li><a href="text.xhtml">{html.escape(title)}</a></li>'
           + "".join(f'<li><a href="text.xhtml#p{n}">{html.escape(tt)}</a></li>' for tt, n in (nav_items or [])) + '</ol></nav>'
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


ISBN_RX = re.compile(r"(?<![\d-])(?:ISBN(?:-1[03])?:?\s*)?((?:97[89][- ]?)?\d{1,5}[- ]?\d{1,7}[- ]?\d{1,7}[- ]?[\dXx])(?![\d-])")


def _isbn_ok(digits: str) -> bool:
    """Checksum test for ISBN-10 / ISBN-13."""
    if len(digits) == 13 and digits.isdigit():
        return sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(digits)) % 10 == 0
    if len(digits) == 10 and digits[:9].isdigit() and (digits[9].isdigit() or digits[9] in "Xx"):
        total = sum((10 - i) * int(d) for i, d in enumerate(digits[:9])) + (10 if digits[9] in "Xx" else int(digits[9]))
        return total % 11 == 0
    return False


def find_isbns(text: str) -> list[str]:
    """ISBN candidates (valid checksum only) found in OCR text, in order of appearance, without duplicates."""
    found: list[str] = []
    for m in ISBN_RX.finditer(text):
        digits = re.sub(r"[- ]", "", m.group(1))
        if _isbn_ok(digits) and digits not in found:
            found.append(digits)
    return found
