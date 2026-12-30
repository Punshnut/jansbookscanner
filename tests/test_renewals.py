"""Files renew themselves after editing: only when wished for, only after a quiet while, once for each state of the book, never next to a scan."""
import os
import tempfile
import time

os.environ.setdefault("JBS_HOME", tempfile.mkdtemp())
from bookscan.app import server as S  # noqa: E402
from bookscan.core import finished as FIN  # noqa: E402
from bookscan.core.project import Project  # noqa: E402
from bookscan.output import stale  # noqa: E402

bad, made, scan = 0, [], [False]


def check(name, ok, info=""):
    global bad
    print("OK  " if ok else "FAIL", name, "" if ok else info)
    bad += not ok


p = Project.create("Renew")
cid = p.db.execute("INSERT INTO captures(file, ts, layout, status) VALUES ('raw/s000001.jpg', 0, 'single', 'ok')").lastrowid
p.db.execute("INSERT INTO pages(capture_id, part, sort_key, status) VALUES (?, 'F', 1, 'ok')", (cid,))
p.set_setting("auto_renew_files", False)
FIN.folder(p.root).mkdir(parents=True, exist_ok=True)
(FIN.folder(p.root) / "Renew_bw.pdf").write_bytes(b"%PDF-1.4")
(p.root / "cache").mkdir(exist_ok=True)
stale.record(p, read=False)
p.set_setting("ocr", False)
stale.record(p, read=False)
S.JOBS.create = lambda name, kind, params: made.append((name, kind, params))
S.GV.scanning = lambda: scan[0]
S.BG.name = "Renew"
r, now = S.Renewals(), time.time()


def turn(n):
    """An edit: the page turned to another angle."""
    page = p.pages()[0]
    p.update_page(page.id, overrides={"tilt": n})


turn(1)
r.look(now), r.look(now + 900)
check("nothing without the setting", not made, made)
p.set_setting("auto_renew_files", True)
r.look(now + 1000), r.look(now + 1200)
check("not yet after a short while", not made, made)
turn(2)
r.look(now + 1310), r.look(now + 1500)
check("another edit starts the time again", not made, made)
scan[0] = True
r.look(now + 1700)
check("never while scanning", not made, made)
scan[0] = False
r.look(now + 1700), r.look(now + 1800), r.look(now + 9000)
check("then once, and only the files that are out of date", made == [("Renew", "export", {"auto": True, "only": ["pdf"]})], made)
turn(3)
r.look(now + 9100), r.look(now + 9500)
check("a new edit, a new run", len(made) == 2, made)
stale.record(p, read=False)
r.look(now + 9600), r.look(now + 20000)
check("up to date: rest", len(made) == 2, made)
raise SystemExit(bad)
