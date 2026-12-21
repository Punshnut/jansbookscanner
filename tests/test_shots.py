"""Burst mode: the picture with a soft part loses, the next best are kept beside the book and can be taken instead."""
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

from bookscan.capture import quality as Q
from bookscan.core import shots
from bookscan.core.project import Project

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


rng = np.random.default_rng(2)
sharp = np.full((1200, 1600, 3), 225, np.uint8)
for y in range(60, 1160, 34):
    cv2.putText(sharp, "".join(chr(int(c)) for c in rng.integers(97, 123, 70)), (40, y), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (20, 20, 20), 2)
half = sharp.copy()
half[:, 800:] = cv2.blur(sharp, (15, 1))[:, 800:]                    # one page still moving
soft = cv2.GaussianBlur(sharp, (0, 0), 2.0)
ranked = Q.rank_burst([(50.0, soft, "soft"), (51.0, half, "half"), (50.5, sharp, "sharp")])
check("sharp first, one soft page next to last", [r for _, _, r in ranked][0] == "sharp", [r for _, _, r in ranked])

with tempfile.TemporaryDirectory() as tmp:
    p = Project(Path(tmp) / "Book")
    one, two = cv2.imencode(".jpg", sharp)[1].tobytes(), cv2.imencode(".jpg", soft)[1].tobytes()
    cid, _ = p.add_capture(one, None, "manual", "single")
    shots.keep(p.root, cid, [two])
    name = shots.of(p.root, cid)[0].name
    shots.use(p, cid, name)
    raw = p.root / p.pages()[0].file
    check("the kept shot took the place, the old one is kept", raw.read_bytes() == two and shots.of(p.root, cid)[0].read_bytes() == one)
    check("and creates no page", len(p.pages()) == 1)
    p.db.close()
print("Result:", "all ok" if ok else "FAILURES")
sys.exit(0 if ok else 1)
