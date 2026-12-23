"""The same pages photographed twice in a row (no page numbers read): found, the sharper shot stays, the other goes to the bin and
comes back with undo; other pages and a view of the same pages far away in the book are left alone."""
import os
import sys
import tempfile
from pathlib import Path

os.environ["JBS_HOME"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from bookscan.core import repair  # noqa: E402
from bookscan.core.project import Project  # noqa: E402

p = Project.create("Rep", Path(os.environ["JBS_HOME"]), layout="double")


def jpg(seed, blur=0):
    r = np.random.default_rng(seed)
    img = np.full((600, 800, 3), 235, np.uint8)
    for y in range(40, 560, 24):
        cv2.rectangle(img, (60, y), (60 + int(r.integers(200, 680)), y + 10), (30, 30, 30), -1)
    for _ in range(40):
        cv2.circle(img, (int(r.integers(60, 740)), int(r.integers(40, 560))), int(r.integers(3, 9)), (40, 40, 40), -1)
    if blur:
        img = cv2.GaussianBlur(img, (0, 0), blur)
    return cv2.imencode(".jpg", img)[1].tobytes()


def add(seed, blur=0):
    return p.add_capture(jpg(seed, blur), None, "auto", "double", {})[0]


first = [add(s) for s in (1, 2, 3)]
soft = add(3, 1.0)                                    # the same pages as the third capture, softer
add(4)
add(5)
checks = []
found = repair.find_repeats(p)
checks.append(("one pair found", len(found) == 1 and found[0].certain))
checks.append(("it names the two captures", bool(found) and {found[0].params["a"], found[0].params["b"]} == {first[2], soft}))
n_before = len(p.pages())
plan = repair.plan(p)
checks.append(("the plan changes nothing", len(p.pages()) == n_before and any(f["fixer"] == "repeats" for f in plan["findings"])))
done = repair.auto_apply(p, only=("repeats",))
left = {q.capture_id for q in p.pages()}
checks.append(("applied once", len(done["applied"]) == 1 and not done["failed"]))
checks.append(("the sharper capture stays", first[2] in left and soft not in left))
checks.append(("two pages less", len(p.pages()) == n_before - 2))
checks.append(("nothing left to find", repair.find_repeats(p) == []))
repair.undo_last(p)
checks.append(("undo brings the shot back", soft in {q.capture_id for q in p.pages()}))
many = Project.create("Viele", Path(os.environ["JBS_HOME"]), layout="double")
for seed in range(1, 8):                                                  # every page photographed twice: that is a fault of the matching, not seven slips
    for _ in range(2):
        many.add_capture(jpg(100 + seed), None, "auto", "double", {})
fm = repair.find_repeats(many)
checks.append(("too many at once are only proposals", len(fm) >= 6 and not any(f.certain for f in fm)))
checks.append(("and nothing is done by itself", repair.auto_apply(many, only=("repeats",))["applied"] == []))
bad = 0
for name, ok in checks:
    print("OK  " if ok else "FAIL", name)
    bad += not ok
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
