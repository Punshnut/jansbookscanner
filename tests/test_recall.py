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
print("Result:", "all ok" if ok else "failed")
sys.exit(not ok)
