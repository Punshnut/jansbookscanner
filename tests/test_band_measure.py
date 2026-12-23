"""A printed head band is no text: the type area starts at the first line of the body whether the band lies at the very top (cut by the
page edge) or a little lower, so that every page of a book is placed by the same thing."""
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.imaging import layout as L  # noqa: E402


def page(band_y: int | None, body_y: int = 420):
    img = np.full((2000, 1400, 3), 242, np.uint8)
    if band_y is not None:
        cv2.rectangle(img, (0, band_y), (1399, band_y + 70), (110, 110, 110), -1)
        cv2.putText(img, "3.8 The one-time pad", (500, band_y + 50), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (235, 235, 235), 2)
    for k in range(30):
        y = body_y + k * 46
        for x in range(160, 1240, 70):
            cv2.putText(img, "wxyz", (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (20, 20, 20), 2)
    return img


def main() -> int:
    tops = {name: L.measure_page(page(by))["text_box"][1] for name, by in (("no band", None), ("band cut at the edge", 20), ("band below the edge", 100))}
    ref = tops["no band"]
    checks = [(f"{name}: top {t} within 12 px of {ref}", abs(t - ref) <= 12) for name, t in tops.items()]
    band = L._head_band(cv2.cvtColor(cv2.resize(page(20), (700, 1000)), cv2.COLOR_BGR2GRAY))
    checks.append(("the band is found", band is not None and band[1] - band[0] >= 10))
    full = np.full((1000, 700), 90, np.uint8)
    checks.append(("a dark picture is no band", L._head_band(full) is None))
    bad = 0
    for name, ok in checks:
        print("OK  " if ok else "FAIL", name)
        bad += not ok
    print("Result:", "all ok" if not bad else f"{bad} failures")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
