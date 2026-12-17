"""Search hits carry a citation and a picture of the place; a retake is compared with the picture it replaces."""
import tempfile
from pathlib import Path

import cv2
import numpy as np

from bookscan.capture import quality as Q
from bookscan.core.project import Project
from bookscan.output import library as LB

OK = True


def check(what, good):
    global OK
    OK &= bool(good)
    print(("ok  " if good else "FAIL"), what)


with tempfile.TemporaryDirectory() as d:
    root = Path(d) / "Buch"
    p = Project(root)
    p.set_meta("title", "Der Bauernkrieg")
    p.set_meta("language", "deu")
    p.db.commit()
    p.db.close()
    (root / "pdf" / "Buch_fulltext.md").write_text("<!-- Page 7 -->\n\nNothing here.\n\n<!-- Page 8 -->\n\nThe peasants asked for their rights.\n")
    hits = LB.cite_hits(LB.search("peasants", Path(d)), Path(d))
    check("one hit on the second page", len(hits) == 1 and hits[0]["page"] == "8" and hits[0]["index"] == 1)
    check("with a citation", "Der Bauernkrieg" in hits[0]["cite"] and "8" in hits[0]["cite"])
    img = np.full((600, 900), 255, np.uint8)
    cv2.putText(img, "The peasants asked", (50, 300), cv2.FONT_HERSHEY_DUPLEX, 1.5, 0, 2)
    cv2.imwrite(str(root / "cache" / "processed" / "k_flat.jpg"), cv2.resize(img, None, fx=2, fy=2))      # read at half this size
    (root / "cache" / "ocr" / "k.hocr").write_text(
        "<div class='ocr_page' title='bbox 0 0 900 600'><p class='ocr_par'><span class='ocr_line' title='bbox 50 270 520 310'>"
        "<span class='ocrx_word' title='bbox 50 270 130 310; x_wconf 90'>The</span> <span class='ocrx_word' title='bbox 150 270 340 310; x_wconf 90'>peasants</span></span></p></div>")
    data = LB.hit_picture(root, "k", "peasants")
    check("a picture of the place", data is not None and data[:2] == b"\xff\xd8")
    check("no picture for another word", LB.hit_picture(root, "k", "emperor") is None)

page = np.full((720, 1280, 3), 225, np.uint8)
for y in range(120, 640, 40):
    cv2.putText(page, "Lines of a printed page to measure sharpness", (150, y), cv2.FONT_HERSHEY_DUPLEX, 1.0, (30, 30, 30), 1, cv2.LINE_AA)
soft = cv2.GaussianBlur(page, (0, 0), 1.5)
check("a blurred retake is softer", Q.compare(page, soft) == "softer")
check("the other way round sharper", Q.compare(soft, page) == "sharper")
check("the same picture the same", Q.compare(page, page) == "same")
print("Result:", "all ok" if OK else "FAILED")
