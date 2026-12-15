"""Black-and-white methods: text stays black, uneven paper becomes white, the default is unchanged."""
import cv2
import numpy as np

from bookscan.imaging import render as R

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


H, W = 600, 800
img = np.full((H, W), 235, np.uint8)
for k in range(8):
    cv2.putText(img, "Wasser und Brot", (40, 60 + k * 65), cv2.FONT_HERSHEY_SIMPLEX, 1.2, 40, 3, cv2.LINE_AA)
ink = img < 120
grad = np.linspace(1.0, 0.62, W)[None, :].astype(np.float32)                  # the right side is much darker paper
g = np.clip(img.astype(np.float32) * grad, 0, 255).astype(np.uint8)
block = 31
res = {m: R.binarize(g, m, block) for m in ("adaptive", "sauvola", "wolf", "otsu")}
for m, bw in res.items():
    check(f"{m}: only black and white", set(np.unique(bw)) <= {0, 255})
for m in ("adaptive", "sauvola", "wolf"):
    bw = res[m]
    paper_white = (bw[~cv2.dilate(ink.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)] == 255).mean()
    text_black = (bw[ink] == 0).mean()
    check(f"{m}: uneven paper is white ({paper_white:.3f}) and the text black ({text_black:.2f})", paper_white > 0.97 and text_black > 0.8, (paper_white, text_black))
check("default is the old call", np.array_equal(R.binarize(g, "adaptive", block), cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, block, 14)))
check("unknown method falls back to the default", np.array_equal(R.binarize(g, "nope", block), res["adaptive"]))
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
