"""Scan-engine tests with a static fake camera (one image): the page under the camera when an auto scan starts is captured once,
and an unchanged book is not captured again when a project is resumed.

Usage: .venv/bin/python -m tests.test_engine
"""
from __future__ import annotations
# The fixtures are real photographs and stay private (not in the public repository): without them this test has nothing to look at.
import sys as _sys
from pathlib import Path as _Path
if not (_Path(__file__).resolve().parent / "fixtures").is_dir():
    print("SKIP: tests/fixtures (real photos, kept private) is not in this checkout")
    _sys.exit(0)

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


def hand_wait_test():
    """The automatic mode waits while a hand rests over the page, and goes on when it is gone (or after the longest wait)."""
    import time
    from types import SimpleNamespace as NS
    from bookscan.capture import engine as E
    said = []
    me = NS(kind="page", status="", _why=lambda *a, **k: said.append(a), HAND_WAIT_MAX=E.ScanEngine.HAND_WAIT_MAX)
    cam = NS(latest=lambda: (object(), 1, 0.0))
    real = E.hand_blocks
    try:
        E.hand_blocks = lambda f: (True, 0.1, 0.1)
        first = E.ScanEngine._hand_in_way(me, cam)
        E.hand_blocks = lambda f: (False, 0.0, 0.0)
        gone = E.ScanEngine._hand_in_way(me, cam)
        E.hand_blocks = lambda f: (True, 0.1, 0.1)
        E.ScanEngine._hand_in_way(me, cam)
        me._hand_since = time.time() - 60
        late = E.ScanEngine._hand_in_way(me, cam)
    finally:
        E.hand_blocks = real
    check("a hand over the page makes the automatic mode wait", first and me.status.startswith("Take your hand") is not None)
    check("and it goes on when the hand is gone", gone is False)
    check("or after the longest wait", late is False and len(said) >= 2)


def edge_test():
    """A book too close to the edge of the picture: said once and left standing, not shot again and again; when nobody moves it, it is taken as it lies."""
    from types import SimpleNamespace as NS
    import numpy as np
    from bookscan.capture import engine as E
    shots, sg = [], np.zeros((90, 160), np.uint8)
    me = NS(paused=False, mode="auto", state="wait_turn", initial=False, status="fills the frame", motion=0.2, s={"motion_on": 6.0}, last_capture_small=sg,
            _edge_since=time.time(), _burst=lambda cam, why: shots.append(why))
    E.ScanEngine._auto_step(me, None, sg, 0)
    check("the message stays while the book lies still", me.state == "wait_turn" and not shots and me.status == "fills the frame")
    me._edge_since -= E.EDGE_WAIT_S + 1
    E.ScanEngine._auto_step(me, None, sg, 0)
    check("left lying there, it is taken", me.state == "burst" and len(shots) == 1)
    me.state = "wait_turn"
    E.ScanEngine._auto_step(me, None, sg + 200, 0)
    check("moved: the turn is looked at as usual", me.state == "moving" and me._edge_since is None)


def start_test():
    """When a scan starts the print decides whether the last page still lies there: neighbouring pages of text differ little as whole pictures."""
    from types import SimpleNamespace as NS
    from bookscan.capture import engine as E
    me = NS(last_capture_small=object(), last_capture_img=object(), kind="page", s={"duplicate_thresh": 3.0}, _why=lambda *a, **k: None)
    cam, real = NS(latest=lambda: (object(), 1, 0.0)), (E.same_page, E.Q.motion)

    def ask(same, diff):
        E.same_page, E.Q.motion = (lambda a, b: same), (lambda a, b: diff)
        return E.ScanEngine._still_there(me, cam, object())
    try:
        check("a page turned during the break is taken at the start", not ask(0.01, 4.8))
        check("the same page is not, also when the light has changed", ask(0.56, 9.0))
        check("blank pages: the picture as a whole decides", ask(E.UNJUDGED, 1.0) and not ask(E.UNJUDGED, 5.0))
    finally:
        E.same_page, E.Q.motion = real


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
        import cv2                                       # the same page so close that it leaves the picture on three sides
        import numpy as np
        from bookscan.capture import quality as Q
        page = cv2.imread(str(FIX / "erster.jpg"))
        near = next(c for k in range(1, 30) if len(Q.analyze(c := np.ascontiguousarray(page[page.shape[0] * k // 100: -page.shape[0] * k // 100, page.shape[1] * k // 100:])).touches) >= 3)
        cv2.imwrite(str(cam / "page.jpg"), near)
        Project.create("StartT2", layout="double").close()
        p = Project.open("StartT2")
        eng = ScanEngine(CameraHub(), p, mode="auto")
        why = []
        eng._why = lambda what, reason, **k: why.append(what)
        eng.start()
        end = time.time() + 25
        while time.time() < end and "capture" not in why:
            time.sleep(0.2)
        eng.stop()
        time.sleep(1)
        check("too close: a few looks, then the page is taken all the same", "capture" in why and 1 <= why.count("refused") <= 3, why)
        p.close()
        shutil.copy(FIX / "erster.jpg", cam / "page.jpg")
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
    hand_wait_test()
    edge_test()
    start_test()
    print("Result:", "all ok" if not BAD else f"{len(BAD)} failures")
    return 1 if BAD else 0


if __name__ == "__main__":
    sys.exit(main())
