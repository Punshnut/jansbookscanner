"""Printable calibration mat: valid PDF, right size, and the program reads its grid period back (if Ghostscript is there)."""
import shutil
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np
import pikepdf

from bookscan.imaging import objects
from bookscan.output import mat

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


tmp = Path(tempfile.mkdtemp())
try:
    f = mat.build(tmp / "m.pdf", "a3")
    with pikepdf.open(f) as pdf:
        box = [float(x) for x in pdf.pages[0].MediaBox]
    check("A3 landscape size", abs(box[2] / mat.MM - 420) < 0.1 and abs(box[3] / mat.MM - 297) < 0.1, box)
    check("A4 and letter build", mat.build(tmp / "a4.pdf", "a4").is_file() and mat.build(tmp / "l.pdf", "letter").is_file())
    gs = shutil.which("gs")
    if gs:
        png = tmp / "m.png"
        subprocess.run([gs, "-q", "-dNOPAUSE", "-dBATCH", "-sDEVICE=png16m", "-r50", f"-sOutputFile={png}", str(f)], check=True, timeout=60)
        img = cv2.imread(str(png))
        h, w = img.shape[:2]
        px_per_mm = w / 420
        paper = np.zeros((h, w), np.uint8)            # no book: nothing covered
        small = img[: int(h * 0.8)]                   # leave out the strip with the scale bar and the wedge
        per = objects.mat_grid_period(small, paper[: small.shape[0]])
        check("program reads the grid period (10 mm)", per is not None and abs(per / px_per_mm - 10) < 0.5, (per, px_per_mm))
    else:
        print("skip  Ghostscript not found: grid period not read back")
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
