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
print("Result:", "all ok" if OK else "FAILED")
