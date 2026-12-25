"""Regression test for object detection: real captures + synthetic cases.

Usage:  .venv/bin/python -m tests.test_objects
Reference: tests/fixtures/objects_expected.json (regions in relative coordinates 0..1 that must be masked / stay free).
"""
from __future__ import annotations
# The fixtures are real photographs and stay private (not in the public repository): without them this test has nothing to look at.
import sys as _sys
from pathlib import Path as _Path
if not (_Path(__file__).resolve().parent / "fixtures").is_dir():
    print("SKIP: tests/fixtures (real photos, kept private) is not in this checkout")
    _sys.exit(0)

import glob
import json
import os
import sys
from pathlib import Path

import cv2
import numpy as np

from bookscan.imaging import geometry as G
from bookscan.imaging import objects as O

FIX = Path(__file__).parent / "fixtures" / "objects_expected.json"


def detect(path: str) -> np.ndarray:
    """Mask as in the pipeline: detected objects OR everything outside the page area (table/overhang)."""
    img = cv2.imread(path)
    s = 2304 / img.shape[1]
    sm = cv2.resize(img, (2304, int(img.shape[0] * s)), interpolation=cv2.INTER_AREA)
    obj = O.detect_objects(sm, G.paper_mask(sm))
    _, _, objmask, pagemask = G.analyze_capture(img, "double")
    objmask = cv2.resize(objmask, (obj.shape[1], obj.shape[0]), interpolation=cv2.INTER_NEAREST)
    pm = cv2.resize(pagemask, (obj.shape[1], obj.shape[0]), interpolation=cv2.INTER_NEAREST)
    return np.maximum(np.maximum(obj, objmask), (pm == 0).astype(np.uint8) * 255)


def frac(mask: np.ndarray, box) -> float:
    H, W = mask.shape
    x0, y0, x1, y1 = box
    sub = mask[int(y0 * H):int(y1 * H), int(x0 * W):int(x1 * W)]
    return float((sub > 0).mean()) if sub.size else 0.0


def main() -> int:
    """Compare the detected objects of every fixture with the reference."""
    exp = json.loads(FIX.read_text())
    bad = 0
    for case in exp:
        hits = sorted(glob.glob(str(FIX.parent / case["file"])))
        path = hits[0] if hits else ""
        if not path or not os.path.exists(path):
            print(f"skipped (file missing): {case['file']}")
            continue
        m = detect(path)
        for box in case.get("must_mask", []):
            f = frac(m, box)
            ok = f >= 0.6
            bad += not ok
            print(("OK  " if ok else "FAIL"), case["name"], "masked", box, f"{f:.2f}")
        for box in case.get("must_keep", []):
            f = frac(m, box)
            ok = f <= 0.05
            bad += not ok
            print(("OK  " if ok else "FAIL"), case["name"], "free    ", box, f"{f:.2f}")
    print("Result:", "all ok" if not bad else f"{bad} failures")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
