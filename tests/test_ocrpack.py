"""hOCR zip and the page-by-page text with separator lines."""
import shutil
import tempfile
import zipfile
from pathlib import Path
from types import SimpleNamespace

from bookscan.output import ocrpack
from bookscan.text import ocr as O

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


HOCR = """<html><body><div class='ocr_page' title='bbox 0 0 1000 1400'>
<span class='ocr_line' title='bbox 100 100 900 140'><span class='ocrx_word' title='bbox 100 100 300 140; x_wconf 95'>Hello</span> <span class='ocrx_word' title='bbox 320 100 500 140; x_wconf 95'>world</span></span>
<span class='ocr_line' title='bbox 100 160 900 200'><span class='ocrx_word' title='bbox 100 160 300 200; x_wconf 95'>second</span> <span class='ocrx_word' title='bbox 320 160 500 200; x_wconf 95'>line</span></span>
</div></body></html>"""
tmp = Path(tempfile.mkdtemp())
try:
    pages = [SimpleNamespace(key="a"), SimpleNamespace(key="b"), SimpleNamespace(key="c")]
    ocr_out = {}
    hocrs = {}
    for p in pages[:2]:                                  # the third page was not read
        base = tmp / p.key
        base.with_suffix(".hocr").write_text(HOCR)
        ocr_out[p.key] = base.with_suffix(".pdf")
        hocrs[p.key] = O.parse_hocr(base.with_suffix(".hocr"))
    labels = [("12", 1.0), ("iv/2", 1.0), (None, 0.0)]
    z = ocrpack.hocr_zip(tmp / "o.zip", pages, ocr_out, labels)
    names = sorted(zipfile.ZipFile(z).namelist())
    check("hocr zip holds the pages that were read, numbered in book order", names == ["README.txt", "hocr/0001_12.hocr", "hocr/0002_iv2.hocr"], names)
    check("nothing read: no zip", ocrpack.hocr_zip(tmp / "e.zip", pages, {}, labels) is None and not (tmp / "e.zip").exists())
    t = ocrpack.pages_text(pages, hocrs, labels)
    check("text has a separator line per read page", t.count("-----File: ") == 2 and "-----File: 0001.png-----" in t and "-----File: 0002.png-----" in t, t)
    check("text of the page follows its separator", "Hello world" in t.split("-----File: 0002")[0], t)
    import cv2
    import numpy as np
    pic = tmp / "g.jpg"
    cv2.imwrite(str(pic), np.full((20, 20, 3), 200, np.uint8))
    entries = [{"renders": {"gray": str(pic)}} for _ in pages]
    z2 = ocrpack.proof_zip(tmp / "proof.zip", pages, entries, hocrs, labels)
    zf = zipfile.ZipFile(z2)
    names = set(zf.namelist())
    check("correction package: picture and text per page, book.txt", {"images/0001.jpg", "text/0003.txt", "book.txt", "README.txt"} <= names, names)
    check("book.txt names the jpg pictures", "-----File: 0001.jpg-----" in zf.read("book.txt").decode() and "Hello world" in zf.read("text/0001.txt").decode())
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
