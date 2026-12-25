"""When things go wrong while scanning: a camera that falls silent, a disk that refuses, a program that was killed."""
# The fixtures are real photographs and stay private (not in the public repository): without them this test has nothing to look at.
import sys as _sys
from pathlib import Path as _Path
if not (_Path(__file__).resolve().parent / "fixtures").is_dir():
    print("SKIP: tests/fixtures (real photos, kept private) is not in this checkout")
    _sys.exit(0)
import os
import sys
import tempfile
import time
from pathlib import Path

TMP = tempfile.TemporaryDirectory()
os.environ["JBS_HOME"] = TMP.name
os.environ["JBS_FAKE_CAMERA"] = str(Path(__file__).parent / "fixtures" / "real4.jpg")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from bookscan.capture import engine as E  # noqa: E402
from bookscan.core.project import Project  # noqa: E402

bad = 0


def check(name, ok, detail=""):
    global bad
    bad += not ok
    print("OK  " if ok else "FAIL", name, "" if ok else detail)


def wait(cond, seconds=30):
    end = time.time() + seconds
    while not cond() and time.time() < end:
        time.sleep(0.1)
    return cond()


hub = E.CameraHub(idle_s=1.0)
first = hub.acquire()
first._run = False                                    # the cable is pulled: no new pictures
time.sleep(0.2)
first._ts = time.time() - 60
check("a silent camera is noticed", hub.gone)
second = hub.acquire()
check("and opened anew for the next use", second is not first and not hub.gone)
hub.close()

# a disk that refuses the picture: it is kept beside the book and the scan says so
p = Project.create("Hard")
engine = E.ScanEngine(E.CameraHub(), p, once=True)


def refuse(*a, **k):
    raise OSError("No space left on device")


p.add_capture = refuse
engine.start()
check("the scan ends by itself", wait(lambda: not engine.running))
kept = list((Path(TMP.name) / "_rescue" / "Hard").glob("*.jpg"))
check("the picture is kept in the rescue folder", len(kept) == 1, kept)
check("the message says where", bool(engine.error) and "_rescue" in engine.error, engine.error)
check("the book is not left locked", not (p.root / ".lock").exists())
p.db.close()

# killed between writing the picture and entering it: the next start takes it into the book
p = Project.create("Killed")
ok, jpg = cv2.imencode(".jpg", np.full((60, 80, 3), 200, np.uint8))
(p.root / "raw" / "s00").mkdir(parents=True, exist_ok=True)
(p.root / "raw" / "s00" / "s000001_20261217-120000.jpg").write_bytes(jpg.tobytes())
p.check_consistency()
check("a picture written but not entered is taken into the book", len(p.pages()) == 2)
p.db.close()
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
