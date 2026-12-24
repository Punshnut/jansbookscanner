"""Tests of the table-of-contents module: unit tests on fake hOCR data and an end-to-end run on a synthetic book.

Usage: .venv/bin/python -m tests.test_toc [--fast]      (--fast skips the end-to-end part, which needs OCR and takes a few minutes)
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

from bookscan.text import toc as T

BAD: list[str] = []


def check(name: str, cond: bool, detail=""):
    print(("OK  " if cond else "FAIL"), name, "" if cond else f"-> {detail}"[:300])
    if not cond:
        BAD.append(name)


class FakeHocr:
    """Minimal stand-in for ocr._Hocr: page size, word boxes, (unused) lines."""

    def __init__(self, rows: list[tuple[int, list[tuple[str, int]]]], w: int = 1000, h: int = 1500, lh: int = 24):
        self.page, self.words, self.lines = (0, 0, w, h), [], []
        for y, items in rows:
            for text, x in items:
                self.words.append((text, 95, x, y, x + 11 * len(text), y + lh))


def toc_page(entries: list[tuple[int, str, str]], heading: str | None = "Inhalt", start_y: int = 200, step: int = 60) -> FakeHocr:
    """Fake hOCR of a contents page from (level, title, page number) entries."""
    rows = []
    if heading:
        rows.append((100, [(heading, 150)]))
    y = start_y
    for level, title, num in entries:
        words = title.split()
        x = 120 + 50 * level
        items = []
        for w in words:
            items.append((w, x))
            x += 11 * len(w) + 12
        items.append((num, 860))
        rows.append((y, items))
        y += step
    return FakeHocr(rows)


def text_page(seed: int = 0) -> FakeHocr:
    """Fake hOCR of a plain body text page."""
    rows = []
    for i in range(30):
        x, items = 120, []
        for j in range(8):
            w = "wort" * (1 + (i + j + seed) % 3)
            items.append((w, x))
            x += 11 * len(w) + 12
        if i == 7:
            items.append(("1525", x))                       # a year at a line end must not look like a TOC column
        rows.append((150 + i * 40, items))
    return FakeHocr(rows)


def plain_toc_tests():
    """A contents list without page numbers is linked through its titles."""
    titles = [(0, "Vorwort"), (0, "Die Quellenlage"), (1, "Der Forschungsstand und seine Grenzen"), (0, "Der Bauernkrieg in Franken"),
              (0, "Folgen und Nachwirkung"), (0, "Anhang")]
    toc_rows = [(100, [("Inhalt", 150)])]
    for k, (lvl, t) in enumerate(titles):
        x, items = 120 + 50 * lvl, []
        for w in t.split():
            items.append((w, x))
            x += 11 * len(w) + 12
        toc_rows.append((200 + 60 * k, items))
    toc = FakeHocr(toc_rows)

    def chapter(title: str, seed: int):
        pg = text_page(seed)
        x, y = 120, 150
        for w in title.split():
            pg.words.append((w, 95, x, y, x + 11 * len(w), y + 30))
            x += 11 * len(w) + 12
        return pg

    book = [text_page(0), toc, chapter("Vorwort", 1), text_page(2), chapter("Die Quellenlage", 3), chapter("Der Forschungsstand und seine Grenzen", 4),
            text_page(5), chapter("Der Bauernkrieg in Franken", 6), text_page(7), chapter("Folgen und Nachwirkung", 8), text_page(9), chapter("Anhang", 10)]
    r = T.detect_pages(book)
    check("plain list: contents page found without numbers", r.pages == [1] and r.unnumbered == [1], (r.pages, r.unnumbered))
    check("a page of body text is not taken for a plain list", T.detect_pages([text_page(3), text_page(4)]).pages == [])
    ent = T.parse_entries(book, r)
    check("plain list: six entries, no numbers", len(ent) == 6 and all(e.number == "" for e in ent), [e.title for e in ent])
    check("plain list: levels from indentation", [e.level for e in ent] == [0, 0, 1, 0, 0, 0], [e.level for e in ent])
    T.resolve_targets(ent, [None] * len(book), book, set(r.pages))
    check("plain list: titles found in book order", [e.target for e in ent] == [2, 4, 5, 7, 9, 11], [e.target for e in ent])
    check("plain list: found by title, medium confidence", all(0.5 <= e.confidence <= 0.7 for e in ent))
    ocr_slip = chapter("Die Quellenlaqe", 3)                       # OCR slip: g read as q
    book2 = list(book)
    book2[4] = ocr_slip
    ent2 = T.parse_entries(book2, r)
    T.resolve_targets(ent2, [None] * len(book2), book2, set(r.pages))
    check("plain list: a small OCR slip in the chapter title is tolerated", ent2[1].target == 4, ent2[1].target)
    both = chapter("Die Quellenlage", 3)                           # chapter opener and its first section on one page
    for w, x in (("Der", 120), ("Forschungsstand", 160), ("und", 300), ("seine", 340), ("Grenzen", 400)):
        both.words.append((w, 95, x, 260, x + 60, 290))
    book3 = list(book)
    book3[4], book3[5] = both, text_page(4)
    ent3 = T.parse_entries(book3, r)
    T.resolve_targets(ent3, [None] * len(book3), book3, set(r.pages))
    check("plain list: a section title on the same page as the chapter opener is found there", ent3[2].target == 4, ent3[2].target)
    md = T.markdown(T.TocResult(pages=[1], entries=ent), [None] * len(book))
    check("markdown without number column", "- Vorwort -> position 3" in md, md.splitlines()[2:4])


def gap_tests():
    """A contents list that skips whole chapters points at a missing contents page; a misread number does not."""
    E = lambda t: T.Entry(title=t, number="1")  # noqa: E731
    seq = [E("3.9 Ein Titel"), E("3.10 Zusammenfassung"), E("8.2 S/MIME und mehr"), E("8.3 Weiter")]
    check("contents gap found", T.gaps(seq) == [("3.10 Zusammenfassung", "8.2 S/MIME und mehr")], T.gaps(seq))
    odd = [E("7.1 Erstens"), E("1.2 Misread number"), E("7.3 Drittens")]
    check("misread number is no gap", T.gaps(odd) == [], T.gaps(odd))


def unit_tests():
    """Detection, parsing, column re-reading and target resolution on fake data."""
    gap_tests()
    plain_toc_tests()
    e1 = [(0, "I EINLEITUNG", "9"), (1, "1. Die Quellen", "11"), (1, "2. Der Forschungsstand und seine Grenzen", "15"), (0, "II HAUPTTEIL", "21"),
          (1, "1. Ausgangslage", "23"), (1, "2. Verlauf", "30")]
    p = toc_page(e1)
    prof = T._page_profile(p)
    check("TOC page recognised by number column + heading", T._looks_like_toc(prof), prof)
    check("normal text page not recognised", not T._looks_like_toc(T._page_profile(text_page())), T._page_profile(text_page()))

    pages = [text_page(1), toc_page(e1), text_page(2)]
    r = T.detect_pages(pages)
    check("detect single TOC page", r.pages == [1], r.pages)
    ent = T.parse_entries(pages, r)
    check("six entries parsed", len(ent) == 6, [e.title for e in ent])
    check("levels from numbering and indentation", [e.level for e in ent] == [0, 1, 1, 0, 1, 1], [e.level for e in ent])
    check("page numbers read", [e.number for e in ent] == ["9", "11", "15", "21", "23", "30"])

    # wrapped title: the title continues on the line above the number
    wrapped = FakeHocr([(100, [("Inhalt", 150)]), (200, [("1.", 120), ("Ein", 160), ("sehr", 200), ("langer", 250), ("Titel", 320)]),
                        (230, [("der", 160), ("umbrochen", 200), ("ist", 300), ("17", 860)]),
                        (290, [("2.", 120), ("Kurz", 160), ("20", 860)]), (350, [("3.", 120), ("Mehr", 160), ("23", 860)]),
                        (410, [("4.", 120), ("Noch", 160), ("28", 860)]), (470, [("5.", 120), ("Ende", 160), ("31", 860)])])
    r2 = T.detect_pages([wrapped])
    e2 = T.parse_entries([wrapped], r2)
    check("wrapped title joined", e2 and e2[0].title == "1. Ein sehr langer Titel der umbrochen ist" and e2[0].number == "17", [e.title for e in e2])
    check("heading row skipped", all(e.title != "Inhalt" for e in e2))

    # dot leaders: separate token, glued to the word, and made of middle dots
    leaders = FakeHocr([(100, [("Inhalt", 150)])] + [(200 + 60 * i, [(t, 120), (d, 400), (str(10 + 5 * i), 860)]) for i, (t, d) in
                                                    enumerate([("Einleitung", "...................."), ("Methode.......", "........"), ("Ergebnisse", "·········"),
                                                               ("Diskussion", "………………"), ("Fazit", "....................")])])
    el = T.parse_entries([leaders], T.detect_pages([leaders]))
    check("dot leaders removed from titles", [e.title for e in el] == ["Einleitung", "Methode", "Ergebnisse", "Diskussion", "Fazit"], [e.title for e in el])

    # roman page numbers (front matter) are accepted
    rom = toc_page([(0, "Vorwort", "vii"), (0, "Danksagung", "xi"), (0, "Einleitung", "1"), (0, "Kapitel eins", "13"), (0, "Kapitel zwei", "40")])
    er = T.parse_entries([rom], T.detect_pages([rom]))
    check("roman and arabic numbers", [e.number for e in er] == ["vii", "xi", "1", "13", "40"], [e.number for e in er])

    # a TOC spread over many pages (up to 16), with a continuation page that has no heading
    many = [toc_page([(1, f"{k + 1}. Abschnitt Nummer {k + 1}", str(10 + 3 * (6 * i + k))) for k in range(6)], heading="Inhalt" if i == 0 else None) for i in range(16)]
    r16 = T.detect_pages([text_page()] + many + [text_page(3)])
    check("16 TOC pages found, headingless continuations included", r16.pages == list(range(1, 17)), r16.pages)
    check("a run is capped at 16 pages", len(T.detect_pages(many + many).pages) == T.MAX_TOC_PAGES, len(T.detect_pages(many + many).pages))
    ent16 = T.parse_entries([text_page()] + many + [text_page(3)], r16)
    check("96 entries over 16 pages", len(ent16) == 96, len(ent16))

    # a blank page between two TOC pages is bridged
    blank = FakeHocr([(700, [("•", 480)])])
    rb = T.detect_pages([toc_page(e1), blank, toc_page(e1, heading=None)])
    check("blank page between TOC pages bridged", rb.pages == [0, 1, 2], rb.pages)

    # manual override
    check("forced page", T.detect_pages([text_page(), text_page(1)], forced={1}).pages == [1])
    check("excluded page", T.detect_pages([toc_page(e1)], excluded={0}).pages == [])

    # number column re-read: monotonic choice repairs wrong/missing readings (old-style figures, dropped digits)
    pick = T.choose_monotonic([[("9", 90.0)], [("5", 30.0), ("15", 55.0)], [("15", 80.0)], [("2", 40.0), ("21", 70.0)], [], [("27", 90.0)]])
    check("monotonic choice repairs '15' read as '5'", pick == ["9", "15", "15", "21", None, "27"], pick)
    check("a decreasing reading is dropped", T.choose_monotonic([[("20", 90.0)], [("3", 95.0)], [("25", 90.0)]]) == ["20", None, "25"])
    check("OCR slips in numbers repaired", [T.normalize_number(x) for x in ("I5", "2I", "l12", "abc", "4O")] == ["15", "21", "112", None, "40"],
          [T.normalize_number(x) for x in ("I5", "2I", "l12", "abc", "4O")])

    # resolving: labels, offset from the nearest labelled page, title refinement
    body = [text_page(i) for i in range(30)]
    labels = [None] * 30
    for i in range(30):
        labels[i] = str(i - 2) if i >= 3 else None           # printed page 1 is at index 3
    body[11] = FakeHocr([(150, [("Der", 120), ("Forschungsstand", 170), ("Grenzen", 330)])] + [(300 + 30 * k, [("text", 120)]) for k in range(10)])
    ent_r = [T.Entry("1. Die Quellen", "5", 1, 1), T.Entry("2. Der Forschungsstand und seine Grenzen", "9", 1, 1), T.Entry("Nachwort", "200", 0, 1)]
    T.resolve_targets(ent_r, labels, body, {1})
    check("target by label", ent_r[0].target == 7 and ent_r[0].confidence >= 0.8, (ent_r[0].target, ent_r[0].note))
    check("title match corrects an off-by-two folio", ent_r[1].target == 11, (ent_r[1].target, ent_r[1].note))
    check("unknown page stays unlinked", ent_r[2].target is None, ent_r[2].target)
    # chapter openers without folio: unique title match on a page, which then also anchors the offset for other entries
    nolab = [None] * 12
    pages_nl = [text_page(i) for i in range(12)]
    pages_nl[4] = FakeHocr([(150, [("EINFÜHRUNG", 120)])] + [(300 + 30 * k, [("text", 120)]) for k in range(10)])
    ent_nl = [T.Entry("EINFÜHRUNG", "9", 0, 1), T.Entry("Folgekapitel", "12", 0, 1)]
    T.resolve_targets(ent_nl, nolab, pages_nl, {1})
    check("target found by unique title when no folio is readable", ent_nl[0].target == 4 and ent_nl[0].note == "found by title", (ent_nl[0].target, ent_nl[0].note))
    check("title match anchors the offset of later entries", ent_nl[1].target == 7 and "offset" in ent_nl[1].note, (ent_nl[1].target, ent_nl[1].note))
    labels2 = [None if i in (8, 9, 10, 11) else l for i, l in enumerate(labels)]
    e_off = [T.Entry("Kapitel", "9", 0, 1)]
    T.resolve_targets(e_off, labels2, body, {1})
    check("offset guess when the label is unreadable", e_off[0].target == 11 and "offset" in e_off[0].note, (e_off[0].target, e_off[0].note))


def e2e():
    """Full run on a synthetic book: scan data, processing, export and the links of the resulting PDF."""
    from tests.synth import capture, make_page, make_toc_page
    import numpy as np
    from bookscan.capture.camera import encode_jpeg
    from bookscan.core.project import Project
    tmp = Path(tempfile.mkdtemp(prefix="jbs-toc-"))
    os.environ["JBS_HOME"] = str(tmp)
    try:
        import bookscan.core.config as C
        C.SCANS_ROOT = tmp
        import bookscan.core.project as PR
        PR.SCANS_ROOT = tmp
        chapters = [(0, "I EINLEITUNG", 8), (1, "1. Die Quellenlage", 9), (1, "2. Forschungsstand", 11), (0, "II BAUERNHEER", 13),
                    (1, "1. Aufbruch im Frühjahr", 14), (1, "2. Der Marsch nach Süden", 16), (0, "III DER PROZESS", 19),
                    (1, "1. Die Anklage", 20), (1, "2. Das Urteil", 22), (0, "NACHWORT", 24)]
        toc_pages = [make_toc_page(2 + i, chunk, "INHALT" if i == 0 else None) for i, chunk in enumerate([chapters[:5], chapters[5:]])]
        rng = np.random.default_rng(3)
        titles = {p: t.split(". ", 1)[-1].replace("I ", "").replace("II ", "").replace("III ", "") for _l, t, p in chapters}
        p = Project.create("TocBook", layout="double")
        pages = [make_page(1, "text", rng)] + toc_pages
        n = 4
        while n <= 25:
            pages.append(make_page(n, "text", rng, title=titles.get(n)))
            n += 1
        pages = pages[:26]
        if len(pages) % 2:
            pages.append(make_page(len(pages) + 1, "text", rng))
        sid = p.start_session("auto", "double", "synthetic")
        for i in range(0, len(pages), 2):
            img = capture(pages[i], pages[i + 1], (0, 0), 0.0, lift=0.04, rng=rng)
            p.add_capture(encode_jpeg(img, 95), sid, "auto", "double", {"synthetic": True})
        p.end_session(sid)
        p.rebuild_pages_dir()
        p.close()
        from bookscan.output.export import export
        p = Project.open("TocBook")
        out = export(p, variants=("color",), ocr=True, flipbook=False)
        toc = p.toc
        check("TOC pages found in the synthetic book", toc.pages == [1, 2], toc.pages)
        check("all entries parsed", len(toc.entries) == len(chapters), [e.title for e in toc.entries])
        linked = [e for e in toc.entries if e.target is not None]
        check("all entries linked", len(linked) == len(chapters), [(e.title, e.number, e.note) for e in toc.entries if e.target is None])
        right = sum(1 for e, (_l, _t, pg) in zip(toc.entries, chapters) if e.target is not None and e.target + 1 == pg + 0)
        check("targets point at the printed pages (±0)", right >= len(chapters) - 1, [(e.number, e.target) for e in toc.entries])
        import pikepdf
        pdf = pikepdf.open(out["color"])
        with pdf.open_outline() as ol:
            titles_found = [i.title for i in ol.root]
        check("bookmarks present", len(titles_found) >= 4, titles_found)
        n_links = sum(1 for pg in pdf.pages for a in (pg.obj.get("/Annots") or []) if a.get("/Subtype") == "/Link")
        check("link annotations on the TOC pages", n_links == len(linked), n_links)
        # each link must lead to the page the entry was resolved to
        ok = True
        for ti in toc.pages:
            for a in pdf.pages[ti].obj.get("/Annots") or []:
                dest = a["/A"]["/D"][0]
                ok &= any(dest.objgen == pdf.pages[e.target].obj.objgen for e in linked)
        check("link destinations are real pages", ok)
        check("TOC markdown written", (Path(out["toc"]).read_text().count("\n- ") + Path(out["toc"]).read_text().count("\n  - ")) >= len(chapters) - 1 if "toc" in out else False)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    unit_tests()
    if "--fast" not in sys.argv:
        e2e()
    print("Result:", "all ok" if not BAD else f"{len(BAD)} failures: {', '.join(BAD)}")
    return 1 if BAD else 0


if __name__ == "__main__":
    sys.exit(main())
