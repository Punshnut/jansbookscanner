"""More from the full-text Markdown: a front matter with the details of the book, one file per chapter, and a file of text chunks (one JSON
line per paragraph with its chapter, section and printed page) for search, notes and language models. All three are made from the finished
Markdown, so they always agree with it."""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from ..core import persons as PE
from ..core.config import META_KEYS

PAGE = re.compile(r"^<!--\s*Page\s+(.*?)\s*-->$")
HEAD = re.compile(r"^(#{2,6})\s+(.+)$")
ANCHOR = re.compile(r'^<a id="([\w-]+)"></a>$')


def front_matter(meta: dict, n_pages: int, version: str = "") -> str:
    """YAML front matter that Obsidian, Pandoc, static site generators and most editors understand."""
    rows = {k: meta.get(k) for k in META_KEYS if meta.get(k) and k not in ("status", "details")}
    for role in PE.ROLES:                                      # several people are a list, as Pandoc and Obsidian expect it
        if len(PE.of(meta, role)) > 1:
            rows[role] = PE.of(meta, role)
    rows["pages"] = n_pages
    rows["source"] = "jansbookscanner" + (f" {version}" if version else "")
    rows["made_with"] = "free open-source book scanner (AGPL-3.0), works offline; search: jansbookscanner"
    rows["created"] = datetime.now().strftime("%Y-%m-%d")
    return "---\n" + "\n".join(f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in rows.items()) + "\n---\n\n"


def _blocks(md: str):
    """(kind, text, page label, anchor, number of the page marker) for every block of the Markdown below the contents: heading level as kind "h2".."h6", "body", "note"."""
    page, anchor, skip, count = None, None, False, 0
    buf: list[str] = []

    def flush():
        nonlocal buf
        text = "\n".join(buf).strip()
        buf = []
        if not text or skip:
            return None
        return ("note" if text.startswith(">") else "body", text, page, None, count)

    for line in md.split("\n"):
        s = line.strip()
        m = PAGE.match(s)
        if m:
            b = flush()
            if b:
                yield b
            page = m.group(1)
            count += 1
            skip = False
            continue
        if s.startswith("<!--"):
            continue
        a = ANCHOR.match(s)
        if a:
            b = flush()
            if b:
                yield b
            anchor = a.group(1)
            continue
        h = HEAD.match(s)
        if h:
            b = flush()
            if b:
                yield b
            if page is None:                                   # before the first page: the title block and the contents
                skip = True
                continue
            yield (f"h{len(h.group(1))}", h.group(2).strip(), page, anchor, count)
            anchor = None
            continue
        if page is None:
            continue
        if not s:
            b = flush()
            if b:
                yield b
        else:
            buf.append(line.rstrip())
    b = flush()
    if b:
        yield b


def chunks(md: str, title: str, keys: list[str] | None = None) -> list[dict]:
    """One entry per paragraph: the book, the path of headings above it (chapter, section ...), the printed page, the text.
    With `keys` (the page keys in the order of the text) every entry also names its page of the book ("key", e.g. s000012_L, and "pos"), to jump back to the picture."""
    path: dict[int, str] = {}
    out = []
    for kind, text, page, anchor, nth in _blocks(md):
        if kind.startswith("h"):
            level = int(kind[1])
            path = {k: v for k, v in path.items() if k < level}
            path[level] = text
            continue
        out.append({"book": title, "chapter": path.get(2, ""), "section": " > ".join(v for k, v in sorted(path.items()) if k > 2), "page": page, "kind": kind, "text": text,
                    **({"key": keys[nth - 1], "pos": nth} if keys and 0 < nth <= len(keys) else {})})
    for i, c in enumerate(out, 1):
        c["n"] = i
    return out


def write_chunks(md: str, title: str, path: Path, keys: list[str] | None = None) -> int:
    rows = chunks(md, title, keys)
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + ("\n" if rows else ""), encoding="utf-8")
    return len(rows)


def split_chapters(md: str, folder: Path, title: str) -> list[Path]:
    """One Markdown file per chapter (heading level 2): `01_Title.md`, with the page markers of the book. What stands before the first chapter
    (title, front matter, contents) is `00_front.md`."""
    parts: list[tuple[str, list[str]]] = [("front", [])]
    for line in md.split("\n"):
        h = HEAD.match(line)
        if h and len(h.group(1)) == 2 and not in_front_title(line):
            anchor = parts[-1][1].pop() if parts[-1][1] and ANCHOR.match(parts[-1][1][-1].strip()) else None      # its anchor belongs to it
            parts.append((h.group(2).strip(), [anchor] if anchor else []))
        parts[-1][1].append(line)
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.md"):
        old.unlink()
    written = []
    for i, (name, body) in enumerate(parts):
        text = "\n".join(body).strip()
        if not text:
            continue
        safe = re.sub(r"[^\w\-]+", "_", name, flags=re.UNICODE).strip("_")[:60] or "part"
        f = folder / f"{i:02d}_{safe}.md"
        f.write_text((f"# {title}\n\n" if i else "") + text + "\n", encoding="utf-8")
        written.append(f)
    return written


def in_front_title(line: str) -> bool:
    """The contents heading ("## Contents" and its translations) is not a chapter."""
    from ..text.ocr import CONTENTS
    return line[3:].strip() in CONTENTS.values()
