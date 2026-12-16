"""Vitrine: the folder to hand on - files, data, word boxes on the page picture, and the viewer script parses."""
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

from bookscan.output import vitrine
from bookscan.text import ocr as O

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


HOCR = """<html><body><div class='ocr_page' title='bbox 0 0 1000 2000'><span class='ocr_line' title='bbox 100 200 900 260'>
<span class='ocrx_word' title='bbox 100 200 400 260; x_wconf 95'>Wasser</span> <span class='ocrx_word' title='bbox 500 200 900 260; x_wconf 95'>Brot</span></span></div></body></html>"""
tmp = Path(tempfile.mkdtemp())
try:
    img = np.full((1600, 1000, 3), 240, np.uint8)
    cv2.imwrite(str(tmp / "c.jpg"), img)
    (tmp / "h.hocr").write_text(HOCR)
    h = O.parse_hocr(tmp / "h.hocr")
    pages = [SimpleNamespace(key="a"), SimpleNamespace(key="b")]
    place = {"dx": 100, "dy": 50, "scale": 1.0, "canvas": [1200, 1800]}
    entries = [{"renders": {"color": str(tmp / "c.jpg")}, "place": place, "flat_size": (1000, 1600)} for _ in pages]
    idx = vitrine.build(tmp / "v", {"title": "Wasser <&> Brot", "author": "A. Autor", "year": "2011", "language": "de", "rights": "public domain"},
                        pages, entries, {"a": h}, [("12", 1.0), (None, 0.0)], (1200, 1800), [("Kapitel", 0)], width=500)
    check("index.html and data.js exist", idx.is_file() and (tmp / "v" / "data.js").is_file())
    check("a reduced picture per page", len(list((tmp / "v" / "p").glob("*.jpg"))) == 2 and cv2.imread(str(tmp / "v" / "p" / "0001.jpg")).shape[1] == 500)
    data = json.loads((tmp / "v" / "data.js").read_text().split("=", 1)[1].rstrip(";"))
    check("data has title, rights, labels, text and chapters", data["title"] and data["rights"] == "public domain" and data["pages"][0]["l"] == "12"
          and data["pages"][0]["t"] == "Wasser Brot" and data["toc"] == [["Kapitel", 1]], data)
    check("German texts for a German book", data["ui"]["search"] == "Im Buch suchen")
    w = (tmp / "v" / "w" / "0001.js").read_text()
    words = json.loads("[" + w[len("W(1,"):-2] + "]")[0]
    # word 'Wasser' bbox x 100..400 of 1000 flat px, y 200..260 of 2000 (hOCR page 1000x2000, flat 1000x1600): canvas 1200x1800
    x0 = round(10000 * (100 + 100 / 1000 * 1000) / 1200)
    y0 = round(10000 * (50 + 200 / 2000 * 1600) / 1800)
    check("word box is mapped onto the page picture", words[0][0] == "Wasser" and abs(words[0][1] - x0) <= 1 and abs(words[0][2] - y0) <= 1, (words[0], x0, y0))
    from bookscan.text.register import Link
    idx2 = vitrine.build(tmp / "v2", {"title": "T"}, pages, entries, {"a": h}, [("12", 1.0), (None, 0.0)], (1200, 1800), None, width=500, links=[Link(0, (100, 200, 400, 260), 1, "ref")])
    w2 = (tmp / "v2" / "w" / "0001.js").read_text()
    lk = json.loads("[" + w2[len("W(1,"):-2] + "]")[1]
    check("a page-number link becomes a clickable box leading to page 2", len(lk) == 1 and lk[0][4] == 2 and lk[0][0] > 0, lk)
    check("page without OCR has no word file", not (tmp / "v" / "w" / "0002.js").exists())
    html = idx.read_text()
    check("title is escaped in the HTML", "Wasser &lt;&&gt; Brot" in html or "Wasser &lt;&" in html)
    js = html.split("<script>")[1].split("</script>")[0]
    (tmp / "v.js").write_text(js)
    r = subprocess.run(["node", "--check", str(tmp / "v.js")], capture_output=True, text=True) if shutil.which("node") else None
    check("viewer script parses", r is None or r.returncode == 0, r.stderr if r else "")
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
