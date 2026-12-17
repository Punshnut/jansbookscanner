"""Several documents: cut at marked pages and at separator sheets; true to the original leaves a stamp on the page."""
import tempfile
from pathlib import Path

import cv2
import numpy as np
import pikepdf

from bookscan.imaging import pipeline as P
from bookscan.output import documents as D
from bookscan.output.labels import _qr

OK = True


def check(what, good):
    global OK
    OK &= bool(good)
    print(("ok  " if good else "FAIL"), what)


check("no mark, no parts", D.ranges([False] * 3, [False] * 3) == [])
check("cut at a marked page", D.ranges([False, False, True, False], [False] * 4) == [[0, 1], [2, 3]])
check("a separator belongs to no document", D.ranges([False] * 4, [False, True, False, False]) == [[0], [2, 3]])

with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    sheet = np.full((1600, 1100), 235, np.uint8)
    sheet[200:700, 300:800] = _qr(D.SEPARATOR, 500)
    cv2.imwrite(str(d / "sep.png"), sheet)
    cv2.imwrite(str(d / "page.png"), np.full((1600, 1100), 235, np.uint8))
    check("the separator sheet is recognised", D.is_separator(d / "sep.png") and not D.is_separator(d / "page.png"))
    check("a printable sheet is written", D.separator_sheet(d / "s.pdf").stat().st_size > 1000)
    with pikepdf.Pdf.new() as pdf:
        for _ in range(4):
            pdf.add_blank_page(page_size=(200, 300))
        pdf.save(d / "b.pdf")
    parts = D.split(d / "b_documents", "b", {"gray": d / "b.pdf"}, [[0], [2, 3]])
    check("one PDF per document", [len(pikepdf.open(p).pages) for p in parts] == [1, 2])
    check("an export without cuts removes old parts", D.split(d / "b_documents", "b", {"gray": d / "b.pdf"}, []) == [] and not (d / "b_documents").exists())


class Model:
    part, pose = "R", {}


page = np.full((1400, 1000, 3), (215, 228, 232), np.uint8)
for y in range(200, 1100, 45):
    cv2.putText(page, "A line of the printed text on this page", (120, y), cv2.FONT_HERSHEY_DUPLEX, 0.9, (35, 35, 35), 1, cv2.LINE_AA)
cv2.circle(page, (930, 1280), 45, (120, 40, 40), -1)        # a library stamp in the corner
stamp = np.zeros(page.shape[:2], np.uint8)
cv2.circle(stamp, (930, 1280), 48, 255, -1)
out = P._paper_page(Model(), page, stamp, np.full(page.shape[:2], 255, np.uint8), 0.0, {"keep_original": True})
pixel = out[5][1280, 930].astype(int)
check("the stamp stays", pixel[0] - pixel[2] > 40 and out[2].max() == 0)
print("Result:", "all ok" if OK else "FAILED")
