"""The grey band along the head of a page is found; a picture standing high on a page is not taken for one."""
import sys

import numpy as np

from bookscan.imaging.light import head_strip

ok = True


def check(name, cond):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name)


def page():
    return np.full((1600, 1200, 3), 230, np.uint8)


band = page()
band[0:90] = 130
band[0:260, 80:300] = 130                                   # a chapter number hanging from it
check("a band across the head is found", head_strip(band)[40].mean() > 200)
plate = page()
plate[150:900, 80:700] = 130
check("a picture high on the page is not a band", not head_strip(plate).any())
check("plain paper has none", not head_strip(page()).any())
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
