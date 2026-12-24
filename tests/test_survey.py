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
# half sharp, half soft in opposite halves: the zones of the other shot are taken, no hand is needed
def half(sharp_left: bool) -> np.ndarray:
    im = scene(False, 0 if sharp_left else 5)
    blur = cv2.GaussianBlur(im, (0, 0), 1.2)
    out = im.copy()
    if sharp_left:
        out[:, 600:] = blur[:, 600:]
    else:
        out[:, :600] = blur[:, :600]
    return out
r = Project.create("Survey3", Path(os.environ["JBS_HOME"]), layout="single")
c1, _ = r.add_capture(cv2.imencode(".jpg", half(True), [cv2.IMWRITE_JPEG_QUALITY, 97])[1].tobytes(), None, "auto", "single", {"report": {"sharpness": 700.0}})
c2, _ = r.add_capture(cv2.imencode(".jpg", half(False), [cv2.IMWRITE_JPEG_QUALITY, 97])[1].tobytes(), None, "auto", "single", {"report": {"sharpness": 650.0}})
r3 = survey.run(r)
m3 = r3["groups"] and r3["groups"][0]["mended"]
check("a page that is soft in one half is completed from the other shot", m3 and m3["sharpened"] >= survey.SOFT_MIN, r3["groups"][0]["mended"] if r3["groups"] else r3)
# undo brings the group back as it was, and it is left alone afterwards
key = r3["groups"][0]["key"]
survey.undo(r, key)
check("undo restores both shots and removes the calculated picture", [pg.capture_id for pg in r.pages()] == [c1, c2] and mended.path_for(r.root, c1, r.root / r.pages()[0].file) is None)
r4 = survey.run(r)
check("a group taken back stays as it is", [pg.capture_id for pg in r.pages()] == [c1, c2] and r4["groups"][0].get("locked"))
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
