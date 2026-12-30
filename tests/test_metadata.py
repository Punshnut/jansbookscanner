"""PDF metadata that reference managers read: ISBN as identifier, date, rights."""
import json
import xml.etree.ElementTree as ET

import pikepdf

from bookscan.core import persons as PE
from bookscan.core.report import PRIVATE_SETTINGS
from bookscan.output import cite
from bookscan.output.export import _set_metadata
from bookscan.output.library import _opf_details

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
M = {"title": "T", "author": "Eva Meier, Hans Schulz", "translator": "Rita Gans", "publisher": "P & Co", "series": "R", "volume": "2", "year": "2020"}
pdf4 = pikepdf.new()
pdf4.add_blank_page()
_set_metadata(pdf4, M, "gray", 1)
with pdf4.open_metadata() as m4:
    check("two authors of an older project are two people", list(m4["dc:creator"]) == ["Eva Meier", "Hans Schulz"], m4.get("dc:creator"))
    check("the translator is a contributor", "Rita Gans" in m4["dc:contributor"])
P = {"Ertel, Wolfgang": 1, "Hans Meier; Eva Schulz": 2, "Meier, Hans and Eva Schulz": 2, "von der Heide, Karl Otto": 1, "A B, C D, E F": 3, "Aigner, Berg, Cramm": 3, "Johnson & Johnson;": 1, "": 0}
check("names are told apart", all(len(PE.split(k)) == n for k, n in P.items()), {k: PE.split(k) for k in P})
check("a single name with & in it survives storing", PE.join(PE.split("Johnson & Johnson;")) == "Johnson & Johnson;" and PE.of({"author": "Johnson & Johnson;"}) == ["Johnson & Johnson"])
check("family names with von", PE.parts("Ute von Cramm") == {"family": "von Cramm", "given": "Ute"})
check("a long list is short on a cover", PE.line({"author": "A B; C D; E F; G H"}) == "A B et al.")
root = ET.fromstring(f'<x xmlns:dc="urn:dc">{_opf_details(M)}</x>')
check("EPUB: every person with the role", [e.text for e in root if e.get("property") == "role"] == ["aut", "aut", "trl"])
check("BibTeX: authors, translator", "author = {Meier, Eva and Schulz, Hans}" in cite.bibtex(M, "n") and "translator = {Gans, Rita}" in cite.bibtex(M, "n"))
D = {"title": "Bescheid", "sender": "Finanzamt X", "date": "2026-03-14", "details": "document", "number": "12/3"}
item = json.loads(cite.csl_json(D, "n"))[0]
check("a document is cited as one", item["type"] == "document" and item["author"] == [{"literal": "Finanzamt X"}] and item["issued"] == {"date-parts": [[2026, 3, 14]]}, item)
check("nothing about the book in a problem report", {"editor", "sender", "subtitle", "call_number"} <= PRIVATE_SETTINGS)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
