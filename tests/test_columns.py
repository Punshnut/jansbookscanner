"""One or two text columns on a page: found from the gap between the print blocks."""
import cv2
import numpy as np

from bookscan.imaging.pageclean import text_columns

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


rng = np.random.default_rng(3)


def page(columns: int, picture: bool = False):
    """Synthetic page with one or two text columns."""
    img = np.full((1400, 1000, 3), 245, np.uint8)
    xs = [(100, 900)] if columns == 1 else [(100, 470), (530, 900)]
    for x0, x1 in xs:
        for row in range(48):
            y = 120 + row * 24
            x = x0
            while x < x1 - 30:
                w = int(rng.integers(20, 70))
                cv2.rectangle(img, (x, y), (min(x + w, x1), y + 12), (25, 25, 25), -1)
                x += w + 10
    if picture:
        cv2.rectangle(img, (300, 500), (700, 800), (120, 90, 60), -1)
    return img


check("one column", text_columns(page(1))["columns"] == 1, text_columns(page(1)))
two = text_columns(page(2))
check("two columns with the gap in the middle", two["columns"] == 2 and 0.44 < sum(two["gap"]) / 2 < 0.56, two)
margin = np.full((1400, 1000, 3), 245, np.uint8)
for row in range(48):
    cv2.rectangle(margin, (100, 120 + row * 24), (460, 132 + row * 24), (25, 25, 25), -1)       # text only in the left half: a margin, not two columns
check("text on one side only is not two columns", text_columns(margin)["columns"] == 1)
print("Result:", "all ok" if ok else "FAILED")
raise SystemExit(0 if ok else 1)
