"""Rests of the underlay at the foot of a page must not stretch the type area (and so the canvas of the whole book)."""
import sys

import cv2
import numpy as np

from bookscan.imaging import layout as L

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


def page():
    img = np.full((2000, 1400, 3), 240, np.uint8)
    for k in range(34):
        y = 200 + k * 42
        cv2.putText(img, "Lorem ipsum dolor sit amet consectetur adipiscing elit sed do", (160, y), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (20, 20, 20), 2)
    return img


base = L.measure_page(page())["text_box"]
bar = page()
bar[1800:1880, :] = 110                                              # a dark strip over the whole width, cut by tick lines
bar[1800:1880, ::90] = 240
with_bar = L.measure_page(bar)
check("bar at the foot is no text", with_bar["text_box"][3] <= base[3] + 6, (base, with_bar["text_box"]))
lone = page()
cv2.putText(lone, "Kapitel 4 Moderne Blockchiffren und mehr", (300, 1850), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (20, 20, 20), 2)
m = L.measure_page(lone)
check("lone foot line leaves the text box", m["text_box"][3] <= base[3] + 6, m["text_box"])
check("but stays inside the print box", m["print_box"][3] >= 1820, m["print_box"])
sys.exit(0 if ok else 1)
