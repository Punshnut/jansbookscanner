"""The reflowed PDF: pages are filled and numbered, the table of contents and the references follow the new pages, bookmarks are nested, long mode gives one
page per chapter. Needs the bundled fonts only for the look; without them the standard fonts are used."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pikepdf  # noqa: E402

from bookscan.output import reflow as RFL  # noqa: E402

lorem = ("Die Kryptographie ist die Wissenschaft von der Verschlüsselung von Informationen. Wie wir auf Seite 16 gesehen haben, ist die Sicherheit eines Verfahrens "
         "nicht von der Geheimhaltung des Algorithmus abhängig, sondern allein vom Schlüssel (siehe Abbildung 1.1). Ein weiteres Verfahren steht in Kapitel 2, "
         "vgl. auch Meier 2011, S. 45. Zeitgenössische Verschlüsselungsverfahren verwenden Primzahlen und Berechnungsvorschriften. ")


def para():
    return {"text": lorem.strip() * 2, "kind": "body", "lines": 6, "indent": True}


pg = []
for ch in range(1, 4):
    paras = [{"text": f"{ch} Kapitel Nummer {ch}", "kind": "heading", "level": 1}, {"text": f"{ch}.1 Ein Abschnitt", "kind": "heading", "level": 2}] + [para() for _ in range(7)]
    paras += [{"text": f"> **Abbildung {ch}.1**  \n> Text", "kind": "figure", "lines": 2, "indent": False}] + [para() for _ in range(5)]
    pg += [(str(10 + ch * 3), paras), (str(11 + ch * 3), [para() for _ in range(6)])]
tmp = Path(tempfile.mkdtemp())
checks = []
r = RFL.write(pg, tmp / "a.pdf", RFL.Opts(mode="pages", lang="de"))
pdf = pikepdf.open(tmp / "a.pdf")
sizes = {tuple(round(float(x)) for x in p.MediaBox[2:]) for p in pdf.pages}
checks += [("pages of one size", len(sizes) == 1), ("the book is set on many pages", len(pdf.pages) > 8)]
done = [c for c in r["changes"] if c["state"] == "done" and c["kind"] == "page"]
checks += [("a reference to a printed page is rewritten", bool(done) and done[0]["new"] != done[0]["old"]), ("a citation is left alone", any(c["state"] == "skip" for c in r["changes"]))]
with pdf.open_outline() as ol:
    top = [i.title for i in ol.root]
    kids = [len(i.children) for i in ol.root]
checks += [("bookmarks: chapters with their sections", top == ["1 Kapitel Nummer 1", "2 Kapitel Nummer 2", "3 Kapitel Nummer 3"] and kids == [1, 1, 1])]
n_links = sum(len([a for a in (p.obj.get("/Annots") or []) if a.get("/Subtype") == "/Link"]) for p in pdf.pages)
checks.append(("references and the contents are clickable", n_links > 10))
# the rewritten number points at the page where the old page now begins
L = RFL.typeset(RFL.build_model(pg), RFL.Opts(mode="pages", lang="de"), "Inhaltsverzeichnis", {l for l, _ in pg})
new16 = L.label_page["16"]
checks.append(("the new number of old page 16 is where its mark stands", done[0]["new"].endswith(str(new16))))
r2 = RFL.write(pg, tmp / "b.pdf", RFL.Opts(mode="long", lang="de"))
pdf2 = pikepdf.open(tmp / "b.pdf")
checks.append(("long mode: the contents, one page per chapter and the list of figures", len(pdf2.pages) == 5 and r2["pages"] == 5))
checks.append(("long pages are taller than a page", all(float(p.MediaBox[3]) > 800 for p in list(pdf2.pages)[1:4])))
checks.append(("a list of figures follows the book", any(k.startswith("f") and k[1:].isdigit() for k in L.anchors)))
txt = " ".join(str(it[3]) for pgx in L.pages for it in pgx["items"] if it[0] == "text")
checks.append(("it is titled and has page numbers", "Abbildungsverzeichnis" in RFL.typeset(RFL.build_model(pg, lang_title="Abbildungsverzeichnis"), RFL.Opts(), "Inhaltsverzeichnis", {l for l, _ in pg}).pages[-1]["items"].__str__()))
caps = [("1", [{"kind": "figure", "text": f"> **Abbildung {i}**: Bild"} for i in (1, 2, 3)] + [{"kind": "figure", "text": f"> Tabelle {i}: Werte"} for i in (1, 2, 3)])]
lists = [b for b in RFL.build_model(caps, lang_title="Abbildungsverzeichnis", tables_title="Tabellenverzeichnis") if b["t"] == "lof"]
checks.append(("pictures and tables get a list each", [b["tables"] for b in lists] == [False, True]))
notes = [("1", [{"kind": "heading", "level": 1, "text": "1 Kapitel"}, para(), para(), {"kind": "footnote", "text": "1 Eine Fußnote zum Text der Seite."}, para()])]
Lf = RFL.typeset(RFL.build_model(notes), RFL.Opts(mode="pages", lang="de"), "Inhaltsverzeichnis", {"1"})
page = next(pgx for pgx in Lf.pages if any(it[0] == "text" and "Fußnote" in str(it[3]) for it in pgx["items"]))
note = [it for it in page["items"] if it[0] == "text" and "Fußnote" in str(it[3])]
body_ys = [it[2] for it in page["items"] if it[0] == "text" and "Fußnote" not in str(it[3]) and it[4] == 10.5]
checks.append(("a footnote stands at the foot of its page, under the body text", bool(note) and note[0][2] > max(body_ys) and note[0][2] > page["size"][1] - 40))
import statistics
def spread(optimal):
    S = RFL.Setter(RFL.Opts(optimal=optimal), RFL.Fonts())
    ls = S.wrap(lorem * 3, S.W - 16 * 2.15, 10.5, "serif", "", first_indent=4.5)
    sp = S.F.width(" ", 10.5)
    g = [(l["avail"] - sum(p[3] for p in l["parts"])) / (len(l["parts"]) - 1) / sp for l in ls[:-1] if len(l["parts"]) > 1]
    return statistics.pstdev(g), " ".join(l["text"] for l in ls).replace("- ", "").split() == (lorem * 3).split()
so, ok_o = spread(True)
sg, _ = spread(False)
checks.append(("the lines of a paragraph are broken as a whole: the spaces are more even than line by line, no word is lost", so < sg and ok_o))
pgi = pg + [("30", [{"text": "Register", "kind": "heading", "level": 1},
                    {"text": "Alpha, Anna (1889-1950) 13, 14, 16–17", "kind": "body", "lines": 1, "indent": False},
                    {"text": "Beta 99, 20", "kind": "body", "lines": 1, "indent": False}])]
ri = RFL.write(pgi, tmp / "i.pdf", RFL.Opts(mode="pages", lang="de"))
Li = RFL.typeset(RFL.build_model(pgi), RFL.Opts(mode="pages", lang="de"), "Inhaltsverzeichnis", {l for l, _ in pgi})
idx = [c for c in ri["changes"] if c["kind"] == "index"]
checks.append(("an index entry follows the new pages (a range stays a range, numbers on one page become one)", bool(idx) and any(c["old"] == "16–17" or c["old"] == "16-17" for c in idx)))
checks.append(("years and pages that are not in the book stay as they are", not any(c["old"] in ("1889", "1950") and c["state"] == "done" for c in idx)))
checks.append(("the number of old page 20 becomes the new one", any(c["old"] == "20" and c["new"] == str(Li.label_page["20"]) for c in idx)))
bad = 0
for name, ok in checks:
    print("OK  " if ok else "FAIL", name)
    bad += not ok
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
