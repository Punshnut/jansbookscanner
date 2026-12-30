"""Bookmarks and marked words: kept with the book, found again when a page is read anew, brought back after a wrong tap; the finished files do not notice them.

Usage: .venv/bin/python -m tests.test_reading"""
import os
import tempfile

os.environ["JBS_HOME"] = tempfile.mkdtemp(prefix="jbs-test-")
import cv2  # noqa: E402
import numpy as np  # noqa: E402

from bookscan.core.project import Project  # noqa: E402
from bookscan.output import stale as STALE  # noqa: E402
from bookscan.text import reading as R  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


def refused(f, kind):
    try:
        f()
    except kind:
        return True
    return False


p = Project.create("Marked")
for _ in range(2):
    p.add_capture(cv2.imencode(".jpg", np.full((900, 700, 3), 200, np.uint8))[1].tobytes(), None, "single", "")
k0, k1 = (pg.key for pg in p.pages())


def write(key, *lines, dx=0):
    out = ""
    for n, words in enumerate(lines):
        y = 100 + 60 * n
        out += f"<span class='ocr_line' title='bbox {90 + dx} {y} 690 {y + 30}'>" + "".join(
            f"<span class='ocrx_word' title='bbox {90 + dx + 110 * i} {y} {180 + dx + 110 * i} {y + 30}; x_wconf 95'>{w}</span>" for i, w in enumerate(words.split())) + "</span>"
    f = p.root / "cache" / "ocr" / f"{key}.hocr"
    f.write_text(f"<html><body><div class='ocr_page' title='bbox 0 0 700 900'>{out}</div></body></html>")
    os.utime(f, (write.t, write.t))
    write.t += 10


write.t = 1_700_000_000
write(k0, "The White Rabbit ran", "down the rab-", "bit hole the White", "Rabbit was late")
before = STALE.changes(p)
bm = R.change(p, {"action": "add", "kind": "page", "key": k1})["id"]
check("a second bookmark on the same page is the same one", R.change(p, {"action": "add", "kind": "page", "key": k1})["id"] == bm and len(R.listed(p)) == 1)
m = R.change(p, {"action": "add", "key": k0, "from": 6, "to": 3, "color": "green"})["id"]
got = R.listed(p)
check("in the order of the book, one box for each line", [x["id"] for x in got] == [m, bm] and got[0]["text"] == "ran down the rab-" and len(got[0]["boxes"]) == 2, got)
t = R.change(p, {"action": "add", "key": k0, "text": "the rabbit hole", "near": 0.5})["id"]
check("words out of the running text are found, whatever the hyphens of the print", next(x for x in R.listed(p) if x["id"] == t)["from"] == 5)
late = R.change(p, {"action": "add", "key": k0, "text": "White Rabbit", "near": 0.9})["id"]
check("of the same words the nearer ones", next(x for x in R.listed(p) if x["id"] == late)["from"] == 10, R.listed(p))
R.change(p, {"action": "set", "id": m, "note": "  a  note ", "color": "none"})
check("a note, and no colour that does not exist", (lambda x: (x["note"], x["color"]))(R.listed(p)[0]) == ("a note", "green"))
check("the same words again only change the colour", R.change(p, {"action": "add", "key": k0, "from": 3, "to": 6, "color": "pink"})["id"] == m and R.listed(p)[0]["color"] == "pink")
write(k0, "A new line", "The White Rabbit ran", "down the rab-", "bit hole the White", "Rabbit was late", dx=20)
now = next(x for x in R.listed(p) if x["id"] == m)
check("read anew, the colour stays on its words", now["from"] == 6 and abs(now["boxes"][0][1] - 160 / 900) < 0.001, now)
R.change(p, {"action": "remove", "id": m})
check("taken away and brought back", m not in [x["id"] for x in R.listed(p)] and R.change(p, {"action": "restore", "id": m})["id"] == m and next(x for x in R.listed(p) if x["id"] == m)["note"] == "a note")
check("nonsense is refused", all((refused(lambda: R.change(p, {"action": "add", "key": k0, "from": 2, "to": 999}), ValueError), refused(lambda: R.change(p, {"action": "add", "key": "s000099_L"}), KeyError),
                                  refused(lambda: R.change(p, {"action": "add", "key": k0, "text": "not on this page"}), ValueError), refused(lambda: R.change(p, {"action": "remove", "id": "x"}), KeyError), refused(lambda: R.change(p, {"action": "burn", "id": m}), ValueError))))
check("the finished files are not out of date because of it", STALE.changes(p) == before)
(p.root / R.FILE).write_text("{ broken")
check("a damaged file is not overwritten", refused(lambda: R.change(p, {"action": "add", "kind": "page", "key": k0}), ValueError) and (p.root / R.FILE).read_text() == "{ broken" and R.listed(p) == [])
print("Result:", "all ok" if ok else "FAILED")
raise SystemExit(not ok)
