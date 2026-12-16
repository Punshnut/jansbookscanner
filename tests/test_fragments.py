"""Test of the fragment double check: stray spots outside text/picture are removed, content stays.

Usage: .venv/bin/python -m tests.test_fragments
"""
from __future__ import annotations

import sys

import cv2
import numpy as np

from bookscan.imaging.pageclean import clean_fragments

from bookscan.imaging import pipeline as P

rng = np.random.default_rng(3)


def page_with_text():
    """Clean synthetic page with body text, running head and folio."""
    img = np.full((2200, 1500, 3), 245, np.uint8)
    for i in range(30):
        cv2.putText(img, "Die Bauern zogen im Fruehjahr durch das Land", (170, 320 + i * 52), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (30, 30, 30), 2)
    cv2.putText(img, "DER BAUERNKRIEG", (170, 130), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (40, 40, 40), 2)
    cv2.putText(img, "114", (740, 2110), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (40, 40, 40), 2)
    return img


def line_starts_kept() -> bool:
    """The first letter of a line sticking out of the measured text block is print, not dirt."""
    img = np.full((2000, 1400, 3), 245, np.uint8)
    for row in range(400, 1500, 60):
        cv2.putText(img, "ein Satz der hier steht und weiter geht", (300, row), 0, 1.2, (20, 20, 20), 2)
    cv2.putText(img, "V", (268, 400), 0, 1.2, (20, 20, 20), 2)
    cv2.circle(img, (80, 900), 9, (20, 20, 20), -1)                       # real dirt far from the text
    out, info = clean_fragments(img, {"text_box": [360, 370, 1250, 1490], "ptype": "text", "mode": "normal"})
    return bool((out[375:405, 268:296] < 120).any() and (out[890:912, 70:92] > 200).all())


def main() -> int:
    bad = 0
    img = page_with_text()
    meas = P.measure_page(img)
    meas.update({"mode": "normal"})
    ref = img.copy()
    # stray fragments: clamp remnant far right, shadow blob bottom left, dots in the margin
    cv2.rectangle(img, (1390, 800), (1450, 880), (20, 20, 20), -1)
    cv2.circle(img, (60, 1900), 28, (30, 30, 30), -1)
    cv2.rectangle(img, (700, 12), (760, 50), (25, 25, 25), -1)
    out, info = P.clean_fragments(img, meas)
    print("removed:", info["removed"], "left:", info["left"])
    for name, (x, y) in {"rechts": (1420, 840), "links unten": (60, 1900), "oben": (730, 30)}.items():
        ok = out[y, x].mean() > 200
        bad += not ok
        print(("OK  " if ok else "FEHL"), "Fragment", name, "entfernt")
    # text, header and folio must stay unchanged
    for name, box in {"Text": (170, 300, 1300, 1900), "Kopfzeile": (170, 100, 700, 140), "Seitenzahl": (730, 2085, 830, 2125)}.items():
        x0, y0, x1, y1 = box
        d = np.abs(out[y0:y1, x0:x1].astype(int) - ref[y0:y1, x0:x1].astype(int)).mean()
        ok = d < 0.5
        bad += not ok
        print(("OK  " if ok else "FAIL"), name, "unchanged", f"{d:.2f}")
    # full-page picture: leave untouched
    meas2 = dict(meas, mode="fullbleed")
    out2, info2 = P.clean_fragments(img, meas2)
    ok = info2["removed"] == 0
    bad += not ok
    print(("OK  " if ok else "FAIL"), "full-bleed is not cleaned")
    if not line_starts_kept():
        print("FAIL line starts kept")
        return 1
    print("OK   line starts kept, dirt removed")
    print("Result:", "all ok" if not bad else f"{bad} failures")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
