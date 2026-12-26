"""Check and repair: the plan changes nothing, the sure findings are applied by themselves, a wrong order only on request, undo."""
import os
import sys
import tempfile
from pathlib import Path

os.environ["JBS_HOME"] = tempfile.mkdtemp()

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from bookscan.core import repair  # noqa: E402
from bookscan.core.project import Project  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


rng = np.random.default_rng(3)
p = Project.create("Fix", Path(os.environ["JBS_HOME"]), layout="double")


def jpg(seed):
    r = np.random.default_rng(seed)
    img = np.full((600, 800, 3), 235, np.uint8)
    for y in range(40, 560, 24):                              # lines of "text": bars of random length
        cv2.rectangle(img, (60, y), (60 + int(r.integers(200, 680)), y + 10), (30, 30, 30), -1)
    return cv2.imencode(".jpg", img)[1].tobytes()


def capture(first, seed, labels=None):
    cid, ids = p.add_capture(jpg(seed), None, "auto", "double", {})[:2]
    for pid, lab in zip(ids, labels or (str(first), str(first + 1))):
        p.db.execute("UPDATE pages SET label=?, label_conf=0.95 WHERE id=?", (lab, pid))
    return cid


for i, n in enumerate((2, 4, 6, 8, 10)):
    capture(n, i)
capture(10, 4)                                              # the same pages again, the same picture
capture(12, 5, ("x", "13"))                                 # a letter where 12 belongs
capture(14, 6)
before = [(q.id, q.label, q.sort_key) for q in p.pages()]
r = repair.plan(p)
kinds = sorted(f["fixer"] for f in r["findings"])
check("the plan finds the double and the letter", kinds == ["doubles", "labels"], kinds)
dd = next(f for f in r["findings"] if f["fixer"] == "doubles")["data"]
check("a double says which shot stays and which goes to the bin", {dd.get("keep"), dd.get("drop")} == {dd["capture"], dd["other"]} and dd["keep"] != dd["drop"], dd)
check("the plan changes nothing", before == [(q.id, q.label, q.sort_key) for q in p.pages()])
check("both are sure", r["sure"] == 2, r["sure"])
check("the plan says which parts of an export it touches", "PDF" in r["outputs"] and "contents" in r["outputs"], r["outputs"])

p.db.execute("UPDATE settings SET value='\"ask\"' WHERE key='repair_mode'") if False else None
res = repair.apply(p, "sure")
check("applied: two", len(res["applied"]) == 2 and not res["failed"], res)
check("the double is gone", len(p.pages()) == 14, len(p.pages()))
fixed = [q for q in p.pages() if (q.overrides or {}).get("label")]
check("the letter became 12", [q.overrides["label"] for q in fixed] == ["12"], [q.overrides for q in fixed])
check("a second look finds nothing more", not repair.plan(p)["findings"], repair.plan(p)["findings"])

back = repair.undo_last(p)
check("undo brings both back", len(p.pages()) == 16 and not any((q.overrides or {}).get("label") for q in p.pages()), back)
check("and the plan sees them again", len(repair.plan(p)["findings"]) == 2)

only = repair.plan(p)["findings"]
res = repair.apply(p, [f["id"] for f in only if f["fixer"] == "labels"])
check("a chosen finding is applied alone", len(res["applied"]) == 1 and len(p.pages()) == 16, res)
check("the order is only proposed when numbers say so", all(f["fixer"] != "order" for f in repair.plan(p)["findings"]))

# what is out of date, by group: the picture settings touch the PDFs only, the book data both
from bookscan.output import stale  # noqa: E402
(p.root / "pdf").mkdir(exist_ok=True)
(p.root / "pdf" / "Fix_color.pdf").write_bytes(b"%PDF")
stale.record(p)
check("freshly noted: nothing is behind", not any(stale.by_group(p).values()))
p.set_setting("jpeg_out", 61)
by = stale.by_group(p)
check("a picture setting leaves only the PDFs behind", by["pdf"] and not by["text"], by)
stale.record(p, ("pdf",))
check("noting the PDFs again clears them", not any(stale.by_group(p).values()))
p.set_setting("ocr_langs", "eng")
by = stale.by_group(p)
check("the text language is behind in both groups", by["pdf"] and by["text"], by)
stale.record(p, ("text",))
by = stale.by_group(p)
check("the text group renewed alone leaves the PDFs behind", by["pdf"] and not by["text"], by)

# a stretch of numbers that counts on from one misread number
from bookscan.capture import fill  # noqa: E402
q = Project.create("Run", Path(os.environ["JBS_HOME"]), layout="double")


def cap2(first, seed, conf):
    cid, ids = q.add_capture(jpg(seed), None, "auto", "double", {})[:2]
    for pid, n in zip(ids, (first, first + 1)):
        q.db.execute("UPDATE pages SET label=?, label_conf=? WHERE id=?", (str(n), conf, pid))


for i, n in enumerate((2, 4, 6)):
    cap2(n, 20 + i, 0.95)
for i, n in enumerate((100, 102, 104, 106)):                   # really 8-15, read as 100 and filled in from it
    cap2(n, 30 + i, 0.7)
cap2(20, 40, 0.95)
runs = [f for f in repair.plan(q)["findings"] if f["fixer"] == "runs"]
check("the run is found, and only proposed", len(runs) == 1 and not runs[0]["certain"] and runs[0]["params"]["new"] == 8, runs)
repair.apply(q, [runs[0]["id"]])
after_gap = [g["numbers"] for g in fill.gaps(q)]
check("applied: only the pages that are missing are named", after_gap == [[16, 17, 18, 19]], after_gap)
repair.undo_last(q)
check("undone: the old numbers are back", not any((x.overrides or {}).get("label") for x in q.pages()))
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
