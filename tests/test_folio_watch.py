"""Skipped pages are noticed from the numbers, a misread is not."""
import sys
from types import SimpleNamespace as NS

import cv2
import numpy as np

from bookscan.capture.folio_watch import FolioWatch, _digits, choose, from_book

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


def run(numbers):
    w = FolioWatch()
    return [s for s in (w.seen(n) for n in numbers) if s]


check("in order: nothing", run([10, 12, 14, 16]) == [])
check("one double page passed over", run([82, 86, 88]) == [[84, 85]], run([82, 86, 88]))
check("unreadable pages in between are counted", run([10, None, 14]) == [] and run([10, None, 18]) == [[14, 15, 16, 17]])
check("a single misread stays silent", run([72, 6, 76, 78]) == [], run([72, 6, 76, 78]))
check("turning back and going on is fine", run([40, 42, 30, 32, 34]) == [], run([40, 42, 30, 32, 34]))
check("a jump elsewhere is followed once it repeats", run([10, 200, 202, 206]) == [[204, 205]], run([10, 200, 202, 206]))
check("caught up later: no second alarm behind it", run([82, 86, 88, 84, 90, 92]) == [[84, 85]], run([82, 86, 88, 84, 90, 92]))
check("a chapter number read twice is no page", run([44, 12, 12, 50, 52]) == [], run([44, 12, 12, 50, 52]))
check("a far misread before the right number", run([168, 170, 144, 174]) == [], run([168, 170, 144, 174]))
check("a misread that was a real page long ago", run([*range(724, 788, 2), 728, 790, 792]) == [], run([*range(724, 788, 2), 728, 790, 792]))
check("the foot counts as much as the chapter number in the head", choose([(22, "lone"), (1090, "pair")]) == 1090 and choose([(22, "lone"), (1090, "lone")], 1090) == 1090)
check("a lost first digit is completed when it fits", choose([(108, "pair")], 1108) == 1108 and choose([(112, "lone")], 1108) == 1112 and choose([(108, "pair")]) == 108)
check("two numbers that contradict each other are none", choose([(22, "lone"), (1090, "lone")]) is None and choose([]) is None)
w = FolioWatch()
for n in (82, 86, 84):
    w.seen(n)
check("the notice ends when the page is there", not w.open)


def page(cid, part, label=None, conf=0.95, **over):
    return NS(capture_id=cid, part=part, label=label, label_conf=conf, overrides=over)


w = from_book([page(1, "L", "40"), page(1, "R", "41"), page(2, "L"), page(2, "R")])
check("scanning on: the last number of the book counts", w.seen(44) == [] and from_book([page(1, "L", "40"), page(1, "R", "41")]).seen(44) == [42, 43])
check("an unsure number is not the start", from_book([page(1, "L", "40", 0.3)]).last is None)
strip = np.full((220, 1500), 235, np.uint8)
cv2.putText(strip, "188", (120, 90), cv2.FONT_HERSHEY_SIMPLEX, 1.4, 30, 3)
strip[130:] = 12
cv2.putText(strip, "36", (1350, 190), cv2.FONT_HERSHEY_SIMPLEX, 1.4, 240, 3)
found = [n for n, _ in _digits(strip)]
check("the ruler of a cutting mat is no page number", found == [188], found)
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
