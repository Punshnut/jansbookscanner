"""Work that takes hours: a worker that is killed or hangs costs neither the run nor the other pages, two threads with the same content do not trip over
each other, small pictures are complete when they appear, and a skipped second shot does not end the scan.

Usage: .venv/bin/python -m tests.test_long_runs
"""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

TMP = tempfile.mkdtemp()
os.environ["JBS_HOME"] = TMP

import cv2                                                 # noqa: E402
import numpy as np                                         # noqa: E402

from bookscan.imaging import pipeline as P                 # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


def work(kind, mark=None):
    first = mark and not Path(mark).exists()
    if first:
        Path(mark).write_text("x")
    if kind == "dies" or (kind == "dies once" and first):
        os._exit(1)
    if kind == "hangs" or (kind == "hangs once" and first):
        time.sleep(60)
    if kind == "fails":
        raise ValueError("a fault of its own")
    return kind


def run(kinds, nw=3):
    out = {}
    for key, fu in P.pooled({i: (work, (k, f"{TMP}/{'_'.join(kinds)}{i}")) for i, k in enumerate(kinds)}, nw, None):
        out[key] = None if fu is None else (fu.exception() and "error") or fu.result()
    return [out.get(i, "missing") for i in range(len(kinds))]


def pools():
    P.HANG_S = 3
    check("a worker lost once: everything is done", run(["a", "dies once", "b", "c"]) == ["a", "dies once", "b", "c"])
    got = run(["a", "dies", "b", "fails"])
    check("a task that always costs its worker is given up, the others are done", got == ["a", None, "b", "error"], got)
    t = time.time()
    got = run(["a", "hangs once", "b"])
    check("a worker that hangs is ended and the task done again", got == ["a", "hangs once", "b"], got)
    got = run(["a", "hangs", "b"])
    check("a task that always hangs is given up", got == ["a", None, "b"] and time.time() - t < 40, (got, round(time.time() - t)))
    try:
        run(["dies"] * 6, 2)
        check("a computer where every worker dies: the run ends with an error", False)
    except P.BrokenProcessPool:
        check("a computer where every worker dies: the run ends with an error", True)


def memo():
    from bookscan.core.memo import Memo
    m, bad = Memo(Path(TMP) / "memo"), []

    def go():
        for i in range(150):
            try:
                assert m.get(f"k{i}", lambda i=i: [i] * 50) == [i] * 50
            except Exception as e:  # noqa: BLE001
                bad.append(repr(e))
    ts = [threading.Thread(target=go) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    check("the same content in several threads", not bad, bad[:2])
    check("nothing half done is left", not list((Path(TMP) / "memo").glob("*.tmp")))


def thumbs():
    from bookscan.app import server as S
    from bookscan.core.project import Project
    from tests import synth
    synth.main("TH", 1, False, False)
    p = Project.open("TH")
    cid = p.pages()[0].capture_id
    reads, real = [0], cv2.imread

    def counted(*a, **k):
        reads[0] += 1
        return real(*a, **k)
    S.cv2.imread = counted
    got, bad = {}, []

    def ask(part):
        q = Project.open("TH")
        try:
            got[part] = S.side_thumb(q, cid, part) if part else S.thumb_for(q, cid)
        except Exception as e:  # noqa: BLE001
            bad.append(repr(e))
        finally:
            q.db.close()
    ts = [threading.Thread(target=ask, args=(x,)) for x in ("L", "R")]
    [t.start() for t in ts]
    [t.join() for t in ts]
    ask("")
    S.cv2.imread = real
    check("the photo is read once for its small pictures", reads[0] == 1 and not bad, (reads[0], bad))
    pics = {k: cv2.imdecode(np.frombuffer(v, np.uint8), 1) for k, v in got.items()}
    check("sizes", pics[""].shape[1] == 360 and pics["L"].shape[1] == pics["R"].shape[1] == 180, {k: v.shape for k, v in pics.items()})
    p.db.close()


def second_pass():
    """Weak pages are straightened a second time with the curve of their neighbours, beside the first result. Taken from the cache they must be the same files as when they
    were made: with another path they were rendered again at the next export."""
    from bookscan.core.project import Project
    from tests import synth
    synth.main("WK", 1, False, False)
    p = Project.open("WK")
    s = p.settings()
    pages = p.pages()
    lamp, first = P.lamp_profile(p), {}
    P._run_jobs(p, s, {pages[0].capture_id: P.capture_job(p, s, pages, None, lamp)}, first, "Dewarping pages", nworkers=1, progress=False)
    curve = {k.rsplit("_", 1)[-1]: [float(c) for c in v["model"]["coef"]] for k, v in first.items() if v.get("ok")}
    jobs = {pages[0].capture_id: P.capture_job(p, s, pages, curve, lamp)}
    got = []
    for _ in range(2):
        feats = {}
        P._run_jobs(p, s, jobs, feats, "Weak pages with neighbour model", "_prior", nworkers=1, progress=False)
        got.append({k: (v["flat"], os.stat(v["flat"]).st_mtime_ns) for k, v in feats.items() if v.get("ok")})
    check("pages of the second pass come from the cache as they were made", got[0] and got[0] == got[1], [sorted(x[0][-40:] for x in g.values()) for g in got])
    p.db.close()


def second_shot():
    from bookscan.capture.engine import ScanEngine
    e = ScanEngine.__new__(ScanEngine)
    e.event = lambda *a, **k: None
    e._attach = lambda *a, **k: None
    img = np.full((600, 800, 3), 90, np.uint8)
    e.shift_pending = {"scan": 1, "kind": "spine", "shots": 1, "upper": False, "lower": False, "glare": 0.0, "asked": 0, "stale": False}
    e._spine_shots = [img]

    def skipped(_):
        e.shift_pending = None                               # the click in the browser comes while the shot is being looked at
        return True, True, 0.0
    e._spine_state = skipped
    try:
        e._spine_shot(b"", img)
        check("a second shot skipped while it is worked on does not end the scan", e.shift_pending is None)
    except TypeError as x:
        check("a second shot skipped while it is worked on does not end the scan", False, x)
    e._cone_picture = e._glare_picture = img
    e._check_deadline()
    check("the pictures of a finished procedure are given back", not e._spine_shots and e._cone_picture is None and e._glare_picture is None)


def main():
    limit = P.HANG_S
    pools()
    P.HANG_S = limit
    memo()
    thumbs()
    second_pass()
    second_shot()
    print("ALL OK" if ok else "FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
