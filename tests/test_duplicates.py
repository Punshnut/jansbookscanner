"""Duplicates by content: the same page twice (even without text) is reported, different pages are not."""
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

os.environ["JBS_HOME"] = tempfile.mkdtemp()

import cv2  # noqa: E402

from bookscan.app.background import Background  # noqa: E402
from bookscan.capture.camera import encode_jpeg  # noqa: E402
from bookscan.core.project import Project  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures"
ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


a, b = cv2.imread(str(FIX / "erster.jpg")), cv2.imread(str(FIX / "finger1.jpg"))
shifted = cv2.warpAffine(a, cv2.getRotationMatrix2D((a.shape[1] / 2, a.shape[0] / 2), 1.5, 1.0), (a.shape[1], a.shape[0]))   # same page, book moved a little
p = Project.create("Dup", Path(os.environ["JBS_HOME"]), layout="single")
sid = p.start_session("auto", "single")
ids = [p.add_capture(encode_jpeg(im, 90), sid, "auto", "single", {})[0] for im in (a, b, shifted)]
bg = Background(None, lambda: (None, None, False))
for cid in ids:
    bg._advice_dups(p, cid)
found = {r["capture_id"] for r in p.db.execute("SELECT capture_id FROM advice WHERE kind='dup'")}
check("the moved copy of the first page is reported", ids[2] in found, found)
check("the other page is not", ids[1] not in found, found)
check("the earlier one is reported too (it looks at its neighbours both ways)", ids[0] in found, found)
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
