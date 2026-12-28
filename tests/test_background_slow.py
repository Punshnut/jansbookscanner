"""One page whose reading takes very long must not hold up the others: captures taken meanwhile get their pictures and their text, nothing is read
twice, a second try that hangs costs a minute at most, and the picture for the reading is as big on every page.

Usage: .venv/bin/python -m tests.test_background_slow
"""
import os
import sys
import tempfile
import threading
import time

TMP = tempfile.mkdtemp()
os.environ["JBS_HOME"] = TMP

from bookscan.app import background as B                 # noqa: E402
from bookscan.core.project import Project                # noqa: E402
from bookscan.imaging import pipeline as P               # noqa: E402
from bookscan.text import ocr as O                       # noqa: E402
from tests import synth                                   # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


def states(kind):
    p = Project.open("BG")
    try:
        return {r["capture_id"]: r["state"] for r in p.db.execute("SELECT * FROM tasks WHERE kind=?", (kind,))}
    finally:
        p.close()


def main():
    synth.main("BG", 4, False, False)
    B.background_workers = lambda s: 2
    p = Project.open("BG")
    p.db.execute("UPDATE captures SET ts=? WHERE id<=3", (time.time(),))
    p.db.execute("UPDATE captures SET ts=?, status='later' WHERE id=4", (time.time(),))       # not taken yet
    p.close()
    bg = B.Background(threading.Lock(), lambda: ("BG", "wait_turn", True))
    bg.watch("BG")
    free, reads = threading.Event(), []

    def read(p, s, cid, plist, lamp):
        reads.append(cid)
        if cid == 3:
            free.wait(60)                                       # the page that is lost in noise
        return "read"
    bg._ocr_capture = read
    t = threading.Thread(target=lambda: [setattr(bg, "_last_sync", 0.0) or bg._tick() for _ in range(6) if not free.is_set()], daemon=True)
    t.start()
    end = time.time() + 40
    while 3 not in reads and time.time() < end:
        time.sleep(0.1)
    p = Project.open("BG")
    p.db.execute("UPDATE captures SET status='ok' WHERE id=4")
    p.close()
    while (4 not in reads or states("geo").get(4) != "done") and time.time() < end:
        time.sleep(0.2)
    check("a new capture is straightened while a page hangs", states("geo").get(4) == "done", states("geo"))
    check("and its text is read", 4 in reads and bg.stat.get("active") and 3 in bg.stat["active"], (reads, bg.stat.get("active")))
    free.set()
    t.join(20)
    check("the slow page is read once", reads.count(3) == 1, reads)

    # a second try that does not end leaves the first reading
    from pathlib import Path
    import numpy as np
    import cv2
    img = Path(TMP) / "x.png"
    cv2.imwrite(str(img), np.full((40, 40), 255, np.uint8))
    tess, score = O._tess, O._score

    def slow(image, base, langs, dpi, psm=3, limit=O.TESS_MAX_S):
        if limit < O.TESS_MAX_S:
            raise O.subprocess.TimeoutExpired("tesseract", limit)
        base.with_suffix(".hocr").write_text("first")
    O._tess, O._score = slow, lambda base: (0.8, 20)
    O._ocr_page(img, Path(TMP) / "out", "eng", 300)
    O._tess, O._score = tess, score
    check("the first reading stands", (Path(TMP) / "out.hocr").read_text() == "first" and (Path(TMP) / "out.variant").read_text().startswith("A"))

    s = {"width": 4608, "field_width_mm": 460.0}
    one = lambda m: {"a": {"ok": True, "measure": {}, "model": {"pose": {"mat_dpi": m}}}}      # noqa: E731
    check("the grid of a mat does not change the reading", len({round(P.book_dpi(s, one(m))) for m in (125, 251, 500, None)}) == 1)
    bg._drop_pool()
    print("ALL OK" if ok else "FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
