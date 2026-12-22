"""Dot leaders are painted over for recognition; words outside any line no longer shift the chemistry fixes."""
import sys

import cv2
import numpy as np

from bookscan.science import chemistry
from bookscan.text import ocr as O

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


img = np.full((200, 800), 235, np.uint8)
cv2.putText(img, "Kette", (20, 100), cv2.FONT_HERSHEY_SIMPLEX, 1.6, 20, 3)
for x in range(260, 700, 14):
    cv2.circle(img, (x, 100), 3, 20, -1)
out, n = O.erase_leaders(img, 272)
check("leader dots erased", n >= 25 and (out[90:110, 300:690] > 200).all(), n)
check("word stays", (out[60:110, 20:200] < 100).any())

few = np.full((100, 400), 235, np.uint8)
for x in (50, 120, 370):
    cv2.circle(few, (x, 50), 3, 20, -1)
check("single dots left alone", O.erase_leaders(few, 272)[1] == 0)

h = O._Hocr()
h.feed("<span class='ocr_page' title='bbox 0 0 100 100'><span class='ocrx_word' title='bbox 1 1 5 5; x_wconf 90'>stray</span>"
       "<span class='ocr_line' title='bbox 0 10 100 20'><span class='ocrx_word' title='bbox 1 10 9 20; x_wconf 90'>H20</span></span></span>")
chemistry.apply(h)
check("chemistry with a word before the first line", h.words[1][0] == "H2O", h.words)
sys.exit(0 if ok else 1)
