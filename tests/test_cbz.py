"""CBZ with ComicInfo.xml."""
import shutil
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import cv2
import numpy as np

from bookscan.output import cbz

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


tmp = Path(tempfile.mkdtemp())
try:
    pics = []
    for i in range(3):
        f = tmp / f"p{i}.jpg"
        cv2.imwrite(str(f), np.full((40, 30, 3), 50 * i, np.uint8))
        pics.append(str(f))
    out = cbz.build(tmp / "b.cbz", {"title": "Wasser & Brot", "author": "A. Autor; B. Zweit", "year": "2011", "language": "de", "rights": "public domain"}, pics, rtl=True)
    z = zipfile.ZipFile(out)
    check("pictures in order plus ComicInfo.xml", z.namelist() == ["0001.jpg", "0002.jpg", "0003.jpg", "ComicInfo.xml"], z.namelist())
    x = ET.fromstring(z.read("ComicInfo.xml"))
    g = lambda k: x.findtext(k)   # noqa: E731
    check("title is escaped and kept", g("Title") == "Wasser & Brot")
    check("authors, year, language, page count", g("Writer") == "A. Autor, B. Zweit" and g("Year") == "2011" and g("LanguageISO") == "de" and g("PageCount") == "3")
    check("right to left is declared", g("Manga") == "YesAndRightToLeft")
    check("rights end up in the notes", "public domain" in (g("Notes") or ""))
    x2 = ET.fromstring(cbz.comic_info({}, 0))
    check("empty metadata still gives valid XML, left to right", x2.findtext("Manga") == "No" and x2.find("Title") is None)
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
