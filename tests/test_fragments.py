"""Test of the fragment double check: stray spots outside text/picture are removed, content stays.

Usage: .venv/bin/python -m tests.test_fragments
"""
from __future__ import annotations

import sys

import cv2
import numpy as np

from bookscan.imaging.pageclean import clean_fragments

from bookscan.imaging import pipeline as P

rng = np.random.default_rng(3)


def page_with_text():
    """Clean synthetic page with body text, running head and folio."""
    img = np.full((2200, 1500, 3), 245, np.uint8)
    for i in range(30):
        cv2.putText(img, "Die Bauern zogen im Fruehjahr durch das Land", (170, 320 + i * 52), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (30, 30, 30), 2)
    cv2.putText(img, "DER BAUERNKRIEG", (170, 130), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (40, 40, 40), 2)
    cv2.putText(img, "114", (740, 2110), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (40, 40, 40), 2)
    return img


def line_starts_kept() -> bool:
    """The first letter of a line sticking out of the measured text block is print, not dirt."""
    img = np.full((2000, 1400, 3), 245, np.uint8)
    for row in range(400, 1500, 60):
        cv2.putText(img, "ein Satz der hier steht und weiter geht", (300, row), 0, 1.2, (20, 20, 20), 2)
    cv2.putText(img, "V", (268, 400), 0, 1.2, (20, 20, 20), 2)
    cv2.circle(img, (80, 900), 9, (20, 20, 20), -1)                       # real dirt far from the text
    out, info = clean_fragments(img, {"text_box": [360, 370, 1250, 1490], "ptype": "text", "mode": "normal"})
    return bool((out[375:405, 268:296] < 120).any() and (out[890:912, 70:92] > 200).all())


def main() -> int:
    bad = 0
    img = page_with_text()
    meas = P.measure_page(img)
    meas.update({"mode": "normal"})
    ref = img.copy()
    # stray fragments: clamp remnant far right, shadow blob bottom left, dots in the margin
    cv2.rectangle(img, (1390, 800), (1450, 880), (20, 20, 20), -1)
    cv2.circle(img, (60, 1900), 28, (30, 30, 30), -1)
    cv2.rectangle(img, (700, 12), (760, 50), (25, 25, 25), -1)
    out, info = P.clean_fragments(img, meas)
    print("removed:", info["removed"], "left:", info["left"])
    for name, (x, y) in {"rechts": (1420, 840), "links unten": (60, 1900), "oben": (730, 30)}.items():
        ok = out[y, x].mean() > 200
        bad += not ok
        print(("OK  " if ok else "FEHL"), "Fragment", name, "entfernt")
    # text, header and folio must stay unchanged
    for name, box in {"Text": (170, 300, 1300, 1900), "Kopfzeile": (170, 100, 700, 140), "Seitenzahl": (730, 2085, 830, 2125)}.items():
        x0, y0, x1, y1 = box
        d = np.abs(out[y0:y1, x0:x1].astype(int) - ref[y0:y1, x0:x1].astype(int)).mean()
        ok = d < 0.5
        bad += not ok
        print(("OK  " if ok else "FAIL"), name, "unchanged", f"{d:.2f}")
    # full-page picture: leave untouched
    meas2 = dict(meas, mode="fullbleed")
    out2, info2 = P.clean_fragments(img, meas2)
    ok = info2["removed"] == 0
    bad += not ok
    print(("OK  " if ok else "FAIL"), "full-bleed is not cleaned")
    if not line_starts_kept():
        print("FAIL line starts kept")
        return 1
    print("OK   line starts kept, dirt removed")
    from bookscan.imaging.pageclean import wipe_mat_strips
    pg = page_with_text()
    mat = pg.copy()
    mat[1900:1960, 250:1250] = (70, 40, 25)                 # dark blue bar: the cutting mat below the page
    out, n = wipe_mat_strips(mat)
    gray = pg.copy()
    gray[1900:1960, 250:1250] = (40, 40, 40)                # the same bar in neutral grey is a printed band: it stays
    kept, n2 = wipe_mat_strips(gray)
    ok = n == 1 and out[1930, 700].min() > 200 and n2 == 0 and kept[1930, 700].max() < 60
    print("OK  " if ok else "FAIL", " mat strip wiped, printed band kept")
    bad += 0 if ok else 1
    from bookscan.imaging.pageclean import wipe_ruler_strips
    rl = pg.copy()
    rl[90:150, 150:700] = 245
    cv2.putText(rl, "DER BAUERNKRIEG", (170, 215), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (40, 40, 40), 2)
    for x in range(120, 1380, 60):
        cv2.putText(rl, str(x // 60), (x, 50), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (20, 20, 20), 3)
    for x in range(100, 1400, 12):
        rl[56:92, x:x + 2] = (30, 30, 30)                   # ticks
    rl[92:100, 100:1400] = (30, 30, 30)                      # the ruler: numerals and a dark edge, wide and tall, at the border
    out, n = wipe_ruler_strips(rl)
    head, n0 = wipe_ruler_strips(pg)                        # a clean page: head line and folio stay
    ok = n >= 1 and out[:110].min() > 200 and n0 == 0 and head.min() < 100
    print("OK  " if ok else "FAIL", " ruler above the page wiped, head and folio kept")
    from bookscan.imaging.pageclean import wipe_above_band
    bd = np.full((1000, 800, 3), 245, np.uint8)
    cv2.putText(bd, "23 24 25", (100, 40), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (20, 20, 20), 3)
    bd[60:100, 30:780] = (70, 70, 70)                       # a printed head band under the mat's ruler
    got, nb = wipe_above_band(bd)
    clean, n1 = wipe_above_band(np.full((1000, 800, 3), 245, np.uint8))
    ok = nb == 1 and got[:58].min() > 200 and got[70:90, 100:700].max() < 100 and n1 == 0
    print("OK  " if ok else "FAIL", " ruler numerals above a printed head band wiped, the band stays")
    bad += 0 if ok else 1
    from bookscan.imaging.pageclean import wipe_foot_streaks
    ft = np.full((1000, 800, 3), 245, np.uint8)
    cv2.putText(ft, "Text of the page", (100, 500), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (20, 20, 20), 3)
    ft[960:963, 150:600] = (20, 20, 30)                     # a dark dash line far below the last print: the edge of the sheet or the mat
    ft[560:563, 150:600] = (20, 20, 30)                     # a rule right under print
    got, nf = wipe_foot_streaks(ft)
    tb = np.full((1000, 800, 3), 245, np.uint8)
    cv2.putText(tb, "Last row of a table", (100, 925), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (20, 20, 20), 2)
    tb[940:943, 90:600] = (20, 20, 30)                      # the bottom rule of a table with print above it
    kept, nk = wipe_foot_streaks(tb)
    ok = nf == 1 and got[955:970, 150:600].min() > 200 and got[560:563, 150:600].max() < 100 and nk == 0 and kept[940:943, 90:600].max() < 100
    print("OK  " if ok else "FAIL", " a lone dash line at the foot is wiped, a rule that belongs to print stays")
    bad += 0 if ok else 1
    from bookscan.imaging.pageclean import clamp_mask, prune_interior
    cl = np.full((1000, 800, 3), 245, np.uint8)
    cl[300:420, 380:470] = (20, 20, 20)
    cl[380:420, 390:460] = (30, 30, 230)                    # a black clamp with a red head, hanging into the middle of the page
    om = np.zeros((1000, 800), np.uint8)
    om[300:420, 380:470] = 255
    pr, nd = prune_interior(om, flat=cl)
    pic = np.full((1000, 800, 3), 245, np.uint8)
    pic[300:420, 380:470] = (90, 140, 90)                   # a green patch of a picture of about the same size
    pp, npc = prune_interior(om, flat=pic)
    ok = nd == 0 and pr.any() and clamp_mask(om, cl).any() and npc == 1 and not pp.any() and not clamp_mask(om, pic).any()
    print("OK  " if ok else "FAIL", " a black and red clamp in the middle of the page is kept in the mask, a patch of a picture is not")
    bad += 0 if ok else 1
    print("Result:", "all ok" if not bad else f"{bad} failures")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
