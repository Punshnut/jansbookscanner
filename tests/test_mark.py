"""Sorting marks (keep / retake): stored with the page, no effect on the processing cache."""
import shutil
import tempfile
from pathlib import Path

import cv2
import numpy as np

from bookscan.core.project import Project
from bookscan.imaging import pipeline as P

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


tmp = Path(tempfile.mkdtemp())
try:
    p = Project.create("mk", base=tmp, layout="single")
    sid = p.start_session("manual", "single")
    p.add_capture(cv2.imencode(".jpg", np.full((60, 80, 3), 200, np.uint8))[1].tobytes(), sid, "manual", "single", {})
    pg = p.pages()[0]
    s = p.settings()
    _, h0 = P.capture_job(p, s, [pg], None, None)
    p.update_page(pg.id, overrides={"mark": "retake"})
    pg = p.pages()[0]
    _, h1 = P.capture_job(p, s, [pg], None, None)
    check("a mark does not change the cache hash", h0 == h1)
    p.update_page(pg.id, overrides={"mark": "retake", "mode": "fullbleed"})
    _, h2 = P.capture_job(p, s, [p.pages()[0]], None, None)
    check("a real override still does", h2 != h0)
    p.db.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
