"""Gutter position on real captures that used to fail (hand holding the book, blank page, fold-out map, tilted fold).

Expected values: x of the fold near the top and the bottom edge of the book, analysis width 2304. The values come from the
outline notch and were each confirmed by eye on the image, so the test guards against regressions.
Run: python -m tests.test_gutter
"""
from __future__ import annotations

from pathlib import Path

import cv2

from bookscan import geometry as G

FIX = Path(__file__).parent / "fixtures" / "gutter"
TOL = 25            # px of 2304 = about 3 mm

#            name            (y, x) top      (y, x) bottom
EXPECTED = {"hand13": ((344, 1291), (1500, 1266)), "hand14": ((344, 1287), (1499, 1258)),
            "hand15": ((342, 1282), (1499, 1255)), "blankleft": ((371, 1172), (1555, 1197)),
            "map": ((368, 1496), (1542, 1479)), "text10": ((373, 1145), (1557, 1188)),
            "toc2": ((371, 1163), (1555, 1189)), "clamps_leas6": ((362, 1092), (1545, 1164)),
            "title_leas2": ((377, 1119), (1557, 1168)), "steckbrief": ((368, 1197), (1497, 1192))}


def main() -> int:
    bad = 0
    for name, points in EXPECTED.items():
        img = cv2.imread(str(FIX / f"{name}.jpg"))
        a, b = G.capture_spine_candidates(img)[0][:2]
        err = max(abs(a * y + b - x) for y, x in points)
        bad += err > TOL
        print(f"{'OK  ' if err <= TOL else 'FAIL'} {name:14s} off by {err:5.0f} px")
    print("Result:", "all ok" if not bad else f"{bad} failures")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
