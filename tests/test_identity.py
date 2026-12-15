"""Page identity by content: the same page is recognised wherever it lies in the book; a better shot replaces, a worse one is dropped."""
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

os.environ["JBS_HOME"] = tempfile.mkdtemp()

import cv2  # noqa: E402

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
check("taken by hand: always replaces", e._identify(moved, poor, manual=True) is True and e.replace == 1)
e.replace = None
check("a different page is new even after going back", e._identify(cv2.flip(b, 1), good) is True and e.replace is None)
check("nothing was added meanwhile", len(p.pages()) == n)
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
