"""Flaps with text and sheets that fold out: made from several pictures, cut out along their sides, named instead of numbered, and in their place.
Run: python -m tests.test_foldout
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = tempfile.TemporaryDirectory()
os.environ["JBS_HOME"] = TMP.name
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from bookscan.capture.engine import CameraHub, ScanEngine  # noqa: E402
from bookscan.capture.fill import gaps  # noqa: E402
from bookscan.core.project import Project  # noqa: E402
from bookscan.imaging import foldout as FO  # noqa: E402
from bookscan.imaging import pipeline as PL  # noqa: E402
from bookscan.imaging.composite import stitch_groups  # noqa: E402
from bookscan.output import covers  # noqa: E402
from bookscan.output.export import book_order  # noqa: E402

bad = 0


def check(name, ok, got=""):
    global bad
    bad += not ok
    print("OK  " if ok else "FAIL", name, "" if ok else got)


def print_on(w, h, ground, ink, seed, n=170):
    """A sheet with its own print."""
    rng = np.random.default_rng(seed)
    img = np.full((h, w, 3), ground, np.uint8)
    for _ in range(n):
        x, y = int(rng.integers(20, w - 90)), int(rng.integers(40, h - 20))
        cv2.putText(img, "".join(chr(int(c)) for c in rng.integers(65, 90, 4)), (x, y), cv2.FONT_HERSHEY_SIMPLEX, float(rng.uniform(0.5, 1.1)), ink, 2, cv2.LINE_AA)
    return img


def mat(w, h):
    img = np.full((h, w, 3), (28, 22, 20), np.uint8)
    img[::60], img[:, ::60] = (90, 90, 90), (90, 90, 90)
    return img


SHEET = print_on(2300, 900, (205, 215, 200), (60, 40, 30), 1, 420)          # three panels wide


def shot(x, dx=0, glare=None):
    """1600 x 1200 of the table, the sheet pushed so that its place x lies at the left edge of the picture."""
    img = mat(1600, 1200)
    a, b = max(0, x), min(SHEET.shape[1], x + 1600)
    img[140 + dx: 1040 + dx, a - x: b - x] = SHEET[:, a:b]
    if glare:
        spot = np.zeros((1200, 1600), np.float32)
        cv2.circle(spot, glare, 60, 1.0, -1)
        spot = cv2.GaussianBlur(spot, (0, 0), 14)[..., None] * 1.5
        img = np.clip(img * (1 - np.minimum(spot, 1)) + 255 * np.minimum(spot, 1), 0, 255).astype(np.uint8)
    return img


parts = [shot(-150, glare=(1150, 500)), shot(350, 20), shot(840)]
flat, info = FO.make([parts[0]], "foldout", "whole")
check("one picture: the sheet goes on to the right", info["cut"] == ["right"], info["cut"])
flat, info = FO.make(parts, "foldout", "whole")
check("three pictures make the whole sheet", info["used"] == [0, 1, 2] and not info["cut"], info)
check("in its own size", abs(flat.shape[1] / flat.shape[0] - 2300 / 900) < 0.05, flat.shape)
small, want = cv2.resize(flat, (1150, 450), interpolation=cv2.INTER_AREA), cv2.resize(SHEET, (1150, 450), interpolation=cv2.INTER_AREA)
H = cv2.findTransformECC(cv2.cvtColor(want, cv2.COLOR_BGR2GRAY), cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), np.eye(3, dtype=np.float32), cv2.MOTION_HOMOGRAPHY,
                         (3, 60, 1e-5), None, 5)[0]
check("the print is that of the sheet, also under the reflection", H > 0.93 and info["hidden"] == 0, (H, info["hidden"]))
flat, info = FO.make([parts[0], print_on(1600, 1200, (225, 230, 235), (20, 20, 20), 9)], "foldout", "whole")
check("a picture of something else is left out", info["used"] == [0] and info["lost"] == [1], info)

# an open book: the flap at the far left, a strip of the inner cover, page 1
FLAP, PAGE = print_on(400, 900, (110, 45, 30), (235, 235, 235), 3, 60), np.full((860, 560, 3), (225, 230, 232), np.uint8)
for y in range(90, 800, 26):
    cv2.putText(PAGE, "the quick brown fox jumps over the lazy dog", (60, y), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (30, 30, 30), 1, cv2.LINE_AA)
opened = mat(1600, 1200)
opened[140:1040, 300:700] = FLAP
opened[150:1030, 700:840] = (170, 205, 190)
opened[160:1020, 840:1400] = PAGE
flat, info = FO.make([opened], "flap")
check("the flap is found and lies on the left", info["side"] == "L" and abs(flat.shape[1] / flat.shape[0] - 400 / 900) < 0.03, (info["side"], flat.shape))
_, info = FO.make([opened[:, ::-1].copy()], "flap")
check("the back flap lies on the right", info["side"] == "R", info["side"])

p = Project.create("Fold", Path(TMP.name), layout="double")


def add(img, mode=None, layout="double", labels=()):
    cid, pids = p.add_capture(cv2.imencode(".jpg", img)[1].tobytes(), None, "manual", layout, {})
    for q, lab in zip([q for q in p.pages() if q.id in pids], labels or [None, None]):
        p.update_page(q.id, overrides={"mode": mode} if mode and q.part in ("F", "L") else {}, label=lab, label_conf=1.0)
    return cid


blank = np.full((60, 80, 3), 230, np.uint8)
first = add(blank, labels=("46", "47"))
sheet = add(blank, "foldout", "single")
second = add(blank, labels=("48", "49"))
third = add(blank, labels=("51", "52"))
back = add(blank, "flap", "single")
front = add(opened, "flap", labels=(None, "1"))
covers.arrange(p)
order, names = book_order(p.pages())
check("front flap first, fold-out between its pages", [q.capture_id for q in order][:4] == [front, first, first, sheet], [q.key for q in order])
check("named, not numbered", sorted(names.values()) == ["Flap back", "Flap front", "Foldout 1"], names)
check("a missing page is still found behind a fold-out", [g["numbers"] for g in gaps(p)][-1:] == [[50]], gaps(p))
p.sort_by_numbers(apply=True)
keys = [q.capture_id for q in p.pages()]
check("sorting by numbers leaves the fold-out behind page 47", keys[keys.index(sheet) - 1] == first and keys[keys.index(sheet) + 1] == second, keys)

# half of a capture: the page beside the flap is an ordinary page
pages = [q for q in p.pages() if q.capture_id == front]
args, _ = PL.capture_job(p, {**p.settings(), "auto_turn": False}, pages, None, None)
Path(args[1]).mkdir(parents=True, exist_ok=True)
(p.root / "cache" / "debug").mkdir(parents=True, exist_ok=True)
made = {x["key"]: x for x in PL.process_capture(*args)}
right = made[f"s{front:06d}_R"]
check("flap and page 1 come out of one picture", made[f"s{front:06d}_L"]["measure"]["mode_reason"] == "flap" and right["ok"]
      and abs(right["measure"]["W"] / right["measure"]["H"] - 560 / 860) < 0.08, (right["measure"]["W"], right["measure"]["H"]))

# taken as captures of their own and joined afterwards
p = Project.create("Later", Path(TMP.name), layout="single")
for x in parts:
    add(x, "foldout", "single")
p.set_stitch([1, 2, 3])
feats = {q.key: {"key": q.key, "ok": True, "flat": "", "measure": {}} for q in p.pages()}
proc = p.root / "cache" / "processed"
proc.mkdir(parents=True, exist_ok=True)
left = stitch_groups(p, p.pages(), feats, proc, None)
got = feats[left[0].key]["measure"]
check("three captures joined into one page of the same size", len(left) == 1 and got["mode_reason"] == "foldout" and abs(got["W"] / got["H"] - 2300 / 900) < 0.05, got)
p.set_stitch(None, clear_at=1)
check("undone, each is a fold-out of its own", [q.overrides for q in p.pages()] == [{"mode": "foldout"}] * 3, [q.overrides for q in p.pages()])

# while scanning: pictures are asked for until the sheet is complete, and none of them makes a page
p = Project.create("Live", Path(TMP.name), layout="double")
e = ScanEngine(CameraHub(), p, mode="manual")
e.sid = p.start_session("manual", "double")
e.set_kind("foldout")
e._save(parts[0], None)
check("the first picture asks for more", (e.shift_pending or {}).get("cut") == ["right"] and e.kind == "page", e.shift_pending)
e._save(parts[1], None)
e._save(parts[2], None)
only = p.pages()
check("complete after three, one page", e.shift_pending is None and len(only) == 1 and len(only[0].overrides["glare_with"]) == 2, (e.shift_pending, only))
e.set_kind("foldout")
e._save(parts[0], None)
e._save(opened, None)
check("another page instead of the next part is saved as a page", e.shift_pending is None and len(p.pages()) == 4, len(p.pages()))
print("FAILED" if bad else "ok")
sys.exit(1 if bad else 0)
