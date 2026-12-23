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
# a second shot whose picture does not match (tilted, badly straightened) but which reads the same: found by the text
from bookscan.text import ocr as OCR  # noqa: E402
rng = np.random.default_rng(7)
vocab = [f"wort{n}abc" for n in range(400)]
def words_of(seed):
    r = np.random.default_rng(seed)
    return [(vocab[int(i)], 90, 10 * k, 10, 10 * k + 8, 20) for k, i in enumerate(r.integers(0, 400, 120))]
a1 = add(31)
b1 = add(32)                                                              # a different picture: the picture match cannot see it
add(33)
ocr_dir = p.root / "cache" / "ocr"
ocr_dir.mkdir(parents=True, exist_ok=True)
for cid, seed in ((a1, 1), (b1, 1)):
    for q in [q for q in p.pages() if q.capture_id == cid]:
        OCR._write_hocr(ocr_dir / f"{q.key}.hocr", 800, 600, [{"words": words_of(seed + (q.part == "R")), "angle": 0}])
ft = repair.find_repeats(p)
checks.append(("the same text in a different picture is found", any({f.params["a"], f.params["b"]} == {a1, b1} for f in ft)))
done_t = repair.auto_apply(p, only=("repeats",))
left_t = {q.capture_id for q in p.pages()}
checks.append(("and it is folded: one of the two is gone", any(x["id"].startswith("repeats:") and {x["params"]["a"], x["params"]["b"]} == {a1, b1} for x in done_t["applied"]) and len({a1, b1} & left_t) == 1))
repair.undo_last(p)
for q in [q for q in p.pages() if q.capture_id == b1]:
    OCR._write_hocr(ocr_dir / f"{q.key}.hocr", 800, 600, [{"words": words_of(99), "angle": 0}])
checks.append(("other text is left alone", not any({f.params["a"], f.params["b"]} == {a1, b1} for f in repair.find_repeats(p))))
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
