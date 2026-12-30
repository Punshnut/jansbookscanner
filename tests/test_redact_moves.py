"""Blacked-out areas stay on their words when a page is straightened anew and comes out differently, or cannot be missed when they do not."""
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

os.environ["JBS_HOME"] = tempfile.mkdtemp()

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from bookscan.imaging import redact  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


W, H, AREA = 1500, 2100, (520, 900, 1000, 960)
rng = np.random.default_rng(4)


def paper(print_it=True):
    img = np.full((H, W, 3), 235, np.uint8)
    for row in range(26 if print_it else 0):
        word = " ".join("".join(chr(97 + c) for c in rng.integers(0, 26, rng.integers(3, 9))) for _ in range(9))
        cv2.putText(img, word[:52], (120, 200 + 70 * row), cv2.FONT_HERSHEY_COMPLEX, 1.15, (30, 30, 30), 2, cv2.LINE_AA)
    img[AREA[1]:AREA[3], AREA[0]:AREA[2]] = (0, 0, 255)               # what is to be hidden: red, to count what is left of it
    return img


def red(img):
    return int(((img[..., 2] > 120) & (img[..., 0] < 90)).sum())


root = Path(tempfile.mkdtemp())
flat = root / "s000001_F_flat.jpg"
share = [round(v / s, 5) for v, s in zip(AREA, (W, H, W, H))]


def page(rects, **more):
    return SimpleNamespace(id=1, key="s000001_F", capture_id=1, overrides={"redact": rects, **more})


def run(p, img):
    cv2.imwrite(str(flat), img, [cv2.IMWRITE_JPEG_QUALITY, 95])
    done = []
    redact.apply([p], {p.key: {"ok": True, "flat": str(flat)}}, root, lambda i, overrides: done.append(overrides))
    return done, cv2.imread(str(flat))


one = paper()
p = page([share], burned=[share])
done, out = run(p, one)
check("marked: black, and the areas stay as they are", red(out) == 0 and not done)
done, out = run(p, one)
check("made again the same: nothing moves", red(out) == 0 and not done and p.overrides["redact"] == [share])
for name, M, size in (("cut out differently", np.float32([[1, 0, -60], [0, 1, 85]]), (W - 60, H + 85)),
                      ("a little turned and larger", cv2.getRotationMatrix2D((W / 2, H / 2), 1.2, 1.06), (W, H)),
                      ("the other way up", np.float32([[-1, 0, W], [0, -1, H]]), (W, H))):
    q = page([share], burned=[share])
    redact.remember(root, q.key, flat)
    done, out = run(q, cv2.warpAffine(one, M, size, borderValue=(235, 235, 235)))
    a = q.overrides["redact"][0]
    big = (a[2] - a[0]) * size[0] * (a[3] - a[1]) * size[1] / ((AREA[2] - AREA[0]) * (AREA[3] - AREA[1]))
    check(f"{name}: the black goes with the words", red(out) == 0 and done and q.overrides["burned"] == q.overrides["redact"], (red(out), round(big, 2)))
    check(f"{name}: and hides hardly more than before", big < 1.6, round(big, 2))
    p.overrides = {"redact": [share]}
    redact.remember(root, p.key, flat)
    (root / "redact" / "s000001_F.jpg").unlink()
    run(p, one)

try:
    run(p, cv2.warpAffine(paper(False), np.float32([[1, 0, 0], [0, 1, 200]]), (W, H), borderValue=(235, 235, 235)))
    check("not found again: no export", False)
except RuntimeError as e:
    check("not found again: no export", "scan 1" in str(e))
try:
    redact.apply([p], {p.key: {"ok": True, "flat": str(flat)}}, root, None)
    check("also not at the next try", False)
except RuntimeError:
    check("also not at the next try", True)
redact.remember(root, p.key, flat)
check("marked again: it goes on", redact.apply([p], {p.key: {"ok": True, "flat": str(flat)}}, root, None) == 1)

# an empty page with a label on it has no print to go by: the grain of its paper says whether it lies where it lay
grain = np.clip(235 + cv2.GaussianBlur(rng.normal(0, 14, (H, W)), (0, 0), 1.2), 0, 255).astype(np.uint8)
label = cv2.merge([grain] * 3)
label[AREA[1]:AREA[3], AREA[0]:AREA[2]] = (0, 0, 255)
p = page([share])
(root / "redact" / "s000001_F.jpg").unlink(missing_ok=True)
run(p, label)
done, out = run(p, label)
check("an empty page made again the same: the area stays, the export goes on", red(out) == 0 and not done)
(root / "redact" / "s000001_F.lost").touch()
done, out = run(p, label)
check("given up by an older version: it goes on as well", red(out) == 0 and not (root / "redact" / "s000001_F.lost").exists())
for what, moved in (("one pixel beside", np.roll(label, 1, axis=1)), ("five pixels lower", np.roll(label, 5, axis=0))):
    was = cv2.imread(str(root / "redact" / "s000001_F.jpg"))
    check(f"{what} is not the same place", redact.unmoved(was, label, [share]) and not redact.unmoved(was, moved, [share]))
try:
    run(p, np.roll(label, 5, axis=0))
    check("an empty page that moved: no export", False)
except RuntimeError:
    check("an empty page that moved: no export", True)
redact.before(root, [page([])])
check("taken back: nothing is kept", not list((root / "redact").iterdir()))
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
