"""Filling gaps: what is missing follows from the page numbers, and a capture finds its place by the number read on it."""
import os
import sys
import tempfile
from pathlib import Path

os.environ["JBS_HOME"] = tempfile.mkdtemp()

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from bookscan.capture import fill  # noqa: E402
from bookscan.core.project import Project  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


jpg = cv2.imencode(".jpg", np.full((40, 60, 3), 200, np.uint8))[1].tobytes()
p = Project.create("Gaps", Path(os.environ["JBS_HOME"]), layout="double")


def capture(first, extra=None):
    cid, ids = p.add_capture(jpg, None, "auto", "double", extra or {})[:2]
    for pid, n in zip(ids, (first, first + 1) if first else (None, None)):
        p.db.execute("UPDATE pages SET label=?, label_conf=0.9 WHERE id=?", (str(n) if n else None, pid))
    return cid


for n in (10, 12, 16, 18, 22):                                     # 14-15 and 20-21 were never taken
    capture(n)
found = [g["numbers"] for g in fill.gaps(p)]
check("both missing double pages are found", found == [[14, 15], [20, 21]], found)

late = capture(None, {"fill": "waiting"})                          # taken for a gap, its number not read yet
state = fill.settle(p)
check("a waiting capture does not disturb the gaps and is being read", [g["numbers"] for g in state["gaps"]] == found
      and state["captures"][0]["state"] == "reading", state["captures"])
fill.place(p, late, state["gaps"][1], {"L": 20, "R": 21})
order = [pg.capture_id for pg in p.pages()]
check("it moves between its neighbours", order.index(late) == 8, order)
left = [g["numbers"] for g in fill.gaps(p)]
check("its gap is closed, the other stays", left == [[14, 15]], left)
other = capture(None, {"fill": "waiting"})
fill.place(p, other, fill.gaps(p)[0])                              # said by hand, without a readable number
check("placed by hand: the gap is closed", fill.gaps(p) == [], fill.gaps(p))
kept = capture(None, {"fill": "waiting"})
fill.place(p, kept, None)
check("left at the end stays at the end", p.pages()[-1].capture_id == kept)
# two shots of the same pages: the sharper one has a hand over the print, so the free one stays
old = capture(40, {"report": {"score": 90.0}})
new = capture(40, {"report": {"score": 70.0}})
fill._covered = lambda proj, cid: cid == old
res = fill.settle_pair(p, new, {"L": 40, "R": 41}, old, by_text=True)
check("a free shot beats a sharper one with a hand over the print", res == (new, old), res)
fill._covered = lambda proj, cid: False
a2 = capture(50, {"report": {"score": 70.0}})
b2 = capture(50, {"report": {"score": 90.0}})
res = fill.settle_pair(p, b2, {"L": 50, "R": 51}, a2, by_text=True)
check("without hands the sharper shot still wins", res == (b2, a2), res)
# a missing page that lies in the bin needs no new scan
lost = capture(60); capture(62); capture(64)
gone = next(pg.capture_id for pg in p.pages() if pg.label == "62")
p.db.execute("UPDATE pages SET status='trash' WHERE capture_id=?", (gone,)); p.db.execute("UPDATE captures SET status='replaced' WHERE id=?", (gone,))
(p.root / "cache" / "ocr").mkdir(parents=True, exist_ok=True)
for part, n in (("L", 62), ("R", 63)):
    (p.root / "cache" / "ocr" / f"s{gone:06d}_{part}.hocr").write_text(f"<div class='ocr_page' title='bbox 0 0 1000 1400'><span class='ocr_line' title='bbox 100 40 160 70'><span class='ocrx_word' title='bbox 100 40 160 70; x_wconf 95'>{n}</span></span></div>")
fill.binned = lambda proj: [{"scan": gone, "status": "replaced", "file": ""}]
hole = next(g for g in fill.gaps(p) if 62 in g["numbers"])
check("the missing page is found in the bin", fill.in_bin(p, [hole]).get(hole["after"], {}).get("scan") == gone, fill.in_bin(p, [hole]))
fill.take_out(p, gone)
near = [pg.capture_id for pg in p.pages()]
check("taken out it stands in its gap", not any(62 in g["numbers"] for g in fill.gaps(p)) and near.index(gone) == near.index(lost) + 2, near)
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
