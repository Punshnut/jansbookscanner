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
plate = np.full((900, 700, 3), 235, np.uint8)
cv2.rectangle(plate, (200, 200), (500, 600), (60, 120, 40), -1)          # the picture
cv2.rectangle(plate, (0, 500), (120, 640), (110, 140, 200), -1)          # a finger from the left, skin coloured
out = R.clear_around_plate(plate)
check("a finger at the side of a plate becomes paper", out[570, 40].min() > 200 and bool((out[200:600, 200:500] == plate[200:600, 200:500]).all()))
edge_map = np.full((900, 700, 3), (200, 190, 140), np.uint8)
check("a map printed to the edge stays as it is", bool((R.clear_around_plate(edge_map) == edge_map).all()))
cover = np.full((900, 600, 3), (140, 70, 30), np.uint8)
cv2.rectangle(cover, (0, 500), (70, 540), (25, 25, 25), -1)              # the arm of a clamp
cv2.rectangle(cover, (40, 495), (80, 545), (20, 20, 220), -1)            # its red jaws
check("a clamp on a plain cover is filled", R.remove_clamps(cover)[520, 40].tolist()[2] < 90)
art = cover.copy()
for y in range(440, 620, 12):
    cv2.line(art, (0, y), (200, y + 40), (255, 255, 255), 4)             # lettering around it
cv2.rectangle(art, (40, 495), (80, 545), (20, 20, 220), -1)
check("on a picture nothing is painted over", bool((R.remove_clamps(art) == art).all()))
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
