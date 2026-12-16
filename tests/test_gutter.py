"""Gutter position on real captures that used to fail (hand, blank page, fold-out map, shadows, curved pages).

A wrong gutter destroys the ends of all lines, so two things are checked: the line lies at the fold (x near the top
and near the bottom, analysis width 2304, each confirmed by eye) and it runs through no print.
Run: python -m tests.test_gutter
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from bookscan.imaging import geometry as G

FIX = Path(__file__).parent / "fixtures" / "gutter"
TOL = 15                      # px of 2304, about 2 mm
MAX_INK = 0.006               # share of the line that may lie on letters

#            name            x at y=450, x at y=1450
EXPECTED = {"hand13": (1294, 1263), "hand14": (1284, 1253), "hand15": (1277, 1263), "blankleft": (1165, 1189),
            "map": (1510, 1500), "text10": (1181, 1207), "toc2": (1161, 1200), "clamps_leas6": (1090, 1149),
            "title_leas2": (1118, 1157), "steckbrief": (1206, 1214), "himmel": (1223, 1219), "muentzer": (1227, 1197)}
OPEN_GAP = {"steckbrief", "himmel", "muentzer"}   # a black gap between the pages counts as "ink" itself
WIDE = {"map": 30}            # the fold-out has no visible crease: anywhere in the narrow blank strip is right


def main() -> int:
    """Compare the detected gutter of each fixture with its expected position."""
    bad = 0
    for name, (top, bottom) in EXPECTED.items():
        img = cv2.imread(str(FIX / f"{name}.jpg"))
        a, b = G.capture_spine_candidates(img)[0][:2]
        err = max(abs(a * 450 + b - top), abs(a * 1450 + b - bottom))
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        mask = G.paper_mask(img)
        _, ink = G.fold_evidence(gray, mask)
        rows = np.nonzero(mask.any(axis=1))[0]
        ys = np.arange(int(rows[0] + 0.05 * len(rows)), int(rows[-1] - 0.05 * len(rows)), 3)
        crossed = float(ink[ys, np.clip(np.rint(a * ys + b).astype(int), 0, gray.shape[1] - 1)].mean())
        ok = err <= WIDE.get(name, TOL) and (crossed <= MAX_INK or name in OPEN_GAP)
        bad += not ok
        print(f"{'OK  ' if ok else 'FAIL'} {name:14s} off by {err:4.0f} px, on letters {crossed:.3f}")
    print("Result:", "all ok" if not bad else f"{bad} failures")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
