"""A running head is found on a flat that shows more than the page (the mat beside the page), and marks of the mat above the head are not the top of the text."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.imaging.layout import measure_page  # noqa: E402


def flat(ruler: bool):
    img = np.full((1600, 1400, 3), 240, np.uint8)
    x0, x1 = 560, 1200                       # the page stands in the right part of the flat; the left part is the mat
    if ruler:
        img[40:90, 700:1300] = 40             # a dark mark of the mat's ruler above the page
    rng = np.random.default_rng(1)
    def line(y, a, b):                       # a line of "print": small dark blocks
        for x in range(a, b, 14):
            if rng.random() > 0.15:
                img[y:y + 14, x:x + 9] = 20
    line(250, x0, x0 + 60)                   # page number at one end of the head
    line(250, x1 - 300, x1)                  # title at the other end
    for k in range(18):
        line(380 + k * 40, x0, x1)           # body lines
    return img


for ruler in (False, True):
    m = measure_page(flat(ruler))
    ok = bool(m["header"]) and abs(m["header"][1] - 250) < 12 and m["text_box"][1] > 200
    print("OK  " if ok else "FAIL", "head found" + (" below marks of the mat" if ruler else " on a narrow page"), m["header"], m["text_box"])
    if not ok:
        sys.exit(1)
# a short head (page number and the short title of the chapter, "296 | EPILOG") stands apart from the body: it is the head, and the page is held by it
img = np.full((1600, 1400, 3), 240, np.uint8)
rng = np.random.default_rng(2)
for a, b, y in [(300, 420, 150)] + [(300, 1200, 380 + k * 40) for k in range(18)]:
    for x in range(a, b, 14):
        if rng.random() > 0.15:
            img[y:y + 14, x:x + 9] = 20
m = measure_page(img)
ok = bool(m["header"]) and abs(m["header"][1] - 150) < 12
print("OK  " if ok else "FAIL", "a short head standing apart is the head", m["header"], m["text_box"])
if not ok:
    sys.exit(1)
print("Result: all ok")
