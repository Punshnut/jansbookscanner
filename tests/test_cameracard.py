"""Camera card: text for an issue, no book content."""
import shutil
import tempfile
from pathlib import Path

import cv2
import numpy as np

from bookscan.core import cameracard as CC
from bookscan.core.project import Project

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


tmp = Path(tempfile.mkdtemp())
try:
    d0 = CC.info()
    check("without a project: version and system", d0["version"] and d0["system"] and "picture" not in d0)
    p = Project.create("cc", base=tmp, layout="single")
    p.set_meta("title", "Geheimes Buch")
    sid = p.start_session("manual", "single")
    p.add_capture(cv2.imencode(".jpg", np.full((90, 120, 3), 200, np.uint8))[1].tobytes(), sid, "manual", "single", {})
    d = CC.info(p)
    check("picture size of the captures", d["picture"] == "120x90" and d["pages"] == 1, d)
    md = CC.markdown(d)
    check("card names the size and asks for remarks, no title", "120x90" in md and "Please add" in md and "Geheimes Buch" not in md)
    p.db.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
