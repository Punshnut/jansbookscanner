"""Clamps at the border of coloured pages (maps): the visible rest of a clamp goes, picture content stays."""
import cv2
import numpy as np

from bookscan.imaging.pageclean import CROP_GENEROUS, band_cover, crop_to_pagemask, remove_edge_clamps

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
print("Result:", "all ok" if ok else "FAILED")
raise SystemExit(0 if ok else 1)
