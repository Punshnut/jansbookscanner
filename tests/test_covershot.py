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
warm = shot(cover)
band = np.zeros((1500, 2000, 1), np.float32)
band[1100:, 600:1700] = np.linspace(0, 1, 400)[:, None, None]                                   # a warm lamp over the mat at the foot of the book
warm = np.where((shot(np.full_like(cover, 255)) < 200).any(axis=2)[..., None], np.clip(warm + band * np.float32([0, 25, 75]), 0, 255), warm).astype(np.uint8)
seen = C.look(warm)
check("mat in a warm light is no part of the cover", seen is not None and abs(seen["quad"][2:, 1] - 1400).max() < 15 and not seen["cut"], seen and seen["quad"].round().tolist())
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

# a cover without the lamp gives everything it shows, not only the spots that are blown out
clear = shot(cover, -2.0)
check("a clear shot clears the cover", float((C.glare_map(C.together([a, clear])) > 0).mean()) < 0.002)
other = cv2.flip(cover, 1)
check("another cover is never laid over it", C._over(C.cut_out(a)[0], C.cut_out(shot(other))[0]) is None)

# the scan took a closed book for a map and joined two shots of it by itself: taken apart again; what was joined by hand stays
from bookscan.output import covers  # noqa: E402


def joined(name, log):
    q = Project.create(name)
    c = [q.add_capture(cv2.imencode(".jpg", x)[1].tobytes(), None, "manual", "double", {"report": {"score": 50.0, "coverage": 0.2}})[0] for x in (a, clear)]
    q.set_stitch([1, 3])
    if log:
        rows = [{"kind": "saved", "scan": c[0]}, {"kind": "shift_needed", "scan": c[0], "part": "L"}, {"kind": "saved", "scan": c[1]}, {"kind": "shift_done", "positions": [1, 3]}]
        (q.root / "events.jsonl").write_text("".join(json.dumps(x) + "\n" for x in rows))
    closed.mark_covers(q)
    covers.arrange(q)
    out = [(x.part, sorted(x.overrides or {})) for x in q.pages()]
    q.db.close()
    return out


one = joined("Joined", True)
check("two shots of a cover joined as a map become one cover", len(one) == 1 and one[0][0] == "F" and "stitch" not in one[0][1] and "glare_with" in one[0][1], one)
by_hand = joined("By hand", False)
check("pages joined by hand stay joined", len(by_hand) == 4 and "stitch" in by_hand[0][1], by_hand)

# a spine too long for one picture: every shot shows another part of it
from bookscan.imaging import spinejoin as J  # noqa: E402
rng = np.random.default_rng(5)
long = np.full((3000, 240, 3), (40, 40, 200), np.uint8)
for y in range(80, 2900, 90):
    cv2.putText(long, "".join(chr(int(k)) for k in rng.integers(65, 90, 4)), (int(rng.integers(5, 60)), y), cv2.FONT_HERSHEY_SIMPLEX, 1.9, (240, 240, 240), 5)
long[2700:] = (225, 225, 230)                                                             # a light label at the foot, as libraries put it there


def standing(y0):
    img = np.full((1500, 2000, 3), 28, np.uint8)
    img[:, 880:1120] = long[y0:y0 + 1500]
    return img


parts = [standing(y) for y in (0, 750, 1500)]
whole = J.stitch(parts)
check("the spine is joined from all its parts", abs(whole.shape[0] / whole.shape[1] - 3000 / 240) < 0.6, whole.shape)
flat = [x[:, 880:1120] for x in parts]
foreign = np.full((3000, 240, 3), (40, 40, 200), np.uint8)                                 # the same colour, other words
for y in range(110, 2900, 97):
    cv2.putText(foreign, "".join(chr(int(k)) for k in rng.integers(65, 90, 4)), (int(rng.integers(5, 60)), y), cv2.FONT_HERSHEY_SIMPLEX, 1.7, (240, 240, 240), 5)
check("neighbouring parts are known as one spine, another spine is not", J.fits(flat[0], flat[1]) and J.fits(flat[1], flat[2]) and not J.fits(flat[0], foreign[:1500]))
bright = np.clip(cv2.resize(flat[0], None, fx=1.0, fy=0.9).astype(np.int16) * 1.6 + 60, 0, 255).astype(np.uint8)       # far too bright and taken from farther away
two = J.join(flat[1], bright)
check("a shot that is too bright and of another scale still finds its place", two is not None and abs(len(two) - 2250) < 25, two is not None and two.shape)
k = np.abs(two[760:2240, 20:220].astype(int) - long[760:2240, 20:220]).mean() if two is not None and len(two) >= 2240 else 99
check("and no letter is doubled at the seam", k < 25, round(float(k), 1))
# front and back on the same mat, no straightened picture yet: the grid they lie on does not make them alike
q = Project.create("Mat")
for x in (cover, art()[::-1, ::-1].copy()):
    q.add_capture(cv2.imencode(".jpg", shot(x))[1].tobytes(), None, "manual", "single", {"report": {"score": 50.0}})
for x in q.pages():
    q.update_page(x.id, overrides={"mode": "cover"})
pics = [covers._picture(q, x) for x in q.pages()]
check("only the book is compared, not the mat", all(abs(x.shape[1] / x.shape[0] - 900 / 1300) < 0.03 for x in pics), [x.shape for x in pics])
q.db.close()
from bookscan.imaging.covershot import askew  # noqa: E402
check("a book lying square leads one held up at a slant", askew(np.float32([[0, 0], [70, 0], [70, 100], [0, 100]])) < 0.01 < 0.1 < askew(np.float32([[0, 8], [70, 0], [70, 100], [0, 92]])))
# books that lie across the picture: as wide as an open one
wide = cv2.rotate(shot(cover), cv2.ROTATE_90_CLOCKWISE)
seen = C.look(wide, sure=True)
check("a cover across the picture has no paper to show", seen is not None and seen["coloured"] >= C.NO_PAPER and seen["aspect"] >= C.CLOSED, seen)
turn_of, C.turn_of_page = C.turn_of_page, lambda img: 270
lies = closed.judge(wide, True, False)[0]
flat_, _ = C.cut_out(wide)
check("it is a cover where its print reads better turned, and is cut out upright", lies == "cover" and flat_.shape[0] > flat_.shape[1], (lies, flat_.shape))
C.turn_of_page = lambda img: 0
check("without that it stays an open book (coloured endpapers)", closed.judge(wide, True, False)[0] is None)
C.turn_of_page = turn_of
strip = cv2.rotate(standing(0), cv2.ROTATE_90_CLOCKWISE)
check("a spine across the picture is known by its outline and stood up", C.stand_up(strip).shape[0] > C.stand_up(strip).shape[1] or C.look(strip, sure=True) is None, strip.shape)

# a book held up: its spine across the picture, the cover in the same colour falls away behind it
held = np.full((1500, 2000, 3), 14, np.uint8)
held[::60], held[:, ::60] = 90, 90
cv2.fillPoly(held, [np.int32([[200, 560], [1800, 560], [1450, 1000], [550, 1000]])], (20, 50, 150))
cv2.rectangle(held, (200, 400), (1800, 560), (40, 90, 240), -1)
cv2.rectangle(held, (230, 402), (330, 558), (245, 245, 245), -1)
cv2.putText(held, "RADICAL CANDOR - HONEST", (420, 510), 0, 2.6, (250, 250, 250), 12)
for name, pic in (("above", held), ("below", cv2.rotate(held, cv2.ROTATE_180))):
    got = C.across_spine(pic)
    check(f"a spine held up is cut out from end to end, the cover {name} it is left out", got is not None and abs(got.shape[0] - 1600) < 40 and abs(got.shape[1] - 160) < 14, got is not None and got.shape)
check("an ordinary cover has no spine across it", C.across_spine(shot(cover)) is None)
q1, q2 = np.float32([[100, 100], [800, 110], [800, 1100], [100, 1100]]), np.float32([[95, 80], [805, 85], [790, 1090], [110, 1090]])
check("two outlines that agree: each side from the one that shows more", np.allclose(C.widest(q1, q2), [[95, 80], [805, 85], [800, 1100], [100, 1100]]), C.widest(q1, q2))
check("two that do not agree: the first", np.allclose(C.widest(q1, q2 + 200), q1) and np.allclose(C.widest(q1, None), q1))

print("Result:", "all ok" if not bad else f"{bad} wrong")
sys.exit(1 if bad else 0)
