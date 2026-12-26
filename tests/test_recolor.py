"""Recolouring an area of a finished page: text and lines take a colour (soft edges stay soft), pictures take a hue."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np
from bookscan.imaging import render

fails = 0
def check(name, ok):
    global fails
    print(("OK   " if ok else "FAIL ") + name)
    fails += 0 if ok else 1

paper = np.array([245, 245, 245])
img = np.full((40, 40, 3), 245, np.uint8); img[10:30, 10:30] = (30, 30, 30); img[10:30, 30] = (140, 140, 140)     # a dark block and a soft edge
a = img.copy(); render.recolor_area(a, np.s_[0:40, 0:40], "ink", "#c0392b", paper)
check("ink takes the colour", abs(int(a[20, 20, 2]) - 192) < 25 and a[20, 20, 0] < 80)
check("paper stays paper", (a[2, 2] == 245).all())
check("a soft edge stays between paper and colour", 60 < int(a[20, 30, 1]) < 245 and a[20, 30, 2] > a[20, 30, 1])
b = img.copy(); render.recolor_area(b, np.s_[0:10, 0:10], "ink", "#c0392b", paper)
check("only the area changes", (b[10:, :] == img[10:, :]).all())
pic = np.full((40, 40, 3), 245, np.uint8); pic[10:30, 10:30] = (200, 120, 40)          # blue (BGR)
render.recolor_area(pic, np.s_[0:40, 0:40], "hue", "#00aa00", paper)
check("hue turns a picture green", pic[20, 20, 1] > pic[20, 20, 0] and pic[20, 20, 1] > pic[20, 20, 2])
check("hue leaves the paper", (pic[2, 2] == 245).all())
sw = np.full((40, 40, 3), 245, np.uint8); sw[10:20, 10:20] = (43, 57, 192); sw[22:32, 10:20] = (30, 30, 30)       # a red block (BGR) and a black one
render.recolor_area(sw, np.s_[0:40, 0:40], "swap", "#1f618d", paper, "#c0392b", 70)
check("swap turns the near colour into the new one", abs(int(sw[15, 15, 0]) - 0x8d) < 20 and abs(int(sw[15, 15, 2]) - 0x1f) < 20)
check("swap leaves other colours and paper alone", (sw[27, 15] == (30, 30, 30)).all() and (sw[2, 2] == 245).all())
check("a broken colour gives a colour, not a crash", render.hex_bgr("zzz").shape == (3,))
print("Result:", "all ok" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
