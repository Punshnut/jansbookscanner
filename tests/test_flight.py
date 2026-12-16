"""FLIGHT (temporary): the flight recorder writes notes and refused pictures and can be switched off."""
import json
import os
import shutil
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
    d = tmp / "_flight"
    rows = [json.loads(x) for f in d.glob("*.jsonl") for x in f.read_text().splitlines()]
    ok = [r["kind"] for r in rows] == ["start", "probe", "frame"] and len(list((d / "frames").glob("*.jpg"))) == 1 \
        and "swallowed on purpose" in (d / "debug.log").read_text()
    print("OK  " if ok else "FAIL", "notes, frame and debug log are written", "" if ok else rows)
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("Result:", "all ok" if ok else "failed")
raise SystemExit(not ok)
