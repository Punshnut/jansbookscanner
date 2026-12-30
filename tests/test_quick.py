"""Looks into big folders are remembered until the folder changes, slow answers are shared, sizes survive a restart."""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

TMP = tempfile.TemporaryDirectory()
os.environ["JBS_HOME"] = str(Path(TMP.name) / "home")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bookscan.core import quick, storage  # noqa: E402

bad = 0


def check(name, ok, info=""):
    global bad
    bad += not ok
    print("OK  " if ok else "FAIL", name, "" if ok else info)


d, looks = Path(TMP.name) / "raw", []
d.mkdir()
(d / "a").write_text("x")


def make():
    looks.append(1)
    return sorted(os.listdir(d))


old = time.time() - 100
os.utime(d, (old, old))
check("looked at once", quick.look(d, "t", make) == ["a"] and quick.look(d, "t", make) == ["a"] and len(looks) == 1)
quick._known.clear()
check("still known after a restart", quick.look(d, "t", make) == ["a"] and len(looks) == 1)
(d / "b").write_text("y")
check("a new file is seen", quick.look(d, "t", make) == ["a", "b"])
(d / "c").write_text("z")
check("a folder that changed a moment ago is not remembered yet", quick.look(d, "t", make) == ["a", "b", "c"])
runs = []


def slow():
    runs.append(1)
    time.sleep(0.3)
    return len(runs)


once, got = quick.Shared(slow), []
ts = [threading.Thread(target=lambda: got.append(once())) for _ in range(3)]
[t.start() for t in ts]
[t.join() for t in ts]
check("three ask at once, worked out once", got == [1, 1, 1] and once() == 2, got)
storage.START_CALM = 0
check("a size that is not known yet does not hold anybody up", storage.total_soon(d) is None)
for _ in range(50):
    if storage.total_soon(d) is not None:
        break
    time.sleep(0.05)
size = storage.total_soon(d)
storage._TOTALS.clear()
check("the size is there at once after a restart", size is not None and storage.total_soon(d) == size, size)
(d / "big").write_bytes(b"0" * 3_000_000)
storage.forget(d)
check("after a change the old size stands until the new one is measured, and a direct question measures", storage.total_mb(d) > 2.5, storage.total_mb(d))
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
