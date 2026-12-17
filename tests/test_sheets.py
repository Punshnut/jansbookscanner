"""A sheet lying askew becomes a straight page of its true size in the PDF."""
import os
import sys
import tempfile
from pathlib import Path

os.environ["JBS_HOME"] = tempfile.mkdtemp()

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import pikepdf  # noqa: E402

from bookscan.core.project import Project  # noqa: E402
from bookscan.imaging import sheets  # noqa: E402
from bookscan.output.export import export  # noqa: E402

CORNERS = [[1300, 200], [3350, 330], [3200, 3250], [1150, 3100]]


def picture():
    mat = np.full((3456, 4608, 3), 30, np.uint8)
    for x in range(0, 4608, 106):
        cv2.line(mat, (x, 0), (x, 3455), (150, 150, 150), 3)
    for y in range(0, 3456, 106):
        cv2.line(mat, (0, y), (4607, y), (150, 150, 150), 3)
    sheet = np.full((2970, 2100, 3), 235, np.uint8)
    for i in range(14):
        cv2.putText(sheet, "Dear reader, this letter is perfectly ordinary.", (120, 300 + i * 140), 0, 1.9, (30, 30, 30), 4, cv2.LINE_AA)
    m = cv2.getPerspectiveTransform(np.float32([[0, 0], [2100, 0], [2100, 2970], [0, 2970]]), np.float32(CORNERS))
    warped = cv2.warpPerspective(sheet, m, (4608, 3456))
    mask = cv2.warpPerspective(np.full(sheet.shape[:2], 255, np.uint8), m, (4608, 3456))
    mat[mask > 0] = warped[mask > 0]
    return mat


def main():
    ok = True

    def check(name, cond, info=""):
        nonlocal ok
        ok &= bool(cond)
        print("OK  " if cond else "FAIL", name, info)

    img = picture()
    q = sheets.refine(img, sheets.cover_quad(img))
    off = float(np.abs(q - np.float32(CORNERS)).max())
    check("corners within half a millimetre", off <= 5.5, round(off, 1))          # 10 pixels per millimetre here
    check("an A4 sheet is taken for A4", sheets.pick_format(2100, 2970, 10.0) == (210.0, 297.0))
    check("a small one for A6, landscape kept", sheets.pick_format(1480, 1050, 10.0) == (148.0, 105.0))
    check("an odd strip is no format", sheets.pick_format(800, 2900, 10.0) is None)
    p = Project.create("Letter", Path(os.environ["JBS_HOME"]), layout="single")
    p.set_setting("sheet_format", "auto")
    p.add_capture(cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tobytes(), None, "auto", "single", {})
    export(p, variants=("gray",), flipbook=False)
    with pikepdf.open(next((p.root / "pdf").glob("*_gray.pdf"))) as z:
        mm = [float(v) / 72 * 25.4 for v in z.pages[0].mediabox[2:]]
    check("the PDF page is A4", abs(mm[0] - 210) < 0.5 and abs(mm[1] - 297) < 0.5, [round(v, 1) for v in mm])
    md = (p.root / "pdf" / "Letter_fulltext.md").read_text()
    check("its text is read as text, not as a picture", "ordinary" in md and "Figure" not in md and "Abbildung" not in md, md[:200])
    print("Result:", "all ok" if ok else "FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
