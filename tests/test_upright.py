"""A capture lying the wrong way round is turned, an upright one is left alone."""
import sys

import cv2
import numpy as np

from bookscan.core.system import have
from bookscan.imaging.upright import turn_of, upright

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


if not have("tesseract"):
    print("SKIP: no tesseract")
    sys.exit(0)
img = np.full((1800, 2400, 3), 236, np.uint8)
words = "the quick brown fox jumps over the lazy dog and runs back into the dark forest again"
for i in range(20):
    cv2.putText(img, words if i % 2 else "Then nothing happened for a very long while, as usual.", (120, 120 + 80 * i),
                cv2.FONT_HERSHEY_COMPLEX, 1.5, (30, 30, 30), 3, cv2.LINE_AA)
flipped = cv2.rotate(img, cv2.ROTATE_180)
check("upright stays", turn_of(img, True) == 0)
check("upside down is turned", turn_of(flipped, False) == 180 and np.array_equal(upright(flipped, False), img))
side = cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
check("a sideways single sheet is turned", turn_of(side, True) == 270, turn_of(side, True))
check("a double page is never turned by a quarter", turn_of(side, False) == 0)
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
