"""What the book lacks comes out of the bin by itself, once; sheets that fold out are recognised.  Run: python -m tests.test_recall"""
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS

os.environ["JBS_HOME"] = tempfile.mkdtemp()

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from bookscan.capture import fill, folio_watch, recall, survey  # noqa: E402
from bookscan.core.project import Project  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


p = Project.create("Recall", Path(os.environ["JBS_HOME"]), layout="double")


def capture(n, tone=200):
    jpg = cv2.imencode(".jpg", np.full((40, 60, 3), tone, np.uint8))[1].tobytes()
    cid, ids = p.add_capture(jpg, None, "auto", "double", {})[:2]
    for pid, k in zip(ids, (n, n + 1)):
        p.db.execute("UPDATE pages SET label=?, label_conf=0.9 WHERE id=?", (str(k), pid))
    return cid


caps = {n: capture(n) for n in range(10, 40, 2)}
for n in (16, 18):                                              # two double pages in a row lie in the bin
    p.trash_capture(caps[n])
reads = {caps[16]: 16, caps[18]: 18}
file_of = {r[1]: r[0] for r in p.db.execute("SELECT id, file FROM captures")}
real = recall._numbers
recall._numbers = lambda project, shots: {s["scan"]: [reads[s["scan"]]] if s["scan"] in reads else [] for s in shots}
got = recall.run(p)
order = list(dict.fromkeys(pg.capture_id for pg in p.pages()))
check("both missing double pages come back, in their order", order == [caps[n] for n in sorted(caps)] and not fill.gaps(p), (got, order))
p.trash_capture(caps[16])
check("put into the bin again by hand it stays there", recall.run(p) == [], fill.gaps(p))
recall._numbers = real

# a bin shot whose margin seems to say a missing number, but which was read as another page before, stays in the bin
q = Project.create("Late", Path(os.environ["JBS_HOME"]), layout="double")
p, first = q, p
two = {n: capture(n) for n in (10, 12, 14, 16, 22, 24)}            # 18-21 are missing
old = capture(12)
q.trash_capture(old)
recall._numbers = lambda project, shots: {s["scan"]: [18] for s in shots}
check("a shot of other pages does not come back into a gap", recall.run(q) == [], [pg.capture_id for pg in q.pages()])
recall._numbers = real

# pages caught up later stand at the end: into their gap, each once
new = [capture(0), capture(0), capture(0)]
q.db.execute(f"UPDATE pages SET label=NULL, label_conf=NULL WHERE capture_id IN ({','.join(map(str, new))})")
print_ = {new[0]: {"L": 20, "R": 21}, new[1]: {}, new[2]: {"L": 18, "R": 19}, two[24]: {"L": 24, "R": 25}}
read = recall.printed_numbers
recall.printed_numbers = lambda project, c: print_.get(c) or {}
check("the last captures may be late ones", recall.maybe_late(q))
recall.late(q)
order = list(dict.fromkeys(pg.capture_id for pg in q.pages()))
check("late pages move into their gap, an unreadable one stays", order == [two[10], two[12], two[14], two[16], new[2], new[0], two[22], two[24], new[1]] and not fill.gaps(q), order)
check("only once", recall.late(q) == [])
# the same with more pages scanned after the late one: it stands between 24 and 26 and was counted on from its neighbours, so a number is there twice
q.trash_capture(new[2]), q.trash_capture(new[1])
mid, after = capture(24), capture(26)
fill._set_info(q, after, seated=True)
print_[mid] = {"L": 18, "R": 19}
check("a late page inside the book is noticed by the number that is there twice", recall._twice(q, fill._infos(q)) == [two[24], mid] and recall.maybe_late(q))
recall.late(q)
order = list(dict.fromkeys(pg.capture_id for pg in q.pages()))
check("and moves into its gap, the page with the right number stays", order == [two[10], two[12], two[14], two[16], mid, new[0], two[22], two[24], after], order)
recall.printed_numbers, p = read, first
band = np.full((2800, 1900), 245, np.uint8); band[40:120] = 90      # the number stands light on a grey band, a chapter number beside it
cv2.putText(band, "26", (180, 100), cv2.FONT_HERSHEY_SIMPLEX, 1.5, 200, 4); cv2.putText(band, "2", (430, 100), cv2.FONT_HERSHEY_SIMPLEX, 1.5, 200, 4)
seen = recall.corner_votes(band, "L")
check("a number light on a grey band is read, the chapter number is not taken for it", seen.get(26, 0) >= 2 and 2 not in seen, seen)

check("the outer edge of a lying page is as tall as before", survey.LIFTED > 1.1)
rng = np.random.default_rng(3)
flat = np.full((1200, 1600, 3), 25, np.uint8)
flat[150:1050, 200:1400] = 235
for _ in range(900):                                            # marks of all sizes, like letters and rules, each unlike the others
    x, y, w, h = int(rng.integers(225, 1360)), int(rng.integers(190, 1000)), int(rng.integers(4, 26)), int(rng.integers(4, 26))
    cv2.rectangle(flat, (x, y), (x + w, y + h), (int(rng.integers(20, 200)),) * 3, -1)
src = np.float32([[800, 150], [1400, 150], [1400, 1050], [800, 1050]])
M = cv2.getPerspectiveTransform(src, np.float32([[800, 150], [1400, 30], [1400, 1170], [800, 1050]]))
air = cv2.warpPerspective(flat, M, (1600, 1200))
air[:, :800] = flat[:, :800]
grow = survey._outer_growth(flat, air)
check("a page in the air is seen, the one beside it lies", None not in grow and grow[1] >= survey.LIFTED and abs(grow[0] - 1) < 0.05, grow)

pages = p.pages()
shape = {pg.key: {"measure": {"W": 1600, "H": 2300}} for pg in pages}
sheet, closed = next(pg for pg in pages if pg.capture_id == caps[38] and pg.part == "R"), next(pg for pg in pages if pg.capture_id == caps[36] and pg.part == "R")
strip = next(pg for pg in pages if pg.capture_id == caps[20] and pg.part == "L")
shape[sheet.key]["measure"]["W"], shape[closed.key]["measure"]["W"] = 2600, 900
shape[strip.key]["measure"].update(W=2600, H=1200)
marked = recall.fold_outs(p, NS(pages=pages, feats=shape))
mode = lambda pg: json.loads(p.db.execute("SELECT overrides FROM pages WHERE id=?", (pg.id,)).fetchone()[0] or "{}").get("mode")  # noqa: E731
check("the wide sheet folds out, the narrow one before it is its flap", (mode(sheet), mode(closed)) == ("foldout", "flap"), marked)
check("a page that is only cut badly is neither", mode(strip) is None, mode(strip))
p.db.execute("UPDATE pages SET overrides='{}' WHERE id=?", (sheet.id,))
check("set back by hand it is not marked again", recall.fold_outs(p, NS(pages=p.pages(), feats=shape)) == [])
both = [pg for pg in p.pages() if pg.capture_id == caps[24]]                       # one picture over the double page: both halves are measured as wide as both
for pg in both:
    shape[pg.key]["measure"]["W"] = 3000
check("a double page is no sheet that folds out", recall.fold_outs(p, NS(pages=p.pages(), feats=shape)) == [] and mode(both[0]) is None)
shape[both[1].key]["measure"]["W"], shape[both[0].key]["measure"]["mode_auto"] = 1600, "spread?"
check("nor is the half that carries the picture", recall.fold_outs(p, NS(pages=p.pages(), feats=shape)) == [])
for pg in both:
    p.db.execute("UPDATE pages SET overrides='{\"mode\": \"foldout\"}' WHERE id=?", (pg.id,))
recall.fill._set_info(p, caps[24], unfolds=["L", "R"])
recall.fold_outs(p, NS(pages=p.pages(), feats=shape))
check("marked so by an earlier check, both are set back", [mode(pg) for pg in both] == [None, None])
print("Result:", "all ok" if ok else "failed")
sys.exit(not ok)
