"""Blacking out takes effect at once: the page is painted over and everything made from it before is gone."""
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

from bookscan.output import cleared
from bookscan.imaging import redact

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp) / "Book"
    other = Path(tmp) / "out"
    files = ["cache/ocr/s000001_L.hocr", "cache/ocr/s000001_L_text.pdf", "cache/render/s000001_L_color.jpg", "cache/preview/s000001_L_color.jpg",
             "debug/s000001_x_geo.jpg", "debug/overlay.jpg", "pdf/Book_gray.pdf", "pdf/Book_fulltext.md", "pdf/Book_tables/table001.csv", "cache/science.json"]
    keep = ["cache/ocr/s000001_R.hocr", "raw/s00/s000001_x.jpg", "pdf/Book.jbs", "pdf/Other.pdf"]
    for f in files + keep:
        (root / f).parent.mkdir(parents=True, exist_ok=True)
        (root / f).write_text("secret")
    (other / "Book").mkdir(parents=True)
    (other / "Book" / "Book_gray.pdf").write_text("secret")
    flat = root / "cache" / "processed" / "s000001_L_flat.jpg"
    flat.parent.mkdir(parents=True)
    cv2.imwrite(str(flat), np.full((200, 200, 3), 230, np.uint8))
    cleared.purge(root, "Book", "s000001_L", [[0.25, 0.25, 0.75, 0.75]], "raw/s00/s000001_x.jpg", str(other))
    img = cv2.imread(str(flat))
    check("the page is painted over", img[60:140, 60:140].max() < 25 and img[10, 10].min() > 200)
    left = [f for f in files if (root / f).exists()]
    check("derived files are gone", not left, left)
    check("the copy in the export folder too", not (other / "Book" / "Book_gray.pdf").exists())
    check("raw picture, archive and other pages stay", all((root / f).exists() for f in keep))


class H:
    page = (0, 0, 100, 100)
    words = [("secret", 90, 30, 30, 60, 40)]


class P:
    key, overrides = "k", {"redact": [[0.25, 0.25, 0.75, 0.75]]}


check("a word under the black is noticed", redact.leaks([P()], {"k": H()}) == ["k"])
P.overrides = {"redact": [[0.8, 0.8, 0.9, 0.9]]}
check("a word beside it is not", redact.leaks([P()], {"k": H()}) == [])
from bookscan.text import figures_text  # noqa: E402
check("the black is no picture of the book", figures_text._blacked_out((0.05, 0.36, 0.3, 0.53), [[0.053, 0.367, 0.294, 0.524]]))
check("a picture with a small black spot stays one", not figures_text._blacked_out((0.1, 0.1, 0.9, 0.9), [[0.4, 0.4, 0.6, 0.5]]))
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
