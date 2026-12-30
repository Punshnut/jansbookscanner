"""Citing and documenting the copy: BibTeX and CSL-JSON from the book's metadata, a ready citation for a page, and the
methods paragraph for the quality report (how the digital copy was made). Pure text, no external programs."""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import date

from .. import __version__
from ..core import persons as PE


def _ascii(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "", unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode())


def authors(meta: dict, role: str = "author") -> list[dict]:
    """'Hans Meier; Eva Schulz' or 'Meier, Hans and Eva Schulz' -> [{family, given}]."""
    return [PE.parts(n) for n in PE.split(meta.get(role))]


def _is_document(meta: dict) -> bool:
    return meta.get("details") == "document" or bool(meta.get("sender")) and not meta.get("isbn") and meta.get("details") != "book"


def _makers(meta: dict) -> list[dict]:
    """Who stands first in a citation: the authors, else the editors, else the sender of a document."""
    return authors(meta) or authors(meta, "editor") or [{"family": n, "given": ""} for n in (meta.get("sender"),) if n]


def cite_key(meta: dict, name: str) -> str:
    a = _makers(meta)
    first = _ascii(a[0]["family"]) if a else _ascii(name)
    word = next((w for w in re.findall(r"[A-Za-zÄÖÜäöüß]{4,}", meta.get("title") or "")), "")
    return (first or "book") + (meta.get("year") or (meta.get("date") or "")[:4]) + _ascii(word)[:12]


def bibtex(meta: dict, name: str) -> str:
    def people(role: str) -> str:
        return " and ".join(f"{a['family']}, {a['given']}" if a["given"] else a["family"] for a in authors(meta, role))

    doc = _is_document(meta)
    fields = {"author": people("author") or (f"{{{meta['sender']}}}" if doc and meta.get("sender") else ""), "editor": people("editor"), "translator": people("translator"),
              "title": meta.get("title") or name, "subtitle": meta.get("subtitle"), "edition": meta.get("edition"), "year": meta.get("year") or (meta.get("date") or "")[:4],
              "date": meta.get("date"), "publisher": meta.get("publisher"), "address": meta.get("place"), "series": meta.get("series"), "volume": meta.get("volume"),
              "number": meta.get("number"), "type": meta.get("kind"), "isbn": meta.get("isbn"), "doi": meta.get("doi"), "origtitle": meta.get("original_title"),
              "language": meta.get("language"), "keywords": meta.get("keywords"), "library": meta.get("call_number"), "note": meta.get("note")}
    body = ",\n".join(f"  {k} = {{{v}}}" for k, v in fields.items() if v)
    return f"@{'misc' if doc else 'book'}{{{cite_key(meta, name)},\n{body}\n}}\n"


def csl_json(meta: dict, name: str) -> str:
    """The book as a CSL-JSON item, the exchange format of Zotero and pandoc."""
    doc = _is_document(meta)
    item = {"id": cite_key(meta, name), "type": "document" if doc else "book", "title": PE.full_title(meta) or name}
    for role, csl in (("author", "author"), ("editor", "editor"), ("translator", "translator"), ("illustrator", "illustrator")):
        people = [{k: v for k, v in a.items() if v} for a in authors(meta, role)]
        if people or role == "author":
            item[csl] = people
    if doc and not item["author"] and meta.get("sender"):
        item["author"] = [{"literal": meta["sender"]}]
    if doc and meta.get("recipient"):
        item["recipient"] = [{"literal": meta["recipient"]}]
    day = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", meta.get("date") or "")
    if day:
        item["issued"] = {"date-parts": [[int(x) for x in day.groups()]]}
    elif meta.get("year"):
        item["issued"] = {"date-parts": [[int(meta["year"])]] if str(meta["year"]).isdigit() else [[]]}
    for k, csl in (("publisher", "publisher"), ("place", "publisher-place"), ("edition", "edition"), ("series", "collection-title"), ("volume", "volume"), ("isbn", "ISBN"),
                   ("doi", "DOI"), ("original_title", "original-title"), ("call_number", "call-number"), ("number", "number"), ("kind", "genre"), ("note", "note"), ("language", "language")):
        if meta.get(k):
            item[csl] = meta[k]
    return json.dumps([item], indent=2, ensure_ascii=False) + "\n"


def citation(meta: dict, page: str | None = None) -> str:
    """Author (Year): Title. Edition. Place: Publisher, p. 143.  - from what is known; missing parts are left out."""
    a, german = _makers(meta), (meta.get("language") or "").lower().startswith(("de", "ger"))
    who = "; ".join(f"{x['family']}, {x['given']}" if x["given"] else x["family"] for x in (a if len(a) <= 3 else a[:1])) + ("" if len(a) <= 3 else " u. a." if german else " et al.")
    if a and not authors(meta) and authors(meta, "editor"):
        who += " (Hrsg.)" if german else " (ed.)" if len(a) == 1 else " (eds.)"
    when = meta.get("year") or meta.get("date")
    s = who + (f" ({when})" if when else "") + (": " if who else "")
    s += PE.full_title(meta).rstrip(".") + "."
    if meta.get("edition"):
        s += f" {meta['edition'].rstrip('.')}."
    if meta.get("publisher"):
        s += f" {meta['place'] + ': ' if meta.get('place') else ''}{meta['publisher']}."
    if page:
        s += f" S. {page}." if german else f" p. {page}."
    return s.strip()


def methods(project, res, pages, ocr_langs: str | None, device: str | None = None, read: bool = True) -> list[str]:
    """Markdown lines: how this digital copy was made (for the methods section of a paper)."""
    st = project.settings()
    caps = project.db.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM captures WHERE status='ok'").fetchone()
    imported = project.db.execute("SELECT COUNT(*) FROM captures WHERE info LIKE '%\"imported\"%' AND status='ok'").fetchone()[0]
    d = lambda ts: date.fromtimestamp(ts).isoformat() if ts else "-"   # noqa: E731
    cam = device or st.get("camera_name") or "camera"
    src = f"{caps[0]} captures" + (f" ({imported} imported from existing picture files, {caps[0] - imported} taken with the scanner {cam})" if imported else f" with {cam}")
    return ["", "## How this copy was made", "",
            f"- Source: {src}, {d(caps[1])} to {d(caps[2])}. The raw pictures are kept unchanged in the project (`raw/`).",
            f"- Software: jansbookscanner v{__version__}; pages dewarped and cleaned digitally, resolution {res.dpi:.0f} dpi, "
            f"{len(pages)} pages.",
            (f"- Text recognition: Tesseract (LSTM), languages {ocr_langs or st.get('ocr_langs', '-')}; the text layer is searchable, the page image is the original."
             if read else "- Text recognition: none in this export (the PDFs have no text layer and the printed page numbers were not read)."),
            ("- Page numbers: printed numbers were read from the pages and are used as PDF page labels; cite by the printed number."
             if read else "- Page numbers: not read in this export."),
            "- Citation (adjust before use; {p} is the page you cite): " + citation(project.metadata(), "{p}")]
