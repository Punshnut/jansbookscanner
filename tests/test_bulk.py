"""Many documents in one project: the list, the names, the suggestions from the first page, one PDF per document with the name."""
import os
import sys
import tempfile
from pathlib import Path

os.environ["JBS_HOME"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import pikepdf  # noqa: E402

from bookscan.capture import bulk  # noqa: E402
from bookscan.core import profiles  # noqa: E402
from bookscan.core.project import Project  # noqa: E402
from bookscan.output import documents  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info if not cond else "")


letter = """Telekom Deutschland GmbH
Landgrabenweg 151
53227 Bonn

Rechnung Nr. 4711-2025
Datum: 14.03.2025
Betreff: Ihre Rechnung für den Monat Februar
"""
names = bulk.suggest(letter)
check("a letter gets a name with date, type and sender", names and names[0] == "2025-03-14 Rechnung Telekom Deutschland GmbH", names)
check("there are alternatives", len(names) >= 2, names)
check("a date in words is read", bulk._date_in("Bonn, den 3. März 2024") == "2024-03-03")
check("a name is safe as a file name", bulk.clean_name('a/b:c*"d"?  ') == "a b c d")
check("nothing readable: the fallback", bulk.suggest("", "2025-01-01 Document 2") == ["2025-01-01 Document 2"])

p = Project.create("Stapel", Path(os.environ["JBS_HOME"]), layout="single")
profiles.apply(p, "bulk")
check("the profile makes a project of documents", p.setting("bulk_documents") is True and p.setting("layout") == "single" and p.setting("drop_duplicates") is False)
jpg = cv2.imencode(".jpg", np.full((40, 60, 3), 200, np.uint8))[1].tobytes()
for n in range(5):
    cid, ids = p.add_capture(jpg, None, "auto", "single", {})[:2]
    if n in (2, 3):                                           # documents begin at the third and fourth capture
        pg = next(x for x in p.pages() if x.capture_id == cid)
        p.update_page(pg.id, overrides={"doc_start": True})
docs = bulk.documents(p)
check("three documents of 2, 1 and 2 pages", [d["pages"] for d in docs] == [2, 1, 2], docs)
bulk.set_name(p, 2, "2025-03-14 Rechnung Telekom")
bulk.set_name(p, 1, "Mietvertrag")
check("names are kept on the first page", [d["name"] for d in bulk.documents(p)] == ["Mietvertrag", "2025-03-14 Rechnung Telekom", ""], bulk.documents(p))
check("a renamed document stays one document", len(bulk.documents(p)) == 3)

pdf = Path(tempfile.mkdtemp()) / "whole.pdf"
with pikepdf.Pdf.new() as w:
    for _ in range(5):
        w.add_blank_page(page_size=(200, 300))
    w.save(pdf)
ranges = documents.ranges([False, False, True, True, False], [False] * 5, force=True)
nm = [bulk_doc["name"] for bulk_doc in bulk.documents(p)]
out = documents.split(pdf.parent / "docs", "Stapel", {"gray": pdf}, ranges, nm)
files = sorted(x.name for x in out)
check("one PDF per document, named by the name given", files == ["2025-03-14 Rechnung Telekom_gray.pdf", "Mietvertrag_gray.pdf", "Stapel_03_gray.pdf"], files)
check("the pages are cut right", [len(pikepdf.open(x).pages) for x in sorted(out)] == [1, 2, 2])
index = (pdf.parent / "docs" / "index.csv").read_text(encoding="utf-8").splitlines()
check("an index lists them", len(index) == 4 and "Mietvertrag" in index[1], index)
out2 = documents.split(pdf.parent / "docs2", "Stapel", {"gray": pdf}, ranges, nm, [{"date": "2025-03-14", "total": "1234.56", "currency": "EUR"}, {}, {}])
rows = (pdf.parent / "docs2" / "index.csv").read_text(encoding="utf-8").splitlines()
check("the index has the fields (date, total, currency) and the files", "total" in rows[0] and "1234.56" in rows[1] and "EUR" in rows[1] and "_gray.pdf" in rows[1], rows[:2])
one = documents.ranges([False, False], [False, False], force=True)
check("a single document is a document in a project of documents", one == [[0, 1]] and documents.ranges([False, False], [False, False]) == [])
# fields, template
inv = """Telekom Deutschland GmbH
Rechnung Nr. 4711-2025
Datum: 14.03.2025
Zwischensumme netto 100,00
MwSt 19 % 19,00
Gesamtbetrag 1.234,56 EUR
"""
f = bulk.fields(inv)
check("total, currency, VAT and number are read", f["total"] == "1234.56" and f["currency"] == "EUR" and f["vat"] == "19.00" and f["vat_rate"] == "19" and f["number"] == "4711-2025", f)
check("the template decides the name", bulk.render("{type} {number} ({date})", f) == "Rechnung 4711-2025 (2025-03-14)" and bulk.render("{sender} {subject}", f) == "Telekom Deutschland GmbH")
check("the first suggestion follows the template", bulk.suggest(inv, template="{sender} {total}")[0] == "Telekom Deutschland GmbH 1234.56 EUR", bulk.suggest(inv, template="{sender} {total}"))
check("a US amount is read", bulk._amount("1,234.50") == 1234.5 and bulk._amount("12,5") == 12.5 and bulk._amount("1 234,00") == 1234.0)

# moving the cut, joining, splitting
q = Project.create("Stapel2", Path(os.environ["JBS_HOME"]), layout="single")
for n in range(6):
    cid, _ids = q.add_capture(jpg, None, "auto", "single", {})[:2]
    if n in (2, 4):
        q.update_page(next(x for x in q.pages() if x.capture_id == cid).id, overrides={"doc_start": True})
bulk.set_name(q, 2, "B")
check("two cuts: 2, 2 and 2 pages", [d["pages"] for d in bulk.documents(q)] == [2, 2, 2])
bulk.shift(q, 2, "first")                                    # the first page of B goes to the document before
check("the cut moves by one page, the name goes with it", [d["pages"] for d in bulk.documents(q)] == [3, 1, 2] and bulk.documents(q)[1]["name"] == "B", bulk.documents(q))
bulk.shift(q, 1, "last")
check("a last page goes to the next document", [d["pages"] for d in bulk.documents(q)] == [2, 2, 2] and bulk.documents(q)[1]["name"] == "B", bulk.documents(q))
bulk.merge_previous(q, 3)
check("joined with the one before", [d["pages"] for d in bulk.documents(q)] == [2, 4])
bulk.split_at(q, 6)
check("split where a page begins a new one", [d["pages"] for d in bulk.documents(q)] == [2, 3, 1])
try:
    bulk.shift(q, 1, "first")
    check("the first document cannot give pages backwards", False)
except ValueError:
    check("the first document cannot give pages backwards", True)

# a separator sheet belongs to no document
r = Project.create("Stapel3", Path(os.environ["JBS_HOME"]), layout="single")
ids = [r.add_capture(jpg, None, "auto", "single", {})[0] for _ in range(5)]
r.update_page(next(x for x in r.pages() if x.capture_id == ids[2]).id, overrides={"separator": True})
check("a separator sheet ends a document and is no page of any", [d["pages"] for d in bulk.documents(r)] == [2, 2], bulk.documents(r))

# the engine sees a separator sheet and asks for the name
import types  # noqa: E402

from bookscan.capture.engine import ScanEngine  # noqa: E402
sheet = Path(tempfile.mkdtemp()) / "sep.pdf"
png = documents.separator_sheet(sheet).with_suffix(".png")
page = cv2.imread(str(png)) if png.exists() else None
if page is None:
    from PIL import Image
    import io
    from bookscan.output.labels import A4, _qr
    img = Image.new("L", A4, 255)
    img.paste(Image.fromarray(_qr(documents.SEPARATOR, 700)), ((A4[0] - 700) // 2, 350))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG")
    sheet_jpg = buf.getvalue()
else:
    sheet_jpg = cv2.imencode(".jpg", page)[1].tobytes()
t = Project.create("Stapel4", Path(os.environ["JBS_HOME"]), layout="single")
profiles.apply(t, "bulk")
t.add_capture(jpg, None, "auto", "single", {})
t.add_capture(jpg, None, "auto", "single", {})
cid = t.add_capture(sheet_jpg, None, "auto", "single", {})[0]
events = []
fake = types.SimpleNamespace(p=t, paused=False, paused_for_name=False, event=lambda k, d=None: events.append((k, d)), pause=lambda on=None: setattr(fake, "paused", bool(on)))
ScanEngine._separator_check(fake, cid)
check("the sheet is marked and asks for the name of the finished document", events and events[0][0] == "separator" and events[0][1]["pages"] == 2 and fake.paused and fake.paused_for_name, events)
# sums
check("net plus VAT fits the total", bulk.check_sums({"total": "119.00", "net": "100.00", "vat": "19.00"}) == "ok")
check("a total that does not fit says so", bulk.check_sums({"total": "129.00", "net": "100.00", "vat": "19.00"}).startswith("differs"))
check("net and the rate are enough", bulk.check_sums({"total": "119.00", "net": "100.00", "vat_rate": "19"}) == "ok" and bulk.check_sums({"total": "120.00", "net": "100.00", "vat_rate": "19"}).startswith("differs"))
check("VAT and the rate alone are checked too", bulk.check_sums({"total": "119.00", "vat": "19.00", "vat_rate": "19"}) == "ok")
check("nothing to compare: nothing said", bulk.check_sums({"total": "10.00"}) == "" and bulk.check_sums({}) == "")
check("the net amount is read", bulk.fields(inv)["net"] == "100.00", bulk.fields(inv))
check("the invoice above, whose numbers do not add up, is told so", bulk.check_sums(bulk.fields(inv)).startswith("differs"), bulk.check_sums(bulk.fields(inv)))

# a sender that was seen before: the name that was confirmed is the first suggestion next time
n_ = Project.create("Gelernt", Path(os.environ["JBS_HOME"]), layout="single")
page_img = np.full((300, 900, 3), 240, np.uint8)
cv2.putText(page_img, "Stadtwerke Beispiel", (20, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (10, 10, 10), 2)
cv2.putText(page_img, "Rechnung Nr 1234", (20, 130), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (10, 10, 10), 2)
cv2.putText(page_img, "Datum: 02.04.2025", (20, 200), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (10, 10, 10), 2)
n_.add_capture(cv2.imencode(".jpg", page_img)[1].tobytes(), None, "auto", "single", {})
doc1 = bulk.documents(n_)[0]
bulk.set_name(n_, 1, "2025-04-02 Rechnung Strom")
learned_entry = bulk.learn(n_, 1, "2025-04-02 Rechnung Strom")
check("the name is turned into a template where the text says so", learned_entry and learned_entry["pattern"] == "{date} {type} Strom", learned_entry)
check("the sender is found again", bulk.learned("Stadtwerke Beispiel") is not None and bulk.learned("Another Firm") is None)
sug = bulk.suggest("Stadtwerke Beispiel\nRechnung Nr 99\nDatum: 05.05.2025\n")
check("the next document of the sender is named the same way first", sug[0] == "2025-05-05 Rechnung Strom", sug)

# folders by type, year
check("folders", bulk.folder_for("type", {"type": "Rechnung"}) == "Rechnung" and bulk.folder_for("year/type", {"type": "Vertrag", "date": "2024-02-01"}) == "2024/Vertrag" and bulk.folder_for("year", {}) == "Undated" and bulk.folder_for("none", {"type": "x"}) == "")
out3 = documents.split(pdf.parent / "docs3", "Stapel", {"gray": pdf}, ranges, ["A", "A", "B"], [{}, {}, {}], ["Rechnung", "Rechnung", "Vertrag"])
f3 = sorted(str(x.relative_to(pdf.parent / "docs3")) for x in out3)
check("the PDFs go into the folders and equal names are told apart per folder", f3 == ["Rechnung/A (2)_gray.pdf", "Rechnung/A_gray.pdf", "Vertrag/B_gray.pdf"], f3)
check("the index names the folder", "Rechnung" in (pdf.parent / "docs3" / "index.csv").read_text(encoding="utf-8"))

# import from files: separator sheets and names
v = Project.create("Einlesen", Path(os.environ["JBS_HOME"]), layout="single")
profiles.apply(v, "bulk")
inv_img = np.full((500, 900, 3), 240, np.uint8)
cv2.putText(inv_img, "Muster AG", (20, 70), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (10, 10, 10), 2)
cv2.putText(inv_img, "Rechnung Nr 777", (20, 160), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (10, 10, 10), 2)
cv2.putText(inv_img, "Datum: 03.06.2025", (20, 250), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (10, 10, 10), 2)
ji = cv2.imencode(".jpg", inv_img)[1].tobytes()
new_ids = [v.add_capture(x, None, "auto", "single", {})[0] for x in (ji, ji, sheet_jpg, ji)]
got = bulk.after_import(v, new_ids)
check("separator sheets from files end documents, and each document gets a name", got["separators"] == 1 and got["documents"] == 2 and got["named"] == 2, got)
check("the names are by the template", all("Rechnung" in d["name"] for d in bulk.documents(v)), bulk.documents(v))
check("a word is no document number", bulk.fields("Finanzamt X\nNothing to pay\nBescheid")["number"] == "", bulk.fields("Nothing to pay")["number"])
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
