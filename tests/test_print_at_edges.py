"""Print at the head and the foot of a page is no rest of the mat: the printed head band, words low on the page, a line with a speck beside it and a
caption wider than its picture stay; the mat's ruler still goes."""
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.imaging import layout as L, light as Lt, pageclean as C, pipeline as P, render as R  # noqa: E402

H, W = 2400, 1700
FONT = cv2.FONT_HERSHEY_COMPLEX
bad = 0


def check(name: str, ok: bool) -> None:
    global bad
    print("OK  " if ok else "FAIL", name)
    bad += not ok


def page() -> np.ndarray:
    img = np.full((H, W, 3), 245, np.uint8)
    for y in range(320, 2000, 60):
        cv2.putText(img, "Die Seite traegt gewoehnlichen Text in Zeilen", (200, y), FONT, 1.5, (30, 30, 30), 3, cv2.LINE_AA)
    return img


def dark(img: np.ndarray, y0: int, y1: int, x0: int = 0, x1: int = W) -> int:
    return int((img[y0:y1, x0:x1].min(axis=2) < 130).sum())


box = [200, 280, 1480, 2000]

img = page()
img[0:70] = 105                                                    # the band along the head, white letters on it
cv2.putText(img, "3 Klassische Chiffren   32", (300, 50), FONT, 1.1, (235, 235, 235), 2, cv2.LINE_AA)
check("a printed head band at the very edge stays", dark(R.wipe_margin_fragments(img, box), 0, 70) > 0.9 * dark(img, 0, 70))

img = page()
img[0:14, 100:1650] = 60                                           # as wide, but thin: the ruler of the mat
check("the mat's ruler at the head goes", dark(R.wipe_margin_fragments(img, box), 0, 60) == 0)

img = page()
for x in range(200, 800, 32):                                       # letters set so close that only two pixels part them
    cv2.rectangle(img, (x + 3, 2108), (x + 26, 2147), (20, 20, 20), 6)
low = [200, 280, 1480, 2170]
check("a bold word at the foot stays", dark(R.wipe_margin_fragments(img, low), 2080, 2180) > 0.98 * dark(img, 2080, 2180))
img = page()
img[2120:2150, 300:900] = 20
for x in range(300, 900, 24):
    img[2138:2150, x:x + 6] = 245
check("a black ruler at the foot goes", dark(R.wipe_margin_fragments(img, low), 2080, 2180) == 0)

img = page()
cv2.putText(img, "8 Embedded System   518", (300, 130), FONT, 1.1, (30, 30, 30), 2, cv2.LINE_AA)
for x in range(300, 1400):                                         # the sloping line under it
    img[150 + (x - 300) // 50: 153 + (x - 300) // 50, x] = 30
head = [200, 100, 1480, 2000]
check("the running head and the line under it stay", dark(R.wipe_margin_fragments(img, head), 90, 190) > 0.98 * dark(img, 90, 190))

img = page()
cv2.putText(img, "8 Embedded System   518", (300, 130), FONT, 1.1, (30, 30, 30), 2, cv2.LINE_AA)
img[200:260, 600:1300] = 120                                       # a grey picture right below the head
check("a grey picture below it is no head band: nothing above it is painted over",
      dark(P._keep_head_strip(img, img.copy(), P.Lt.printed_head(img)), 90, 160) == dark(img, 90, 160))

img = page()                                                       # the title bar of a pictured window: as wide and as high as a head band
cv2.putText(img, "8 Embedded System   518", (300, 130), FONT, 1.1, (30, 30, 30), 2, cv2.LINE_AA)
img[190:250, 200:1300] = 120
check("a title bar below the running head is no head band", not Lt.printed_band(Lt.head_strip(img)).any())
img[0:70] = 120
check("a band at the head of the page is one", Lt.printed_band(Lt.head_strip(img))[20:50].mean() > 0.9)

img = page()                                                       # a thin line right across under a short running head, nothing else near it
cv2.putText(img, "1 Hacking", (1200, 125), FONT, 1.1, (30, 30, 30), 2, cv2.LINE_AA)
for x in range(200, 1480):
    img[150 + (x - 200) // 60: 154 + (x - 200) // 60, x] = 30
meas = {"ptype": "text", "mode": "normal", "text_box": box, "print_box": [200, 100, 1480, 2000]}
check("the line under a running head is no fragment", dark(C.clean_fragments(img, meas)[0], 140, 185) > 0.9 * dark(img, 140, 185))
cv2.rectangle(img, (400, 20), (900, 40), (30, 30, 30), -1)
check("a bar above the print is one", dark(C.clean_fragments(img, meas)[0], 10, 50) == 0)
img = page()
cv2.putText(img, "Contents", (200, 110), FONT, 1.1, (30, 30, 30), 2, cv2.LINE_AA)
for x in range(200, 1480):
    img[115 + (x - 200) // 24: 119 + (x - 200) // 24, x] = 30
check("a running head with a sloping line is no ruler", dark(C.wipe_ruler_strips(img)[0], 80, 180) == dark(img, 80, 180))

rows = np.zeros((40, 1000), np.uint8)
rows[10:30, 450:960:3] = 1
rows[10:14, 10:14] = 1
check("a line of print with a speck at the page edge is no strip of the mat", not L._edge_to_edge(rows))
rows[10:30, 5:990:3] = 1
check("ink from side to side is one", L._edge_to_edge(rows))

words = np.zeros((H, W), bool)
words[1900:1930, 300:1400:9] = True                                 # the caption
words[1900:1930, 301:1400:9] = True
words[400:900, 1550:1560] = True                                    # something beside the page, not on a line
check("a caption that runs past its picture sets the edge", 1380 < P.lines_run_to(words, 1000) < 1420)
check("without such a line the picture's edge counts", P.lines_run_to(words[:1500], 1000) == 1000)
img = page()                                                       # a big black picture right below the running head is no head band
cv2.putText(img, "8.4 OrCAD-Capture   639", (300, 110), FONT, 1.1, (30, 30, 30), 2, cv2.LINE_AA)
img[170:700, 200:1500] = 20
check("the running head above a black picture stays", C.wipe_above_band(img)[1] == 0)
img[0:160] = 245
for x in range(60, 1660, 12):                                      # the mat's ruler: ticks, and a number of two digits every centimetre
    img[60:90, x:x + 3] = 30
for k, x in enumerate(range(60, 1600, 110)):
    cv2.putText(img, str(10 + k), (x, 50), FONT, 0.9, (30, 30, 30), 2, cv2.LINE_AA)
check("the ruler of the mat there goes", C.wipe_above_band(img)[1] == 1)

img = page()                                                       # the imprint under the first page of a chapter
img[1960:] = 245
for k, line in enumerate(("Der Autor, exklusiv lizenziert an den Verlag, ein", "Teil des Verlags 2022", "Assembler, https://doi.org/10.1007")):
    cv2.putText(img, line, (200, 2240 + 34 * k), FONT, 0.8, (30, 30, 30), 2, cv2.LINE_AA)
check("three small lines at the foot are no ruler", C.wipe_ruler_strips(img)[1] == 0)

img = page()                                                       # a footnote under its rule, paper above it
img[1960:] = 245
img[2200:2203, 200:560] = 30
cv2.putText(img, "In der Praxis genuegt es, wenn das Wort", (240, 2240), FONT, 0.8, (30, 30, 30), 2, cv2.LINE_AA)
check("the rule above a footnote stays", C.wipe_foot_streaks(img)[1] == 0)
img[2204:2300] = 245
check("a lone dash at the foot goes", C.wipe_foot_streaks(img)[1] == 1)
sys.exit(1 if bad else 0)
