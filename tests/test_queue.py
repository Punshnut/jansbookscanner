"""The remembered queue: what was waiting or running when jbs ended comes back as "interrupted" and runs again on request, in order."""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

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
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
