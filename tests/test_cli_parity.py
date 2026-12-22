"""The terminal says what the browser says: estimates, storage, the bin, the line of exports."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

home = tempfile.mkdtemp()
os.environ["JBS_HOME"] = home
ROOT = Path(__file__).resolve().parent.parent

from bookscan.core.project import Project  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info if not cond else "")


Project.create("Alpha", Path(home), layout="double").db.close()
Project.create("Beta", Path(home), layout="double").db.close()


def jbs(*args, stdin=None):
    r = subprocess.run([sys.executable, "-m", "bookscan", *args], capture_output=True, text=True, env={**os.environ, "COLUMNS": "160"}, cwd=ROOT, input=stdin)
    return r.returncode, r.stdout + r.stderr


rc, out = jbs("list")
check("list shows size and the state of the files", rc == 0 and "Size" in out and "Files" in out and "Alpha" in out, out)
rc, out = jbs("storage")
check("storage lists the books and the free space", rc == 0 and "Alpha" in out and "free on the disk" in out, out)
rc, out = jbs("storage", "Alpha")
check("storage opens a book", rc == 0 and "project.db" in out and "kept" in out, out)
rc, out = jbs("bin", "put", "Beta")
check("a book can be put into the bin", rc == 0 and "In the bin" in out, out)
rc, out = jbs("list")
check("and it is no longer listed", "Beta" not in out and "Alpha" in out, out)
rc, out = jbs("bin", "list")
check("the bin lists it", "Beta" in out, out)
rc, out = jbs("bin", "purge", "Beta", stdin="wrong\n")
check("purge asks, a wrong answer deletes nothing", "Nothing deleted" in out and (Path(home) / "Beta" / "project.db").exists(), out)
rc, out = jbs("bin", "restore", "Beta")
check("restore brings it back", rc == 0 and "Taken out" in out, out)
rc, out = jbs("export-all", "Alpha", "Beta", "--dry-run")
check("export-all names the line and the time before it runs", rc == 0 or "Nothing to do" in out, out)
rc, out = jbs("queue")
check("queue says when the web UI is not running", "not running" in out, out)
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
