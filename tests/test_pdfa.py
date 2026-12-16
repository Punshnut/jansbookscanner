"""PDF/A check and Ghostscript conversion."""
import shutil
import tempfile
from pathlib import Path

import pikepdf
from pikepdf import Array, Dictionary, Name

from bookscan.output import pdfa

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


def make(path, link_flag=4):
    """Write a minimal one-page PDF with a font and a link annotation."""
    pdf = pikepdf.new()
    pdf.add_blank_page(page_size=(300, 400))
    font = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica))
    pdf.pages[0].Resources = Dictionary(Font=Dictionary(F1=font))
    pdf.pages[0].Contents = pdf.make_stream(b"BT /F1 12 Tf 20 300 Td (Hello PDF/A) Tj ET")
    annot = pdf.make_indirect(Dictionary(Type=Name.Annot, Subtype=Name.Link, Rect=Array([10, 10, 50, 30]), Border=Array([0, 0, 0]), F=link_flag,
                                         A=Dictionary(S=Name.GoTo, D=Array([pdf.pages[0].obj, Name.Fit]))))
    pdf.pages[0].Annots = pdf.make_indirect(Array([annot]))
    pdf.save(path)


tmp = Path(tempfile.mkdtemp())
try:
    f = tmp / "a.pdf"
    make(f)
    r = pdfa.check(f)
    check("a plain PDF is not PDF/A: no identification, no output intent, font not embedded",
          not r["ok"] and any("pdfaid" in x for x in r["problems"]) and any("output intent" in x for x in r["problems"]) and any("not embedded" in x for x in r["problems"]), r)
    check("summary says so plainly", pdfa.summary(r).startswith("not PDF/A:"))
    g = tmp / "b.pdf"
    make(g, link_flag=0)
    check("a link without the print flag is named", any("print flag" in x for x in pdfa.check(g)["problems"]))
    if shutil.which("gs"):
        out = tmp / "a_pdfa.pdf"
        pdfa.convert(f, out)
        r2 = pdfa.check(out)
        check("after the Ghostscript conversion nothing known blocks PDF/A-2b", r2["ok"], r2)
        with pikepdf.open(out) as o:
            check("the converted copy keeps its page and the link", len(o.pages) == 1 and len(o.pages[0].obj.get("/Annots", [])) == 1)
    else:
        print("skip  Ghostscript not found: conversion not tried")
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
