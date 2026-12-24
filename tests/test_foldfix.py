"""Residual foreshortening at the fold: print that is too narrow next to the gutter is measured by its pitch and stretched back.

Usage: PYTHONPATH=. .venv/bin/python tests/test_foldfix.py
"""
from __future__ import annotations

import sys

import cv2
import numpy as np

from bookscan.imaging import foldfix as F

BAD = []


def check(name, cond, detail=""):
    print("OK  " if cond else "FAIL", name, "" if cond else f"-> {detail}")
    if not cond:
        BAD.append(name)


def page(w=1800, h=2400):
    rng = np.random.default_rng(4)
    img = np.full((h, w, 3), 240, np.uint8)
    letters = "abcdefghiklmnoprstuwz"
    for i in range(38):
        line, n = "", 0
        while n < 78:
            word = "".join(rng.choice(list(letters), int(rng.integers(2, 9))))
            line += word + " "
            n += len(word) + 1
        cv2.putText(img, line, (60, 180 + i * 52), cv2.FONT_HERSHEY_SIMPLEX, 0.95, (25, 25, 25), 2)
    return img


def squeeze(img, share=0.2, low=0.75):
    """Compress the first `share` of the width the way a steep page looks: pitch low at the edge, 1 at `share`."""
    h, w = img.shape[:2]
    x = np.arange(w, dtype=np.float32)
    u = x / w
    s = np.where(u < share, low + (1 - low) * (u / share), 1.0)
    pos = np.cumsum(s)                                  # where a source column lands
    src = np.interp(np.arange(int(pos[-1])), pos, x).astype(np.float32)
    return cv2.remap(img, np.tile(src[None, :], (h, 1)), np.tile(np.arange(h, dtype=np.float32)[:, None], (1, len(src))), cv2.INTER_CUBIC)


def main() -> int:
    flat = page()
    prof = F.profile(flat, "R")
    check("an even page is left alone", prof is None or not F.believable(*prof) or F.stretch(prof[0], prof[1], flat.shape[1]) is None,
          None if prof is None else np.round(prof[1][:10], 2))
    sq = squeeze(flat)
    prof = F.profile(sq, "R")
    check("a squeezed fold is measured", prof is not None and F.believable(*prof), None if prof is None else np.round(prof[1][:10], 2))
    if prof is not None and F.believable(*prof):
        src = F.stretch(prof[0], prof[1], sq.shape[1])
        check("and stretched", src is not None and len(src) > sq.shape[1] + 20, None if src is None else len(src) - sq.shape[1])
    prof_l = F.profile(sq[:, ::-1].copy(), "L")
    check("the left page is read from its right side", prof_l is not None and F.believable(*prof_l))
    check("a single page has no fold", F.profile(flat, "F") is None)
    print("Result:", "all ok" if not BAD else f"{len(BAD)} failures: {', '.join(BAD)}")
    return 1 if BAD else 0


if __name__ == "__main__":
    sys.exit(main())
