"""A page photographed twice: it is found, it is not counted, and the shot with a hand over the print is set aside."""
import os
import sys
import tempfile
from pathlib import Path

os.environ["JBS_HOME"] = tempfile.mkdtemp()

import cv2  # noqa: E402

from bookscan.capture import presence  # noqa: E402
from bookscan.capture.camera import encode_jpeg  # noqa: E402
from bookscan.capture.identity import repeated_pages_of  # noqa: E402
from bookscan.core import refused  # noqa: E402
from bookscan.core.project import Project  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures"
ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


a, b = cv2.imread(str(FIX / "erster.jpg")), cv2.imread(str(FIX / "finger1.jpg"))
shifted = cv2.warpAffine(a, cv2.getRotationMatrix2D((a.shape[1] / 2, a.shape[0] / 2), 1.5, 1.0), (a.shape[1], a.shape[0]))
p = Project.create("Rep", Path(os.environ["JBS_HOME"]), layout="single")
sid = p.start_session("auto", "single")
ids = [p.add_capture(encode_jpeg(im, 90), sid, "auto", "single", {})[0] for im in (a, b, shifted)]

check("the second shot repeats the first", repeated_pages_of(p, p.pages()) == {2: 0}, repeated_pages_of(p, p.pages()))
real = presence.hand_blocks
presence.hand_blocks = lambda img: (False, "")
check("without a hand both stay", refused.set_aside_covered(p) == [] and len(p.pages()) == 3)
seen = []
presence.hand_blocks = lambda img: (seen.append(1) is None and len(seen) == 1, "")     # only the one asked first is covered
gone = refused.set_aside_covered(p)
presence.hand_blocks = real
check("the covered shot is set aside", gone == [ids[2]] and [q.capture_id for q in p.pages()] == ids[:2], gone)
p.restore_capture(gone[0])
check("and can be restored", len(p.pages()) == 3)
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
