"""The same thing elsewhere in the book: a name over a line break, another number, a stamp put down askew; blacking out and taking back."""
import http.client
import json
import os
import tempfile
import threading
import time
from pathlib import Path

import cv2
import numpy as np

os.environ.setdefault("JBS_HOME", tempfile.mkdtemp(prefix="jbs-test-"))          # also when the file is started directly: never between somebody's books
from bookscan.app import server as S  # noqa: E402
from bookscan.core.project import Project  # noqa: E402
from bookscan.text import samespot as X  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


def words(*lines):
    return [(X.plain(w), (0.1 + 0.1 * i, 0.1 + 0.05 * n, 0.19 + 0.1 * i, 0.13 + 0.05 * n)) for n, line in enumerate(lines) for i, w in enumerate(line.split()) if X.plain(w)]


hit = X.find_text(words("so said Hans-Peter", "Müller, of Lindenstraße 5", "and went"), X.plain("Hans Peter Müller"))
check("a name over a line break is found, one area per line", len(hit) == 1 and len(hit[0]["rects"]) == 2 and hit[0]["score"] == 1.0, hit)
check("a misread letter is shown", [h["score"] >= X.ALIKE for h in X.find_text(words("Herr Miiller-Lindenstrasse kam"), X.plain("Müller-Lindenstraße"))] == [True])
far = X.find_text(words("Telefon 0301234567890123 abends"), X.plain("0301234567890124"))
check("another number is never the same by itself", all(h["score"] < X.SAME for h in far), far)
check("other words are left alone", not X.find_text(words("Mühlen und Mütter am Müll"), X.plain("Müller")))

# ---- a book: a stamp on three of four pages, a name on two
rng = np.random.default_rng(3)
stamp = np.full((150, 330, 3), 255, np.uint8)
cv2.rectangle(stamp, (6, 6), (323, 143), (150, 40, 40), 5)
cv2.circle(stamp, (70, 75), 42, (150, 40, 40), 5)
cv2.putText(stamp, "LIBRARY", (125, 70), cv2.FONT_HERSHEY_DUPLEX, 1.2, (150, 40, 40), 3)
cv2.line(stamp, (125, 100), (300, 118), (150, 40, 40), 5)
other = np.full((150, 330, 3), 255, np.uint8)                       # the same frame, something else in it
cv2.rectangle(other, (6, 6), (323, 143), (150, 40, 40), 5)
cv2.putText(other, "PAID", (60, 105), cv2.FONT_HERSHEY_DUPLEX, 2.6, (150, 40, 40), 5)


def page(text, put=None, angle=0, at=(520, 1000), faint=1.0):
    img = np.full((1400, 1000, 3), 238, np.uint8)
    for i in range(14):
        cv2.putText(img, "and so the day went by as ever", (90, 180 + 55 * i), cv2.FONT_HERSHEY_COMPLEX, 1.2, (30, 30, 30), 2)
    cv2.putText(img, text, (90, 100), cv2.FONT_HERSHEY_COMPLEX, 1.2, (30, 30, 30), 2)
    if put is not None:
        h, w = put.shape[:2]
        M = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1)
        M[:, 2] += (at[0] - w / 2, at[1] - h / 2)
        ink = (255 - cv2.warpAffine(put, M, (1000, 1400), borderValue=(255, 255, 255)).astype(np.float32)) * faint
        img = np.clip(img - ink, 0, 255).astype(np.uint8)
    return np.clip(img + rng.normal(0, 4, img.shape), 0, 255).astype(np.uint8)


p = Project.create("Samebook")
for d in ("processed", "ocr", "render"):
    (p.root / "cache" / d).mkdir(parents=True, exist_ok=True)
raw = cv2.imencode(".jpg", np.full((60, 80, 3), 200, np.uint8))[1].tobytes()
TEXTS = ["by Hans Miller today", "nothing here", "Hans Miller again", "no name"]
PICS = [page(TEXTS[0], stamp), page(TEXTS[1], stamp, 9, (380, 1050), 0.7), page(TEXTS[2], other), page(TEXTS[3], stamp, 90, (700, 1000))]
for _ in range(4):
    p.add_capture(raw, None, "single", "")
keys = [pg.key for pg in p.pages()]
for key, text, pic in zip(keys, TEXTS, PICS):
    cv2.imwrite(str(p.root / "cache" / "processed" / f"{key}_flat.jpg"), pic)
    spans = "".join(f"<span class='ocrx_word' title='bbox {90 + 130 * i} 70 {210 + 130 * i} 110; x_wconf 95'>{w}</span>" for i, w in enumerate(text.split()))
    (p.root / "cache" / "ocr" / f"{key}.hocr").write_text(f"<html><body><div class='ocr_page' title='bbox 0 0 1000 1400'><span class='ocr_line' title='bbox 90 70 700 110'>{spans}</span></div></body></html>")
check("four pages", len(keys) == 4, keys)
srv = S.Server(("127.0.0.1", 0), S.Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()


def ask(path, method="GET", body=None):
    c = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=30)
    c.request(method, "/api/projects/Samebook/" + path, json.dumps(body) if body is not None else None, {"X-JBS": "1", "Content-Type": "application/json"})
    r = c.getresponse()
    data = r.read()
    return r.status, json.loads(data) if "json" in r.getheader("Content-Type", "") else data


def wait(r):
    for _ in range(200):
        if r["state"] != "running":
            break
        time.sleep(0.05)
        r = ask("same/" + r["id"])[1]
    return r


where = lambda r, how: [h["pos"] for h in r["hits"] if h["how"] == how and h["sure"]]  # noqa: E731
r = wait(ask("same", "POST", {"text": "Hans Miller\nsomebody else"})[1])
check("a typed name is found on both pages", where(r, "text") == [1, 3], r)
box = [0.35, 0.655, 0.69, 0.775]
code, r = ask("same", "POST", {"key": keys[0], "rect": box})
r = wait(r)
check("a marked stamp has no text; the picture is offered, not looked for yet", r["picture"] and not r["pictures"] and not r["hits"], r)
code, _ = ask("pages/1/redact", "POST", {"rect": box})
r = wait(ask(f"same/{r['id']}/look", "POST", {})[1])
check("askew, faint and sideways it is found after the marked one is black; the other stamp is not", sorted(where(r, "picture")) == [2, 4] and all(h["pos"] != 3 for h in r["hits"]), [(h["pos"], h["score"]) for h in r["hits"]])
code, pic = ask(f"same/{r['id']}/picture?n=0")
check("the place can be looked at, and what was marked too", code == 200 and pic[:2] == b"\xff\xd8" and ask(f"same/{r['id']}/picture")[1][:2] == b"\xff\xd8")
code, done = ask(f"same/{r['id']}/apply", "POST", {"n": [h["n"] for h in r["hits"]]})
P2 = Project(p.root)
black = lambda i: cv2.imread(str(p.root / "cache" / "processed" / f"{keys[i]}_flat.jpg"))  # noqa: E731
check("both are black at once and their text is gone", done == {"places": 2, "pages": 2} and black(1)[1050, 380].max() < 40 and black(3)[1000, 700].max() < 40
      and not (p.root / "cache" / "ocr" / f"{keys[1]}.hocr").exists(), done)
r2 = wait(ask("same", "POST", {"text": "Hans Miller"})[1])
check("a page whose text went with the blacking out can still be searched", where(r2, "text") == [1, 3], r2)
check("the search before it is over", ask("same/" + r["id"])[0] == 404)
code, done = ask(f"same/{r2['id']}/apply", "POST", {"n": [1]})
code, back = ask(f"same/{r2['id']}/undo", "POST", {})
left = {pg.key: len((pg.overrides or {}).get("redact") or []) for pg in P2.pages()}
check("taking back removes only what this search added", back["areas"] == 1 and list(left.values()) == [1, 1, 0, 1], (back, left))
geo = {"canvas": [1200, 1600], "place": {k: {"scale": 1.0, "dx": 100, "dy": 50} for k in keys[:3]}}          # the finished page shows the straightened one moved
(p.root / "cache" / "layout.json").write_text(json.dumps(geo))
H, Wd = black(2).shape[:2]
r3 = wait(ask("same", "POST", {"key": keys[0], "rect": [(100 + 0.05 * Wd) / 1200, (50 + 0.03 * H) / 1600, (100 + 0.75 * Wd) / 1200, (50 + 0.1 * H) / 1600], "space": "render"})[1])
check("an area of the finished page is read where it lies on the straightened one", "Hans Miller" in r3["text"], r3["text"])
r3 = wait(ask("same", "POST", {"text": "Hans Miller"})[1])
n3 = [h["n"] for h in r3["hits"] if h["pos"] == 3 and h["sure"]]
code, done = ask(f"same/{r3['id']}/apply", "POST", {"n": n3, "as": "erase"})
zone = ((P2.pages()[2].overrides or {}).get("erase") or [[0] * 4])[0]
hit = next(h for h in r3["hits"] if h["n"] == n3[0])["rects"][0]
check("the same can be erased instead, on the finished page", done == {"places": 1, "pages": 1, "left": 0} and abs(zone[0] - (100 + hit[0] * Wd) / 1200) < 2e-3 and abs(zone[1] - (50 + hit[1] * H) / 1600) < 2e-3
      and black(2).max() > 200, (done, zone, hit))
ask(f"same/{r3['id']}/undo", "POST", {})
from bookscan.core import freeing  # noqa: E402
SRV = type("S", (), {})()
flat3 = black(2)
page3 = np.full((1600, 1200, 3), 255, np.uint8)
page3[50:50 + H, 100:100 + Wd] = flat3[:1550, :1100]
(p.root / "cache" / "render").mkdir(exist_ok=True)
cv2.imwrite(str(p.root / "cache" / "render" / f"{keys[2]}_color.jpg"), page3)
before = S.Handler._render_map(SRV, P2, keys[:3])
freeing.free(p.root, ["processed"])
check("the places on the finished pages are known after the straightened ones were cleaned up", before and S.Handler._render_map(SRV, P2, keys[:3]) == before and not list((p.root / "cache" / "processed").glob("*_flat.jpg")))
seen = S.SAMESPOT.begin(P2, text="Hans Miller")._flat(keys[2])
check("and a place can still be looked at, cut out of the finished page", seen is not None and seen.shape == flat3.shape and np.abs(seen.astype(int) - flat3).mean() < 4, seen is None)
check("and be taken back", not (P2.pages()[2].overrides or {}).get("erase"))
check("too little to look for is said", ask("same", "POST", {"text": "ab"})[0] == 400)
traces = [f for f in p.root.rglob("*") if f.is_file() and f.suffix in (".json", ".log", ".txt") and "Miller" in f.read_text(errors="ignore")]
check("nothing of what was looked for is written down", not traces, traces)
print("Result:", "all ok" if ok else "FAILED")
raise SystemExit(not ok)
