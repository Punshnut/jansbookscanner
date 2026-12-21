"""Notes on pages (and quotes from them): kept in notes.json in the project, written out as Markdown with page references
(for Obsidian and the like), as a card file for Anki and as annotations in the PDFs. A note belongs to the page, not to its
number: moving pages keeps it. It may mark an area of the page: rect = [x0, y0, x1, y1] as shares of the page picture,
measured from its top left corner."""
from __future__ import annotations

import csv
import io
import json
import time
import uuid
from pathlib import Path

from . import cite


def _file(project) -> Path:
    return Path(project.root) / "notes.json"


def exportable(project) -> list[dict]:
    """The notes that may leave the project: none from a page with blacked-out areas (a quote could repeat what is hidden)."""
    hidden = {p.key for p in project.pages() if (p.overrides or {}).get("redact")}
    return [n for n in load(project) if n["key"] not in hidden]


def load(project) -> list[dict]:
    f = _file(project)
    try:
        d = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else []
    except (OSError, ValueError):
        d = []
    return [n for n in d if isinstance(n, dict) and n.get("key") and (n.get("text") or n.get("rect"))]


def _save(project, notes: list[dict]) -> None:
    f = _file(project)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(notes, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)


def _rect(rect) -> list[float] | None:
    """Validated area as shares of the page with x0 < x1 and y0 < y1, or None."""
    if rect in (None, []):
        return None
    try:
        x0, y0, x1, y1 = (min(1.0, max(0.0, float(v))) for v in rect)
    except (TypeError, ValueError):
        raise ValueError("A marked area is four numbers between 0 and 1") from None
    x0, x1 = sorted((x0, x1))
    y0, y1 = sorted((y0, y1))
    if x1 - x0 < 0.005 or y1 - y0 < 0.005:
        raise ValueError("The marked area is too small")
    return [round(v, 4) for v in (x0, y0, x1, y1)]


COLOURS = {"yellow": [1, 0.82, 0.3], "green": [0.55, 0.85, 0.5], "blue": [0.55, 0.72, 1], "pink": [1, 0.6, 0.76]}


def add(project, key: str, text: str, quote: str = "", rect=None, color: str = "") -> dict:
    text, quote, area = text.strip(), quote.strip(), _rect(rect)
    if not (text or area) or len(text) > 5000 or len(quote) > 2000:
        raise ValueError("A note needs text (up to 5000 characters) or a marked area; a quote up to 2000")
    n = {"id": uuid.uuid4().hex[:8], "key": key, "text": text, "quote": quote, "time": time.strftime("%Y-%m-%d %H:%M")}
    if area:
        n["rect"] = area
        if color in COLOURS:
            n["color"] = color
    _save(project, load(project) + [n])
    return n


def delete(project, note_id: str) -> bool:
    before = load(project)
    after = [n for n in before if n["id"] != note_id]
    _save(project, after)
    return len(after) < len(before)


def _where(notes: list[dict], pages: list, labels: list) -> list[tuple[int, str, dict]]:
    """(position, printed page or position, note) in book order; notes of pages that are gone are left out."""
    pos = {p.key: i for i, p in enumerate(pages)}
    out = []
    for n in notes:
        i = pos.get(n["key"])
        if i is not None:
            lab = labels[i][0] if i < len(labels) and labels[i] and labels[i][0] else str(i + 1)
            out.append((i + 1, lab, n))
    return sorted(out, key=lambda t: (t[0], t[2]["time"]))


def markdown(meta: dict, notes: list[dict], pages: list, labels: list) -> str:
    """All notes as Markdown in book order, each with its quote and a page citation."""
    rows = _where(notes, pages, labels)
    lines = [f"# Notes - {meta.get('title') or 'book'}", ""]
    for i, lab, n in rows:
        ref = cite.citation(meta, lab).rstrip(".") if meta.get("title") else f"p. {lab}"
        if n["quote"]:
            lines += [f"> {n['quote']}", ""]
        lines += [f"**p. {lab}** (scan page {i}) - {n['text'] or 'marked area'}", "", f"*{ref}*", ""]
    return "\n".join(lines).rstrip() + "\n"


def anki_csv(meta: dict, notes: list[dict], pages: list, labels: list) -> str:
    """Front: the quote (or the note), back: the note and the source; tab separated, one card per note (Anki import)."""
    out = io.StringIO()
    w = csv.writer(out, delimiter="\t", lineterminator="\n")
    for i, lab, n in _where(notes, pages, labels):
        if not (n["text"] or n["quote"]):
            continue                                     # a bare marking has nothing to learn from
        src = cite.citation(meta, lab) if meta.get("title") else f"p. {lab}"
        w.writerow([n["quote"] or n["text"], (n["text"] if n["quote"] else "") + ("<br>" if n["quote"] else "") + src])
    return out.getvalue()


def annotate(pdf, notes: list[dict], keys: list[str]) -> int:
    """Write the notes into `pdf`, whose pages belong to the page keys in `keys`; returns the number of annotations.

    A marked area becomes a highlight, any other note a small sticky note in the upper right corner. The quote and
    the text are the comment of the annotation.
    """
    from pikepdf import Array, Dictionary, Name, String
    page_of = {k: i for i, k in enumerate(keys)}
    done, stacked = 0, {}
    for n in notes:
        i = page_of.get(n["key"])
        if i is None or i >= len(pdf.pages):
            continue
        page = pdf.pages[i]
        left, bottom, right, top = (float(v) for v in page.mediabox)
        width, height = right - left, top - bottom
        body = "\n\n".join(x for x in (f"\u201c{n['quote']}\u201d" if n["quote"] else "", n["text"]) if x)
        common = {"Type": Name.Annot, "Contents": String(body), "F": 4, "C": Array(COLOURS.get(n.get("color"), COLOURS["yellow"]))}
        if n.get("rect"):
            x0, y0, x1, y1 = n["rect"]
            x0, x1 = left + x0 * width, left + x1 * width
            y0, y1 = top - y0 * height, top - y1 * height                  # PDF counts from the bottom
            annot = Dictionary(Subtype=Name.Highlight, Rect=Array([x0, y1, x1, y0]), QuadPoints=Array([x0, y0, x1, y0, x0, y1, x1, y1]), **common)
        else:
            k = stacked[i] = stacked.get(i, -1) + 1
            y = top - 24 - 22 * k
            annot = Dictionary(Subtype=Name.Text, Rect=Array([right - 24, y, right - 4, y + 20]), Name=Name.Comment, **common)
        if "/Annots" not in page.obj:
            page.obj.Annots = pdf.make_indirect(Array())
        page.obj.Annots.append(pdf.make_indirect(annot))
        done += 1
    return done
