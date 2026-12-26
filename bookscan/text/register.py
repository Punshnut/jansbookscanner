"""Lists at the back (and front) of a book that point to pages, made interactive: indexes and registers (every single page number
in a line is its own link), lists of figures, tables and abbreviations, the bibliography (short references in the text such as
"Meier 2011" become links to the entry, the entry links back to the first page that cites it) and timelines.
Everything is read from the recognised text; a heading ("Register", "Literaturverzeichnis", "Zeittafel" ...) starts a section.
Nothing is changed on the page picture: links are invisible rectangles, bookmarks are added in the PDF."""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field

from .toc import rows

def _load_headings() -> dict[str, set[str]]:
    """kind -> all heading words of all languages (bookscan/text/headings.json)."""
    import json
    from pathlib import Path
    d = json.loads((Path(__file__).with_name("headings.json")).read_text(encoding="utf-8"))
    out: dict[str, set[str]] = {k: set() for k in ("index", "bibliography", "figures", "abbrev", "timeline", "glossary")}
    for lang, kinds in d.items():
        if lang.startswith("_"):
            continue
        for kind, words in kinds.items():
            out[kind] |= {w.lower() for w in words}
    return out


def unverified_language(code: str) -> bool:
    """True when the heading words of a book's language (a two-letter code or a name like 'de-AT') are in headings.json but were not checked against real books yet."""
    import json
    from pathlib import Path
    d = json.loads((Path(__file__).with_name("headings.json")).read_text(encoding="utf-8"))
    c = (code or "").lower().split("-")[0][:2]
    return bool(c) and c in d and c not in d.get("_verified", [])


HEADINGS = _load_headings()
TITLES = {"index": "Register", "bibliography": "Literatur", "figures": "Abbildungen", "abbrev": "Abkürzungen", "timeline": "Zeittafel", "glossary": "Glossar"}
LONG_KINDS = {"index", "bibliography"}                 # run on until another section starts
MAX_SHORT = 12                                         # other lists: at most this many pages
REF = re.compile(r"^(\d{1,4})[a-f]?(?:[-–—](\d{1,4}))?[.,;]?$")
REF_SUFFIX = {"f", "f.", "ff", "ff.", "f.,", "ff.,", "f,", "ff,", "u.", "ff;", "sq", "sq.", "sqq", "sqq.", "ss", "ss.", "et", "e", "y", "en", "och", "og"}
YEAR = re.compile(r"(?<!\d)(1[0-9]{3}|20[0-9]{2})(?!\d)")
DATE_LINE = re.compile(r"^(?:(?:um|ca\.?|circa|vor|nach|c\.)\s+)?(\d{3,4})(?:\s*[-–/]\s*\d{2,4})?(?=\W|$)|^\d{1,2}\.\s*(?:\d{1,2}\.|[A-ZÄÖÜ][a-zäöü]+)\s*\d{3,4}")


@dataclass
class Section:
    kind: str
    start: int
    end: int                                           # last page index (inclusive)
    heading: str = ""


@dataclass
class Link:
    page: int                                          # page the link sits on
    bbox: tuple                                        # hOCR pixels
    target: int                                        # book index of the destination page
    kind: str = "ref"                                  # ref | cite | back | year
    top: tuple | None = None                           # (page, bbox) to land at, if more exact than the page start


@dataclass
class Plan:
    sections: list[Section] = field(default_factory=list)
    links: list[Link] = field(default_factory=list)
    entries: list[dict] = field(default_factory=list)  # bibliography entries
    timeline: list[dict] = field(default_factory=list)

    def counts(self) -> dict:
        c = {k: sum(1 for s in self.sections if s.kind == k) for k in HEADINGS}
        c["links"] = len(self.links)
        return c


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s-]", " ", t.lower())).strip()


def heading_kind(h) -> tuple[str, str] | None:
    """(kind, heading text) if one of the first rows of the page is a section heading."""
    rs = rows(h)[:4]
    for r in rs:
        text = " ".join(w[0] for w in r["words"])
        n = _norm(text)
        if not n or len(n.split()) > 6:
            continue
        for kind, names in HEADINGS.items():
            if n in names or (len(n.split()) >= 2 and any(n == f"{p} {nm}" for nm in names for p in ("anhang", "appendix"))):
                return kind, text.strip()
    return None


def detect_sections(hocrs: list, ptypes: list[str] | None = None) -> list[Section]:
    """Find the list sections (index, bibliography, figures ...) by their headings and estimate where each one ends."""
    found: list[tuple[int, str, str]] = []
    for i, h in enumerate(hocrs):
        if h is None:
            continue
        k = heading_kind(h)
        if k and not (found and found[-1][1] == k[0] and i == found[-1][0] + 1):
            found.append((i, *k))
    out = []
    for n, (i, kind, head) in enumerate(found):
        nxt = found[n + 1][0] if n + 1 < len(found) else len(hocrs)
        end = nxt - 1 if kind in LONG_KINDS else min(nxt - 1, i + MAX_SHORT - 1)
        if ptypes:                                              # a chapter opener inside a long section ends it
            for j in range(i + 1, end + 1):
                if j < len(ptypes) and ptypes[j] == "chapter":
                    end = j - 1
                    break
        out.append(Section(kind, i, max(i, end), head))
    return out


# ---------------------------------------------------------------- references at the end of a line
def _tail_refs(words: list[tuple]) -> tuple[int, list[tuple]]:
    """Index where the trailing page references of a row start, and the reference words: [(number, word)]. (len(words), []) if none."""
    k = len(words)
    refs: list[tuple] = []
    while k > 0:
        t = words[k - 1][0].strip()
        m = REF.match(t)
        if m:
            refs.insert(0, (int(m.group(1)), words[k - 1]))
        elif t.lower() in REF_SUFFIX or t in ("-", "–", "—", "und", "u.", "&"):
            pass                                                # "12 f." / "12 und 14" belong to the references
        else:
            break
        k -= 1
    while k < len(words) and not REF.match(words[k][0].strip()):    # do not start the reference run with a bare suffix
        k += 1
    return k, [r for r in refs if r[1] in words[k:]]


def _resolve(labels: list) -> tuple[dict, list]:
    by = {}
    for i, lab in enumerate(labels):
        if lab and str(lab).isdigit():
            by.setdefault(int(lab), i)
    return by, sorted(by.items())


def _target(n: int, by: dict, anchors: list, skip: set[int]) -> int | None:
    i = by.get(n)
    if i is not None and i not in skip:
        return i
    if anchors:
        lab, idx = min(anchors, key=lambda t: abs(t[0] - n))
        if abs(n - lab) <= 4 and (idx + n - lab) not in skip and idx + n - lab >= 0:
            return idx + n - lab
    return None


def ref_links(hocrs: list, sec: Section, labels: list, nbook: int) -> list[Link]:
    """Link the page numbers at the end of index lines to the scanned pages that carry those printed numbers."""
    by, anchors = _resolve(labels)
    skip = set(range(sec.start, sec.end + 1))
    links = []
    for pi in range(sec.start, sec.end + 1):
        h = hocrs[pi] if pi < len(hocrs) else None
        if h is None:
            continue
        for r in rows(h):
            ws = r["words"]
            k, refs = _tail_refs(ws)
            if not refs:
                continue
            for n, w in refs:
                t = _target(n, by, anchors, skip)
                if t is not None and t < nbook:
                    links.append(Link(pi, (w[1], w[2], w[3], w[4]), t, "ref"))
    return links


# ---------------------------------------------------------------- bibliography
def bib_entries(hocrs: list, sec: Section) -> list[dict]:
    """Entries of the bibliography: {text, surname, year, page, bbox (first row)}."""
    entries: list[dict] = []
    cur = None
    for pi in range(sec.start, sec.end + 1):
        h = hocrs[pi] if pi < len(hocrs) else None
        if h is None:
            continue
        rs = [r for r in rows(h) if r["bbox"][1] > 0]
        if pi == sec.start:
            rs = rs[1:]                                         # the heading
        if not rs:
            continue
        left = sorted(r["bbox"][0] for r in rs)[len(rs) // 5]
        _, _, pw, _ = h.page
        for r in rs:
            text = " ".join(w[0] for w in r["words"])
            if re.fullmatch(r"\d{1,4}|[ivxlc]+", text.strip().lower()):
                continue                                        # a page number
            flush = r["bbox"][0] <= left + 0.012 * pw
            starts = flush and r["words"][0][0][:1].isupper() and (cur is None or len(cur["text"]) > 25)
            if starts or cur is None:
                cur = {"text": text, "page": pi, "bbox": r["bbox"]}
                entries.append(cur)
            else:
                cur["text"] += " " + text
    for e in entries:                                           # every entry is kept; those with a surname and a year can be cited
        m = re.match(r"^([A-ZÄÖÜ][\w'\-À-ſ]{2,})", e["text"])
        y = YEAR.search(e["text"])
        e["surname"], e["year"] = (m.group(1).strip("-'"), y.group(1)) if (m and y) else (None, None)
    return entries


def _clean(w: str) -> str:
    return re.sub(r"^\W+|\W+$", "", w)


def cite_links(hocrs: list, entries: list[dict], sections: list[Section]) -> tuple[list[Link], dict]:
    """Short references (surname followed within four words by the year) -> link to the bibliography entry; returns the links and
    entry index -> sorted citing pages."""
    inside = {i for s in sections for i in range(s.start, s.end + 1)}
    by_name: dict[str, list[int]] = {}
    for k, e in enumerate(entries):
        if e.get("surname"):
            by_name.setdefault(e["surname"], []).append(k)
    links, cited = [], {}
    for pi, h in enumerate(hocrs):
        if h is None or pi in inside:
            continue
        ws = [(w[0], w[2], w[3], w[4], w[5]) for w in h.words]
        for i, w in enumerate(ws):
            c = _clean(w[0])
            ks = by_name.get(c)
            if not ks:
                continue
            for j in range(i + 1, min(i + 5, len(ws))):
                yv = YEAR.search(_clean(ws[j][0]))
                if yv:
                    hit = next((k for k in ks if entries[k]["year"] == yv.group(1)), None)
                    if hit is not None:
                        x0, y0, x1, y1 = w[1], min(w[2], ws[j][2]), ws[j][3], max(w[4], ws[j][4])
                        e = entries[hit]
                        links.append(Link(pi, (x0, y0, x1, y1), e["page"], "cite", (e["page"], e["bbox"])))
                        cited.setdefault(hit, set()).add(pi)
                    break
    return links, {k: sorted(v) for k, v in cited.items()}


# ---------------------------------------------------------------- timeline
def timeline_entries(hocrs: list, sec: Section) -> list[dict]:
    """Parse a timeline into {date, text, year, page, bbox}; lines without a date continue the previous entry."""
    out, cur = [], None
    for pi in range(sec.start, sec.end + 1):
        h = hocrs[pi] if pi < len(hocrs) else None
        if h is None:
            continue
        rs = rows(h)
        if pi == sec.start:
            rs = rs[1:]
        for r in rs:
            text = " ".join(w[0] for w in r["words"]).strip()
            m = DATE_LINE.match(text)
            if m:
                year = m.group(1) or (YEAR.search(text).group(1) if YEAR.search(text) else "")
                cur = {"date": text[: m.end()].strip(), "text": text[m.end():].strip(" :-–—"), "year": year, "page": pi, "bbox": tuple(r["words"][0][1:5])}
                out.append(cur)
            elif cur and not re.fullmatch(r"\d{1,4}", text):
                cur["text"] = (cur["text"] + " " + text).strip()
    return out


def year_links(hocrs: list, entries: list[dict], sections: list[Section]) -> list[Link]:
    """A year in the timeline leads to the one page of the main text that names the same year (only if it is clear: one to three pages)."""
    inside = {i for s in sections for i in range(s.start, s.end + 1)}
    pages_of: dict[str, list[int]] = {}
    for pi, h in enumerate(hocrs):
        if h is None or pi in inside:
            continue
        for y in {m.group(1) for w in h.words for m in [YEAR.search(w[0])] if m}:
            pages_of.setdefault(y, []).append(pi)
    out = []
    for e in entries:
        ps = pages_of.get(e["year"], [])
        if 1 <= len(ps) <= 3:
            out.append(Link(e["page"], e["bbox"], ps[0], "year"))
    return out


# ---------------------------------------------------------------- everything
def build(hocrs: list, labels: list, ptypes: list[str] | None = None) -> Plan:
    """Analyse all list sections and return the link plan: index references, citations with back links, timeline years."""
    plan = Plan()
    plan.sections = detect_sections(hocrs, ptypes)
    nbook = len(hocrs)
    for s in plan.sections:
        if s.kind in ("index", "figures"):
            plan.links += ref_links(hocrs, s, labels, nbook)
    for s in plan.sections:
        if s.kind == "bibliography":
            plan.entries += bib_entries(hocrs, s)
    if plan.entries:
        cl, cited = cite_links(hocrs, plan.entries, plan.sections)
        plan.links += cl
        for k, pages in cited.items():
            e = plan.entries[k]
            e["cited_on"] = pages
            plan.links.append(Link(e["page"], e["bbox"], pages[0], "back"))
    for s in plan.sections:
        if s.kind == "timeline":
            tl = timeline_entries(hocrs, s)
            plan.timeline += tl
    if plan.timeline:
        plan.links += year_links(hocrs, plan.timeline, plan.sections)
    return plan


def apply_to_pdf(pdf, plan: Plan, rect_for) -> tuple[int, int]:
    """Adds the links and a bookmark group per section; rect_for(page_index, bbox) -> PDF rectangle. Returns (bookmarks, links)."""
    import pikepdf
    from pikepdf import Array, Dictionary, Name
    n = 0
    for lk in plan.links:
        if not (0 <= lk.page < len(pdf.pages) and 0 <= lk.target < len(pdf.pages)):
            continue
        rect = rect_for(lk.page, lk.bbox)
        if lk.top:
            top = rect_for(lk.top[0], lk.top[1])[3]
            dest = Array([pdf.pages[lk.target].obj, Name.XYZ, 0, top + 6, None])
        else:
            dest = Array([pdf.pages[lk.target].obj, Name.Fit])
        annot = pdf.make_indirect(Dictionary(Type=Name.Annot, Subtype=Name.Link, Rect=Array(rect), Border=Array([0, 0, 0]), F=4, A=Dictionary(S=Name.GoTo, D=dest)))
        page = pdf.pages[lk.page]
        if "/Annots" not in page.obj:
            page.obj.Annots = pdf.make_indirect(Array())
        page.obj.Annots.append(annot)
        n += 1
    marks = 0
    if plan.sections:
        with pdf.open_outline() as ol:
            for s in plan.sections:
                if 0 <= s.start < len(pdf.pages):
                    ol.root.append(pikepdf.OutlineItem((s.heading or TITLES[s.kind])[:120], s.start))
                    marks += 1
    return marks, n


# ---------------------------------------------------------------- written out
def sources_markdown(plan: Plan, labels: list) -> str:
    def lab(i):
        return labels[i] if i < len(labels) and labels[i] else str(i + 1)
    lines = ["# Sources and where they are cited", ""]
    for e in plan.entries:
        pages = ", ".join(str(lab(p)) for p in e.get("cited_on", [])) or "-"
        lines += [f"- {e['text'][:300]}  ", f"  cited on page(s): {pages}"]
    return "\n".join(lines) + "\n"


def timeline_csv(plan: Plan, labels: list) -> str:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["date", "event", "page"])
    for e in plan.timeline:
        p = e["page"]
        w.writerow([e["date"], e["text"], labels[p] if p < len(labels) and labels[p] else p + 1])
    return out.getvalue()


# ---------------------------------------------------------------- for the EPUB
def epub_blocks(plan: Plan, hocrs: list, labels: list, epub_no: dict[int, int]) -> tuple[dict, list, list]:
    """What the EPUB needs to make the lists usable. epub_no: book index -> page number inside the EPUB text (1-based; pages without text are missing).
    Returns (blocks, cites, nav): blocks = {epub page: [html paragraphs]} replacing the plain text of the register and bibliography pages
    (page numbers as links, entries with anchors); cites = [(surname, year, anchor)] to link short references in the text; nav = [(title, epub page)]."""
    import html
    by, anchors = _resolve(labels)
    blocks: dict[int, list[str]] = {}
    for s in plan.sections:
        if s.kind not in ("index", "figures"):
            continue
        skip = set(range(s.start, s.end + 1))
        for pi in range(s.start, s.end + 1):
            h = hocrs[pi] if pi < len(hocrs) else None
            if h is None or pi not in epub_no:
                continue
            out = []
            for r in rows(h)[1:] if pi == s.start else rows(h):
                ws = r["words"]
                k, refs = _tail_refs(ws)
                term = html.escape(" ".join(w[0] for w in ws[:k]).strip(" ,;:."))
                parts = []
                for n, w in refs:
                    t = _target(n, by, anchors, skip)
                    txt = html.escape(w[0].strip(" ,;"))
                    parts.append(f'<a href="#p{epub_no[t]}">{txt}</a>' if t in epub_no else txt)
                out.append("<p>" + (term + (", " if term and parts else "") + ", ".join(parts)).strip() + "</p>")
            blocks[epub_no[pi]] = out
    for k, e in enumerate(plan.entries):
        pn = epub_no.get(e["page"])
        if pn is not None:
            blocks.setdefault(pn, []).append(f'<p id="bib{k}">{html.escape(e["text"])}</p>')
    cites = [(e["surname"], e["year"], f"bib{k}") for k, e in enumerate(plan.entries) if e.get("surname")]
    nav = [((s.heading or TITLES[s.kind]), epub_no[s.start]) for s in plan.sections if s.start in epub_no]
    return blocks, cites, nav


def summary(plan: Plan) -> str:
    if not plan.sections:
        return "no indexes, bibliography or timelines found"
    names = {"index": "index", "bibliography": "bibliography", "figures": "list of figures", "abbrev": "abbreviations", "timeline": "timeline", "glossary": "glossary"}
    parts = [f"{sum(1 for s in plan.sections if s.kind == k)} {names[k]}" for k in names if any(s.kind == k for s in plan.sections)]
    return ", ".join(parts) + f"; {len(plan.links)} links, {len(plan.entries)} sources"
