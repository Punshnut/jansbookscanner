"""An empty page that shows only rests of the mat along its top edge is blank (not 'text'), and its rests become paper; a real page is left alone."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import cv2  # noqa: E402
import numpy as np  # noqa: E402

from bookscan.imaging import layout as L  # noqa: E402
from bookscan.imaging import render as R  # noqa: E402

img = np.full((2000, 1400, 3), 240, np.uint8)
for x in range(60, 1300, 28):                                   # ruler ticks and numbers along the top edge
    cv2.line(img, (x, 60), (x, 100 if x % 140 else 130), (40, 40, 40), 3)
cv2.line(img, (60, 100), (1300, 110), (40, 40, 40), 4)
for x in range(100, 1300, 140):
    cv2.putText(img, str(x // 140), (x, 160), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (40, 40, 40), 3)
m = L.measure_page(img)
checks = [("only a strip at the top: blank", m["ptype"] == "blank" and m.get("edge_only")),
          ("its rests become paper", int(R.clear_empty_page(img).min()) > 200)]
page = np.full((2000, 1400, 3), 240, np.uint8)
for y in range(300, 1700, 40):
    cv2.putText(page, "Dies ist eine Zeile mit Text im Satzspiegel", (150, y), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (30, 30, 30), 2)
checks.append(("a page of text stays text", L.measure_page(page)["ptype"] == "text"))
# show-through: faint thin strokes go back to paper; real print, its soft edges and a shaded field stay
f = np.full((1000, 1000, 3), 252, np.uint8)
cv2.putText(f, "Real print", (100, 200), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (20, 20, 20), 4)
ghost = np.zeros((1000, 1000), np.uint8)
cv2.putText(ghost, "Ghost of the verso", (100, 500), cv2.FONT_HERSHEY_SIMPLEX, 2.0, 255, 4)
f[cv2.GaussianBlur(ghost, (0, 0), 2) > 60] = 238
f[700:900, 100:500] = 236
f = f.astype(np.float32)                                    # a shaded table field
o = R.suppress_showthrough(f)
checks += [("the ghost text goes", float(o[440:520, 100:900].mean()) > 250.0),
           ("real print is untouched", float(np.abs(o[150:220, 100:500] - f[150:220, 100:500]).max()) < 1.0),
           ("a shaded field stays", float(o[750:850, 150:450].mean()) < 240.0)]
bad = 0
for n, ok in checks:
    print("OK  " if ok else "FAIL", n)
    bad += not ok
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
