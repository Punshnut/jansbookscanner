"""Marks of the underlay above a printed head band are wiped; the band and the print under it stay."""
import sys

import numpy as np

from bookscan.imaging.render import _above_head_band

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


g = np.full((1000, 800), 245, np.uint8)
g[40:90, 60:760] = 110                                  # the printed grey band
g[5:20, 100:104] = 10                                   # black marks of the mat above it
g[8:25, 300:340] = 20
g[300:304, 200:600] = 15                                # a line of print far below
wipe = _above_head_band(g, 245.0)
check("the marks above the band are taken", wipe[5:20, 100:104].all() and wipe[8:25, 300:340].all())
check("the band itself stays", not wipe[40:90, 60:760].any())
check("print below stays", not wipe[300:304, 200:600].any())
check("a page without a band is left alone", not _above_head_band(np.full((1000, 800), 245, np.uint8), 245.0).any())

# ---- a band with the box of the chapter's number hanging from it (imaging/light.py): the whole box is print, the title beside it is not dyed
import cv2  # noqa: E402

from bookscan.imaging import light as Lt  # noqa: E402

page = np.full((2600, 1750, 3), 175, np.uint8)
page[0:80] = 82
page[0:310, 70:500] = 82
cv2.putText(page, "4", (170, 270), cv2.FONT_HERSHEY_DUPLEX, 9, (172,) * 3, 34, cv2.LINE_AA)
cv2.putText(page, "Modern block ciphers", (540, 230), cv2.FONT_HERSHEY_DUPLEX, 2.6, (60,) * 3, 9, cv2.LINE_AA)
for y in range(700, 2400, 60):
    cv2.putText(page, "The quick brown fox jumps over the lazy dog", (90, y), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (60,) * 3, 4, cv2.LINE_AA)
head = Lt.printed_head(page)
check("band and box are print, the number in it too", head[5:75].mean() > 0.97 and head[80:300, 80:490].mean() > 0.97, (head[5:75].mean(), head[80:300, 80:490].mean()))
check("the title beside the box is not", head[100:, 520:].mean() < 0.001, head[100:, 520:].mean())
plain = page.copy()
plain[80:310, 70:500] = 175
check("a band without a box ends where it ends", Lt.printed_head(plain)[90:].mean() < 0.001, Lt.printed_head(plain)[90:].mean())
through = plain.copy()
through[80:700] = 150                                   # the other side of the leaf shows below the band
check("show-through below it does not join it", 0.9 < Lt.printed_head(through)[5:75].mean() and Lt.printed_head(through)[110:].mean() < 0.01, Lt.printed_head(through)[110:].mean())
line = np.full((1000, 800), 245, np.uint8)
for x in range(60, 700, 12):
    line[30:46, x:x + 4] = 90                           # the strokes of a first line of print, no band above it
check("the first line of a page without a band is left alone", not _above_head_band(line, 245.0).any())

# ---- the band in the small picture (imaging/geometry.py): it belongs to the page, with the box and beside a narrow grey side
from bookscan.imaging import geometry as G  # noqa: E402

small = np.full((1728, 2304, 3), 14, np.uint8)
small[220:1650, 200:1150] = small[220:1650, 1160:1950] = 178
small[170:220, 200:1150] = small[170:220, 1160:1965] = 90
small[170:520, 1950:1965] = 90                          # the cut edge of the other pages runs down the side
small[170:380, 1190:1400] = 90
paper = np.zeros((1728, 2304), np.uint8)
paper[220:1650, 200:1150] = paper[220:1650, 1160:1950] = 255
paper[200:380, 1190:1400] = 0
found = G.head_band(small, paper) > 0
shares = found[180:215, 210:1140].mean(), found[180:215, 1170:1940].mean(), found[180:370, 1200:1390].mean()
check("the band is found on both pages, the box with it", min(shares) > 0.95, shares)
check("and nothing of the mat", not found[:160].any() and not found[:, :190].any())
sys.exit(0 if ok else 1)
