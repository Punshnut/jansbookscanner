"""PDF metadata that reference managers read: ISBN as identifier, date, rights."""
import pikepdf

from bookscan.output.export import _set_metadata

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


pdf = pikepdf.new()
pdf.add_blank_page()
_set_metadata(pdf, {"title": "Der Bauernkrieg", "author": "Hans Meier", "year": "2011", "isbn": "978-3-406-12345-0", "rights": "public domain", "language": "de"}, "gray", 1)
with pdf.open_metadata() as m:
    check("isbn as urn identifier", m["dc:identifier"] == "urn:isbn:9783406123450", m.get("dc:identifier"))
    check("date from the year", "2011" in str(m["dc:date"]), m.get("dc:date"))
    check("rights in XMP", "public domain" in str(m["dc:rights"]), m.get("dc:rights"))
check("rights in the info dictionary", str(pdf.docinfo["/Rights"]) == "public domain")
pdf2 = pikepdf.new()
pdf2.add_blank_page()
_set_metadata(pdf2, {"title": "T"}, "gray", 1)
with pdf2.open_metadata() as m2:
    check("no isbn: no identifier", "dc:identifier" not in m2)
pdf3 = pikepdf.new()
pdf3.add_blank_page()
_set_metadata(pdf3, {"title": "T", "retouched": "3, 7"}, "gray", 9)
check("filled-in pages are named in the PDF", str(pdf3.docinfo["/Retouched"]) == "areas filled in on pages 3, 7" and "pages 3, 7" in str(pdf3.docinfo["/Subject"]))
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
