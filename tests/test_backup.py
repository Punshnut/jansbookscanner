"""A long session keeps copies of the database while it runs (every 40 captures), and the copy opens."""
import shutil
import sqlite3
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np

from bookscan.core.project import Project

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


tmp = Path(tempfile.mkdtemp())
try:
    p = Project.create("bk", base=tmp, layout="single")
    j = cv2.imencode(".jpg", np.full((20, 20, 3), 9, np.uint8))[1].tobytes()
    sid = p.start_session("manual", "single")
    before = set((p.root / "backup").glob("project_*.db"))
    time.sleep(1.1)                                           # backup names count seconds
    for _ in range(39):
        p.add_capture(j, sid, "manual", "single", {})
    check("no extra copy before capture 40", set((p.root / "backup").glob("project_*.db")) == before)
    p.add_capture(j, sid, "manual", "single", {})
    now = set((p.root / "backup").glob("project_*.db"))
    check("a copy appears at capture 40", len(now - before) == 1, (before, now))
    new = next(iter(now - before))
    n = sqlite3.connect(new).execute("SELECT COUNT(*) FROM captures").fetchone()[0]
    check("the copy holds the captures so far and opens", n == 40, n)
    p.db.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
