"""Comic book archive (CBZ): the page pictures in book order plus ComicInfo.xml (title, author, year, language, reading direction).
Kavita, Komga and most reader apps open it; it is the form comics, picture books and scanned books for a tablet take."""
from __future__ import annotations

import zipfile
from pathlib import Path
from xml.sax.saxutils import escape
from ..core import persons as PE
from . import stamp as STAMP


def comic_info(meta: dict, n_pages: int, rtl: bool = False) -> str:
    """ComicInfo.xml (the de-facto schema of Anansi Project, v2.0)."""
    rows = [("Title", meta.get("title")), ("Writer", ", ".join(PE.of(meta))), ("Year", meta.get("year")),
            ("Translator", ", ".join(PE.of(meta, "translator"))), ("Editor", ", ".join(PE.of(meta, "editor"))), ("Series", meta.get("series")), ("Publisher", meta.get("publisher")), ("LanguageISO", (meta.get("language") or "")[:2]), ("PageCount", n_pages),
            ("Tags", meta.get("keywords")), ("Notes", " | ".join(x for x in (meta.get("rights") and f"Rights: {meta['rights']}", STAMP.line()) if x))]
    body = "".join(f"  <{k}>{escape(str(v))}</{k}>\n" for k, v in rows if v not in (None, ""))
    manga = "YesAndRightToLeft" if rtl else "No"
    return f'<?xml version="1.0" encoding="utf-8"?>\n<ComicInfo xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema">\n{body}  <Manga>{manga}</Manga>\n</ComicInfo>\n'


def build(out: Path, meta: dict, pictures: list[str], rtl: bool = False) -> Path:
    """Writes `out` (.cbz): pictures as 0001.jpg ... (stored, they are JPEG already) and ComicInfo.xml."""
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        for i, src in enumerate(pictures, 1):
            z.write(src, f"{i:04d}{Path(src).suffix.lower() or '.jpg'}")
        z.writestr("ComicInfo.xml", comic_info(meta, len(pictures), rtl))
    return out
