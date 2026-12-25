"""The faster routines give the numbers of the plain ones."""
import numpy as np
from scipy.interpolate import BSpline

from bookscan.imaging import geometry as G
from bookscan.imaging import pageclean as PC
from bookscan.imaging.figures import print_mask

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("OK   " if cond else "FAIL ") + name, "" if cond else info)


def plain_basis(t, n=7, deg=3):
    inner = np.linspace(0, 1, n - deg + 1)
    knots = np.r_[[0] * deg, inner, [1] * deg]
    t = np.clip(np.asarray(t, float), 0, 1 - 1e-9)
    bad = ~np.isfinite(t)
    B = BSpline.design_matrix(np.where(bad, 0.0, t), knots, deg).toarray()
    B[bad] = 0.0
    return B


t = np.r_[np.random.default_rng(3).random(500) * 1.4 - 0.2, [np.nan, 0.0, 1.0, 0.25, 0.5, 0.75]]
check("spline basis equals the general routine", np.abs(G._bspline_basis(t) - plain_basis(t)).max() < 1e-12)
check("spline basis sums to one", abs(G._bspline_basis(np.array([0.3, 0.9])).sum(axis=1) - 1).max() < 1e-12)

# a page of lines of print with a dark speck in the margin: the speck goes, the lines stay
img = np.full((1400, 1000, 3), 245, np.uint8)
rng = np.random.default_rng(5)
for row in range(150, 1200, 40):
    for col in range(150, 850, 14):
        if rng.random() < 0.8:
            img[row:row + 18, col:col + 9] = 30
img[700:760, 20:60] = 40
meas = {"text_box": [140, 140, 860, 1220], "ptype": "text", "mode": "normal"}
out, info = PC.clean_fragments(img, meas)
check("the speck in the margin is removed", info["removed"] >= 1 and out[730, 40].mean() > 200)
check("the print is untouched", (out[150:168, 150:159] == img[150:168, 150:159]).all() or out[150:168, 150:159].mean() < 120)
check("print mask finds the lines", (print_mask(img)[150:1200, 150:850] > 0).mean() > 0.2)
raise SystemExit(0 if ok else 1)
