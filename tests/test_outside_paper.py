"""The black mat with its ruler at the border of a straightened page becomes paper; what is printed there stays.

Usage: .venv/bin/python -m tests.test_outside_paper
"""
import sys

import cv2
import numpy as np

from bookscan.imaging.pageclean import outside_to_paper

H, W, PAPER = 1400, 1000, 240
ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


def page():
    img = np.full((H, W, 3), PAPER, np.uint8)
    for y in range(200, 1200, 40):
        cv2.putText(img, "the quick brown fox jumps over", (120, y), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (30, 30, 30), 2)
    return img, np.full((H, W), 255, np.uint8)


def ink(img):
    return float((img.mean(axis=2) < 200).mean())


# the mat at the right border: black with white numerals and ticks
img, pm = page()
img[:, 950:] = 20
for y in range(40, H, 60):
    cv2.putText(img, str(y // 60), (956, y), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (250, 250, 250), 2)
pm[:, 950:] = 0
out = outside_to_paper(img, pm, img)
check("a black strip with white numerals becomes paper", ink(out[:, 950:]) < 0.002, ink(out[:, 950:]))
check("the page beside it is untouched", np.array_equal(out[:, :940], img[:, :940]))

# the rim of the mat is soft: between black and paper lie a few grey pixels
img, pm = page()
img[:40] = 20
img[40:43] = np.array([70, 110, 160])[:, None, None]
pm[:42] = 0
out = outside_to_paper(img, pm, img)
check("the soft rim of the mat leaves no line", ink(out[:60]) == 0, ink(out[:60]))

# a printed grey head band the mask takes for the outside
img, pm = page()
img[:70] = 120
cv2.putText(img, "KAPITEL 3", (400, 50), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (250, 250, 250), 3)
pm[:70] = 0
out = outside_to_paper(img, pm, img)
check("a printed grey band stays", np.abs(out.astype(int) - img).max() == 0, int(np.abs(out.astype(int) - img).max()))

# the same band with dark specks along its white letters (sharpening makes them) and the black mat above it
img, pm = page()
img[:90] = 105
img[:20] = 20
for x in range(420, 600, 15):
    img[55:60, x:x + 6] = 40
pm[:90] = 0
out = outside_to_paper(img, pm, img)
check("dark specks in a printed band are no mat", np.array_equal(out[30:], img[30:]), int((out[30:] != img[30:]).any(axis=2).sum()))
check("the mat above the band goes", ink(out[:18]) == 0, ink(out[:18]))

# a dark photograph up to the border: it belongs to the page
img, pm = page()
img[900:, 500:] = 35
out = outside_to_paper(img, pm, img)
check("a dark picture inside the mask stays, up to the border", np.array_equal(out, img))

# a gap in the mask that does not reach the border
img, pm = page()
img[600:700, 300:500] = 15
pm[600:700, 300:500] = 0
out = outside_to_paper(img, pm, img)
check("a hole in the middle of the mask is not touched", np.array_equal(out, img))
check("without a mask nothing happens", outside_to_paper(img, None, img) is img)
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
