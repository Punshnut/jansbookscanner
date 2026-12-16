"""Scan-engine tests with a static fake camera (one image): the page under the camera when an auto scan starts is captured once,
and an unchanged book is not captured again when a project is resumed.

Usage: .venv/bin/python -m tests.test_engine
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

FIX = Path(__file__).resolve().parent / "fixtures"
BAD = []


def check(name: str, cond: bool, detail=""):
    print(("OK  " if cond else "FAIL"), name, "" if cond else f"-> {detail}")
    if not cond:
        BAD.append(name)


def main() -> int:
    """Run the engine on a static fake camera and count the captures."""
    tmp = Path(tempfile.mkdtemp(prefix="jbs-engine-"))
    cam = tmp / "cam"
    cam.mkdir()
    shutil.copy(FIX / "erster.jpg", cam / "page.jpg")
    os.environ["JBS_HOME"] = str(tmp / "Scans")
    os.environ["JBS_FAKE_CAMERA"] = str(cam)
    import bookscan.core.config as C
    import bookscan.core.project as PR
    C.SCANS_ROOT = PR.SCANS_ROOT = tmp / "Scans"
    from bookscan.capture.engine import CameraHub, ScanEngine
    from bookscan.core.project import Project

    def run(secs: float) -> tuple[int, str]:
        p = Project.open("StartT")
        eng = ScanEngine(CameraHub(), p, mode="auto")
        eng.start()
        time.sleep(secs)
        eng.stop()
        for _ in range(40):
            if not eng.running:
                break
            time.sleep(0.25)
        n = len({q.capture_id for q in p.pages()})
        p.close()
        return n, eng.status

    try:
        Project.create("StartT", layout="double").close()
        n, _ = run(9)
        check("auto start captures the page that lies under the camera (once)", n == 1, n)
        n, _ = run(9)
        check("resuming with an unchanged book does not capture it again", n == 1, n)
        Project.create("StartM", layout="double").close()
        p = Project.open("StartM")
        eng = ScanEngine(CameraHub(), p, mode="manual")
        eng.start()
        time.sleep(7)
        check("manual mode captures nothing on its own", len({q.capture_id for q in p.pages()}) == 0)

        def wait(cond, secs=15.0):
            end = time.time() + secs
            while time.time() < end and not cond():
                time.sleep(0.1)
            return cond()

        eng.trigger()
        wait(lambda: eng.last_keys)
        first, keys = eng.last_scan_id, list(eng.last_keys)
        eng.retake()
        wait(lambda: eng.last_scan_id != first)
        eng.stop()
        time.sleep(2)
        ids = {q.capture_id for q in p.pages()}
        check("'once more' replaces the latest capture instead of adding one", len(ids) == 1 and first not in ids and len(keys) == 2 and len(p.pages()) == 2,
              (first, ids, keys))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("Result:", "all ok" if not BAD else f"{len(BAD)} failures")
    return 1 if BAD else 0


if __name__ == "__main__":
    sys.exit(main())
