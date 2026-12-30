"""Paper refinement against known truth: stains, shading and halos of a synthetic page go, the print and the grain stay; pictures and coloured marks are left alone."""
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "samples"))
from bookscan.imaging import paperclean as P  # noqa: E402
from bookscan.imaging.render import dark_ground, suppress_showthrough  # noqa: E402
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


# the other side of the sheet shows through: mirrored lines, a cloud under the text; a printed box, a pale line and the fields of a table are design
def sheet():
    rng = np.random.default_rng(3)
    page = np.full((2700, 1800, 3), 250, np.float32)
    words = lambda y, x0, x1, tone, h=20: [cv2.rectangle(page, (x, y), (x + 34, y + h), (tone,) * 3, -1) for x in range(x0, x1 - 34, 52)]       # noqa: E731
    for y in range(330, 1300, 58):                                        # verso lines between and under the lines of the page
        words(y + 26, 230, 1560, 236)
    cloud = np.zeros(page.shape[:2], np.float32)
    cv2.ellipse(cloud, (900, 800), (480, 260), 0, 0, 360, 1.0, -1)
    page -= cv2.GaussianBlur(cloud, (0, 0), 60)[..., None] * np.array([6, 12, 10], np.float32)
    cv2.rectangle(page, (220, 1500), (1580, 1900), (236,) * 3, -1)        # a tinted box with text in it
    cv2.rectangle(page, (220, 2000), (1580, 2200), (228,) * 3, -1)        # two tinted fields with a white line between them
    cv2.rectangle(page, (896, 2000), (904, 2200), (250,) * 3, -1)
    cv2.rectangle(page, (220, 246), (1580, 256), (212,) * 3, -1)          # a pale line right under the running head
    words(215, 1000, 1560, 25)
    for y in list(range(330, 1300, 58)) + list(range(1560, 1850, 58)):
        words(y, 270, 1530, 25)
    return np.clip(cv2.GaussianBlur(page, (0, 0), 1.2) + rng.normal(0, 1.2, page.shape[:2])[..., None], 0, 255).astype(np.uint8)


page = sheet()
tint, rule = P.design(page)
at = lambda m, x, y: int(m[int(y * m.shape[0] / 2700), int(x * m.shape[1] / 1800)])                  # noqa: E731
check("a tinted box and tinted fields are found", at(tint, 240, 1700) and at(tint, 900, 1880) and at(tint, 500, 2100) and at(tint, 1300, 2100))
check("the white line between two fields is none of them", not at(tint, 900, 2100))
check("a cloud and lines that show through are no box", not tint[: int(tint.shape[0] * 1450 / 2700)].any())
check("the pale line below the running head is found", at(rule, 400, 251) and at(rule, 1400, 251))
free = cv2.dilate((gray(page) < 150).astype(np.uint8), np.ones((15, 15), np.uint8)) == 0
for level, most in (("light", 4.0), ("normal", 2.0)):
    f = suppress_showthrough(page.astype(np.float32), None, (tint, rule))
    res = P.apply(np.clip(f, 0, 255).astype(np.uint8), P.prepare(np.clip(f, 0, 255).astype(np.uint8), None, level, None, (tint, rule)), level)
    soft = cv2.GaussianBlur(res.astype(np.float32), (0, 0), 4)
    margin = np.median(soft[2300:2600, 300:1500], axis=(0, 1))
    zone = np.zeros(free.shape, bool)
    zone[320:1300, 230:1560] = True
    off = float(np.percentile(np.abs(soft - margin).max(axis=2)[zone & (cv2.dilate((~free).astype(np.uint8), np.ones((9, 9), np.uint8)) == 0)], 98))
    check(f"{level}: the paper between the lines has the tone of the margin ({off:.1f} grey levels)", off < most, off)
    check(f"{level}: box, fields and line keep their tone", abs(soft[1880, 900].mean() - 236) < 4 and abs(soft[2100, 500].mean() - 228) < 4 and res[251, 700].mean() < 222,
          (soft[1880, 900], soft[2100, 500], res[251, 700]))
# a table under a dark head is one tinted area from the head to its last row, and a whole page is none
table = np.full((2700, 1800, 3), 250, np.uint8)
cv2.rectangle(table, (300, 600), (1300, 680), (50,) * 3, -1)
cv2.rectangle(table, (300, 681), (1300, 1500), (234,) * 3, -1)
for y in range(700, 1480, 56):
    for x in range(330, 1260, 220):
        cv2.putText(table, "1234", (x, y + 30), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (25,) * 3, 3)
tint, _ = P.design(cv2.GaussianBlur(table, (0, 0), 1.2))
check("a table under a dark head is tinted as a whole", at(tint, 1290, 720) and at(tint, 700, 1100) and at(tint, 700, 1490) and not at(tint, 700, 1560))

# a plot, pale lines on a black ground that is darker than the black of the book: the lines stay visible, black print elsewhere stays black
plot = np.full((1600, 1200, 3), 240, np.uint8)
plot[300:900, 200:1000] = 12
cv2.line(plot, (220, 860), (980, 340), (34, 34, 34), 3)
cv2.putText(plot, "Text", (300, 1200), cv2.FONT_HERSHEY_SIMPLEX, 3, (30, 30, 30), 8)
pm = np.zeros(plot.shape[:2], np.uint8)
pm[290:910, 190:1010] = 255
low = dark_ground(plot, pm, 32.0)
check("the ground of a dark plot is its own black point", float(low[600, 400].item()) < 18 and float(low[1200, 400].item()) > 31 and float(low[320, 210].item()) <= 32)
check("no picture, no change", dark_ground(plot, np.zeros_like(pm), 32.0) == 32.0)
sys.exit(0 if ok else 1)
