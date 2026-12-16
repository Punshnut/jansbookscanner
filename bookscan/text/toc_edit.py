"""The table of contents as the person at the scanner wants it: kept in <project>/toc_edits.json and put in place of what
was recognised at every export. One line per entry: "title | printed page", two spaces in front for each level down."""
from __future__ import annotations

import json
from pathlib import Path

from .toc import Entry, TocResult

FILE = "toc_edits.json"
MAX_ENTRIES = 2000


def parse(text: str) -> list[dict]:
    out = []
    for line in text.splitlines():
        if not line.strip():
            continue
        level = (len(line) - len(line.lstrip(" "))) // 2
        title, _, number = line.strip().rpartition("|") if "|" in line else (line.strip(), "", "")
        out.append({"title": title.strip() or line.strip(), "number": number.strip(), "level": min(level, 6)})
    if len(out) > MAX_ENTRIES:
        raise ValueError("Too many entries")
    return out


def load(root: Path) -> list[dict] | None:
    f = Path(root) / FILE
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None


def save(root: Path, entries: list[dict] | None):
    """None takes the changes back: the recognised list counts again."""
    f = Path(root) / FILE
    if entries is None:
        f.unlink(missing_ok=True)
    else:
        f.write_text(json.dumps(entries, ensure_ascii=False, indent=1), encoding="utf-8")


def apply(toc: TocResult, edits: list[dict]):
    """Replaces the entries; where a line is a recognised one, its place on the contents page (for the link) is kept."""
    known = {e.title: e for e in toc.entries}
    by_number: dict[str, Entry] = {e.number: e for e in toc.entries if e.number}
    new = []
    for item in edits:
        old = known.get(item["title"]) or by_number.get(item["number"])
        new.append(Entry(item["title"], item["number"], item["level"], old.page_index if old else (toc.pages[0] if toc.pages else 0),
                         old.bbox if old else (0, 0, 0, 0)))
    toc.entries = new
