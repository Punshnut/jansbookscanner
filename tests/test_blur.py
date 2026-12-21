"""A moved picture and a page that is soft in one part are noticed; a sharp one is not complained about."""
import sys
from pathlib import Path

import cv2
import numpy as np

from bookscan.capture import blur

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


rng = np.random.default_rng(4)
page = np.full((2600, 3600, 3), 45, np.uint8)
page[150:2450, 200:3400] = 225
for y in range(230, 2400, 52):
    for x in (280, 1880):
        cv2.putText(page, "".join(chr(int(c)) for c in rng.integers(97, 123, 44)), (x, y), cv2.FONT_HERSHEY_COMPLEX, 1.3, (25, 25, 25), 2, cv2.LINE_AA)


def moved(img, n):
    k = np.zeros((n, n), np.float32)
    k[n // 2, :] = 1 / n
    return cv2.filter2D(img, -1, k)


good = blur.assess(page)
check("a sharp picture passes", not good["soft"], good)
for n in (9, 15, 27):
    r = blur.assess(moved(page, n), good["width"])
    check(f"movement of {n} px is noticed", r["soft"] and r["where"] == "all", r)
soft = cv2.GaussianBlur(page, (0, 0), 3.5)
r = blur.assess(soft)
check("out of focus, without knowing the set-up", r["soft"], r)
for name, a, b in (("right", 1800, 3600), ("left", 0, 1800), ("fold", 1350, 2250)):
    part = page.copy()
    part[:, a:b] = soft[:, a:b]
    r = blur.assess(part, good["width"])
    check(f"soft only {name}", r["soft"] and r["partial"] and r["where"] == name, r)
check("an empty sheet is not judged", not blur.assess(np.full((2600, 3600, 3), 225, np.uint8))["soft"])
if Path("tests/fixtures/erster.jpg").is_file():
    r = blur.assess(cv2.imread("tests/fixtures/erster.jpg"))
    check("a real capture passes", not r["soft"], r)
print("Result:", "all ok" if ok else "FAILURES")
sys.exit(0 if ok else 1)
