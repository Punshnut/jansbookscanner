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
bad = 0
for name, ok in checks:
    print("OK  " if ok else "FAIL", name)
    bad += not ok
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
