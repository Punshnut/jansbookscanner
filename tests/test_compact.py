"""Compact PDF page: mask over small background - size, structure, and (with Ghostscript) that the letters come out black on paper."""
import shutil
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np
import pikepdf
from PIL import Image

from bookscan.output import compact

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


tmp = Path(tempfile.mkdtemp())
try:
    W, H = 1200, 1600                                           # colour render at 300 dpi
    col = np.full((H, W, 3), (210, 225, 235), np.uint8)         # yellowish paper (BGR)
    bw = np.full((H * 2, W * 2), 255, np.uint8)                 # black-and-white at 600 dpi
    for k in range(20):
        y = 150 + k * 60
        cv2.putText(col, "Wasser und Brot", (120, y), cv2.FONT_HERSHEY_SIMPLEX, 1.3, (20, 20, 20), 2, cv2.LINE_AA)
        cv2.putText(bw, "Wasser und Brot", (240, 2 * y), cv2.FONT_HERSHEY_SIMPLEX, 2.6, 0, 4)
    cp, bp = tmp / "c.jpg", tmp / "b.png"
    cv2.imwrite(str(cp), col, [cv2.IMWRITE_JPEG_QUALITY, 90])
    Image.fromarray(bw).convert("1").save(bp)
    r = {"color": str(cp), "bw": str(bp), "dpi_color": 300.0}
    check("plain text page is usable", compact.usable({"ptype": "text", "image_boxes": []}, r))
    check("a text page with a picture is split too (the picture stays whole on top)", compact.usable({"ptype": "mixed", "image_boxes": [[0, 0, 1, 1]]}, r))
    check("a map or plate stays one image", not compact.usable({"ptype": "mixed", "mode": "fullbleed"}, r))
    check("image page is not", not compact.usable({"ptype": "image"}, r))
    pdf = pikepdf.new()
    compact.page(pdf, r, 300.0)
    out = tmp / "c.pdf"
    pdf.save(out)
    plain = tmp / "plain.pdf"
    import img2pdf
    plain.write_bytes(img2pdf.convert(str(cp), layout_fun=img2pdf.get_fixed_dpi_layout_fun((300, 300))))
    check("compact page is far smaller than the colour page", out.stat().st_size < plain.stat().st_size / 4, (out.stat().st_size, plain.stat().st_size))
    with pikepdf.open(out) as d:
        box = [float(x) for x in d.pages[0].MediaBox]
        xo = d.pages[0].Resources.XObject
        check("page size follows the colour render", abs(box[2] - W * 72 / 300) < 0.1 and abs(box[3] - H * 72 / 300) < 0.1, box)
        check("mask is an image mask with CCITT", bool(xo.Fg.ImageMask) and "CCITT" in str(xo.Fg.Filter), (xo.Fg.get("/Filter")))
    gs = shutil.which("gs")
    if gs:
        png = tmp / "o.png"
        subprocess.run([gs, "-q", "-dNOPAUSE", "-dBATCH", "-sDEVICE=png16m", "-r150", f"-sOutputFile={png}", str(out)], check=True, timeout=60)
        o = cv2.imread(str(png))
        g = cv2.cvtColor(o, cv2.COLOR_BGR2GRAY)
        paper = np.median(o.reshape(-1, 3), axis=0)
        check("paper keeps its tone", abs(paper[2] - 235) < 12 and abs(paper[0] - 210) < 12, paper)
        check("letters are black", (g < 60).sum() > 3000, int((g < 60).sum()))
    else:
        print("skip  Ghostscript not found: page not rendered")
    r2 = {**r, "bw": str(tmp / "other.png")}
    Image.fromarray(np.full((300, 900), 255, np.uint8)).convert("1").save(r2["bw"])
    try:
        compact.page(pikepdf.new(), r2, 300.0); check("mismatching renders are refused", False)
    except ValueError:
        check("mismatching renders are refused", True)
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
