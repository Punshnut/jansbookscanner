"""Rests of the background on a finished page, the column of print despite a speck, and the order of front and back cover."""
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bookscan.imaging import layout as L, render as R  # noqa: E402
from bookscan.output.export import book_order  # noqa: E402

bad = 0


def check(name, ok, detail=""):
    global bad
    bad += not ok
    print("OK  " if ok else "FAIL", name, "" if ok else detail)


page = np.full((2200, 1600, 3), 235, np.uint8)
for y in range(250, 1750, 60):
    cv2.putText(page, "und leistet keine Fronarbeit mehr der Unterschied", (420, y), cv2.FONT_HERSHEY_SIMPLEX, 1.3, (20, 20, 20), 3)
clean = L.measure_page(page)["text_box"]
dirty = page.copy()
cv2.rectangle(dirty, (60, 900), (68, 912), (10, 10, 10), -1)             # a speck far left of the column
box = L.measure_page(dirty)["text_box"]
check("a speck does not widen the column of print", abs(box[0] - clean[0]) < 20, f"{box} {clean}")
cv2.rectangle(dirty, (500, 2090), (1100, 2125), (0, 0, 0), -1)           # a black bar pulled in from the mat
cv2.rectangle(dirty, (20, 300), (45, 1500), (15, 15, 15), -1)            # the page stack at the edge
out = R.wipe_margin_fragments(dirty, box)
check("a black bar in the foot and a stripe at the edge go", out[2105, 800].min() > 200 and out[900, 30].min() > 200)
check("the print stays as it was", bool((out[200:1800, 420:1500] == dirty[200:1800, 420:1500]).all()))


class Pg:
    def __init__(self, key, **ov):
        self.key, self.overrides = key, ov


order, names = book_order([Pg("back", mode="cover", cover_side="back"), Pg("p1"), Pg("front", mode="cover", cover_side="front")])
check("the front cover comes first, however they were scanned", [p.key for p in order] == ["front", "p1", "back"], [p.key for p in order])
order, _ = book_order([Pg("a", mode="cover"), Pg("p1"), Pg("b", mode="cover")])
check("without that knowledge the order of scanning counts", [p.key for p in order] == ["a", "p1", "b"])
from bookscan.text import toc as T  # noqa: E402

lone = [T.Entry("EINFÜHRUNG", "i", 0)] + [T.Entry(str(n), str(n), 0) for n in (15, 21, 27, 35)]
check("a lone roman digit among page numbers is dropped", T.drop_misread_numbers(lone)[0].number == "")
front = [T.Entry("Vorwort", "v", 0), T.Entry("Dank", "x", 0)] + [T.Entry(str(n), str(n), 0) for n in (1, 5, 9, 12)]
check("real front matter numbers stay", T.drop_misread_numbers(front)[0].number == "v")
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
