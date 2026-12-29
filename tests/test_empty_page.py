"""An empty page that shows only rests of the mat along its top edge is blank (not 'text'), and its rests become paper; a real page is left alone."""
import sys
import tempfile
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
pale = np.full((300, 1000), 252, np.uint8)                   # a line that came out pale and soft: every stroke of it stays
cv2.putText(pale, "Pale - print", (100, 180), cv2.FONT_HERSHEY_SIMPLEX, 2.0, 105, 3)
pale = cv2.cvtColor(cv2.GaussianBlur(pale, (0, 0), 1.6), cv2.COLOR_GRAY2BGR).astype(np.float32)
pale[:, 100:] = 252 - (252 - pale[:, 100:]) * np.linspace(1.0, 0.45, 900)[None, :, None]
cut = pale.copy()
cut[:, 960:962] = 175                                       # the cut of the sheet beside the print, pale as well
checks.append(("a pale line beside the print goes", float(R.suppress_showthrough(cut)[50:250, 960:962].min()) > 235.0))
checks.append(("pale print is not perforated", float(np.abs(R.suppress_showthrough(pale) - pale).max()) < 8.0))
checks += [("the ghost text goes", float(o[440:520, 100:900].mean()) > 250.0),
           ("real print is untouched", float(np.abs(o[150:220, 100:500] - f[150:220, 100:500]).max()) < 1.0),
           ("a shaded field stays", float(o[750:850, 150:450].mean()) < 240.0)]
# what was blacked out stays black: on a cover the cleaning takes a dark field at the side for a clamp and paints it over
with tempfile.TemporaryDirectory() as tmp:
    cover, area = np.full((1000, 700, 3), (40, 120, 220), np.uint8), [0.8, 0.4, 1.0, 0.5]
    cover[400:500, 560:] = 0
    cv2.imwrite(f"{tmp}/flat.png", cover)
    cv2.imwrite(f"{tmp}/mask.png", np.zeros((1000, 700), np.uint8))
    made = R.render_page(f"{tmp}/flat.png", f"{tmp}/mask.png", (700, 1000), {"scale": 1.0, "dx": 0, "dy": 0, "cover": True, "redact": [area]}, f"{tmp}/p", 30, False,
                         {"dpi": 150, "denoise": 0, "up_color": 1.0, "up_bw": 1.0, "dpi_bw": 150, "jpeg": 90, "sharpen": 0.6})
    for v in ("color", "gray", "bw"):
        im = cv2.imread(made[v], 0)
        checks.append((f"a blacked-out area stays black ({v})", int(im[int(0.41 * im.shape[0]):int(0.49 * im.shape[0]), int(0.82 * im.shape[1]):int(0.98 * im.shape[1])].max()) < 20))
bad = 0
for n, ok in checks:
    print("OK  " if ok else "FAIL", n)
    bad += not ok
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
