"""Blacking out for good: the area is found in the camera picture, painted there, and discarded copies are destroyed."""
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

from bookscan.core import burn
from bookscan.core import refused as REFUSED
from bookscan.core.project import Project

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


def sheet(seed):
    """A page of random words: letters that no other page has in the same places."""
    rng = np.random.default_rng(seed)
    img = np.full((1600, 1200, 3), 235, np.uint8)
    for y in range(90, 1520, 38):
        line = " ".join("".join(chr(int(c)) for c in rng.integers(97, 123, int(rng.integers(3, 9)))) for _ in range(9))
        cv2.putText(img, line[:52], (80, y), cv2.FONT_HERSHEY_COMPLEX, 0.9, (30, 30, 30), 2, cv2.LINE_AA)
    return img


def photo(page):
    src = np.float32([[0, 0], [1200, 0], [1200, 1600], [0, 1600]])
    dst = np.float32([[420, 180], [1760, 230], [1690, 1990], [380, 1940]])
    return cv2.warpPerspective(page, cv2.getPerspectiveTransform(src, dst), (2200, 2200), borderValue=(40, 40, 40))


def jpeg(img):
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tobytes()


with tempfile.TemporaryDirectory() as tmp:
    p = Project(Path(tmp) / "Book")
    for seed in (1, 2):
        p.add_capture(jpeg(photo(sheet(seed))), None, "manual", "single")
    REFUSED.keep(p.root, jpeg(photo(sheet(1))), "test", 1)
    page = p.pages()[0]
    flat = p.root / "cache" / "processed" / f"{page.key}_flat.jpg"
    flat.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(flat), sheet(1))
    rect = [0.1, 0.4, 0.6, 0.45]
    p.update_page(page.id, overrides={"redact": [rect]})
    other = (p.root / p.pages()[1].file).read_bytes()
    plan = burn.plan(p, 1)
    check("only the picture of this page is to be painted", [b["capture"] for b in plan["burn"]] == [page.capture_id], plan["burn"])
    check("the area is found", not plan["burn"][0]["unsure"], plan)
    check("the discarded copy is to be destroyed", [d["kind"] for d in plan["destroy"]] == ["duplicate"], plan["destroy"])
    burn.apply(p, 1, plan, {})
    raw = cv2.imread(str(p.root / p.pages()[0].file))
    H = cv2.getPerspectiveTransform(np.float32([[0, 0], [1200, 0], [1200, 1600], [0, 1600]]), np.float32([[420, 180], [1760, 230], [1690, 1990], [380, 1940]]))
    xs, ys = np.meshgrid(np.linspace(rect[0] * 1200, rect[2] * 1200, 40), np.linspace(rect[1] * 1600, rect[3] * 1600, 10))
    at = cv2.perspectiveTransform(np.float32(np.stack([xs.ravel(), ys.ravel()], axis=1))[None], H)[0]
    check("every point of the area is black in the camera picture", max(int(raw[int(y), int(x)].max()) for x, y in at) < 30)
    check("the other page is untouched", (p.root / p.pages()[1].file).read_bytes() == other)
    check("the discarded copy is gone", not list(REFUSED.folder(p.root).glob("*.jpg")))
    check("the page is marked as final", p.pages()[0].overrides.get("burned") == [rect])
    p.db.close()


# hard cases: the fit itself, checked against where the area truly lies
W, H = 1200, 1600
persp = cv2.getPerspectiveTransform(np.float32([[0, 0], [W, 0], [W, H], [0, H]]), np.float32([[420, 180], [1760, 230], [1690, 1990], [380, 1940]]))


def curved(img):
    """A page that dives into the fold at its right edge."""
    xs, ys = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))
    return cv2.remap(img, xs, ys - bend(xs), cv2.INTER_CUBIC, borderValue=(235, 235, 235))


def bend(x):
    return 45.0 * (x / W) ** 3


def covered(picture, truth, rect):
    """Share of the true place of the area that the found polygon covers; None where the program asks for a hand-drawn area."""
    flat = sheet(1)
    m = burn.match(burn._features(flat, 2200), burn._features(picture, 2600))
    poly = m and burn.outline(m, rect, (W, H), (picture.shape[1], picture.shape[0]))
    if not poly:
        return None
    mask = np.zeros(picture.shape[:2], np.uint8)
    cv2.fillPoly(mask, [np.int32([(x * picture.shape[1], y * picture.shape[0]) for x, y in poly])], 1)
    xs, ys = np.meshgrid(np.linspace(rect[0] * W, rect[2] * W, 60), np.linspace(rect[1] * H, rect[3] * H, 16))
    at = truth(np.float32(np.stack([xs.ravel(), ys.ravel()], axis=1)))
    return float(np.mean([mask[int(y), int(x)] for x, y in at if 0 <= x < picture.shape[1] and 0 <= y < picture.shape[0]]))


def flat_to(points):
    return cv2.perspectiveTransform(points[None], persp)[0]


AREAS = {"middle": [0.1, 0.4, 0.6, 0.45], "corner at the fold": [0.7, 0.88, 0.95, 0.94], "one word": [0.3, 0.2, 0.42, 0.22]}
plain = photo(sheet(1))
turned = cv2.rotate(plain, cv2.ROTATE_180)
hand = plain.copy()
cv2.ellipse(hand, (500, 1150), (260, 120), 20, 0, 360, (90, 120, 180), -1)
cases = {"upside down": (turned, lambda p: np.float32([2199, 2199]) - flat_to(p)),
         "curved page": (photo(curved(sheet(1))), lambda p: flat_to(p + np.stack([0 * p[:, 0], bend(p[:, 0])], axis=1).astype(np.float32))),
         "blurred": (cv2.GaussianBlur(plain, (0, 0), 2.0), flat_to), "a hand on the page": (hand, flat_to)}
for name, (picture, truth) in cases.items():
    for where, rect in AREAS.items():
        share = covered(picture, truth, rect)
        check(f"{name}, {where}: " + ("asks for a hand-drawn area" if share is None else "all of it covered"), share is None or share > 0.999, share)
blank = sheet(1)
cv2.rectangle(blank, (0, 560), (1200, 1400), (235, 235, 235), -1)          # a part of the page without any letters
m = burn.match(burn._features(blank, 2200), burn._features(photo(blank), 2600))
check("no letters around the area: no guess", burn.outline(m, [0.3, 0.55, 0.6, 0.65], (W, H), (2200, 2200)) is None)

print("Result:", "all ok" if ok else "FAILURES")
sys.exit(0 if ok else 1)
