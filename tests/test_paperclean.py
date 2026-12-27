"""Paper refinement against known truth: stains, shading and halos of a synthetic page go, the print and the grain stay; pictures and coloured marks are left alone."""
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "samples"))
from bookscan.imaging import paperclean as P  # noqa: E402
from stains import clean_page, spoil  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("OK   " if cond else "FAIL ") + name, "" if cond else info)


clean, ink = clean_page()
bad = spoil(clean)
gray = lambda a: cv2.cvtColor(a, cv2.COLOR_BGR2GRAY).astype(np.float32)       # noqa: E731
far = cv2.dilate(ink, np.ones((25, 25), np.uint8)) == 0
far[:120] = far[-120:] = False
far[:, :120] = far[:, -120:] = False


def err_paper(img):
    """Mean distance to the clean page on free paper, with the grain taken out (the veil only)."""
    a, b = cv2.GaussianBlur(gray(img), (0, 0), 6), cv2.GaussianBlur(gray(clean), (0, 0), 6)
    d = (a - b)[far]
    return float(d.std())                       # (the overall level of the page is the business of the tones, not of this step)


def texture(img, s=1.0):
    g = gray(img)
    return float((g - cv2.GaussianBlur(g, (0, 0), s))[far].std())


before = err_paper(bad)
for level, need in (("light", 0.2), ("normal", 0.35), ("strong", 0.45)):
    out = P.refine(bad, level)
    after = err_paper(out)
    check(f"{level}: the veil is closer to the truth ({before:.1f} -> {after:.1f})", after < (1 - need) * before + 0.4, (before, after))
    check(f"{level}: the grain stays (at least 85 % of the fine texture)", texture(out) >= 0.85 * texture(bad), (texture(out), texture(bad)))
    d_ink = float(np.abs(gray(out) - gray(bad))[gray(bad) < 60].mean())
    check(f"{level}: print is not touched (mean change {d_ink:.2f} grey levels)", d_ink < 6.0, d_ink)
rim = (cv2.dilate(ink, np.ones((9, 9), np.uint8)) > 0) & (ink == 0)


def halo(img):
    """How far the pixels beside the print rise above the paper around (normalised convolution of the free paper)."""
    g = gray(img)
    freep = (cv2.dilate(ink, np.ones((25, 25), np.uint8)) == 0).astype(np.float32)
    field = cv2.GaussianBlur(g * freep, (0, 0), 14) / np.maximum(cv2.GaussianBlur(freep, (0, 0), 14), 1e-3)
    return float(np.maximum(g - field - 1.0, 0)[rim].mean())


check("halos around the print are weaker", halo(P.refine(bad, "light")) < 0.75 * halo(bad), (halo(P.refine(bad, "light")), halo(bad)))
check("off leaves the picture as it is", P.refine(bad, "off") is bad)
# protected: a picture area and a red stamp keep every pixel
mask = np.zeros(bad.shape[:2], np.uint8)
mask[300:500, 300:700] = 255
stamp = bad.copy()
cv2.circle(stamp, (900, 1100), 70, (40, 40, 200), -1)
res = P.refine(stamp, "strong", mask)
check("a picture area is left alone", np.array_equal(res[300:500, 300:700], stamp[300:500, 300:700]))
check("a coloured stamp is left alone", np.abs(res[1100:1110, 900:910].astype(int) - stamp[1100:1110, 900:910].astype(int)).max() <= 2)
check("same size and kind", res.shape == stamp.shape and res.dtype == stamp.dtype)
gr = P.apply(gray(bad).astype(np.uint8), P.prepare(bad, None, "normal"), "normal")
check("a grey picture works too", gr.shape == bad.shape[:2] and gr.dtype == np.uint8)
sys.exit(0 if ok else 1)
