"""Provenance seal: written from the export files and raw pictures, verified, and tamper evidence."""
import json
import shutil
import tempfile
from pathlib import Path

import cv2
import numpy as np

from bookscan.core.project import Project
from bookscan.output import provenance as PV

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


tmp = Path(tempfile.mkdtemp())
try:
    p = Project.create("pv", base=tmp, layout="single")
    p.set_meta("title", "Geheim"); p.set_meta("author", "Nobody")
    sid = p.start_session("manual", "single")
    for i in range(2):
        p.add_capture(cv2.imencode(".jpg", np.full((40, 40, 3), 100 + i, np.uint8))[1].tobytes(), sid, "manual", "single", {})
    try:
        PV.build(p); check("no export: refused", False)
    except RuntimeError:
        check("no export: refused", True)
    (p.root / "pdf").mkdir(exist_ok=True)
    (p.root / "pdf" / "pv_gray.pdf").write_bytes(b"%PDF-1.4 gray")
    (p.root / "pdf" / "pv.epub").write_bytes(b"PK")
    path = PV.build(p)
    m = json.loads(path.read_text())
    check("seal lists raw pictures and files with checksums", len(m["raw"]) == 2 and set(m["files"]) == {"pv_gray.pdf", "pv.epub"} and all(len(r["sha256"]) == 64 for r in m["raw"]), m)
    check("seal holds no title or author", "Geheim" not in path.read_text() and "Nobody" not in path.read_text())
    res = PV.verify(p)
    check("untouched copy verifies", [l for l, _ in res] == ["ok"], res)
    (p.root / "pdf" / "pv_gray.pdf").write_bytes(b"%PDF-1.4 changed")
    res = PV.verify(p)
    check("changed PDF is found", any(l == "error" and "pv_gray.pdf" in m for l, m in res), res)
    raw = sorted((p.root / "raw").rglob("s*.jpg"))[0]
    raw.write_bytes(raw.read_bytes() + b"x")
    check("changed raw picture is found", any(l == "error" and "Raw picture changed" in m for l, m in PV.verify(p)))
    try:
        PV.build(p, sign="nobody@example.org")
        check("signing without a usable key fails clearly or gpg is missing", False)
    except RuntimeError:
        check("signing without a usable key fails clearly or gpg is missing", True)
    p.db.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
