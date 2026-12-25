"""Citing and documenting the copy: BibTeX and CSL-JSON from the book's metadata, a ready citation for a page, and the
methods paragraph for the quality report (how the digital copy was made). Pure text, no external programs."""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import date

from .. import __version__


def _ascii(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "", unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode())


def authors(meta: dict) -> list[dict]:
    """'Hans Meier; Eva Schulz' or 'Meier, Hans and Eva Schulz' -> [{family, given}]."""
    raw = [a.strip() for a in re.split(r";|\band\b|&|\bund\b", meta.get("author") or "") if a.strip()]
    out = []
    for a in raw:
        if "," in a:
            fam, _, giv = a.partition(",")
        else:
            parts = a.split()
            fam, giv = (parts[-1], " ".join(parts[:-1])) if len(parts) > 1 else (a, "")
        out.append({"family": fam.strip(), "given": giv.strip()})
    return out


def cite_key(meta: dict, name: str) -> str:
    a = authors(meta)
    first = _ascii(a[0]["family"]) if a else _ascii(name)
    word = next((w for w in re.findall(r"[A-Za-zÄÖÜäöüß]{4,}", meta.get("title") or "")), "")
    return (first or "book") + (meta.get("year") or "") + _ascii(word)[:12]


def bibtex(meta: dict, name: str) -> str:
    fields = {"author": " and ".join(f"{a['family']}, {a['given']}" if a["given"] else a["family"] for a in authors(meta)),
              "title": meta.get("title") or name, "year": meta.get("year"), "publisher": meta.get("publisher"),
              "isbn": meta.get("isbn"), "language": meta.get("language"), "keywords": meta.get("keywords")}
    body = ",\n".join(f"  {k} = {{{v}}}" for k, v in fields.items() if v)
    return f"@book{{{cite_key(meta, name)},\n{body}\n}}\n"


def csl_json(meta: dict, name: str) -> str:
    """The book as a CSL-JSON item, the exchange format of Zotero and pandoc."""
    item = {"id": cite_key(meta, name), "type": "book", "title": meta.get("title") or name,
            "author": [{k: v for k, v in a.items() if v} for a in authors(meta)]}
    if meta.get("year"):
        item["issued"] = {"date-parts": [[int(meta["year"])]] if str(meta["year"]).isdigit() else [[]]}
    for k, csl in (("publisher", "publisher"), ("isbn", "ISBN"), ("language", "language")):
        if meta.get(k):
            item[csl] = meta[k]
    return json.dumps([item], indent=2, ensure_ascii=False) + "\n"


def citation(meta: dict, page: str | None = None) -> str:
    """Author (Year): Title. Publisher, p. 143.  - from what is known; missing parts are left out."""
    a = authors(meta)
    who = "; ".join(f"{x['family']}, {x['given']}" if x["given"] else x["family"] for x in a)
    s = who + (f" ({meta['year']})" if meta.get("year") else "") + (": " if who else "")
    s += (meta.get("title") or "").rstrip(".") + "."
    if meta.get("publisher"):
        s += f" {meta['publisher']}."
    if page:
        s += f" S. {page}." if (meta.get("language") or "").startswith("de") else f" p. {page}."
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
