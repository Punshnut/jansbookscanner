"""Printed pictures are never treated as objects or dirt (synthetic page). Run: python -m tests.test_figures"""
from __future__ import annotations

import cv2
import numpy as np

from bookscan.imaging.figures import figure_mask
from bookscan.imaging.gloss import PICTURE_WORTH_IT, clear_cones, picture_share
from bookscan.imaging.pageclean import intruding_only, limit_removal

BAD: list[str] = []


def check(name: str, ok: bool):
    print(("OK   " if ok else "FAIL ") + name)
    if not ok:
        BAD.append(name)


def page() -> np.ndarray:
    """Synthetic page with text, a painting and a thumb at the edge."""
    rng = np.random.default_rng(3)
    img = np.full((2000, 1400, 3), 232, np.uint8)
    for row in range(1300, 1800, 46):                       # text block
        for x in range(150, 1200, 70):
            cv2.putText(img, "wort", (x, row), 0, 0.9, (25, 25, 25), 2)
    art = cv2.resize(rng.integers(0, 200, (60, 80, 3), dtype=np.uint8), (900, 700), interpolation=cv2.INTER_CUBIC)
    img[300:1000, 250:1150] = art                           # a painting
    cv2.rectangle(img, (0, 1850), (330, 2000), (90, 120, 190), -1)        # a thumb coming in from the corner
    return img


def main() -> int:
    img = page()
    m = figure_mask(img)
    check(f"painting found ({(m[320:980, 270:1130] > 0).mean():.0%} of it)", (m[320:980, 270:1130] > 0).mean() > 0.95)
    check("text is not a picture", (m[1300:1800, 150:1250] > 0).mean() < 0.02)
    check("the thumb at the edge is not a picture", (m[1870:2000, 0:300] > 0).mean() < 0.02)
    obj = np.zeros(img.shape[:2], np.uint8)
    obj[320:900, 300:1100] = 255                            # a detector mistaking the painting for an object
    obj[1850:2000, 0:330] = 255                             # and the real thumb
    kept = intruding_only(obj)
    check("surrounded by paper: not an object", not kept[320:900, 300:1100].any())
    check("reaching in from outside: an object", (kept[1850:2000, 0:330] > 0).all())
    # a lamp cone on the picture of one shot; in the second shot the book has moved, the lamp has not
    base = page()
    base[1850:2000, 0:330] = 232
    frame = np.full((2600, 2000, 3), 20, np.uint8)
    frame[300:2300, 300:1700] = base
    lamp = np.zeros(frame.shape[:2], np.float32)
    cv2.circle(lamp, (800, 800), 130, 90.0, -1)                    # the scanner has two lamps
    cv2.circle(lamp, (1180, 800), 130, 90.0, -1)
    lamp = cv2.GaussianBlur(lamp, (0, 0), 50)[..., None]
    first = np.clip(frame + lamp, 0, 255).astype(np.uint8)
    moved = cv2.warpAffine(frame, np.float32([[1, 0, 60], [0, 1, 300]]), (2000, 2600), borderValue=(20, 20, 20))
    second = np.clip(moved + lamp, 0, 255).astype(np.uint8)
    spot = np.s_[750:850, 750:1230]
    err = lambda x: float(np.abs(x[spot].astype(int) - frame[spot].astype(int)).mean())      # noqa: E731
    moved_by: list[float] = []
    out = clear_cones(first, second, moved_by)
    check(f"movement between the shots measured ({moved_by[0]:.2f} of the width)", 0.1 < moved_by[0] < 0.17)
    check("a page with a picture is noticed", picture_share(frame) > PICTURE_WORTH_IT)
    check(f"lamp cone taken from the second shot (error {err(first):.0f} -> {err(out):.0f})", err(out) < 0.4 * err(first))
    big = np.zeros((2000, 1400), np.uint8)
    big[0:1700, 0:900] = 255                                # "object" swallowing a picture and a hand
    out, net = limit_removal(big)
    check("safety net keeps the inside of the page", net and not out[300:1500, 300:800].any() and out[800, 20] > 0)
    small = np.zeros((2000, 1400), np.uint8)
    small[0:200, 0:150] = 255
    check("a clamp is still removed", limit_removal(small)[1] is False)
    both = big.copy()
    both[0:600, 1100:1300] = 255                            # and a clamp at the top edge, apart from it
    out, net = limit_removal(both)
    check("a clamp at the border is removed even when the safety net was needed for something else", net and out[300, 1200] > 0 and not out[300:1500, 300:800].any())
    print("Result:", "all ok" if not BAD else f"{len(BAD)} failures")
    return 1 if BAD else 0


if __name__ == "__main__":
    raise SystemExit(main())
