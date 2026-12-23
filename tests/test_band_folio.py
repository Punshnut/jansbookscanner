"""A page number in white on a dark head band is read from the band itself (the word recognition skips inverted print)."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import cv2  # noqa: E402
import numpy as np  # noqa: E402

from bookscan.text import ocr as O  # noqa: E402

d = Path(tempfile.mkdtemp())
img = np.full((2400, 1700), 240, np.uint8)
img[20:100, :] = 110                                              # the band
cv2.putText(img, "142", (330, 80), cv2.FONT_HERSHEY_SIMPLEX, 1.6, 255, 3)
cv2.putText(img, "9  Electronic cash", (560, 80), cv2.FONT_HERSHEY_SIMPLEX, 1.3, 255, 2)
for y in range(300, 2000, 50):
    cv2.putText(img, "Text of the page body goes here", (250, y), cv2.FONT_HERSHEY_SIMPLEX, 1.0, 20, 2)
cv2.imwrite(str(d / "left.jpg"), img)
plain = np.full((2400, 1700), 240, np.uint8)
cv2.imwrite(str(d / "plain.jpg"), plain)
a = O.band_folio(d / "left.jpg", "L", d / "a.txt")
b = O.band_folio(d / "plain.jpg", "L", d / "b.txt")
checks = [("the number at the outer end of the band", a[0] == "142" and a[1] > 0.75), ("no band, no number", b == (None, 0.0))]
bad = 0
for n, ok in checks:
    print("OK  " if ok else "FAIL", n)
    bad += not ok
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
