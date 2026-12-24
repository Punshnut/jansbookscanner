"""The survey: two shots of one page, the sharp one with a hand over the print, the free one soft - the free one is taken out of the bin
or the two are calculated into one; the raw pictures stay."""
import os
import sys
import tempfile
from pathlib import Path

os.environ["JBS_HOME"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from bookscan.capture import survey  # noqa: E402
from bookscan.core import mended  # noqa: E402
from bookscan.core.project import Project  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


def scene(hand: bool, shift: int = 0) -> np.ndarray:
    rng = np.random.default_rng(7)
    img = np.full((900, 1200, 3), 25, np.uint8)                                  # the mat
    page = np.full((700, 900, 3), 235, np.uint8)
    for y in range(40, 660, 22):                                                  # lines of "text" with texture
        for x in range(40, 860, 38):
            w = int(rng.integers(14, 34))
            cv2.rectangle(page, (x, y), (x + w, y + 9), (30, 30, 30), -1)
    img[100 + shift:800 + shift, 150:1050] = page
    if hand:                                                                      # skin coming in from the bottom edge over the page
        cv2.ellipse(img, (600, 899), (220, 360), 0, 180, 360, (120, 140, 205), -1)
    return img


p = Project.create("Survey", Path(os.environ["JBS_HOME"]), layout="single")
sharp_hand = cv2.imencode(".jpg", scene(True))[1].tobytes()
soft_free = cv2.imencode(".jpg", cv2.GaussianBlur(scene(False, 6), (0, 0), 2.0))[1].tobytes()
a, _ = p.add_capture(sharp_hand, None, "auto", "single", {"report": {"sharpness": 900.0, "score": 80.0}})
b, _ = p.add_capture(soft_free, None, "auto", "single", {"report": {"sharpness": 300.0, "score": 70.0}})
p.trash_capture(b)
raw_a = (p.root / p.pages()[0].file).read_bytes()

res = survey.run(p)
g = res["groups"]
check("the two shots form one group", len(g) == 1 and {s["id"] for s in g[0]["shots"]} == {a, b}, g)
check("the shot with the hand is seen as covered", g and next(s for s in g[0]["shots"] if s["id"] == a)["covered"])
check("the free shot is not", g and not next(s for s in g[0]["shots"] if s["id"] == b)["covered"])
made = g and g[0]["mended"]
if made:
    check("the shots are calculated into one", made["filled"] >= survey.FILLED, made)
    img = mended.path_for(p.root, a, p.root / p.pages()[0].file)
    check("the calculated picture is found for the capture", img is not None)
    out = cv2.imread(str(img))
    check("the hand is gone from it", float(survey._hand_mask(out).mean()) < 0.01, float(survey._hand_mask(out).mean()))
else:
    check("else the free shot is the one that stays", g and g[0]["keep"] == b and g[0]["restored"], g)
again = survey.run(p)
check("a second run changes nothing and does not calculate again", again["groups"][0]["keep"] == a and again["groups"][0]["mended"] and not again["set_aside"] and not again["restored"])
from bookscan.imaging import pipeline  # noqa: E402
args, _h = pipeline.capture_job(p, p.settings(), [pg for pg in p.pages() if pg.capture_id == a], None, None)
check("the geometry reads the calculated picture", "mended" in args[0], args[0])
check("the raw picture is untouched", (p.root / p.pages()[0].file).read_bytes() == raw_a if p.pages() else True)
# the sharp shot is free and lay in the bin, the soft one is in the book: the sharp one comes back and takes the place
q = Project.create("Survey2", Path(os.environ["JBS_HOME"]), layout="single")
soft_in, _ = q.add_capture(cv2.imencode(".jpg", cv2.GaussianBlur(scene(False, 4), (0, 0), 2.0))[1].tobytes(), None, "auto", "single", {"report": {"sharpness": 300.0}})
sharp_bin, _ = q.add_capture(cv2.imencode(".jpg", scene(False))[1].tobytes(), None, "auto", "single", {"report": {"sharpness": 900.0}})
q.trash_capture(sharp_bin)
r2 = survey.run(q)
check("the sharp free shot is taken out of the bin and the soft one goes", r2["restored"] == 1 and r2["set_aside"] == 1 and [pg.capture_id for pg in q.pages()] == [sharp_bin], r2)
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
