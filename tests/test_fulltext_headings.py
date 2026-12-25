"""Headings in the full-text Markdown (from the table of contents and from the size of numbered lines), a clickable contents list, front
matter, chunks and one file per chapter."""
import sys
import tempfile
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.output import fulltext_extras as FX  # noqa: E402
from bookscan.output import library  # noqa: E402
from bookscan.text import ocr as O  # noqa: E402


def para(text, lines=1, h=20, kind="body"):
    return {"text": text, "kind": kind, "lines": lines, "indent": False, "box": (100, 100, 900, 100 + h * lines)}


body = [para("Dies ist ein langer Absatz mit vielen Worten, der über drei Zeilen läuft und normal gesetzt ist.", 3, 20) for _ in range(6)]
pg = [("1", [para("1 Einleitung", 1, 34), body[0], para("1.1 Ziel des Buches", 1, 28), body[1]]),
      ("2", [body[2], para("2 Verfahren", 1, 34), body[3]]),
      ("3", [para("Danach kommt eine Zeile die nur groß gesetzt ist", 1, 34), body[4]]),     # no number, not in the contents: stays text
      ("4", [para("2.1 Grundlagen", 1, 30), body[5], para("2.2 Beispiele", 1, 30), body[5]])]
toc = {"p2": [types.SimpleNamespace(title="2 Verfahren", level=0)]}
pg = O.mark_headings(pg, ["p1", "p2", "p3", "p4"], toc)
heads = [(p["level"], p["text"]) for _, ps in pg for p in ps if p["kind"] == "heading"]
checks = [("headings found", [t for _, t in heads] == ["1 Einleitung", "1.1 Ziel des Buches", "2 Verfahren", "2.1 Grundlagen", "2.2 Beispiele"]),
          ("depth from the number", [lv for lv, _ in heads] == [1, 2, 1, 2, 2]), ("an unnumbered large line is no heading", not any("Danach" in t for _, t in heads))]
# a contents entry whose title the OCR garbled: the heading still stands at the top of its page
garbled = [("7", [para("Iruchsess Siegeszug xx", 1, 20), body[0]]), ("8", [body[1]])]
fixed = O.mark_headings(garbled, ["q7", "q8"], {"q7": [types.SimpleNamespace(title="2. Truchsess: Siegeszug (Mai/Juni 1525)", level=1)]})
top = fixed[0][1][0]
checks_garbled = [("a missing title is put in from the contents", top["kind"] == "heading" and top["text"].startswith("2. Truchsess") and top.get("from_contents")),
                  ("the garbled line stays as text", any("Iruchsess" in q["text"] for q in fixed[0][1]))]
# noise that looks like a numbered title is dropped when the book does not know its words
vocab = {"einleitung", "verfahren", "grundlagen", "beispiele", "absatz", "worten"} | {f"wort{n}" for n in range(300)}
noisy = [("9", [para("5 Er aa fbenfberfheendtene", 1, 34), body[0], para("6 Grundlagen der Beispiele", 1, 34), body[1]])]
nh = [p["text"] for _, ps in O.mark_headings(noisy, ["n9"], None, None, vocab) for p in ps if p["kind"] == "heading"]
checks_garbled.append(("a title of unknown words is no heading", nh == ["6 Grundlagen der Beispiele"]))
md = O.fulltext_markdown("Ein Buch", pg, "de")
checks += checks_garbled
checks += [("markdown headings", "## 1 Einleitung" in md and "### 1.1 Ziel des Buches" in md and "## 2 Verfahren" in md),
           ("an anchor before each", md.count('<a id="') == 5), ("a clickable contents at the start", "## Inhaltsübersicht" in md and "- [1 Einleitung](#" in md and md.index("Inhaltsübersicht") < md.index("<!-- Page 1 -->")),
           ("sections are nested in the contents", "  - [1.1 Ziel des Buches](#" in md)]
fm = FX.front_matter({"title": "Ein Buch", "author": "A. Autor", "year": "1999"}, 4, "1.0")
full = fm + md
rows = FX.chunks(full, "Ein Buch")
checks += [("front matter", fm.startswith("---\ntitle: \"Ein Buch\"") and "pages: 4" in fm), ("chunks carry chapter and page", rows[0]["chapter"] == "1 Einleitung" and rows[0]["page"] == "1"),
           ("sections in the path", any(r["section"] == "1.1 Ziel des Buches" for r in rows)), ("no heading or contents text as a chunk", not any(r["text"].startswith(("## ", "- [")) for r in rows))]
tmp = Path(tempfile.mkdtemp())
files = FX.split_chapters(full, tmp / "chap", "Ein Buch")
checks.append(("one file per chapter", [f.name[:2] for f in files] == ["00", "01", "03"] or len(files) == 3))
html = library._page_html(1, "1", '<a id="einleitung-1"></a>\n## 1 Einleitung', {}, [])
checks.append(("EPUB: a heading element with its anchor", any('<h2 id="einleitung-1">1 Einleitung</h2>' in x for x in html)))
# a book without a table of contents: parts (unnumbered, the largest size), numbered chapters one level lower, noise and captions left alone
body2 = [para("Ein ganz normaler Absatz mit vielen Wörtern, der über mehrere Zeilen läuft und klein gesetzt ist.", 3, 20) for _ in range(8)]
book = [("1", [para("ERSTER TEIL", 1, 40), para("1. Anfang der Dinge", 1, 30), body2[0]]),
        ("2", [body2[1], para("Abb. 3: Ein Bild mit langer Unterschrift das groß gesetzt ist", 1, 40)]),
        ("3", [para("ZWEITER TEIL", 1, 40), para("1. Wieder von vorn", 1, 30), body2[2]]),
        ("Spine", [para("CHRISTIAN PANTLE", 1, 40)]),
        ("4", [para("SIBONUOHOANIW MOAS|YRJaQ", 1, 40), body2[3]])]
book = O.mark_headings(book, ["a", "b", "c", "d", "e"], None)
hs = [(p["level"], p["text"]) for _, ps in book for p in ps if p["kind"] == "heading"]
checks += [("parts above numbered chapters", hs[:2] == [(1, "ERSTER TEIL"), (2, "1. Anfang der Dinge")] and (1, "ZWEITER TEIL") in hs and (2, "1. Wieder von vorn") in hs),
           ("a caption, a spine and noise are no headings", len(hs) == 4)]
marked = O.fulltext_markdown("T", [("7", [para("Ein Absatz.", 1, 20)])], "de", True)
plain = O.fulltext_markdown("T", [("7", [para("Ein Absatz.", 1, 20)])], "de")
checks += [("visible page marks on request", "*[S. 7]*" in marked and "*[S. 7]*" not in plain), ("english marks", "*[p. 7]*" in O.fulltext_markdown("T", [("7", [para("A.", 1, 20)])], "en", True))]
from bookscan.text import heading_edits as HE
pgx = [("1", [{"kind": "body", "text": "Ein  Neuer\nAbschnitt"}, {"kind": "body", "text": "Text."}])]
got = HE.apply(pgx, {"add": {"Ein Neuer Abschnitt": 2}, "drop": [], "level": {}})[0][1]
checks.append(("a line named by hand becomes a heading of that depth", got[0]["kind"] == "heading" and got[0]["level"] == 2 and got[1]["kind"] == "body"))
md_keyed = O.fulltext_markdown("T", [("12", [{"kind": "body", "text": "Hello world.", "lines": 2}])], "de", True, "Pantle2024")
checks.append(("a page mark can carry the citation key of the book", "*[@Pantle2024, S. 12]*" in md_keyed))
checks.append(("without a key the mark is as before", "*[p. 12]*" in O.fulltext_markdown("T", [("12", [{"kind": "body", "text": "Hello world.", "lines": 2}])], "en", True)))
bad = 0
for name, ok in checks:
    print("OK  " if ok else "FAIL", name)
    bad += not ok
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
