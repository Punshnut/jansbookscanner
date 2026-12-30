"""An automatic check (after a scan, after a gap was filled) waits until the camera has been still for a while; one asked for by hand does not."""
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ["JBS_HOME"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.app import server as S  # noqa: E402
from bookscan.core import governor as GV  # noqa: E402

auto, hand = {"params": {"auto": True}}, {"params": {}}
state = {"scan": True}
GV.watch_scan(lambda: state["scan"])
checks = [("while scanning an automatic job is not ready", not S.Jobs._ready(auto)), ("a job asked for by hand always is", S.Jobs._ready(hand))]
state["scan"] = False
GV._last_scan[0] = time.time() - 5
checks.append(("5 s after the scan it still waits", not S.Jobs._ready(auto)))
GV._last_scan[0] = time.time() - S.Jobs.AUTO_QUIET_S - 1
checks.append(("after a quiet moment it goes", S.Jobs._ready(auto)))
S.BG.user_paused = True
checks.append(("not while the work in the background is switched off", not S.Jobs._ready(auto) and S.Jobs._ready(hand)))
S.BG.user_paused = False

# a real check gives way to a scan that begins, and comes back by itself; one asked for by hand goes on
from bookscan.capture import survey as SURVEY  # noqa: E402
from bookscan.core import progress as PG  # noqa: E402
from bookscan.core.project import Project  # noqa: E402

Project.create("Away").db.close()
runs = []


def long_work(p):
    runs.append(time.time())
    for _ in range(100 if len(runs) == 1 else 4):
        PG.checkpoint()
        time.sleep(0.05)


SURVEY.run, S.pipeline.run = long_work, lambda *a, **k: (_ for _ in ()).throw(RuntimeError("the end of the test"))


def until(cond, s=8):
    end = time.time() + s
    while time.time() < end and not cond():
        time.sleep(0.05)
    return cond()


GV._last_scan[0], S.Jobs.AUTO_QUIET_S = 0.0, 1
job = S.JOBS.create("Away", "check", {"auto": True})
checks.append(("it runs while no scan does", until(lambda: job["state"] == "running" and runs)))
state["scan"] = True
checks.append(("a scan begins: it steps back within a moment", until(lambda: job["state"] == "queued", 1.5) and not S.JOBS.run_lock.locked()))
time.sleep(1.2)
kept = job["worked"]
checks.append(("only the time at work counts, not the place in the line", 0 < kept < time.time() - job["started"] - 1 and S.JOBS._worked(job) == kept))
checks.append(("and stays away as long as the scan runs", job["state"] == "queued" and len(runs) == 1))
state["scan"] = False
checks.append(("afterwards it goes on by itself", until(lambda: len(runs) == 2)))
checks.append(("a job that ended has an end time", until(lambda: job["ended"]) and job["state"] == "error"))
state["scan"], n = True, len(runs)
hand = S.JOBS.create("Away", "check", {})
checks.append(("one asked for by hand runs next to the scan", until(lambda: len(runs) > n)))
# what was left when jbs closed: automatic work comes back by itself and waits, asked-for work is offered
import json  # noqa: E402
S.JOBS._queue_file().parent.mkdir(parents=True, exist_ok=True)
later = S.Jobs()
S.JOBS._queue_file().write_text(json.dumps([{"project": "Away", "kind": "check", "params": {"auto": True}, "ts": 1}] * 2 + [{"project": "Away", "kind": "export", "params": {}, "ts": 2}]))
later.load()
quiet, S.Jobs.AUTO_QUIET_S = S.Jobs.AUTO_QUIET_S, 300
state["scan"] = False
later.take_up()
kinds = sorted((j["kind"], j["state"]) for j in later.items.values())
checks.append(("after a restart the automatic check waits, once, and only the export is offered again", kinds == [("check", "queued"), ("export", "interrupted")]))
wait = next(j for j in later.items.values() if j["kind"] == "check")
checks.append(("a waiting check says when it starts", until(lambda: wait.get("starts_at"), 4) and wait["waits_for"] == "quiet" and 200 < wait["starts_at"] - time.time() <= 301))
S.EXPORT_SEEN, real = [], (S.export, S.check_book)
S.export, S.check_book = (lambda p, **k: S.EXPORT_SEEN.append("export") or {}), (lambda p, *a, **k: S.EXPORT_SEEN.append("check") or {})
made = later.create("Away", "export", {})
checks.append(("an export takes the waiting check along, as one task", made["params"].get("check") is True and wait["id"] not in later.items))
checks.append(("and the check comes first in it", until(lambda: made["ended"]) and S.EXPORT_SEEN[:2] == ["check", "export"]))
moved = later.create("Away", "check", {"auto": True})
later.move(moved["id"], "first")
checks.append(("brought forward by hand, a check starts at once", until(lambda: moved["state"] in ("running", "done"), 3)))
until(lambda: moved["ended"])
# the files after the check: only when wished for, and only when nothing is missing
open_now, was, S.Jobs.AUTO_QUIET_S = [], S.TODO.of_project, 0
S.TODO.of_project = lambda p: open_now
files = lambda: [j for j in later.items.values() if j["kind"] == "export" and (j["params"] or {}).get("auto")]      # noqa: E731


def checked():
    j = later.create("Away", "check", {"auto": True})
    return until(lambda: j["ended"]) and j["state"] == "done"


checks.append(("a check makes no files by itself", checked() and not files()))
book = Project.open("Away")
book.set_setting("auto_export_after_scan", True)
book.db.close()
open_now = [{"kind": "missing"}]
checks.append(("nor with the setting while pages are missing", checked() and not files()))
open_now = [{"kind": "quality"}]
checks.append(("once nothing is missing the files follow", checked() and len(files()) == 1))
S.TODO.of_project = was
S.export, S.check_book = real
for j in later.items.values():
    j["cancel"] = True
S.Jobs.AUTO_QUIET_S = quiet

# a cancelled job must not take the work in the background with it (its stop once stayed in force: nothing was read or straightened any more)
until(lambda: hand["ended"])
state["scan"], n = False, len(runs)
runs.clear()
gone = S.JOBS.create("Away", "check", {})
until(lambda: runs)
gone["cancel"] = True
checks.append(("a cancelled job ends", until(lambda: gone["ended"]) and gone["state"] == "cancelled"))
checks.append(("its stop is not left standing", not PG.stopped() and not PG.paused()))
ticks = []


def tick():
    ticks.append(1)
    if len(ticks) == 1:
        raise PG.Cancelled()
    if len(ticks) == 3:
        raise SystemExit                       # the thread dies, whatever the reason
    return True


S.BG._tick = tick
S.BG.start()
checks.append(("a stop that comes from elsewhere ends one round only", until(lambda: len(ticks) >= 3)))
until(lambda: not S.BG.busy)
S.BG.status()
checks.append(("a worker thread that died is started again", until(lambda: len(ticks) >= 5) and S.BG.busy))
S.BG.stop()
bad = 0
for name, ok in checks:
    print("OK  " if ok else "FAIL", name)
    bad += not ok
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
