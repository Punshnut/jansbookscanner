"""The mat's ruler above a page of pictures goes (a low, sparse strip of marks that ends in paper); a picture that fills the top of the page does not."""
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.imaging.pageclean import wipe_ruler_strips  # noqa: E402


def page(top: str):
    img = np.full((2400, 1800, 3), 246, np.uint8)
    if top == "ruler":                                   # ticks and a line, then paper, then a picture
        img[40:46, 100:1700] = 40
        for x in range(100, 1700, 24):
            img[22:46, x:x + 3] = 40
    elif top == "picture":                               # a picture that runs through the top band and on
        img[20:900, 200:1600] = 90
    img[1000:1900, 200:1600] = 90                        # the picture below (the page is one of pictures)
    return img


bad = 0
a, n = wipe_ruler_strips(page("ruler"), strict=True)
ok = n == 1 and a[:80].min() > 200 and a[1200, 800, 0] < 120
print("OK  " if ok else "FAIL", "a strip of ticks above a picture page is wiped, the picture stays")
bad += not ok
b, n = wipe_ruler_strips(page("picture"), strict=True)
ok = n == 0 and b[300, 800, 0] < 120
print("OK  " if ok else "FAIL", "a picture that fills the top of the page is not wiped")
bad += not ok
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
