"""The work beside the scan goes on after a worker process died, gives idle workers back also while an export runs, and parses the text of a page once;
an export measures straightened pages again when only the measuring changed.

Usage: .venv/bin/python -m tests.test_background_robust
"""
import json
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
from tests import synth                                   # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


def states(kind="geo"):
    p = Project.open("BG")
    try:
        return {r["capture_id"]: r["state"] for r in p.db.execute("SELECT * FROM tasks WHERE kind=?", (kind,))}
    finally:
        p.close()


def ticks(bg, n):
    for _ in range(n):
        bg._last_sync = 0.0
        try:
            bg._tick()
        except Exception as e:  # noqa: BLE001
            print("  tick:", type(e).__name__)


class Deadly:
    """A pool whose worker dies on one capture, as the system does it when the memory is full."""
    made = 0

    def __init__(self, bad):
        self.bad, self.broken = bad, False
        Deadly.made += 1

    def submit(self, fn, *args):
        from concurrent.futures import Future
        from concurrent.futures.process import BrokenProcessPool
        if self.broken:
            raise BrokenProcessPool("dead")
        fu = Future()
        if self.bad in args[2][0]:
            self.broken = True
            fu.set_exception(BrokenProcessPool("dead"))
        else:
            fu.set_result(fn(*args))
        return fu

    def shutdown(self, **k):
        pass


def main():
    synth.main("BG", 3, False, False)
    B.background_workers = lambda s: 2
    bg = B.Background(threading.Lock(), lambda: ("BG", "wait_turn", True))
    bg.watch("BG")

    # a real worker that is gone
    try:
        bg._get_pool(2).submit(os._exit, 1).result()
    except Exception:  # noqa: BLE001
        pass
    ticks(bg, 2)
    check("the work goes on after a worker died", "done" in states().values(), states())

    # one picture that kills its worker every time: the others are done, this one counts as failed in the end
    p = Project.open("BG")
    p.db.execute("DELETE FROM tasks")
    p.close()
    for f in (P.Path(TMP) / "BG" / "cache" / "geometry").glob("*.json"):
        f.unlink()
    bg._drop_pool()

    def deadly(n):
        if bg._pool is None:
            bg._pool = Deadly("s000003")
        return bg._pool
    real, bg._get_pool = bg._get_pool, deadly
    ticks(bg, 8)
    got = states()
    check("only the deadly capture fails", got.get(3) == "error" and got.get(1) == got.get(2) == "done", got)
    bg._get_pool, bg._pool = real, None

    # idle workers are given back while an export holds the machine
    bg._get_pool(1)
    bg._last_work = time.time() - B.POOL_IDLE_S - 1
    with bg.run_lock:
        bg._tick()
    check("idle workers end during an export", bg._pool is None)

    # the text of a page is parsed once per state of its file
    p = Project.open("BG")
    P.run(p, progress=False, upto="geometry", nworkers=1)
    from bookscan.output.export import read_for_check
    read_for_check(p, P.run(p, progress=False, nworkers=1))
    count, parse = [0], B.O.parse_hocr

    def counted(f):
        count[0] += 1
        return parse(f)
    B.O.parse_hocr = counted
    s = p.settings()
    bg._texts = {}
    bg._advice_book(p, s)
    first = count[0]
    one = json.loads((p.root / "cache" / "live_labels.json").read_text())
    bg._advice_book(p, s)
    check("unchanged pages are not parsed again", first >= 6 and count[0] == first, (first, count[0]))
    check("the numbers are the same", one == json.loads((p.root / "cache" / "live_labels.json").read_text()), one)
    f = sorted((p.root / "cache" / "ocr").glob("*.hocr"))[0]
    f.write_text(f.read_text() + "\n")
    bg._advice_book(p, s)
    check("a page read again is parsed again", count[0] == first + 1, count[0])
    B.O.parse_hocr = parse

    # an export after a change of the measuring
    g = sorted((p.root / "cache" / "geometry").glob("s??????.json"))[0]
    d = json.loads(g.read_text())
    page = next(x for x in d["pages"] if x["ok"])
    right, page["measure"]["pitch"], d["measure"] = page["measure"]["pitch"], -99, "older"
    g.write_text(json.dumps(d))
    flat = os.stat(page["flat"]).st_mtime_ns
    r = P.run(p, progress=False, upto="geometry", nworkers=1)
    check("an older measuring is made again", r.feats[page["key"]]["measure"]["pitch"] == right, r.feats[page["key"]]["measure"]["pitch"])
    check("without straightening again", os.stat(page["flat"]).st_mtime_ns == flat)

    # what is said about a page without touching its straightening leaves the kept result valid
    pg = p.pages()[0]
    lamp = P.lamp_profile(p)

    def key(**ov):
        pg.overrides = ov
        return P.capture_job(p, s, [pg], None, lamp)[1]
    plain = key()
    same = [k for k, v in (("label", "66"), ("separator", True), ("doc_type", "bill"), ("erase", [[0, 0, 1, 0.1]]), ("bright", 1)) if key(**{k: v}) != plain]
    other = [k for k, v in (("mode", "cover"), ("turn", 90), ("ptype", "image"), ("redact", [[0, 0, 1, 1]]), ("glare_with", ["x.jpg"])) if key(**{k: v}) == plain]
    check("a page number or a wiped spot does not straighten the capture again", not same, same)
    check("what changes the page does", not other, other)
    # somebody waits for the book: the rendering in the background ends after the page it is at, the rest is counted
    for g in (p.root / "cache" / "render").glob("*.json"):
        g.unlink()
    P.run(p, progress=False, nworkers=1, give_way=lambda: True)
    left, made = p._render_left, len(list((p.root / "cache" / "render").glob("*.json")))
    check("rendering gives way after one page", made == 1 and left == len(p.pages()) - 1, (made, left))
    P.run(p, progress=False, nworkers=1)
    check("and goes on where it stopped", p._render_left == 0 and len(list((p.root / "cache" / "render").glob("*.json"))) == len(p.pages()))
    bg.run_lock.acquire()

    def batch():                                              # stands for a pass that looks at wanted() between two pages
        while not bg.wanted():
            time.sleep(0.01)
        bg.run_lock.release()
    threading.Thread(target=batch).start()
    with bg.step_aside("busy"):
        check("a change by hand gets the book", bg.run_lock.locked())
    check("and gives it back", not bg.run_lock.locked() and not bg.wanted())
    with bg.run_lock:
        try:
            with bg.step_aside("an export has it", 0.1):
                check("an export keeps the book", False)
        except ValueError as e:
            check("an export keeps the book", str(e) == "an export has it" and not bg.wanted())
    p.close()
    bg.stop()
    print("ALL OK" if ok else "FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
