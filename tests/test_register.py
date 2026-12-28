"""Indexes, bibliography and timelines made interactive: sections, single page numbers as links, short references, years."""
from pathlib import Path
import re
import tempfile

from bookscan.text import ocr as O
from bookscan.text import register as RG

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


def page(rows, w=1000, h=1400, x0=100):
    """hOCR of a page; rows are lists of words (or (word, x) pairs); one row per 50 px."""
    out = [f"<html><body><div class='ocr_page' title='bbox 0 0 {w} {h}'>"]
    y = 100
    for r in rows:
        x = x0
        for wd in (r if isinstance(r, list) else r.split()):
            xx = x
            if isinstance(wd, tuple):
                wd, xx = wd
            wl = max(30, 14 * len(wd))
            out.append(f"<span class='ocr_line' title='bbox {xx} {y} {xx + wl} {y + 30}'><span class='ocrx_word' title='bbox {xx} {y} {xx + wl} {y + 30}; x_wconf 95'>{wd}</span></span>")
            x = xx + wl + 12
        y += 50
    out.append("</div></body></html>")
    return "".join(out)


def parse(html):
    f = Path(tempfile.mkdtemp()) / "p.hocr"
    f.write_text(html)
    return O.parse_hocr(f)


N = 130
labels = [str(i + 1) for i in range(N)]
hocrs = [None] * N
hocrs[20] = parse(page(["Der", "Bauernkrieg", "in", "Schwaben", "wie", "Meier", "(2011)", "zeigt,", "und", "Schulz", "1999:", "88", "Texte"]))
hocrs[30] = parse(page(["Im", "Jahr", "1525", "brach", "der", "Aufstand", "los"]))
hocrs[107] = parse(page(["Register"] and [["Register"], "Bauern, 12, 45-47, 101", "Luther, Martin, 20 f., 30", "Zwölf Artikel, 12 ff., 999", "Müller", "Zinsen, 45 und 46"]))
hocrs[108] = parse(page(["Aachen 12, 30"]))
hocrs[110] = parse(page([["Literaturverzeichnis"], "Meier, Hans: Der Bauernkrieg. Köln 2011.", [("Schulz,", 100), ("Eva:", 180), ("Aufstände.", 230), ("Bonn", 330), ("1999.", 380)], "Weber, Max: Wirtschaft. Tübingen 1922."]))
hocrs[112] = parse(page([["Zeittafel"], "1483 Luthers Geburt", "1525 Bauernkrieg in Schwaben", "und Franken", "um 1530 Augsburger Reichstag"]))
hocrs[125] = parse(page([["Abbildungsverzeichnis"], "Abb. 1 Karte der Aufstände 12", "Abb. 2 Flugblatt 30"]))
ptypes = ["text"] * N
plan = RG.build(hocrs, labels, ptypes)
kinds = [s.kind for s in plan.sections]
check("sections found: index, bibliography, timeline, figures", kinds == ["index", "bibliography", "timeline", "figures"], [(s.kind, s.start, s.end) for s in plan.sections])
check("the index runs over its second page", plan.sections[0].start == 107 and plan.sections[0].end == 109, plan.sections[0])
refs = [(l.page, l.target) for l in plan.links if l.kind == "ref"]
check("every page number in an index line is its own link (12, 45, 101 and more)", {(107, 11), (107, 44), (107, 100), (107, 19), (107, 29), (108, 11), (108, 29)} <= set(refs), sorted(refs)[:12])
check("numbers beyond the book are no links", not any(t >= N for _, t in refs) and (107, 998) not in refs)
check("a range 45-47 links to its first page 45 (index 44), not to 47", (107, 44) in refs and (107, 46) not in refs)
check("list of figures: the page numbers at the end are links", {(125, 11), (125, 29)} <= set(refs), refs)
cites = [(l.page, l.target) for l in plan.links if l.kind == "cite"]
check("two sources found in the bibliography", [(e["surname"], e["year"]) for e in plan.entries] == [("Meier", "2011"), ("Schulz", "1999"), ("Weber", "1922")], plan.entries)
check("short references in the text link to the entry (Meier 2011, Schulz 1999)", cites == [(20, 110), (20, 110)], cites)
back = [(l.page, l.target) for l in plan.links if l.kind == "back"]
check("an entry links back to the first citing page", back.count((110, 20)) == 2, back)
check("an entry nobody cites gets no back link", all(e.get("cited_on") for e in plan.entries[:2]) and not plan.entries[2].get("cited_on"))
check("timeline entries with continuation lines", [e["year"] for e in plan.timeline] == ["1483", "1525", "1530"] and "Franken" in plan.timeline[1]["text"], plan.timeline)
years = [(l.page, l.target) for l in plan.links if l.kind == "year"]
check("a year in the timeline leads to the one page that names it", (112, 30) in years, years)
csv = RG.timeline_csv(plan, labels)
check("timeline as CSV with the printed page", csv.splitlines()[0] == "date,event,page" and "1525" in csv, csv)
md = RG.sources_markdown(plan, labels)
check("sources list names where each is cited", "cited on page(s): 21" in md, md)
check("a book without such sections gives an empty plan", not RG.build([parse(page(["Nur", "Text"]))] * 3, ["1", "2", "3"]).sections)
check("summary names what was found", "index" in RG.summary(plan) and "links" in RG.summary(plan))
import pikepdf
pdf = pikepdf.new()
for _ in range(N):
    pdf.add_blank_page(page_size=(500, 700))
marks, nlinks = RG.apply_to_pdf(pdf, plan, lambda pi, bb: (bb[0] * 0.5, 700 - bb[3] * 0.5, bb[2] * 0.5, 700 - bb[1] * 0.5))
check("links and one bookmark per section are written into the PDF", nlinks == len(plan.links) and marks == 4, (nlinks, len(plan.links), marks))
annots = pdf.pages[107].obj.get("/Annots")
tgt = [a.A.D[0].objgen for a in annots if a.get("/A")]
check("a link on the index page points at the page it names (page 13)", pdf.pages[11].obj.objgen in tgt)
cite_annot = [a for a in pdf.pages[20].obj.Annots if a.A.D[1] == pikepdf.Name.XYZ]
check("every link carries the print flag (a PDF/A rule)", all(int(a.get("/F", 0)) & 4 for pg_ in pdf.pages for a in pg_.obj.get("/Annots", [])))
check("a short reference lands at the entry (XYZ destination on the bibliography page)", cite_annot and cite_annot[0].A.D[0].objgen == pdf.pages[110].obj.objgen)
with pdf.open_outline() as ol:
    names = [str(i.title) for i in ol.root]
check("bookmarks carry the headings of the book", names == ["Register", "Literaturverzeichnis", "Zeittafel", "Abbildungsverzeichnis"], names)
# EPUB: register page numbers and short references become links; the navigation lists chapters and lists
import zipfile
from bookscan.output import library as LB
epub_no = {i: i + 1 for i in range(N)}
blocks, cites, nav = RG.epub_blocks(plan, hocrs, labels, epub_no)
check("register page: every page number is a link to its page", '<a href="#p12">12</a>' in "".join(blocks[108]) and '<a href="#p102">101</a>' not in "".join(blocks[108]) and '<a href="#p101">101</a>' in "".join(blocks[108]), blocks[108][:3])
check("a reference to a page that is not in the book stays plain text", "999" in "".join(blocks[108]) and 'href="#p999"' not in "".join(blocks[108]))
check("bibliography entries get anchors", 'id="bib0"' in "".join(blocks[111]) and cites[0] == ("Meier", "2011", "bib0"), cites)
check("navigation names the lists", [t for t, _ in nav] == ["Register", "Literaturverzeichnis", "Zeittafel", "Abbildungsverzeichnis"], nav)
tmpd = Path(tempfile.mkdtemp())
md = tmpd / "b_fulltext.md"
md.write_text("# T\n\n" + "\n\n".join(f"<!-- Page {i + 1} -->\n\n" + ("Wie Meier (2011) zeigt, brach der Aufstand aus." if i == 20 else "Text der Seite.") for i in range(N)))


def book_ident(ident):
    import re as re_
    import zipfile as zf_
    return re_.search(r"urn:uuid:([\w-]+)<", zf_.ZipFile(LB.export_epub(md, tmpd / "i.epub", {"title": "T"}, book_id=ident)).read("OEBPS/content.opf").decode())[1]


check("EPUB: the same book keeps its identifier at every export, another book has another", book_ident("1") == book_ident("1") != book_ident("2"), "")
out = LB.export_epub(md, tmpd / "b.epub", {"title": "T", "language": "de"}, blocks, cites, [("Kapitel", 5)] + nav)
z = zipfile.ZipFile(out)
tx = z.read("OEBPS/text.xhtml").decode()
check("EPUB: a short reference in the text links to the entry", '<a href="text.xhtml#bib0">Meier (2011)</a>' in tx, tx[tx.find("Meier") - 40: tx.find("Meier") + 80])
check("EPUB: the register page uses the linked entries", '<a href="#p12">12</a>' in tx)
nv = z.read("OEBPS/nav.xhtml").decode()
check("EPUB: the navigation points to the chapters and lists", 'href="text.xhtml#p5">Kapitel' in nv and "Register" in nv and "Literaturverzeichnis" in nv)
(tmpd / "c.jpg").write_bytes(b"jpeg")
out = LB.export_epub(md, tmpd / "c.epub", {"title": "T", "language": "de"}, blocks, cites, nav, chapters=[("Kapitel", 5), ("Zweites", 21)], cover=tmpd / "c.jpg", rtl=True)
z = zipfile.ZipFile(out)
opf, nv = z.read("OEBPS/content.opf").decode(), z.read("OEBPS/nav.xhtml").decode()
one, two = z.read("OEBPS/chap001.xhtml").decode(), z.read("OEBPS/chap002.xhtml").decode()
check("EPUB: a file per chapter", 'id="p5"' in one and 'id="p21"' in two and 'href="chap001.xhtml#p5">Kapitel' in nv and 'href="chap002.xhtml#p21">Zweites' in nv)
check("EPUB: cover image and reading direction", 'properties="cover-image"' in opf and "OEBPS/cover.jpg" in z.namelist() and 'page-progression-direction="rtl"' in opf)
ids = {f"{n[6:]}#{a}" for n in z.namelist() if n.endswith(".xhtml") for a in re.findall(r' id="([\w-]+)"', z.read(n).decode())}
links = [f"{h[0] or n[6:]}#{h[1]}" for n in z.namelist() if n.endswith(".xhtml") for h in re.findall(r'href="([\w.]*)#([\w-]+)"', z.read(n).decode())]
check("EPUB: every link leads to an existing anchor across the files", links and not set(links) - ids, sorted(set(links) - ids)[:5])
# headings in many languages: the file is sound, and one heading of every kind in every language is found
import json
HD = json.loads((Path(RG.__file__).with_name("headings.json")).read_text(encoding="utf-8"))
langs = [k for k in HD if not k.startswith("_")]
check("headings known for at least twelve languages", len(langs) >= 12, langs)
allw = {}
dup = []
for lg in langs:
    for kind, words in HD[lg].items():
        for w in words:
            if w != w.lower():
                dup.append(("not lower case", w))
            if w in allw and allw[w] != kind:
                dup.append((w, allw[w], kind))
            allw[w] = kind
check("every word belongs to one kind only, in lower case", not dup, dup)
toc_words = {"indice", "índice", "inhalt", "inhaltsverzeichnis", "contents", "table of contents", "sommaire", "table des matières", "innehåll", "inhoud", "obsah", "spis treści", "indhold", "sumario", "sumário", "contenido"}
check("words that mean 'table of contents' are not index headings", not (toc_words & set(allw)), toc_words & set(allw))
missed = []
for lg in langs:
    for kind, words in HD[lg].items():
        h = parse(page([[words[0].capitalize()], "irgendein Text 12"]))
        got = RG.heading_kind(h)
        if not got or got[0] != kind:
            missed.append((lg, kind, words[0], got))
check("the first heading of every kind in every language is recognised", not missed, missed[:6])
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
