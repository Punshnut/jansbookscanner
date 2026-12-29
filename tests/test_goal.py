"""A part of a book as the goal, and the day it goes back: what lies outside is not missing, what lies inside is."""
import os
import tempfile
from pathlib import Path

os.environ["JBS_HOME"] = tempfile.mkdtemp()

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from bookscan.core import goal  # noqa: E402
from bookscan.core.config import validate_setting  # noqa: E402
from bookscan.core.project import Project  # noqa: E402
from bookscan.output import todos  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


def refused(key, value):
    try:
        validate_setting(key, value)
    except ValueError:
        return True
    return False


check("ranges are read", goal.parse("1-180; 200") == [(1, 180), (200, 200)] and goal.parse("") == [])
check("nonsense is refused", refused("scan_range", "9-3") and refused("scan_range", "abc") and refused("return_by", "31.1.2027") and validate_setting("return_by", " 2027-01-31 ") == "2027-01-31"
      and validate_setting("return_by", "") == "")
check("numbers between two pages", goal.between([(1, 20)], 18, 25) == 2 and goal.between([(1, 20)], 20, 25) == 0 and goal.between([], 20, 25) == 4)

p = Project.create("Part", Path(os.environ["JBS_HOME"]), layout="double")
jpg = cv2.imencode(".jpg", np.full((40, 60, 3), 200, np.uint8))[1].tobytes()
for n in (10, 12, 16, 18, 22, 24):                                  # 14-15 and 20-21 are not there
    for pid, k in zip(p.add_capture(jpg, None, "auto", "double", {})[1], (n, n + 1)):
        p.db.execute("UPDATE pages SET label=?, label_conf=0.9 WHERE id=?", (str(k), pid))
p.set_setting("expected_pages", 300)
line = lambda key: next(i for i in todos.handover(p) if i["key"] == key)  # noqa: E731
check("the whole book: both gaps, the end is far", line("complete")["numbers"] == [14, 15, 20, 21] and not line("end")["ok"] and line("front_cover")["must"])
p.set_setting("scan_range", "10-19")
check("a part: only the gap inside counts, the end is there, covers can wait", line("complete")["numbers"] == [14, 15] and line("end")["ok"] and not line("front_cover")["must"], todos.handover(p))
p.set_setting("scan_range", "10-40")
check("the end of the part is the end", line("end")["last"] == 25 and line("end")["of"] == 40 and not line("end")["ok"], line("end"))
check("the size of the goal", goal.length(p) == 31 and p.summary()["scan_range"] == "10-40")
q = Project.create("Next", Path(os.environ["JBS_HOME"]), layout="double")
p.set_setting("return_by", "2027-01-31")
q.copy_setup_from(p)
check("the next book does not inherit it", not q.setting("return_by") and not q.setting("scan_range"))
print("Result:", "all ok" if ok else "FAILED")
raise SystemExit(not ok)
