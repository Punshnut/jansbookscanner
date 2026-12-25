"""A hand in the margin is not protected as a picture, and a stripe at the page edge does not count as a column of text."""
import numpy as np

from bookscan.imaging import pipeline as P

OK = True


def check(what, good):
    global OK
    OK &= bool(good)
    print(("ok  " if good else "FAIL"), what)


def mask(*boxes):
    m = np.zeros((1000, 1000), np.uint8)
    for x0, y0, x1, y1 in boxes:
        m[y0:y1, x0:x1] = 255
    return m


thumb, fill, around = mask((880, 500, 960, 700)), mask((850, 480, 1000, 720)), mask((860, 490, 990, 710))
check("a \"picture\" that is the thumb and its surroundings is dropped", P.pictures_without_hands(around, thumb, fill).max() == 0)
painting = mask((100, 100, 900, 800))
check("a painting a finger reaches into stays", P.pictures_without_hands(painting, thumb, fill).max() == 255)

text = mask(*[(100, y, 620, y + 12) for y in range(80, 920, 30)])
stripe = text | mask((915, 0, 922, 1000))
out = P.outside_type_area(fill, stripe, "R")
check("the stripe at the edge does not block the fill", (out > 0).sum() > 0.9 * (fill > 0).sum())
wide = mask(*[(100, y, 940, y + 12) for y in range(80, 920, 30)])
check("print up to the edge still does", P.outside_type_area(fill, wide, "R")[:, :940].max() == 0)
# the margins of a page are measured inside its text block: ink of the mat or a hand beside it is no margin
from bookscan.imaging import geometry as G
import numpy as np
bw = np.zeros((600, 900), np.uint8)
for y in range(40, 560, 12):
    bw[y:y + 4, 100:500] = 255
bw[:, 700:900:6] = 255                                       # a grid beside the page
span = G._text_columns(bw)
check("the text columns end at the text, not at the mat beside it", span is not None and 80 <= span[0] <= 100 and 500 <= span[1] <= 540)
import cv2
def lines_page(tilt):
    img = np.full((1600, 1100, 3), 240, np.uint8)
    for y in range(80, 1500, 40):
        for x in range(120, 980, 14):
            yy = y + int(tilt * (x - 550))
            cv2.rectangle(img, (x, yy), (x + 8, yy + 16), (20, 20, 20), -1)
    return img
check("level lines: no tilted places", G.line_tilt(lines_page(0.0))["bad"] == 0)
check("lines tilted by 4 degrees are counted", G.line_tilt(lines_page(0.07))["bad"] >= 3)
print("Result:", "all ok" if OK else "FAILED")
