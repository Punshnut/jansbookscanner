"""The messages behind the bell (app/news.py): one line per book and subject, kept over a restart, conditions come and go."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.app import news as N  # noqa: E402

fails = 0


def check(name, ok, detail=""):
    global fails
    print("OK  " if ok else "FAIL", name, "" if ok else f"-> {detail}")
    fails += not ok


with tempfile.TemporaryDirectory() as td:
    f = Path(td) / "news.json"
    n = N.News(lambda: f)
    codes = lambda x=n: [r["code"] for r in x.rows()]      # noqa: E731
    job = lambda kind, state="done", **kw: {"kind": kind, "project": "A", "state": state, **kw}      # noqa: E731

    n.job(job("export", result={"summary": {"pages": 10, "files": 4, "mb": 3, "seconds": 70, "checked": 4, "problems": 0}}))
    n.job(job("export", result={"summary": {"pages": 12, "files": 4, "mb": 3, "seconds": 60, "checked": 4, "problems": 0}, "left_out": "3, 4"}))
    r = n.rows()
    check("the next export replaces the message of the last one", len(r) == 1 and r[0]["values"]["pages"] == 12, r)
    check("pages that are not in the files make it red", r[0]["kind"] == "bad" and r[0]["values"]["left_out"] == "3, 4", r)
    n.job(job("export", "cancelled"))
    n.job(job("backup", result={}))
    check("stopped by hand and a backup that worked are no news", len(n.rows()) == 1)
    n.job(job("export", "error", error="KeyError: 'x'"))
    check("a failed export says so in place of the old message", codes() == ["export.failed"], codes())
    n.job(job("check", result={"findings": 3}))
    n.scan("B", 40, 12.4, None)
    n.scan("C", 0, 0.1, None)
    check("check and scan are told, a scan without a capture is not", codes() == ["scan.done", "check.done", "export.failed"], codes())
    n.scan("B", 5, 1, "camera gone")
    check("a scan that stopped by itself", n.rows()[0]["code"] == "scan.stopped" and len(n.rows()) == 3)

    first = n.rows()[-1]["id"]
    n.seen(first)
    check("reading up to one message leaves newer ones new", [r["seen"] for r in n.rows()] == [False, False, True], n.rows())
    again = N.News(lambda: f)
    check("a restart keeps the list and what was read", again.rows() == n.rows())

    room, stat = [20.0], {}
    w = N.Watch(n, lambda: room[0], 1.0, lambda: stat)
    w.look()
    check("enough room: no message", "disk" not in codes())
    room[0] = 7.0
    w.look()
    n.drop([r["id"] for r in n.rows() if r["code"] == "disk"])
    room[0] = 6.5
    w.look()
    check("removed by hand: the same state does not come back", "disk" not in codes())
    room[0] = 1.2
    w.look()
    check("getting worse is told", n.rows()[0]["code"] == "disk" and n.rows()[0]["kind"] == "bad")
    room[0] = 30.0
    w.look()
    check("room again: the message goes by itself", "disk" not in codes())

    stat["error"] = "KeyError: 1"
    w.look()
    check("a hiccup in the background is no news", "background" not in codes())
    w.trouble_since -= 100
    w.look()
    check("lasting trouble is", codes()[0] == "background")
    stat.clear()
    w.look()
    check("and it goes when the work recovers", "background" not in codes())

    stat["fill"] = {"project": "B", "placed": 2, "unsure": 0, "duplicate": 0, "doubles": 0, "reading": 0, "missing": [], "stamp": "x"}
    w.look()
    n.drop([n.rows()[0]["id"]])
    w.look()
    check("a round of filling gaps is told once", "fill.done" not in codes())
    rev = n.rev
    w.look()
    check("nothing new: nothing is sent", n.rev == rev)

    f.write_text("{broken")
    check("a damaged file starts empty", N.News(lambda: f).rows() == [])
    for i in range(80):
        n.scan(f"book{i}", 1, 1, None)
    check("the list stays short", len(n.rows()) == N.KEEP)

print("Result:", f"{fails} failures" if fails else "all ok")
sys.exit(1 if fails else 0)
