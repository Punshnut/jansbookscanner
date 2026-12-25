"""The record of a job: written while it runs, read back, replaced by the next one."""
import tempfile
import time
from pathlib import Path

from bookscan.core import timeline as T

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("OK   " if cond else "FAIL ") + name, "" if cond else info)


root = Path(tempfile.mkdtemp())
job = {"kind": "export", "project": "X", "stage": "Dewarping pages", "done": 0, "total": 4, "overall": 5, "left_s": 100}
tl = T.Timeline(root, job, {"units": {"a": 1}})
for i, st in enumerate(["Dewarping pages", "Dewarping pages", "OCR", "Dewarping pages", "OCR"]):
    job.update(stage=st, done=i, overall=20 * (i + 1) - 1, left_s=max(0, 3 - i))
    tl.report(st, i, 5)
    time.sleep(0.3)
job["state"] = "done"
tl.stop("done")
rows = T.read(root)
check("start, rows and end", rows[0]["ev"] == "start" and rows[-1]["ev"] == "end" and any(r["ev"] == "s" for r in rows))
res = T.analyse(rows)
check("stages in order, a revisit is no new stage", [s["stage"] for s in res["stages"]] == ["Dewarping pages", "OCR"], res["stages"])
check("clock errors are listed", res["errors"] and "off_s" in res["errors"][0])
tl2 = T.Timeline(root, dict(job), {})
tl2.stop("cancelled")
check("the next job replaces the record", T.read(root)[-1]["state"] == "cancelled" and len(T.read(root)) < len(rows))
check("nothing to read gives nothing", T.read(Path(tempfile.mkdtemp())) == [] and T.analyse([]) == {})
raise SystemExit(0 if ok else 1)
