"""Backups with several states (core/backup.py): what is copied, what stays, a drive that comes and goes, going back."""
import json
import os
import shutil
import tempfile
import time
from pathlib import Path

home = Path(tempfile.mkdtemp()).resolve()
os.environ["JBS_HOME"] = str(home / "Scans")

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from bookscan.core import backup as B, places, prefs, trash  # noqa: E402
from bookscan.core.project import Project  # noqa: E402

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


def picture(p, sid, shade):
    p.add_capture(cv2.imencode(".jpg", np.full((20, 20, 3), shade, np.uint8))[1].tobytes() + os.urandom(8), sid, "manual", "single", {})


def refused(f, *a, **k):
    try:
        f(*a, **k)
    except ValueError as e:
        return str(e)
    return ""


def age(day, n=0):
    """Dates state `n` (0 = newest) back by `day` days."""
    f = B._lists(shelf)[n]
    s = json.loads(f.read_text())
    s["at"] -= day * 86400
    f.write_text(json.dumps(s))
    f.rename(f.with_name(time.strftime("%Y-%m-%d_%H%M%S", time.localtime(s["at"])) + ".json"))


try:
    stick = home / "stick"
    stick.mkdir()
    p = Project.create("Book", layout="single")
    root = p.root
    sid = p.start_session("manual", "single")
    for i in range(12):
        picture(p, sid, i)
    (root / "pdf" / "Book_bw.pdf").write_bytes(b"one")
    (root / "corrections.json").write_text("{}")
    (root / "cache" / "x.json").write_text("{}")
    check("without a folder nothing is made", "No folder" in refused(B.run, p))
    check("a backup inside a book is refused", "inside a book" in refused(B.check_folder, str(root / "raw")))
    prefs.change({"backup_dir": B.check_folder(str(stick)), "backup_keep": 3})
    r = B.run(p, by_hand=False)
    shelf = stick / "jbsbackup" / "Book"
    names = {f.relative_to(shelf / "files").as_posix().split(".")[0] for f in (shelf / "files").rglob("*") if f.is_file()}
    check("pictures, database, corrections and finished files are there, work files are not", r["new"] and {"project", "corrections", "pdf/Book_bw"} <= names and sum(n.startswith("raw/") for n in names) == 12 and not any("cache" in n or "x" == n for n in names), names)
    t = B.locate(str(stick))
    check("nothing due right after", not B.due(root, B.settings_of(root), t))
    r = B.run(p, by_hand=False)
    check("nothing changed: no new state, nothing copied", not r["new"] and r["states"] == 1 and r["copied_mb"] == 0, r)
    picture(p, sid, 90)
    B.GAP_S = 0
    check("a change is noticed", B.due(root, B.settings_of(root), t))
    r = B.run(p, by_hand=False)
    check("the same day renews the last state", r["new"] and r["states"] == 1 and B.states(shelf)[0]["raw"] == 13, r)
    for _ in range(4):
        for n in reversed(range(len(B._lists(shelf)))):      # the oldest first: no name is taken twice
            age(1, n)
        picture(p, sid, 91)
        (root / "pdf" / "Book_bw.pdf").write_bytes(os.urandom(9))
        r = B.run(p, by_hand=False)
    rows = B.states(shelf)
    check("another day makes another state, three stay", r["states"] == 3 and [s["raw"] for s in rows] == [17, 16, 15], rows)
    check("finished files only with the newest, and once on the drive", [s["finished"] for s in rows] == [True, False, False] and len(list((shelf / "files" / "pdf").glob("*"))) == 1)

    now = time.time()
    S = lambda *x: [{"at": now - d * 86400, "raw": n} for d, n in x]      # noqa: E731
    days = lambda st: [round((now - s["at"]) / 86400) for s in st]        # noqa: E731
    check("a time limit lets old states go, never the newest", days(B.staying(S((9, 5), (12, 5), (40, 5)), 5, 10, now)) == [9] and days(B.staying(S((50, 5), (60, 5)), 5, 10, now)) == [50])
    check("the last whole state outlives a loss", days(B.staying(S((0, 0), (1, 0), (2, 0), (3, 700), (4, 700)), 2, 0, now)) == [0, 1, 3])
    check("nothing from before a blacking out for good", days(B.staying(S((0, 5), (3, 5)), 5, 0, now, burned=now - 86400)) == [0])

    older = rows[2]["id"]
    new = B.restore(shelf, older)
    q = Project(new)
    check("a state comes back as a further book, whole", new.name.startswith("Book_") and q.capture_count() == 15 and len(list((new / "raw").rglob("*.jpg"))) == 15 and len(q.pages()) == 15 and p.capture_count() == 17, new)
    q.db.close()
    p.db.close()
    again = B.restore(shelf, older, back=True)
    q = Project(again)
    binned = trash.listing()
    check("or in the place of the present one, which lies in the bin", again == root and q.capture_count() == 15 and len(binned) == 1 and len(list((binned[0] / "raw").rglob("*.jpg"))) == 17, binned)

    bytes_ = next((shelf / "files" / "raw").rglob("s000001_*.jpg"))
    bytes_.write_bytes(b"x" * bytes_.stat().st_size)
    state = B.states(shelf)[0]["id"]
    n_books = len(places.projects())
    check("a damaged file is never brought back, nothing is left behind", "damaged" in refused(B.restore, shelf, state) and len(places.projects()) == n_books and not list(root.parent.glob(".restore-*")))
    v = B.verify(shelf)
    check("the check finds it", len(v["bad"]) == 1, v)
    B.run(q)
    check("and the next backup brings it anew", not B.verify(shelf)["bad"])

    before = [s["id"] for s in B.states(shelf)]
    stick.rename(home / "away")
    check("drive away: said, and no folder in its place", "not connected" in refused(B.run, q) and not stick.exists() and not B.due(root, B.settings_of(root), B.locate(str(stick))))
    ov = B.overview()
    check("what it held is still known", next(b for b in ov["books"] if b["name"] == "Book")["states"] == len(before) and not ov["places"][0]["ok"], ov["books"])
    (home / "away").rename(stick)
    check("back again: the same states", [s["id"] for s in B.states(shelf)] == before)

    real, n = B._put, [0]

    def pulled(*a):
        n[0] += 1
        if n[0] > 2:
            stick.rename(home / "away")
            raise OSError("gone")
        return real(*a)
    for i in range(5):
        picture(q, sid, i)
    B._put = pulled
    said = refused(B.run, q)
    B._put = real
    (home / "away").rename(stick)
    check("pulled out in the middle: the older states are whole", "not connected" in said and [s["id"] for s in B.states(shelf)] == before and not B.verify(shelf)["bad"], said)
    check("and the next one goes through", B.run(q)["new"] and B.states(shelf)[0]["raw"] == 20)

    f = B._lists(shelf)[0]
    s = json.loads(f.read_text())
    s["files"]["../../out"] = s["files"]["corrections.json"]
    f.write_text(json.dumps(s))
    check("a list that leads outside is refused", "Unsafe" in refused(B.restore, shelf, f.stem) and not (home / "out").exists())
    q.set_setting("backup_dir", "")
    check("one book can be without a backup", not B.due(root, B.settings_of(root), t) and "No folder" in refused(B.run, q))
    q.db.close()
finally:
    shutil.rmtree(home, ignore_errors=True)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
