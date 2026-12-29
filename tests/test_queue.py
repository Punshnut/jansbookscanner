"""The remembered queue: what was waiting or running when jbs ended comes back as "interrupted" and runs again on request, in order."""
import json
import os
import sys
import tempfile
import time

os.environ["JBS_HOME"] = tempfile.mkdtemp()

from bookscan.app import server as S  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


f = S.SCANS_ROOT / "queue.json"
J = S.Jobs()
now = time.time()
for i, (kind, state, extra) in enumerate([("export", "running", {}), ("check", "queued", {}), ("export", "done", {}), ("move", "queued", {}),
                                          ("process", "cancelled", {}), ("process", "cancelled", {"closing": True})]):
    J.items[f"j{i}"] = {"id": f"j{i}", "project": f"B{i}", "kind": kind, "params": {"only": ["text"]} if i == 0 else {}, "state": state, "stage": state,
                        "done": 0, "total": 0, "started": now + i, "ended": None, "result": None, "error": None, **extra}
J._persist()
saved = json.loads(f.read_text())
check("kept: running, waiting and the one stopped by closing", [r["project"] for r in saved] == ["B0", "B1", "B5"], saved)
check("not kept: done, a move, one the user cancelled", all(r["kind"] != "move" for r in saved))

J2 = S.Jobs()
J2.load()
left = sorted(J2.items.values(), key=lambda j: j["started"])
check("they come back as interrupted and do not run", [j["state"] for j in left] == ["interrupted"] * 3, [j["state"] for j in left])
check("with their parameters", left[0]["params"] == {"only": ["text"]})
J2.dismiss([left[2]["id"]])
check("one can be forgotten", len([j for j in J2.items.values() if j["state"] == "interrupted"]) == 2 and len(json.loads(f.read_text())) == 2)
started = J2.resume()
check("the rest starts again, in the first order", [j["project"] for j in started] == ["B0", "B1"], [j["project"] for j in started])
time.sleep(2)
check("nothing interrupted is left", not [j for j in J2.items.values() if j["state"] == "interrupted"])
J2.dismiss()
check("an empty queue leaves no file", not f.exists())

# the line: waiting jobs can be moved, and they run in that order
J3 = S.Jobs()
ran = []
J3.run_lock.acquire()                                       # nothing starts while the line is set up
a, b, c = (J3.create(n, "check", {}) for n in ("Pa", "Pb", "Pc"))
check("they wait in the order they came", [j["project"] for j in sorted(J3.items.values(), key=lambda j: j["order"])] == ["Pa", "Pb", "Pc"])
J3.move(c["id"], "first")
check("one moves to the front", [j["project"] for j in sorted(J3.items.values(), key=lambda j: (j["order"], j["id"]))] == ["Pc", "Pa", "Pb"])
J3.move(c["id"], "down")
check("and one step down", [j["project"] for j in sorted(J3.items.values(), key=lambda j: (j["order"], j["id"]))] == ["Pa", "Pc", "Pb"])
try:
    J3.move("nope", "up")
    check("an unknown job cannot move", False)
except ValueError:
    check("an unknown job cannot move", True)
J3.run_lock.release()
time.sleep(3)
check("they have all been taken in turn", all(j["state"] in ("error", "done", "cancelled") for j in J3.items.values()), [j["state"] for j in J3.items.values()])

# every waiting job gets an estimate of its own, so that the queue can add them up
J4 = S.Jobs()
J4.run_lock.acquire()
est_job = {"id": "jx", "project": "NoSuchBook", "kind": "export", "params": {}, "state": "queued"}
S.Jobs._estimate(est_job)
check("an estimate that cannot be made is None, not an error", est_job["est_s"] is None, est_job)
J4.run_lock.release()

# what is left from last time and part of a new job is not offered beside it
J5 = S.Jobs()
J5.run_lock.acquire()
for n, (book, kind, params) in enumerate([("Qa", "process", {}), ("Qa", "check", {}), ("Qb", "process", {}), ("Qa", "export", {}), ("Qc", "export", {"only": ["text"]})]):
    J5.items[f"o{n}"] = {"id": f"o{n}", "project": book, "kind": kind, "params": params, "state": "interrupted", "stage": "interrupted", "started": now, "ended": None, "order": n}
open_ = lambda: sorted((j["project"], j["kind"]) for j in J5.items.values() if j["state"] == "interrupted")  # noqa: E731
J5.create("Qa", "export", {"only": ["text"]})
check("an export of the text takes the straightening and the check with it, not the full export", open_() == [("Qa", "export"), ("Qb", "process"), ("Qc", "export")], open_())
J5.create("Qb", "check", {"auto": True})
check("work nobody asked for replaces nothing", ("Qb", "process") in open_())
J5.create("Qc", "export", {})
check("a full export takes one of the text only", open_() == [("Qa", "export"), ("Qb", "process")], open_())
J5.run_lock.release()
# between two tasks the queue takes a breath, also for the one that already stands at the door
J9 = S.Jobs()
J9.run_lock.acquire()
w = J9.create("Pr", "check", {})
time.sleep(0.5)
J9.rest_until = time.time() + 1.5
J9.run_lock.release()
time.sleep(0.8)
check("the next task waits while the finished one still stands there", w["state"] == "queued", w["state"])
for _ in range(40):
    if w["state"] != "queued":
        break
    time.sleep(0.1)
check("and starts by itself afterwards", w["state"] != "queued", w["state"])

print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
