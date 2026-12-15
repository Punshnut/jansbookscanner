"""Project integrity check (jbs fsck) and the diagnostic package (jbs report)."""
import json
import shutil
import tempfile
import zipfile
from pathlib import Path

import cv2
import numpy as np

from bookscan.core import fsck, report
from bookscan.core.project import Project

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


tmp = Path(tempfile.mkdtemp())
try:
    p = Project.create("fs", base=tmp, layout="single")
    p.set_meta("title", "Geheimes Buch"); p.set_meta("author", "Anna Autorin")
    sid = p.start_session("manual", "single")
    img = np.full((60, 80, 3), 200, np.uint8)
    for i in range(3):
        p.add_capture(cv2.imencode(".jpg", img)[1].tobytes(), sid, "manual", "single", {})
    check("fresh project is sound", fsck.check(p) == [], fsck.check(p))
    check("seal records every raw picture", fsck.seal(p) == 3 and (p.root / fsck.SEAL).is_file())
    check("sealed project is sound", fsck.check(p) == [])
    raw = sorted((p.root / "raw").rglob("s*.jpg"))
    raw[1].write_bytes(raw[1].read_bytes() + b"x")
    res = fsck.check(p)
    check("a changed raw picture is reported", any("changed since it was sealed" in m for _, m in res), res)
    raw[2].unlink()
    res = fsck.check(p)
    check("a missing raw picture is an error", any(l == "error" and "missing" in m for l, m in res), res)
    check("deep check runs", isinstance(fsck.check(p, deep=True), list))
    s = fsck.summary(p)
    check("summary counts errors", len(s["errors"]) >= 2 and s["sealed"])
    out = report.build(p, tmp)
    z = zipfile.ZipFile(out)
    info = json.loads(z.read("report.json"))
    text = z.read("report.json").decode() + z.read("README.txt").decode()
    check("report has version and counts", info["system"]["version"] and info["project"]["captures"])
    check("report holds no title or author", "Geheimes Buch" not in text and "Anna Autorin" not in text)
    check("report without project works", report.build(None, tmp).is_file())
    p.db.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
