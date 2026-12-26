"""Corrections you make by hand to the recognised text (words of a page) and the list of names the automatic correction must leave alone.
Kept in corrections.json in the project folder (not in the cache), so that they survive recomputing and a new text recognition run:
a correction only applies while the word at that place is still the one you corrected."""
from __future__ import annotations

import json
from pathlib import Path


def _file(project) -> Path:
    return Path(project.root) / "corrections.json"


def load(project) -> dict:
    """The stored corrections; a missing or broken file yields the empty structure."""
    f = _file(project)
    try:
        d = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    except (OSError, ValueError):
        d = {}
    d.setdefault("pages", {})
    d.setdefault("names", [])
    return d


def save(project, d: dict) -> None:
    f = _file(project)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)


def set_word(project, key: str, index: int, original: str, text: str, name: bool = False) -> None:
    """Records that word `index` of page `key`, which the recognition read as `original`, is `text`. Same text again removes it."""
    d = load(project)
    page = d["pages"].setdefault(key, {})
    if text == original:
        page.pop(str(index), None)
    else:
        page[str(index)] = [original, text]
    if not page:
        d["pages"].pop(key, None)
    if name and text.isalpha() and text not in d["names"]:
        d["names"].append(text)
    save(project, d)


def set_many(project, key: str, items: list[tuple[int, str, str]]) -> None:
    """Several words of one page at once: items are (index, original, text)."""
    d = load(project)
    page = d["pages"].setdefault(key, {})
    for index, original, text in items:
        if text == original:
            page.pop(str(index), None)
        else:
            page[str(index)] = [original, text]
    if not page:
        d["pages"].pop(key, None)
    save(project, d)


def replace_in_book(project, find: str, replace: str, whole: bool, apply: bool, pages_words) -> dict:
    """Search and replace over the words of the whole book. `pages_words` yields (pos, key, [(index, original, current text), ...]).
    A whole word must equal `find`; otherwise `find` may be a part of a word. Returns {n, pages, samples}; with apply the corrections are stored."""
    d = load(project)
    n, hit_pages, samples = 0, 0, []
    for pos, key, words in pages_words:
        items = []
        for index, original, current in words:
            if (current == find) if whole else (find in current):
                new = replace if whole else current.replace(find, replace)
                if new != current:
                    items.append((index, original, new))
                    if len(samples) < 8:
                        samples.append({"pos": pos, "was": current, "now": new})
        if not items:
            continue
        n += len(items); hit_pages += 1
        if apply:
            page = d["pages"].setdefault(key, {})
            for index, original, text in items:
                if text == original:
                    page.pop(str(index), None)
                else:
                    page[str(index)] = [original, text]
            if not page:
                d["pages"].pop(key, None)
    if apply and n:
        save(project, d)
    return {"n": n, "pages": hit_pages, "samples": samples}


def count(project) -> int:
    return sum(len(v) for v in load(project)["pages"].values())
