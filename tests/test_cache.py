"""Which changes make which work again: straightening only when its own inputs change, measuring by itself."""
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bookscan.core.project import Project  # noqa: E402
from bookscan.imaging import pipeline as P  # noqa: E402

bad = 0


def check(name, ok):
    global bad
    bad += not ok
    print("OK  " if ok else "FAIL", name)


with tempfile.TemporaryDirectory() as tmp:
    p = Project.create("Cache", Path(tmp))
    home = p.root / "cache" / "processed"
    (home / "prior").mkdir(parents=True)
    page = np.full((900, 700, 3), 235, np.uint8)
    cv2.imwrite(str(home / "prior" / "s000001_L_flat.jpg"), page)
    cv2.imwrite(str(home / "s000001_L_flat.jpg"), np.zeros_like(page))       # overwritten by a first pass since
    feats = [{"key": "s000001_L", "ok": True, "flat": str(home / "prior" / "s000001_L_flat.jpg"), "measure": {"ptype": "text", "extra": 1}}]
    P.write_geometry(p, 1, "h", feats, "_prior")
    got = P._publish(p, P.read_geometry(p, 1, "h", "_prior"))
    check("the second pass puts its picture back in the usual place", cv2.imread(got[0]["flat"]).mean() > 200 and got[0]["flat"].endswith("processed/s000001_L_flat.jpg"))
    old = P.MEASURE_VERSION
    P.MEASURE_VERSION = "changed"
    again = P.read_geometry(p, 1, "h", "_prior")
    P.MEASURE_VERSION = old
    check("a changed measuring keeps the straightened page", again is not None and again[0]["measure"]["extra"] == 1 and "text_box" in again[0]["measure"])
    check("other inputs do not", P.read_geometry(p, 1, "other", "_prior") is None)
    p.db.close()
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
