"""Clamps at the border of coloured pages (maps): the visible rest of a clamp goes, picture content stays."""
import cv2
import numpy as np

from bookscan.imaging.pageclean import CROP_GENEROUS, attached_to_outside, band_cover, gutter_squeeze, crop_to_pagemask, remove_edge_clamps

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


def base():
    img = np.full((900, 1000, 3), (200, 215, 170), np.uint8)       # pale map colour
    cv2.putText(img, "BERN", (400, 300), cv2.FONT_HERSHEY_SIMPLEX, 2, (40, 40, 40), 4)
    return img


img = base()
cv2.rectangle(img, (120, 860), (260, 899), (30, 30, 200), -1)         # the top of a red clamp, cut by the border
out, n = remove_edge_clamps(img)
check("rest of a clamp on the border is removed", n == 1 and out[880, 190, 2] < 215 and abs(int(out[880, 190, 2]) - 170) < 40, (n, out[880, 190]))
check("the rest of the picture is untouched", (out[:800] == img[:800]).all())

img2 = base()
cv2.rectangle(img2, (500, 400), (560, 430), (30, 30, 200), -1)          # a red symbol inside the map
out2, n2 = remove_edge_clamps(img2)
check("red picture content away from the border stays", n2 == 0 and (out2 == img2).all(), n2)

pm = np.zeros((900, 1000), np.uint8)
pm[40:860, 60:940] = 255
flat = base()
c, _ = crop_to_pagemask(flat, pm)
check("the crop keeps a little margin", c.shape[1] >= 880 + 2 * int(1000 * CROP_GENEROUS) - 2, c.shape)
m = np.zeros((900, 1000), np.uint8)
check("no object: strip free", band_cover(m) == 0.0)
m[10:60, 700:900] = 255                                                   # a clamp in the top right corner
check("a clamp in the header strip is seen", band_cover(m) > 0.5, band_cover(m))
m2 = np.zeros((900, 1000), np.uint8)
m2[400:500, 300:400] = 255                                                # in the middle of the page: not the number's place
check("an object mid-page is not", band_cover(m2) == 0.0)
obj = np.zeros((900, 1000), np.uint8)
pagemask = np.full((900, 1000), 255, np.uint8)
pagemask[:, :200] = 0                                                     # left of x=200 is the mat
obj[400:440, 100:420] = 255                                               # clamp: arm on the mat, head 220 px on the page
obj[100:140, 600:640] = 255                                               # something else on the page, not connected to the outside
att = attached_to_outside(obj, pagemask)
check("a clamp with its arm on the mat stays known as an object", att[420, 400] > 0 and att[120, 620] == 0)
page = np.full((1200, 900, 3), 245, np.uint8)
for row in range(40):                                                     # lines of 'letters' 20 px wide, squeezed to 10 px near the right edge
    for k in range(40):
        x = 40 + k * 22
        w = 20 if x < 640 else 9
        cv2.rectangle(page, (x, 60 + row * 26), (x + w, 60 + row * 26 + 14), (20, 20, 20), -1)
sq = gutter_squeeze(page, "L")
check("squeezed letters at the gutter are measured", sq is not None and sq < 0.6, sq)
page2 = np.full((1200, 900, 3), 245, np.uint8)
for row in range(40):
    for k in range(40):
        x = 40 + k * 22
        cv2.rectangle(page2, (x, 60 + row * 26), (x + 14, 60 + row * 26 + 14), (20, 20, 20), -1)
check("even letters give about 1", abs((gutter_squeeze(page2, "L") or 0) - 1.0) < 0.15)
print("Result:", "all ok" if ok else "FAILED")
raise SystemExit(0 if ok else 1)
