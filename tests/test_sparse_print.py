"""Print that stands thinly beside the text (page numbers of a contents page, columns of a table, the end of a title) survives the cleaning of the
outer margin; the ruler of the mat and a smudge beside the page do not widen it.
Run: python -m tests.test_sparse_print"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import cv2  # noqa: E402
import numpy as np  # noqa: E402

from bookscan.imaging import pageclean as C  # noqa: E402

bad = 0
W, H = 1700, 2700


def check(name, ok, detail=""):
    global bad
    bad += not ok
    print("OK  " if ok else "FAIL", name, "" if ok else f"-> {detail}")


def page(texts, ink=60):
    img = np.full((H, W, 3), 243, np.uint8)
    for t, x, y, size in texts:
        cv2.putText(img, t, (x, y), cv2.FONT_HERSHEY_SIMPLEX, size, (ink,) * 3, max(2, int(2.4 * size)), cv2.LINE_AA)
    return img


def dark(img, x0, x1):
    return int((cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)[:, x0:x1] < 150).sum())


def left_after(img, box, part, x0, x1):
    out = C.clean_outer_edge(img.copy(), {"text_box": box, "ptype": "text", "image_frac": 0}, part)
    return dark(out, x0, x1) / max(1, dark(img, x0, x1))


rows = range(500, 2400, 90)
toc = page([(f"{i + 1}  Chapter about things", 130, y, 1.2) for i, y in enumerate(rows)] + [(str(15 + 7 * i), 1480, y, 1.2) for i, y in enumerate(rows)])
check("the page numbers of a contents page stay", left_after(toc, [128, 440, 1560, 2420], "R", 1450, 1600) > 0.95)
title = page([("PART TWO", 130, 600, 1.6), ("Attack and defence", 130, 760, 2.6)])
check("the end of a title stays", left_after(title, [128, 540, 1500, 1500], "R", 700, 1100) > 0.95)
grid = page([(str((i * 7 + k * 5) % 16), 130 + 95 * k, y, 1.1) for i, y in enumerate(rows) for k in range(15)])
check("the last columns of a table stay", left_after(grid, [128, 440, 1500, 2420], "R", 1300, 1500) > 0.95)
side = page([(f"{128 + i}H   Port {i} of the chip in use", 700, y, 1.2) for i, y in enumerate(rows)] + [("Table 3 Addresses", 120, 540, 1.2), ("of the registers", 120, 585, 1.2)])
check("a caption beside a table stays (left page)", left_after(side, [118, 440, 1600, 2420], "L", 100, 500) > 0.95)
text = [("The quick brown fox jumps over the lazy", 130, y, 1.5) for y in rows]
near = [130, 440, 1080, 2420]
ruler = page(text + [(str(n), 1560, 330 + 173 * n, 1.0) for n in range(12)])
check("a ruler beside the page is no print", C._with_sparse_print(ruler, near, [130, 300, 1650, 2420])[2] < 1300, C._with_sparse_print(ruler, near, [130, 300, 1650, 2420]))
long = page(text[1:] + [("The quick brown fox jumps over the lazy dog and the cat 198", 130, rows[0], 1.5)])
check("a few lines longer than the others keep their end, past the measured box", left_after(long, [128, 440, 1100, 2420], "R", 1330, 1690) > 0.95, left_after(long, [128, 440, 1100, 2420], "R", 1330, 1690))
smudge = page(text)
cv2.ellipse(smudge, (1500, 1300), (60, 200), 10, 0, 360, (90, 90, 90), -1)
check("a smudge is no print", C._with_sparse_print(smudge, near, [130, 300, 1650, 2420])[2] < 1300)
print("Result:", "all ok" if not bad else f"{bad} failed")
sys.exit(1 if bad else 0)
