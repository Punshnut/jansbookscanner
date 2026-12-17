"""Colour marks: highlighter and coloured underline are found and read, a colour picture and yellowed paper are not marks."""
import tempfile
from pathlib import Path

import cv2
import numpy as np

from bookscan.output import marks

OK = True


def check(what, good):
    global OK
    OK &= bool(good)
    print(("ok  " if good else "FAIL"), what)


page = np.full((2000, 1400, 3), (205, 232, 240), np.uint8)          # yellowed paper
cv2.rectangle(page, (90, 355), (880, 425), (60, 235, 250), -1)        # yellow highlighter
for y, text in ((200, "Nothing is marked in this line."), (400, "The peasants asked for their rights"), (700, "A line with a red stroke under it")):
    cv2.putText(page, text, (100, y), cv2.FONT_HERSHEY_DUPLEX, 1.6, (30, 30, 30), 2, cv2.LINE_AA)
cv2.line(page, (100, 718), (900, 718), (40, 40, 210), 6)
found = marks.find(page)
check("two marks found", len(found) == 2)
check("colours", [m[0] for m in found] == ["yellow", "red"])
check("the stroke is an underline", len(found) == 2 and not found[0][2] and found[1][2])

with tempfile.TemporaryDirectory() as d:
    f = Path(d) / "p.png"
    cv2.imwrite(str(f), page)
    quotes = marks.harvest([("7", f)], "eng")
    print("    ", quotes)
    check("both passages read", len(quotes) == 2 and "peasants" in quotes[0]["text"] and "stroke" in quotes[1]["text"])
    check("page number travels", "p. 7 (yellow)" in marks.markdown("T", quotes))

plate = page.copy()
cv2.rectangle(plate, (100, 900), (1300, 1800), (40, 140, 60), -1)
check("a colour plate gives no marks", marks.find(plate) == [])
check("plain yellowed paper gives none", marks.find(np.full((800, 600, 3), (190, 225, 235), np.uint8)) == [])
print("Result:", "all ok" if OK else "FAILED")
