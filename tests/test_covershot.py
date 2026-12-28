"""One good cover from several poor shots: askew, with the lamp in it, dark on the dark mat."""
import json
import os
import sys
import tempfile
from pathlib import Path

TMP = tempfile.TemporaryDirectory()
os.environ["JBS_HOME"] = TMP.name
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from bookscan.core import utils as U  # noqa: E402
from bookscan.core.project import Project  # noqa: E402
from bookscan.imaging import closed, covershot as C  # noqa: E402
from bookscan.imaging import pipeline as P  # noqa: E402

bad = 0


def check(name, cond, info=""):
    global bad
    bad += not cond
    print("OK  " if cond else "FAIL", name, info)


def art() -> np.ndarray:
    rng = np.random.default_rng(1)
    img = np.full((1300, 900, 3), (150, 80, 30), np.uint8)
    for _ in range(170):
        cv2.putText(img, "".join(chr(int(c)) for c in rng.integers(65, 90, 4)), (int(rng.integers(20, 760)), int(rng.integers(50, 1270))), cv2.FONT_HERSHEY_SIMPLEX, float(rng.uniform(0.8, 1.8)), (240, 240, 240), 3)
    return img


def shot(cover, turn=0.0, lamp=None) -> np.ndarray:
    """The cover on a dark mat with a grid, turned by some degrees, the lamp at `lamp` of the cover."""
    c = cover.copy()
    if lamp:
        glow = np.zeros(c.shape[:2], np.float32)
        cv2.circle(glow, lamp, 70, 1.0, -1)
        c = np.clip(c + 400 * cv2.GaussianBlur(glow, (0, 0), 12)[..., None], 0, 255).astype(np.uint8)
    img = np.full((1500, 2000, 3), 28, np.uint8)
    img[::50], img[:, ::50] = 120, 120
    h, w = c.shape[:2]
    M = cv2.getRotationMatrix2D((w / 2, h / 2), turn, 1.0)
    M[:, 2] += (1000 - w / 2, 750 - h / 2)
    on = cv2.warpAffine(np.full((h, w), 255, np.uint8), M, (2000, 1500))
    return np.where(on[..., None] > 0, cv2.warpAffine(c, M, (2000, 1500)), img)


cover = art()
a, b = shot(cover, 3.0, (300, 400)), shot(cover, -2.0, (600, 900))
one, both = C.together([a]), C.together([a, b])
check("cut out along the book", abs(one.shape[1] / one.shape[0] - 900 / 1300) < 0.02 and abs(one.shape[1] - 900) < 25, one.shape)
light = [float((C.glare_map(x) > 0).mean()) for x in (one, both)]
check("the second shot fills what the lamp washed out", light[0] > 0.004 and light[1] < 0.3 * light[0], [round(v, 4) for v in light])
q = np.float32([[100, 50], [500, 50], [500, 450], [100, 450]])
check("a cover of which the foot was not seen gets its height", np.allclose(C.whole(q, 0.7, (1000, 1000))[2], [500, 50 + 400 / 0.7], atol=1))
check("where there is no room below it goes up", C.whole(q + np.float32([0, 500]), 0.7, (1000, 1000))[0][1] < 500)
check("a whole outline stays", C.whole(np.float32([[0, 0], [700, 0], [700, 1000], [0, 1000]]), 0.7, (1000, 1100)) [2][1] == 1000)

p = Project.create("Covers")
p.set_settings({"layout": "double"}) if hasattr(p, "set_settings") else None
ids = []
for img, score in ((a, 60.0), (b, 50.0)):
    ids.append(p.add_capture(cv2.imencode(".jpg", img)[1].tobytes(), None, "auto", "double", {"report": {"score": score, "coverage": 0.2}})[0])
page = next(x for x in p.pages() if x.capture_id == ids[1])
p.update_page(page.id, overrides={"glare_with": ["raw/extra.jpg"]})                        # a second shot against the lamp is no decision by hand
found = closed.mark_covers(p)
left = [(x.capture_id, x.part, x.overrides) for x in p.pages()]
file_b = p.db.execute("SELECT file FROM captures WHERE id=?", (ids[1],)).fetchone()[0]
check("both are seen as covers and become one page", found == ids and len(left) == 1 and left[0][:2] == (ids[0], "F"), left)
check("which knows all shots", left and left[0][2].get("glare_with") == [file_b, "raw/extra.jpg"], left and left[0][2])
check("looked at once", closed.mark_covers(p) == [])
args, h = P.capture_job(p, p.settings(), p.pages(), None, None)
check("covers go their own way, pages the usual one", P.work_of(args) is C.straighten and P.work_of((*args[:3], "double", *args[4:])) is P.process_capture)
U_was, P.GEOMETRY_VERSION = P.GEOMETRY_VERSION, "other"
check("and do not hang on the version of the pages", P.capture_job(p, p.settings(), p.pages(), None, None)[1] == h)
P.GEOMETRY_VERSION = U_was
print("Result:", "all ok" if not bad else f"{bad} wrong")
sys.exit(1 if bad else 0)
