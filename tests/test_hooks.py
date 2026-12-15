"""After-export hooks: --then command, hooks folder, environment, failures reported."""
import json
import os
import shutil
import stat
import tempfile
from pathlib import Path

tmp = Path(tempfile.mkdtemp())
os.environ["JBS_HOME"] = str(tmp / "Scans")
from bookscan.core import hooks            # noqa: E402
from bookscan.core.project import Project  # noqa: E402

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


try:
    p = Project.create("hk", base=tmp / "Scans", layout="single")
    pdf = p.root / "pdf" / "hk_gray.pdf"
    pdf.parent.mkdir(exist_ok=True); pdf.write_bytes(b"%PDF")
    out = {"gray": pdf, "epub": p.root / "pdf" / "hk.epub"}
    res = hooks.run_after_export(p, out, 'echo "$JBS_PROJECT $JBS_PDF" > seen.txt; echo ok-done')
    seen = (p.root / "seen.txt").read_text().split()
    check("--then runs with the facts in the environment", seen[0] == "hk" and seen[1].endswith("hk_gray.pdf") and "done - ok-done" in res[0], (seen, res))
    check("outputs come as JSON", json.loads(hooks.env_for(p, out)["JBS_OUTPUTS"])["gray"].endswith("hk_gray.pdf"))
    hooks.folder().mkdir(parents=True)
    h = hooks.folder() / "after_export_copy.sh"
    h.write_text('#!/bin/sh\necho "$JBS_PROJECT" > hook.txt\n'); h.chmod(h.stat().st_mode | stat.S_IXUSR)
    (hooks.folder() / "after_export_notrun.sh").write_text("#!/bin/sh\ntouch nope.txt\n")      # not executable: ignored
    res = hooks.run_after_export(p, out)
    check("hook file runs, a file that is not executable does not", (p.root / "hook.txt").read_text().strip() == "hk" and not (p.root / "nope.txt").exists() and len(res) == 1, res)
    res = hooks.run_after_export(p, out, "exit 3")
    check("failure is reported, the other hook still runs", "failed (3)" in res[0] and len(res) == 2, res)
    p.db.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
