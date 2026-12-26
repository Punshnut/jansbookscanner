"""References inside the text of a book ("see page 47", "p. 12 f.", "Figure 3.2", "Chapter 4"): found, sorted by how sure they are, and
rewritten when the pages of the book are set anew (the reflowed PDF), so that what pointed at a page points at the new place again.

A reference to another work ("Meier 2011, p. 45") is none of ours and is left alone. Three states: `sure` (done by itself), `ask` (nearly sure:
the reader is asked) and `skip`. Nothing here sets pages; it only maps numbers: old printed page -> new page, figure and chapter numbers ->
their new pages."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

PAGE_WORDS = r"(?:Seiten?|S\.|Bl\.|pages?|pp?\.|páginas?|págs?\.|p[áa]g\.|lch\.|leathanach|l\.)"
THING_WORDS = {"figure": r"(?:Abbildung(?:en)?|Abb\.|Figure|Fig\.|Figura|Fig\.|Bild)", "table": r"(?:Tabelle|Tab\.|Table|Tabla)", "chapter": r"(?:Kapitel|Kap\.|Chapter|Cap[ií]tulo)",
               "section": r"(?:Abschnitt|Abschn\.|Section|Sect\.|Secci[óo]n|§)"}
NUM = r"\d{1,4}"
PAGE_REF = re.compile(rf"(?P<word>{PAGE_WORDS})\s*(?P<a>{NUM})(?:\s*(?P<mark>f{{1,2}}\.|ff\.)|\s*[-\u2013]\s*(?P<b>{NUM}))?", re.I)
THING_REF = {k: re.compile(rf"(?P<word>{w})\s*(?P<a>\d{{1,2}}(?:\.\d{{1,2}}){{0,3}})", re.I) for k, w in THING_WORDS.items()}
CITE_BEFORE = re.compile(r"(?:\b[A-ZÄÖÜ][\w\-äöüß]+(?:\s+(?:et al\.|u\.\s?a\.|&|und|and)\s*[A-ZÄÖÜ]?[\w\-äöüß]*)?,?\s*(?:\(?\d{4}[a-z]?\)?)?[,;:]?\s*)$")
SEE_BEFORE = re.compile(r"(?:siehe(?: auch)?|vgl\.|s\.\s?a\.|cf\.|see(?: also)?|véase|ver|cp\.)\s*$", re.I)


@dataclass
class Ref:
    start: int
    end: int
    kind: str                 # page | figure | table | chapter | section
    word: str
    number: str               # the number as written ("47", "3.2")
    last: str | None = None   # the end of a range ("47-49")
    mark: str | None = None   # "f." / "ff."
    state: str = "ask"        # sure | ask | skip
    why: str = ""


@dataclass
class Mapping:
    """What the new setting knows: printed page label -> new page number, and figure/table/chapter/section numbers -> new page number."""
    pages: dict[str, int] = field(default_factory=dict)
    things: dict[str, dict[str, int]] = field(default_factory=dict)

    def page(self, label: str) -> int | None:
        return self.pages.get(str(label))

    def thing(self, kind: str, number: str) -> int | None:
        return (self.things.get(kind) or {}).get(number)


def find(text: str, known_pages: set[str] | None = None, lo: int | None = None, hi: int | None = None) -> list[Ref]:
    """The references in a paragraph. known_pages: the printed page labels of the book; lo/hi: the numeric range of those labels, to tell a page
    from a year or a measure."""
    out: list[Ref] = []
    for m in PAGE_REF.finditer(text):
        a = m.group("a")
        r = Ref(m.start(), m.end(), "page", m.group("word"), a, m.group("b"), (m.group("mark") or None))
        before = text[max(0, m.start() - 48):m.start()]
        inside = known_pages is None or a in known_pages
        in_range = lo is None or hi is None or lo <= int(a) <= hi
        if CITE_BEFORE.search(before.rstrip(" ,;(")) and not SEE_BEFORE.search(before) and re.search(r"\d{4}[a-z]?\)?[,;:]?\s*$|et al\.,?\s*$", before):
            r.state, r.why = "skip", "a citation of another work"
        elif not in_range or not inside:
            r.state, r.why = ("skip" if not in_range else "ask"), "the page is not in this book" if not in_range else "no page with this number was read"
        elif SEE_BEFORE.search(before):
            r.state, r.why = "sure", "introduced by 'see'"
        elif r.word.lower().startswith(("seite", "page", "pág", "pag", "leathanach")):
            r.state, r.why = "sure", "the word page and a page of the book"
        else:
            r.state, r.why = "ask", "an abbreviation without 'see'"
        out.append(r)
    for kind, rx in THING_REF.items():
        for m in rx.finditer(text):
            if any(o.start <= m.start() < o.end for o in out):
                continue
            out.append(Ref(m.start(), m.end(), kind, m.group("word"), m.group("a"), state="ask", why="a number of a figure, table, chapter or section"))
    return sorted(out, key=lambda r: r.start)


def resolve(ref: Ref, mapping: Mapping, known_things: dict[str, set[str]] | None = None) -> tuple[str | None, str]:
    """The text of the reference as it reads on the new pages, and the state it ends in: ("Seite 52", "sure") or (None, "skip")."""
    if ref.state == "skip":
        return None, "skip"
    if ref.kind == "page":
        new = mapping.page(ref.number)
        if new is None:
            return None, "ask"
        text = f"{ref.word} {new}"
        if ref.last:
            hi = mapping.page(ref.last)
            if hi is None:
                return None, "ask"
            text += f"\u2013{hi}" if hi != new else ""
        elif ref.mark:
            text += ref.mark
        return text, ref.state
    new = mapping.thing(ref.kind, ref.number)
    if new is None:
        return None, "skip"
    known = (known_things or {}).get(ref.kind)
    sure = known is not None and ref.number in known
    return f"{ref.word} {ref.number}", ("sure" if sure else "ask")


def rewrite(text: str, mapping: Mapping, known_pages: set[str] | None = None, lo: int | None = None, hi: int | None = None,
            known_things: dict[str, set[str]] | None = None) -> tuple[str, list[dict], list[tuple[int, int, int | None]]]:
    """(new text, changes, links). changes: [{old, new, kind, state, why}] for the report and the questions; links: [(start, end, new page)] in the NEW
    text, for clickable references. Only `sure` ones are written; `ask` ones are listed (and linked, the number stays) until somebody says yes."""
    refs = find(text, known_pages, lo, hi)
    out, links, changes, pos = [], [], [], 0
    shift = 0
    for r in refs:
        new, state = resolve(r, mapping, known_things)
        old = text[r.start:r.end]
        out.append(text[pos:r.start])
        pos = r.end
        target = mapping.page(r.number) if r.kind == "page" else mapping.thing(r.kind, r.number)
        if new is not None and state == "sure":
            out.append(new)
            start = r.start + shift
            links.append((start, start + len(new), target))
            shift += len(new) - len(old)
            changes.append({"old": old, "new": new, "kind": r.kind, "state": "done", "why": r.why})
        else:
            out.append(old)
            if target is not None:
                links.append((r.start + shift, r.start + shift + len(old), target))
            changes.append({"old": old, "new": new, "kind": r.kind, "state": state if r.state != "skip" else "skip", "why": r.why})
    out.append(text[pos:])
    return "".join(out), changes, links


INDEX_NUM = re.compile(r"(?<![\w.\-/(])(?P<a>\d{1,4})(?:\s*(?P<dash>[-\u2013])\s*(?P<b>\d{1,4}))?(?:\s*(?P<mark>ff?\.))?(?!\w)")


def rewrite_index(text: str, mapping: Mapping, known_pages: set[str] | None = None, lo: int | None = None, hi: int | None = None) -> tuple[str, list[dict], list[tuple[int, int, int | None]]]:
    """An entry of an index or register ("Walchner, Kasimir 245, 292"): every page number of the book is set to the NEW page it falls on, a run of
    numbers that now land on one page becomes one number, a range is kept as a range. Same result as `rewrite`. A number that is no page of this
    book (a year, a measure) or that no page was read for stays as it is."""
    res, links, changes, pos, last = "", [], [], 0, None
    for m in INDEX_NUM.finditer(text):
        sep, a = text[pos:m.start()], m.group("a")
        pos = m.end()
        if (known_pages is not None and a not in known_pages) or (lo is not None and hi is not None and not lo <= int(a) <= hi):
            res += sep + m.group(0)
            last = None
            continue
        new_a = mapping.page(a)
        new_b = mapping.page(m.group("b")) if m.group("b") else None
        if new_a is None or (m.group("b") and new_b is None):
            res += sep + m.group(0)
            changes.append({"old": m.group(0), "new": None, "kind": "index", "state": "ask", "why": "no page with this number was read"})
            last = None
            continue
        token = str(new_a) + (f"\u2013{new_b}" if new_b is not None and new_b != new_a else "") + (m.group("mark") if m.group("mark") and new_b is None else "")
        if any(c.isalpha() for c in sep):
            last = None                                                  # a new entry starts
        if last == token and sep.strip(" ,;") == "":
            changes.append({"old": m.group(0), "new": "", "kind": "index", "state": "done", "why": "now on the same page as the number before"})
            continue
        res += sep
        links.append((len(res), len(res) + len(token), new_a))
        res += token
        last = token
        changes.append({"old": m.group(0), "new": token, "kind": "index", "state": "done", "why": "index entry"})
    return res + text[pos:], changes, links
