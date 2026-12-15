"""Notes on pages (and quotes from them): kept in notes.json in the project, written out as Markdown with page references
(for Obsidian and the like) and as a card file for Anki. A note belongs to the page, not to its number: moving pages keeps it."""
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


def load(project) -> list[dict]:
    f = _file(project)
    try:
        d = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else []
    except (OSError, ValueError):
        d = []
    return [n for n in d if isinstance(n, dict) and n.get("key") and n.get("text")]


def _save(project, notes: list[dict]) -> None:
    f = _file(project)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(notes, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)


def add(project, key: str, text: str, quote: str = "") -> dict:
    text, quote = text.strip(), quote.strip()
    if not text or len(text) > 5000 or len(quote) > 2000:
        raise ValueError("A note needs text (up to 5000 characters); a quote up to 2000")
    n = {"id": uuid.uuid4().hex[:8], "key": key, "text": text, "quote": quote, "time": time.strftime("%Y-%m-%d %H:%M")}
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
    rows = _where(notes, pages, labels)
    lines = [f"# Notes - {meta.get('title') or 'book'}", ""]
    for i, lab, n in rows:
        ref = cite.citation(meta, lab).rstrip(".") if meta.get("title") else f"p. {lab}"
        if n["quote"]:
            lines += [f"> {n['quote']}", ""]
        lines += [f"**p. {lab}** (scan page {i}) - {n['text']}", "", f"*{ref}*", ""]
    return "\n".join(lines).rstrip() + "\n"


def anki_csv(meta: dict, notes: list[dict], pages: list, labels: list) -> str:
    """Front: the quote (or the note), back: the note and the source; tab separated, one card per note (Anki import)."""
    out = io.StringIO()
    w = csv.writer(out, delimiter="\t", lineterminator="\n")
    for i, lab, n in _where(notes, pages, labels):
        src = cite.citation(meta, lab) if meta.get("title") else f"p. {lab}"
        w.writerow([n["quote"] or n["text"], (n["text"] if n["quote"] else "") + ("<br>" if n["quote"] else "") + src])
    return out.getvalue()
