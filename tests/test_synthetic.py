"""Checks on pictures made here (no photographs): a drawn book on a dark mat. These run in every checkout, also without the private fixtures."""
import cv2
import numpy as np

from bookscan.capture import quality as Q

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("OK   " if cond else "FAIL ") + name, info if not cond else "")


def drawn_book(w=1280, h=960, shift=0):
    """Two pale pages with lines of 'text' and a darker gutter, on a dark mat."""
    img = np.full((h, w, 3), (38, 42, 40), np.uint8)
    x0, x1, y0, y1 = 200 + shift, w - 200 + shift, 120, h - 120
    cv2.rectangle(img, (x0, y0), (x1, y1), (232, 232, 226), -1)
    mid = (x0 + x1) // 2
    cv2.line(img, (mid, y0), (mid, y1), (150, 150, 148), 5)
    rng = np.random.default_rng(3)
    for side in (x0 + 50, mid + 50):
        for y in range(y0 + 50, y1 - 40, 26):
            cv2.line(img, (side, y), (side + int(rng.integers(300, 440)), y), (40, 40, 40), 4)
    return img


book = drawn_book()
mask, scale = Q.book_mask(book)
share = float((mask > 0).mean())
check("the book is found on the mat", 0.45 < share < 0.75, share)
ys, xs = np.nonzero(mask)
check("and lies in the middle", abs(xs.mean() / mask.shape[1] - 0.5) < 0.05, xs.mean() / mask.shape[1])
still = Q.motion(Q.small_gray(book), Q.small_gray(drawn_book()))
moved = Q.motion(Q.small_gray(book), Q.small_gray(drawn_book(shift=60)))
check("an unmoved picture has no motion", still < 0.01, still)
check("a shifted book is moving", moved > 1.0, moved)
rep = Q.analyze(book, full_sharpness=False)
check("the light of a plain picture is judged", rep.light_level in ("green", "yellow", "red"), rep.light_level)
dark = (book * 0.15).astype(np.uint8)
check("a picture that is far too dark is not green", Q.analyze(dark, full_sharpness=False).light_level != "green")
print("Result:", "all ok" if ok else "FAILURES")
