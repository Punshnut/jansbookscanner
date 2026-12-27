"""What is not a picture of the book: a strip of the underlay, a hand."""
import sys

import cv2
import numpy as np

from bookscan.output.figures_out import litter, sliver

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


band = np.full((340, 900, 3), 250, np.uint8)
band[0:30, 100:600] = 20                                   # a dark strip at the top edge, the rest blank
check("a strip at one end is litter", litter(band) == "band")
drawing = np.full((340, 900, 3), 250, np.uint8)
cv2.rectangle(drawing, (100, 60), (800, 300), (20, 20, 20), 6)
cv2.line(drawing, (100, 180), (800, 180), (20, 20, 20), 6)
check("a drawing with ink all over is not", litter(drawing) == "")
rng = np.random.default_rng(2)
hand = np.zeros((400, 300, 3), np.uint8)
hand[:] = (120, 150, 205)                                  # BGR: an even skin tone
hand = np.clip(hand + rng.normal(0, 6, hand.shape), 0, 255).astype(np.uint8)
check("an even skin tone is a hand", litter(hand) == "skin")
painting = np.zeros((400, 300, 3), np.uint8)
painting[:, :100] = (120, 150, 205)
painting[:, 100:200] = (60, 120, 70)
painting[:, 200:] = (170, 90, 60)
painting[::7] = (20, 30, 40)
check("a picture with many colours is not", litter(painting) == "")
check("a thin strip at the page edge is the neighbour's rim", sliver((0, 100, 40, 900), (1000, 1400)))
check("a picture at the edge that is wide enough stays", not sliver((0, 100, 400, 900), (1000, 1400)))
check("a narrow picture in the middle stays", not sliver((400, 100, 440, 900), (1000, 1400)))
check("a strip along the bottom edge is a rim too", sliver((50, 1370, 950, 1400), (1000, 1400)))
sys.exit(0 if ok else 1)
