"""Gutter position on real captures that used to fail (hand, blank page, fold-out map, shadows, curved pages).

A wrong gutter destroys the ends of all lines, so two things are checked: the line lies at the fold (x near the top
and near the bottom, analysis width 2304, each confirmed by eye) and it runs through no print (holes of the binding or the crease itself are not print).
Run: python -m tests.test_gutter
"""
from __future__ import annotations
# The fixtures are real photographs and stay private (not in the public repository): without them this test has nothing to look at.
import sys as _sys
from pathlib import Path as _Path
if not (_Path(__file__).resolve().parent / "fixtures").is_dir():
    print("SKIP: tests/fixtures (real photos, kept private) is not in this checkout")
    _sys.exit(0)

from pathlib import Path

import cv2
import numpy as np

from bookscan.imaging import geometry as G

FIX = Path(__file__).parent / "fixtures" / "gutter"
TOL = 15                      # px of 2304, about 2 mm
MAX_INK = 0.002               # share of the rows in which the line may cut through print

#            name            x at y=450, x at y=1450
EXPECTED = {"hand13": (1294, 1263), "hand14": (1284, 1253), "hand15": (1277, 1263), "blankleft": (1165, 1189),
            "map": (1510, 1500), "text10": (1147, 1179), "toc2": (1161, 1200), "clamps_leas6": (1102, 1152),
            "title_leas2": (1118, 1157), "steckbrief": (1206, 1214), "himmel": (1223, 1219), "muentzer": (1227, 1197)}
OPEN_GAP = {"steckbrief", "himmel", "muentzer", "map"}   # a black gap or printed map at the fold counts as "ink" itself
WIDE = {"map": 30}            # the fold-out has no visible crease: anywhere in the narrow blank strip is right


def main() -> int:
    """Compare the detected gutter of each fixture with its expected position."""
    bad = 0
    controls: list[float] = []          # a line moved into a text column must register, else the measure is blind
    for name, (top, bottom) in EXPECTED.items():
        img = cv2.imread(str(FIX / f"{name}.jpg"))
        a, b = G.capture_spine_candidates(img)[0][:2]
        err = max(abs(a * 450 + b - top), abs(a * 1450 + b - bottom))
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        mask = G.paper_mask(img)
        _, ink = G.fold_evidence(gray, mask)
        rows = np.nonzero(mask.any(axis=1))[0]
        ys = np.arange(int(rows[0] + 0.05 * len(rows)), int(rows[-1] - 0.05 * len(rows)), 3)
        xs = np.rint(a * ys + b).astype(int)

        def cut_text(shift: int, ink=ink, ys=ys, xs=xs, gray=gray) -> float:
            """Share of rows where print runs through the line `shift` px beside the gutter: letters on it and on both sides."""
            at = [ink[ys, np.clip(xs + shift + d, 0, gray.shape[1] - 1)] for d in (-14, 0, 14)]
            return float((at[0] * at[1] * at[2]).mean())

        crossed = cut_text(0)
        controls.append(max(cut_text(s) for s in range(-500, -100, 40)))
        ok = err <= WIDE.get(name, TOL) and (crossed <= MAX_INK or name in OPEN_GAP)
        bad += not ok
        print(f"{'OK  ' if ok else 'FAIL'} {name:14s} off by {err:4.0f} px, through text {crossed:.4f}")
    if max(controls) <= MAX_INK:
        print("FAIL the print measure never fires")
        bad += 1
    print("Result:", "all ok" if not bad else f"{bad} failures")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
