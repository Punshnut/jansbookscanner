"""Next to a running scan straightening and reading go side by side: the text of the new pages has its turn although a new capture always waits to be straightened."""
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.app import background as B  # noqa: E402

bad = 0


def check(name, ok, info=""):
    global bad
    bad += not ok
    print("OK  " if ok else "FAIL", name, "" if ok else info)


def scan(workers, seconds=1.6, every=0.1, dies=(), pause=None, off=None):
    """A scan that brings a capture every `every` seconds; straightening and reading take as long as that each. Returns what was done, in order."""
    t0, done, straight, asked = time.time(), [], set(), []
    state = {"wanted": False}
    came = lambda: range(1, 1 + min(int(seconds * 0.75 / every), int((time.time() - t0) / every) + 1))      # noqa: E731
    db = NS(execute=lambda *a: NS(fetchall=lambda: [], fetchone=lambda: (0,)))
    p = NS(name="Book", db=db, settings=lambda: {"background": "off" if off and time.time() - t0 > off else "check"}, pages=lambda: [NS(capture_id=c) for c in came()])
    bg = B.Background(threading.Lock(), lambda: ("Book", "wait_turn", time.time() - t0 < seconds))
    pool = ThreadPoolExecutor(4)
    gone = {c: 1 for c in dies}

    def work(cid):
        asked.append(cid)
        time.sleep(every)
        if gone.pop(cid, 0):
            raise BrokenProcessPool("killed")
        return [cid]

    def fresh(_):
        rows = []
        for c in sorted(came(), reverse=True):
            if c not in straight and c not in bg._bending:
                rows.append({"id": c, "kind": "geo", "capture_id": c})
            elif c in straight and ("ocr", c) not in done and c not in bg._reading:
                rows.append({"id": -c, "kind": "ocr", "capture_id": c})
        return rows

    def read(_p, _s, cid, *_):
        time.sleep(every)
        return "h"
    bg._sync, bg._fresh, bg._book, bg._ocr_capture, bg._get_pool = (lambda *a: None), fresh, (lambda *a: None), read, (lambda n: pool)
    bg._straightened = lambda _p, cid, h, res, pl: (straight.add(cid), done.append(("geo", cid)))
    bg._set = lambda _p, kind, cid, st, h: done.append((kind, cid)) if kind == "ocr" else None
    if pause:
        threading.Timer(pause, lambda: setattr(bg, "user_paused", True)).start()
    real = B.P.capture_job, B.P.process_capture, B.P.lamp_profile, B.background_workers
    B.P.capture_job, B.P.process_capture = (lambda _p, _s, pl, *_: ((pl[0].capture_id,), "h")), work
    B.P.lamp_profile, B.background_workers = (lambda _p: None), (lambda _s: workers)
    try:
        for _ in range(4):                    # (a round that lost a worker ends; the loop begins the next one)
            bg._beside(p)
            if not dies:
                break
    finally:
        B.P.capture_job, B.P.process_capture, B.P.lamp_profile, B.background_workers = real
    return done, time.time() - t0, bg


done, took, bg = scan(2)
geo, ocr = [c for k, c in done if k == "geo"], [c for k, c in done if k == "ocr"]
check("both keep up with the scan", len(geo) >= 10 and len(ocr) >= len(geo) - 3, done)
check("nothing is done twice", len(set(done)) == len(done), done)
check("nothing is left marked as under work", not bg._bending and not bg._reading and bg.stat["reading"] == [])
done, _, _ = scan(1)
kinds = [k for k, _ in done]
check("one worker: the two take turns", kinds.count("ocr") >= 3 and "geo geo geo" not in " ".join(kinds), kinds)
done, _, _ = scan(2, dies=(4,))
check("a worker that dies: its capture is done in the next round", ("geo", 4) in done and len(set(done)) == len(done), done)
_, took, _ = scan(2, seconds=5, pause=0.4)
check("the switch stops it at once", took < 1.5, took)
_, took, _ = scan(2, seconds=6, off=0.4)
check("so does the setting", took < 3.5, took)
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
