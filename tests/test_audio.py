"""Knock detector on synthetic audio: three knocks are found, one is suppressed (refractory), steady loud noise gives no hit.

Usage: .venv/bin/python -m tests.test_audio
"""
from __future__ import annotations

import sys

import numpy as np

from bookscan.capture.audio import BLOCK, KnockDetector


def main() -> int:
    """Feed synthetic audio with knocks into the detector and check which ones are reported."""
    rng = np.random.default_rng(0)
    det = KnockDetector()
    hits = []
    for i in range(600):                                   # 12 s at 20 ms per block
        sec = i * 0.02
        block = rng.normal(0, 0.004, BLOCK).astype(np.float32)
        if any(abs(sec - k) < 0.01 for k in (3.0, 6.0, 6.1, 9.0)):
            block += rng.normal(0, 0.3, BLOCK).astype(np.float32)
        if det.feed(block, now=sec):
            hits.append(round(sec, 2))
    ok1 = hits == [3.0, 6.0, 9.0]
    print(("OK  " if ok1 else "FAIL"), "knocks at 3/6/9 s found, the one at 6.1 s suppressed", hits)
    det2 = KnockDetector()
    false = sum(det2.feed(rng.normal(0, 0.05, BLOCK).astype(np.float32), now=i * 0.02) for i in range(500))
    ok2 = false == 0
    print(("OK  " if ok2 else "FAIL"), "steady loud noise gives no hit", false)
    print("Result:", "all ok" if ok1 and ok2 else "failures")
    return 0 if ok1 and ok2 else 1


if __name__ == "__main__":
    sys.exit(main())
