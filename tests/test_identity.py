"""Page identity by content: the same page is recognised wherever it lies in the book; a better shot replaces, a worse one is dropped."""
# The fixtures are real photographs and stay private (not in the public repository): without them this test has nothing to look at.
import sys as _sys
from pathlib import Path as _Path
if not (_Path(__file__).resolve().parent / "fixtures").is_dir():
    print("SKIP: tests/fixtures (real photos, kept private) is not in this checkout")
    _sys.exit(0)
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

os.environ["JBS_HOME"] = tempfile.mkdtemp()

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from bookscan.capture.engine import CameraHub, ScanEngine  # noqa: E402
from bookscan.core.project import Project  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures"
ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


a, b, c = (cv2.imread(str(FIX / n)) for n in ("erster.jpg", "finger1.jpg", "finger4.jpg"))
moved = cv2.warpAffine(a, cv2.getRotationMatrix2D((a.shape[1] / 2, a.shape[0] / 2), 1.5, 1.0), (a.shape[1], a.shape[0]))
p = Project.create("Ident", Path(os.environ["JBS_HOME"]), layout="double")
e = ScanEngine(CameraHub(), p, mode="manual")
e.sid = p.start_session("manual", "double")
good, poor = SimpleNamespace(score=80.0), SimpleNamespace(score=50.0)
for im, rep in ((a, good), (b, good), (c, good)):               # three different pages, paged forwards
    check("a new page is kept", e._identify(im, rep))
    e._save(im, None, {"report": {"score": rep.score}})
    e._remember(im)
    e.shift_pending = None                                        # second-shot questions are not the subject here
n = len(p.pages())
check("the same page again, worse shot: dropped (found among all earlier captures, not only the last)", e._identify(moved, poor) is False and e.replace is None)
e.status = ""
check("the same page again, better shot: replaces the old capture", e._identify(moved, SimpleNamespace(score=95.0)) is True and e.replace == 1, e.replace)
e.replace = None
check("a different page is new even after going back", e._identify(cv2.flip(b, 1), good) is True and e.replace is None)
check("nothing was added meanwhile", len(p.pages()) == n)
from bookscan.capture.identity import FingerprintStore, fingerprint, half_repeat, halves, match  # noqa: E402

# one page of the shot is there already, the other is new (a leaf turned): the shot is kept, whatever the whole picture says
hh, ww = a.shape[:2]
other = cv2.resize(b, (ww, hh))
mixed = a.copy(); mixed[:, ww // 2:] = other[:, ww // 2:]
check("the halves of a shot are judged one by one", half_repeat(fingerprint(mixed), fingerprint(a)) == "left" and half_repeat(fingerprint(mixed), fingerprint(other)) == "right",
      halves(fingerprint(mixed), fingerprint(a)))
check("a whole page again has no half that is new", half_repeat(fingerprint(moved), fingerprint(a)) is None)
n_before = len(p.pages())
check("a shot with one old and one new page is not taken out", e._identify(mixed, poor) is True and e.replace is None and len(p.pages()) == n_before)

# a soft second shot is still the same page; fingerprints of the earlier method are made again from the raw picture
soft = cv2.GaussianBlur(a, (0, 0), 2.0)
check("a soft shot of a page is recognised", match(fingerprint(a), fingerprint(soft)) >= 0.25, match(fingerprint(a), fingerprint(soft)))
store = FingerprintStore(p.root)
(p.root / "cache" / "fp").mkdir(parents=True, exist_ok=True)
(store.dir / "s000001.npz").unlink()
(p.root / "cache" / "fp" / "s000001.npz").write_bytes(b"old")
again = FingerprintStore(p.root)
check("an old fingerprint is made again from the raw picture", again.get(1) is not None and (again.dir / "s000001.npz").exists() and not (again.old / "s000001.npz").exists())

rng = np.random.default_rng(1)
pts = np.float32(rng.uniform(0, 1000, (200, 2)))
desc = rng.integers(0, 120, (200, 128)).astype(np.uint8)
other = {"pts": pts, "desc": desc[::-1].copy()}
other["desc"][5:] = rng.integers(130, 255, (195, 128))           # nothing in common but a handful of look-alike spots
many = {"pts": np.float32(rng.uniform(0, 1000, (200, 2))), "desc": np.tile(other["desc"][0], (200, 1))}
check("many features that all look like one spot of another page do not make it the same page", match(many, other) == 0.0, match(many, other))
from bookscan.capture.identity import judge  # noqa: E402

first = p.pages()[0].capture_id
fp = e.ident.get(first)
check("a sharper shot of the same page may replace it", judge(p, e.ident, fp, 99.0)["verdict"] == "replace")
p.db.execute("UPDATE captures SET info=? WHERE id=?", ('{"report": {"score": 80, "coverage": 0.3}}', first))
check("much more paper in the picture (unfolded): a new page", judge(p, e.ident, fp, 99.0, 0.65)["verdict"] == "new")
p.db.execute("UPDATE captures SET info=? WHERE id=?", ('{"report": {"score": 80}, "trigger": "manual"}', first))
check("a shot taken by hand is never replaced by the automatic mode", judge(p, e.ident, fp, 99.0)["verdict"] == "new")
from bookscan.capture import engine as EN  # noqa: E402
raws = [cv2.imread(str(p.root / pg.file)) for pg in p.pages()]
book = p.pages()
mine, far = book[0], next(pg for pg in reversed(book) if pg.capture_id != book[0].capture_id)
see = lambda pg: cv2.imread(str(p.root / pg.file))  # noqa: E731
check("a retake of the same page replaces it", EN.ScanEngine._other_page(e, see(mine), mine.file, book, 1) is None)
check("a retake that shows another page pushes nothing out", EN.ScanEngine._other_page(e, see(far), mine.file, book, 1) is not None)
# the automatic mode looks before it takes a picture
first = p.pages()[0].capture_id
p.db.execute("UPDATE captures SET info=? WHERE id=?", ('{"report": {"score": 80}}', first))
cam = lambda im: SimpleNamespace(latest=lambda: (im, 1, 0.0))  # noqa: E731
e.mode, e.report = "auto", None
check("pages that are in the book: no picture is taken, and it says so", e._in_the_book(cam(moved)) is True and e.state == "wait_turn" and "already saved" in e.status, e.status)
(p.root / "cache").mkdir(exist_ok=True)
(p.root / "cache" / "live_labels.json").write_text('{"s%06d_L": "44", "s%06d_R": "45"}' % (first, first))
e._in_the_book(cam(moved))
check("it names the printed numbers, never the place in the book as a page", e.status.startswith("Pages 44-45 are already saved"), e.status)
(p.root / "cache" / "live_labels.json").unlink()
e.last_scan_id = first
check("without a number: the page that was just taken", "just taken" in e._say_known(first, 1) and "(position 1)" in e._say_known(-1, 1))
check("a new page is taken", e._in_the_book(cam(cv2.flip(b, 1))) is False)
check("one old and one new page: taken", e._in_the_book(cam(mixed)) is False)
p.set_setting("repeat_shots", True)
check("with the setting on, known pages are taken again", e._in_the_book(cam(moved)) is False)
p.set_setting("repeat_shots", False)
pg = next(q for q in p.pages() if q.capture_id == first)
p.update_page(pg.id, overrides={**(pg.overrides or {}), "mark": "retake"})
check("a page marked for a retake is taken again and replaced", e._in_the_book(cam(moved)) is False and e._identify(moved, poor) is True and e.replace == 1, e.replace)
e.replace = None
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
