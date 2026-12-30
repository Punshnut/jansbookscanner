"""The first soft pictures of a session are the autofocus: waited for once, kept after that, never blamed on the person. Thumbnails of a new shot come from one reading."""
import os
import sys
import tempfile
from pathlib import Path

TMP = tempfile.TemporaryDirectory()
os.environ["JBS_HOME"] = str(Path(TMP.name) / "home")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from bookscan.app import server  # noqa: E402
from bookscan.capture import engine as E  # noqa: E402
from bookscan.core.project import Project  # noqa: E402

bad = 0


def check(name, ok, info=""):
    global bad
    bad += not ok
    print("OK  " if ok else "FAIL", name, "" if ok else info)


p = Project.create("Focus")
e = E.ScanEngine(E.CameraHub(), p, mode="auto")
soft, part = {"width": 3.1, "soft": True, "partial": False, "where": "all"}, {"width": 2.3, "soft": True, "partial": True, "where": "left"}
check("soft at the start: the camera is waited for", e._still_focusing(soft))
check("a page that lies too steep is not", not e._still_focusing(part))
e._focus_until -= E.FOCUS_PATIENCE + 1
check("a camera that is never sharper is not waited for again", not e._still_focusing(soft) and not e._still_focusing(soft))
e2 = E.ScanEngine(E.CameraHub(), p, mode="auto")
e2._widths = [2.3]
check("soft after a sharp picture: moved, tried once more as before", not e2._still_focusing(soft))
pic = np.full((3456, 4608, 3), 40, np.uint8)
pic[300:3100, 300:4300] = 235
for y in range(500, 2900, 60):
    pic[y:y + 14, 500:2100] = pic[y:y + 14, 2500:4100] = 30
(p.root / "raw").mkdir(exist_ok=True)
cv2.imwrite(str(p.root / "raw" / "one.jpg"), pic)
p.db.execute("INSERT INTO captures(id, file, ts, status) VALUES (1, 'raw/one.jpg', 1, 'ok')")
reads, real = [], cv2.imread
server.cv2.imread = lambda *a: (reads.append(a), real(*a))[1]
small, large = server.side_thumb(p, 1, "L", 360), server.side_thumb(p, 1, "R", 1200)
server.cv2.imread = real
check("left and right, small and large, from one reading", len(reads) == 1 and cv2.imdecode(np.frombuffer(large, np.uint8), 1).shape[1] == 600, len(reads))
check("the halves have their size", cv2.imdecode(np.frombuffer(small, np.uint8), 1).shape[1] == 180)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
