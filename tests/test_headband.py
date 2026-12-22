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
sys.exit(0 if ok else 1)
