"""FLIGHT (temporary): the flight recorder writes notes and refused pictures and can be switched off."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

tmp = Path(tempfile.mkdtemp())
os.environ["JBS_HOME"] = str(tmp)
os.environ.pop("JBS_FLIGHT", None)
import numpy as np                    # noqa: E402

from bookscan.core import flight      # noqa: E402
from bookscan.core.log import swallowed  # noqa: E402

try:
    flight.start()
    flight.note("probe", n=1)
    flight.frame(np.zeros((900, 1600, 3), np.uint8), "a test")
    try:
        raise KeyError("swallowed on purpose")
    except KeyError:
        swallowed("test")
    from types import SimpleNamespace as NS
    from bookscan.core.termlog import RING
    RING.add("\x1b[31ma warning\x1b[0m\n")
    page = NS(key="s000001_L")
    flight.pages(NS(name="B"), [page], {page.key: NS(page=(0, 0, 1000, 2000), words=[("one", 90, 100, 200, 300, 240), ("two", 80, 500, 1000, 900, 1100)])}, [("7", 1)])
    subprocess.run([sys.executable, "-c", "from bookscan.core import flight, log\nflight.worker()\ntry: raise KeyError('lost in a worker')\nexcept KeyError: log.swallowed('w')"],
                   timeout=60, check=True)              # what a worker process does at its start
    d = tmp / "_flight"
    rows = [json.loads(x) for f in d.glob("*.jsonl") for x in f.read_text().splitlines()]
    ok = [r["kind"] for r in rows] == ["start", "probe", "frame", "export_pages"] and rows[3]["pages"] == [["s000001_L", "7", 2, 85, [100, 100, 900, 550]]] and len(list((d / "frames").glob("*.jpg"))) == 1 \
        and "swallowed on purpose" in (d / "debug.log").read_text() \
        and (d / "terminal.log").read_text() == "a warning\n" and "lost in a worker" in (d / "workers.log").read_text()
    print("OK  " if ok else "FAIL", "notes, frame and debug log are written", "" if ok else rows)
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("Result:", "all ok" if ok else "failed")
raise SystemExit(not ok)
