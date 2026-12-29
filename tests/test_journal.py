"""The log every jbs keeps: jobs and errors go in, stages do not.  Run: python -m tests.test_journal"""
import os
import shutil
import tempfile
from pathlib import Path

tmp = Path(tempfile.mkdtemp())
os.environ["JBS_HOME"] = str(tmp)
from bookscan.core import journal, termlog      # noqa: E402

try:
    journal.write("early", "before the start nothing is written and nothing breaks")
    journal.start("1.0")
    termlog.say("job", "export", "Book", "started")
    termlog.say("info", "", "  a stage", "240")
    try:
        raise ValueError("no paper")
    except ValueError as e:
        journal.error("export Book", e)
    text = (tmp / "_log" / "jbs.log").read_text()
    lines = [x for x in text.splitlines() if x[:2] == "20"]
    ok = len(lines) == 3 and "jbs 1.0" in lines[0] and "Book started" in lines[1] and "ValueError: no paper" in text and "a stage" not in text
    print("OK  " if ok else "FAIL", "start, job and error with its traceback, no stages", "" if ok else text)
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("Result:", "all ok" if ok else "failed")
raise SystemExit(not ok)
