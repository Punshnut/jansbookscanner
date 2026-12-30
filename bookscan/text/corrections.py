"""Corrections you make by hand to the recognised text (words of a page) and the list of names the automatic correction must leave alone.
Kept in corrections.json in the project folder (not in the cache), so that they survive recomputing and a new text recognition run:
a correction belongs to the word it was made for, found again by the word itself and the words around it. Its number on the page is only where the search
begins: after blacking out or a new reading there may be a word more or less before it."""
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


AROUND = 2                # words on each side that are kept with a correction


def _around(words: list[str], i: int) -> list[str]:
    """The words before and after word `i`; "" beyond the page."""
    return [words[k] if 0 <= k < len(words) else "" for k in (*range(i - AROUND, i), *range(i + 1, i + AROUND + 1))]


def placed(fixes: dict, words: list[str]) -> dict[int, list]:
    """Which word of the page every correction belongs to now: {index: correction}. `words` as the recognition read them. A correction whose word is not there is
    left out, it waits. One without the words around it (made before they were kept) goes to another number only close by and where the word stands once on the page."""
    where: dict[str, list[int]] = {}
    for i, w in enumerate(words):
        where.setdefault(w, []).append(i)
    found = []
    for at, fix in fixes.items():
        if not isinstance(fix, list) or len(fix) < 2:
            continue
        at, spots, near = int(at), where.get(fix[0], []), fix[2] if len(fix) > 2 else None
        if near is None:
            i = at if at in spots else spots[0] if len(spots) == 1 and abs(spots[0] - at) <= 12 else None
            if i is not None:
                found.append((0 if i == at else 1, abs(i - at), i, fix))
            continue
        for i in spots:
            off = sum(a != b for a, b in zip(near, _around(words, i)))
            if off <= AROUND or i == at:                      # half of what stood around it is still there; else it is another word that reads the same
                found.append((off, abs(i - at), i, fix))
    out, used = {}, set()
    for _, _, i, fix in sorted(found, key=lambda x: x[:3]):          # the best match first; each word and each correction once
        if i not in out and id(fix) not in used:
            out[i] = fix
            used.add(id(fix))
    return out


def _numbered(page: dict, words: list[str]) -> dict:
    """The corrections of a page under the numbers their words have now; those that wait get one beyond the page, where no
    new correction takes their place (one without the words around it keeps its own: it has nothing else to be found by)."""
    now = placed(page, words)
    out, here = {str(i): f for i, f in now.items()}, {id(f) for f in now.values()}
    for at, fix in page.items():
        if id(fix) not in here:
            n = int(at) if len(fix) < 3 else max(int(at), len(words))
            while str(n) in out:
                n = max(n + 1, len(words))
            out[str(n)] = fix
    return out


def _put(page: dict, index: int, original: str, text: str, words: list[str] | None) -> None:
    if text == original:
        page.pop(str(index), None)
    else:
        page[str(index)] = [original, text] + ([_around(words, index)] if words else [])


def _page(d: dict, key: str, words: list[str] | None) -> dict:
    page = d["pages"].setdefault(key, {})
    if words and page:
        d["pages"][key] = page = _numbered(page, words)
    return page


def set_word(project, key: str, index: int, original: str, text: str, name: bool = False, words: list[str] | None = None) -> None:
    """Records that word `index` of page `key`, which the recognition read as `original`, is `text`. Same text again removes it. words: all words of the page as read."""
    d = load(project)
    page = _page(d, key, words)
    _put(page, index, original, text, words)
    if not page:
        d["pages"].pop(key, None)
    if name and text.isalpha() and text not in d["names"]:
        d["names"].append(text)
    save(project, d)


def set_many(project, key: str, items: list[tuple[int, str, str]], words: list[str] | None = None) -> None:
    """Several words of one page at once: items are (index, original, text)."""
    d = load(project)
    page = _page(d, key, words)
    for index, original, text in items:
        _put(page, index, original, text, words)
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
            read = [w[1] for w in words]
            page = _page(d, key, read)
            for index, original, text in items:
                _put(page, index, original, text, read)
            if not page:
                d["pages"].pop(key, None)
    if apply and n:
        save(project, d)
    return {"n": n, "pages": hit_pages, "samples": samples}


def count(project) -> int:
    return sum(len(v) for v in load(project)["pages"].values())
