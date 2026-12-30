"""A drive goes away in the middle of the work and comes back: an export waits and runs again, a scan goes on, no picture is lost and jbs does not fall over.

On a Mac the drive is a small disk image of its own that is torn off by force; elsewhere the folder is moved away and back.
Usage: .venv/bin/python -m tests.test_drive_gone"""
import faulthandler
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

faulthandler.enable()
TMP = Path(tempfile.mkdtemp())
os.environ["JBS_HOME"] = str(TMP / "home")
os.environ["JBS_FAKE_CAMERA"] = str(TMP / "cam")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
VOL, IMAGE = TMP / "vol", TMP / "drive.dmg"
VOL.mkdir()
(TMP / "cam").mkdir()


def tool(*a):
    return subprocess.run(["hdiutil", *map(str, a)], capture_output=True).returncode == 0


REAL = sys.platform == "darwin" and tool("create", "-size", "80m", "-fs", "APFS", "-volname", "jbstest", IMAGE) and tool("attach", IMAGE, "-nobrowse", "-mountpoint", VOL)


def tear():
    tool("detach", "-force", VOL) if REAL else VOL.rename(TMP / "away")


def plug():
    tool("attach", IMAGE, "-nobrowse", "-mountpoint", VOL) if REAL else (TMP / "away").rename(VOL)


import cv2  # noqa: E402
import numpy as np  # noqa: E402

page = np.full((900, 1300, 3), 60, np.uint8)
page[80:820, 100:1200] = 235
for y in range(140, 780, 32):
    cv2.putText(page, f"line {y} of the page on the left   line {y} of the right", (150, y), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (30, 30, 30), 2)
cv2.imwrite(str(TMP / "cam" / "page.jpg"), page)

from bookscan.app import server as S  # noqa: E402
from bookscan.capture import engine as E  # noqa: E402
from bookscan.capture.engine import CameraHub, ScanEngine  # noqa: E402
from bookscan.core import drive, places, progress as PG  # noqa: E402
from bookscan.core.project import Project  # noqa: E402

drive.STEADY_S = 1.0
room, E.free_gb = E.free_gb, lambda f: 50.0 if Path(f).is_dir() else room(f)      # (the test drive is tiny)
bad = []


def check(name, ok, info=""):
    print("OK  " if ok else "FAIL", name, "" if ok else info)
    bad.extend([] if ok else [name])


def until(cond, s=15.0):
    end = time.time() + s
    while time.time() < end and not cond():
        time.sleep(0.05)
    return cond()


try:
    print("a real drive image" if REAL else "a folder that is moved away")
    places.make_dirs(places.main())
    places.add(str(VOL))
    p = Project.create("Book", base=VOL)
    # ---- a scan
    eng = ScanEngine(CameraHub(), p, mode="manual")
    eng.start()
    until(lambda: eng.sid)
    time.sleep(1.5)
    eng.trigger()
    check("a page is taken", until(lambda: eng.last_scan_id == 1), eng.error)
    real_add, torn = Project.add_capture, []

    def add(self, *a, **k):                                        # the drive goes just as the picture is written
        if not torn:
            torn.append(1)
            tear()
        return real_add(self, *a, **k)
    Project.add_capture = add
    eng.trigger()
    kept = places.main() / "_rescue" / "Book"
    check("torn off while a picture is saved: the scan waits, the picture is kept beside the book", until(lambda: eng.state == "wait_drive" and kept.is_dir() and any(kept.iterdir())) and eng.running, (eng.state, eng.error))
    plug()
    check("the drive is back: the picture goes into the book", until(lambda: eng.last_scan_id == 2) and not any(kept.iterdir()), (eng.state, eng.error))
    eng.trigger()
    check("and the scan goes on", until(lambda: eng.last_scan_id == 3), (eng.state, eng.error))
    tear()
    check("torn off between two pages: it waits too", until(lambda: eng.state == "wait_drive"), eng.state)
    eng.stop()
    check("and can be stopped meanwhile", until(lambda: not eng.running), eng.state)
    plug()
    q = Project.open(str(VOL / "Book"))
    check("all pages are in the book, each once", q.capture_count() == 3 and len(list((VOL / "Book" / "raw").rglob("*.jpg"))) == 3, q.capture_count())
    q.close()
    Project.add_capture = real_add
    # ---- a job
    runs, go = [], threading.Event()

    def work(p, **k):
        runs.append(len(p.pages()))
        go.set()
        for i in range(200 if len(runs) == 1 else 3):
            PG.report("PDF color", i, 200)
            time.sleep(0.05)
        return {"color": "x"}
    S.export, S.JOBS.REST_AFTER_S = work, 999
    S.check_book = lambda *a, **k: None
    job = S.JOBS.create("Book", "export", {})
    go.wait(15)
    tear()
    check("torn off during an export: it goes back into the line and says why", until(lambda: job["state"] == "queued" and job.get("waits_for") == "drive"), job)
    Project.create("Inside", base=places.main()).close()
    other = S.JOBS.create("Inside", "export", {})
    check("a book on another disk does not wait for it", until(lambda: other["state"] == "done"), other)
    late = S.JOBS.create("Inside", "export", {})
    late["cancel"] = True
    plug()
    check("the drive is back: the export runs again from the start and ends well", until(lambda: job["state"] == "done") and len(runs) >= 3 and not job["error"], job)
    runs.clear()
    go.clear()
    job = S.JOBS.create("Book", "export", {})
    go.wait(15)
    tear()
    plug()
    check("gone only for a moment: seen all the same", until(lambda: job["state"] == "done" and len(runs) == 2), (runs, job))
    runs.clear()
    go.clear()
    job = S.JOBS.create("Book", "export", {})
    go.wait(15)
    tear()
    until(lambda: job.get("away"))
    job["cancel"] = True
    check("a job that waits for its drive can be cancelled", until(lambda: job["state"] == "cancelled"), job)
finally:
    if REAL:
        tool("detach", "-force", VOL)
print("Result:", "all ok" if not bad else f"{len(bad)} failures")
sys.stdout.flush()
os._exit(1 if bad else 0)
