"""A hand that holds the book at its edge or lies on the mat is no reason to wait; a hand on the text is."""
# The fixtures are real photographs and stay private (not in the public repository): without them this test has nothing to look at.
import sys as _sys
from pathlib import Path as _Path
if not (_Path(__file__).resolve().parent / "fixtures").is_dir():
    print("SKIP: tests/fixtures (real photos, kept private) is not in this checkout")
    _sys.exit(0)
import cv2
import numpy as np  # noqa: E402

from bookscan.capture.presence import hand_blocks, hand_share

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


base = cv2.imread("tests/fixtures/erster.jpg")
H, W = base.shape[:2]
SKIN = (140, 172, 224)


def with_hands(*rects):
    im = base.copy()
    for x0, y0, x1, y1 in rects:
        cv2.rectangle(im, (int(W * x0), int(H * y0)), (int(W * x1), int(H * y1)), SKIN, -1)
    return im


from bookscan.imaging.geometry import paper_mask   # noqa: E402

small = cv2.resize(base, (1200, int(H * 1200 / W)))
ys, xs = cv2.findNonZero((paper_mask(small) > 0).astype("uint8")).reshape(-1, 2).T[::-1][0], cv2.findNonZero((paper_mask(small) > 0).astype("uint8")).reshape(-1, 2)[:, 0]
BX0, BX1 = xs.min() / 1200, xs.max() / 1200            # where the open book lies in the picture
MID = (ys.min() + ys.max()) / 2 / small.shape[0]
check("no hand", not hand_blocks(base)[0])
check("hand on the mat is seen as a hand but blocks nothing", hand_share(with_hands((0, .80, .18, .95))) > 0.01 and not hand_blocks(with_hands((0, .80, .18, .95)))[0])
check("two hands holding the outer edges do not block", not hand_blocks(with_hands((0, MID - .08, BX0 + .02, MID + .08), (BX1 - .02, MID - .08, 1, MID + .08)))[0])
check("a hand on the text blocks", hand_blocks(with_hands((.62, .45, .72, 1.0)))[0], hand_blocks(with_hands((.62, .45, .72, 1.0))))
# lit fingers: washed out towards the tips, with real skin tones further back
lit = with_hands((.02, .86, .14, 1.0))
cv2.rectangle(lit, (int(W * .02), int(H * .86)), (int(W * .14), int(H * .96)), (222, 243, 254), -1)
check("washed-out fingers are still a hand", hand_share(lit) > 0.008, round(hand_share(lit), 4))
pale = base.copy()
cv2.rectangle(pale, (0, int(H * .86)), (int(W * .14), H - 1), (222, 243, 254), -1)
check("a pale warm patch alone is no hand", hand_share(pale) < hand_share(base) + 0.001, round(hand_share(pale), 4))
# a thumb over the beginning of some lines: the print it hides is told by the other lines of the column
ruled = np.full((H, W, 3), 30, np.uint8)
cv2.rectangle(ruled, (int(W * .1), int(H * .05)), (int(W * .9), int(H * .95)), (235, 238, 240), -1)
for y in range(int(H * .12), int(H * .88), max(8, H // 45)):
    for x0, x1 in ((.17, .47), (.53, .83)):
        for x in np.arange(x0, x1, .012):
            cv2.rectangle(ruled, (int(W * x), y), (int(W * (x + .008)), y + max(3, H // 130)), (40, 40, 40), -1)
def thumb(img, to):
    out = img.copy()
    cv2.ellipse(out, (int(W * (to - .035)), int(H * .72)), (int(W * .035), int(H * .1)), 0, 0, 360, (120, 150, 215), -1)
    return out
check("print without a hand", not hand_blocks(ruled)[0], hand_blocks(ruled))
check("a thumb on the margin holds the page", not hand_blocks(thumb(ruled, .165))[0], hand_blocks(thumb(ruled, .165)))
check("a thumb on the beginning of the lines blocks", hand_blocks(thumb(ruled, .205))[0], hand_blocks(thumb(ruled, .205)))
print("Result:", "all ok" if ok else "FAILED")
raise SystemExit(0 if ok else 1)
