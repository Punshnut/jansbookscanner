"""Pictures as files of their own: a printed picture is cut out, only real captions are attached."""
import sys

from bookscan.output.figures_out import caption_of

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


box = (100, 100, 500, 400)
body = ("and so the story went on", (100, 410, 500, 430))
named = ("Abb. 3: The castle", (120, 436, 400, 456))
check("a line that names itself a caption wins over nearer text", caption_of([body, named], box, 1000) == named[0])
check("running text is no caption", caption_of([body], box, 1000) == "")
check("a caption elsewhere on the page does not belong", caption_of([("Fig. 9", (600, 900, 700, 920))], box, 1000) == "")
from bookscan.output.figures_out import drawings_of, own_number  # noqa: E402

text = [(f"line {i} of the running text", (100, 700 + 60 * i, 800, 740 + 60 * i)) for i in range(4)]
small = ("The castle seen from the river", (150, 420, 550, 448))
check("small print directly below and apart is a caption without saying so", caption_of([small, *text], box, 1000) == small[0])
two = [named, ("continued here", (120, 460, 400, 480))]
check("a caption of two lines is taken whole", caption_of(two, box, 1000) == named[0] + " continued here")
check("the book's own number is read", own_number(named[0]) == "Abb. 3" and own_number("The castle") == "")
import cv2  # noqa: E402
import numpy as np  # noqa: E402

page_ = np.full((1400, 1000, 3), 240, np.uint8)
for i in range(6):
    cv2.line(page_, (200, 500 + 60 * i), (800, 800 - 40 * i), (30, 30, 30), 3)
cv2.rectangle(page_, (200, 480), (800, 860), (30, 30, 30), 3)
found = drawings_of(page_, [], [])
check("a line drawing is found", len(found) == 1 and abs(found[0][0] - 200) < 40 and abs(found[0][3] - 860) < 40, found)
words = [(100, 100 + 50 * i, 900, 130 + 50 * i) for i in range(20)]
plain = np.full((1400, 1000, 3), 240, np.uint8)
for x0, y0, x1, y1 in words:
    cv2.putText(plain, "running text of a page without any picture on it", (x0, y1), 0, 0.9, (30, 30, 30), 2)
check("a page of text has no drawing", drawings_of(plain, words, []) == [], drawings_of(plain, words, []))
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
