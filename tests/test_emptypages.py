"""Empty pages are left out of the PDFs, and everything that led to them leads on. Run: python -m tests.test_emptypages"""
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import pikepdf  # noqa: E402

from bookscan.output import emptypages as E  # noqa: E402

bad = 0


def check(name, cond, info=""):
    global bad
    bad += not cond
    print("OK  " if cond else "FAIL", name, "" if cond else info)


T = Path(tempfile.mkdtemp())


def entry(name, text="", ptype="blank"):
    img = np.full((1500, 1000), 250, np.uint8)
    img[:, :8] = 40                                              # the cut of the paper
    if text:
        cv2.putText(img, text, (400, 600), cv2.FONT_HERSHEY_SIMPLEX, 0.9, 30, 2)
    f = T / f"{name}.png"
    cv2.imwrite(str(f), img)
    return {"key": name, "measure": {"ptype": ptype}, "renders": {"gray": str(f)}}


es = [entry("a", "Title", "text"), entry("b"), entry("c", "For H"), entry("d"), entry("e"), entry("f"), entry("g", "End", "text")]
ps = [NS(key=e["key"], overrides=None) for e in es]
ps[3].overrides = {"redact": [[0, 0, 1, 1]]}
words = {"e": NS(words=[("pale", 93, 0, 0, 9, 9)]), "b": NS(words=[("ww.", 46, 0, 0, 9, 9), ("ae", 91, 0, 0, 9, 9)])}
check("only what is empty in every respect goes", E.find(ps, es, words) == {1, 5}, E.find(ps, es, words))
check("a page with a note stays", E.find(ps, es, words, {"f"}) == {1})

pdf = pikepdf.new()
for i in range(7):
    pdf.add_blank_page(page_size=(100 + i, 200))
pdf.pages[0].obj.Annots = pikepdf.Array([pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Link, Rect=[0, 0, 9, 9],
                                                                              Dest=pikepdf.Array([pdf.pages[k].obj, pikepdf.Name.Fit]))) for k in (1, 6)])
with pdf.open_outline() as ol:
    top = pikepdf.OutlineItem("One", 0)
    top.children.append(pikepdf.OutlineItem("Empty", 5))
    ol.root += [top, pikepdf.OutlineItem("Three", 2)]
E.take_out(pdf, {1, 5})
pdf.save(T / "x.pdf")
with pikepdf.open(T / "x.pdf") as d:
    width = [int(p.mediabox[2]) for p in d.pages]
    at = {p.obj.objgen: int(p.mediabox[2]) for p in d.pages}
    check("the pages are gone", width == [100, 102, 103, 104, 106], width)
    links = [at.get(a.Dest[0].objgen) for a in d.pages[0].obj.Annots]
    check("a link to an empty page leads to the next one, the others stay", links == [102, 106], links)
    with d.open_outline() as ol:
        marks = [at.get(i.destination[0].objgen) for i in (ol.root[0], ol.root[0].children[0], ol.root[1])]
    check("bookmarks too, also nested ones", marks == [100, 106, 102], marks)
(T / "cache").mkdir()
E.note(T, ["x_gray.pdf"], ["b", "f"])
book = NS(root=T, pages=lambda: ps)
check("a place in the book still finds its page", E.missing(book, "x_gray.pdf") == [1, 5] and E.missing(book, "x_bw.pdf") == [])
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
