"""Every tool of the page editor that changes the look reaches the finished picture of a page that was already rendered, and taking it back does too."""
import os
import sys
from pathlib import Path

from tests import test_redact as R                                        # (sets JBS_HOME to an empty folder)

import cv2
import numpy as np

from bookscan.core.project import Project
from bookscan.imaging import pipeline as P

VALUES = {"bright": 1, "contrast": 2, "blackpt": 40, "tilt": 3.0, "erase": [[0.1, 0.1, 0.6, 0.5]], "crop": [0.1, 0.1, 0.9, 0.7],
          "recolor": [{"rect": [0.0, 0.0, 1.0, 1.0], "mode": "ink", "color": "#c02020"}], "spots": [{"pts": [[0.5, 0.4]], "r": 0.1}],
          "picture": [[0.1, 0.1, 0.9, 0.9]], "corners": [[0.1, 0.1], [0.95, 0.0], [1.0, 1.0], [0.0, 1.0]]}
NEEDS_TEXT = {"retype"}                                                    # set where words were recognised: tested in test_retype


def main():
    ok = set(P.HAND_KEYS) == set(VALUES) | NEEDS_TEXT
    print("OK  " if ok else "FAIL", "every tool is tested here", sorted(set(P.HAND_KEYS) ^ (set(VALUES) | NEEDS_TEXT)))
    p = Project.create("Look", Path(os.environ["JBS_HOME"]), layout="single")
    p.add_capture(R.page(), None, "auto", "single", {})
    pid = p.pages()[0].id
    auto = dict(p.pages()[0].overrides or {})

    def made(over):
        p.update_page(pid, overrides={**auto, **over})
        res = P.run(p, progress=False)
        return cv2.imread(res.renders[p.pages()[0].key]["color"]), Path(res.renders[p.pages()[0].key]["color"]).stat().st_mtime_ns
    plain, t0 = made({})
    for name, value in VALUES.items():
        img, t = made({name: value})
        moved = t != t0 and (name == "picture" or img.shape != plain.shape or np.abs(img.astype(int) - plain).max() > 20)      # (a picture area on plain text may look the same)
        back, t0 = made({})
        same = back.shape == plain.shape and np.abs(back.astype(int) - plain).max() < 3
        print("OK  " if moved and same else "FAIL", name, "" if moved and same else f"changed: {moved}, taken back: {same}")
        ok &= moved and same
    print("Result:", "all ok" if ok else "FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
