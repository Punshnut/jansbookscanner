"""A refused picture is kept, and taken over at the place where it was refused."""
import os
import sys
import tempfile
from pathlib import Path

os.environ["JBS_HOME"] = tempfile.mkdtemp()

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from bookscan.core import refused  # noqa: E402
from bookscan.core.project import Project  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


jpg = cv2.imencode(".jpg", np.full((40, 60, 3), 200, np.uint8))[1].tobytes()
p = Project.create("Ref", Path(os.environ["JBS_HOME"]), layout="double")
first = p.add_capture(jpg, None, "auto", "double", {})[0]
second = p.add_capture(jpg, None, "auto", "double", {})[0]
refused.keep(p.root, jpg, "looked the same", first)
name = refused.listed(p.root)[0]["file"]
cid = refused.take(p, name)
order = [pg.capture_id for pg in p.pages()]
check("it goes where it was refused", order == [first, first, cid, cid, second, second], order)
check("and leaves the list", refused.listed(p.root) == [])
try:
    refused.path(p.root, "../project.db")
    check("no way out of the folder", False)
except KeyError:
    check("no way out of the folder", True)
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
