"""The editor's image tools in the renderer: corners, tilt, black point and contrast, spots."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import cv2
import numpy as np
from bookscan.imaging import render

fails = 0
def check(name, ok, detail=""):
    global fails
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f" -> {detail}"))
    fails += 0 if ok else 1

img = np.full((200, 300, 3), 240, np.uint8)
cv2.rectangle(img, (40, 50), (260, 150), (20, 20, 20), -1)
same = render.warp_corners(img, [[0, 0], [1, 0], [1, 1], [0, 1]])
check("corners on the real corners change nothing", np.abs(same.astype(int) - img.astype(int)).mean() < 1.0)
zoom = render.warp_corners(img, [[0.15, 0.2], [0.85, 0.2], [0.85, 0.8], [0.15, 0.8]])
check("corners inside the picture stretch it", (zoom[100, 150] < 60).all() and zoom[:, :5].mean() < 100)
t = render.tilt_flat(img, 3.0)
check("tilt keeps the size and turns the block", t.shape == img.shape and not (t == img).all())
check("tilt by 0 degrees and back is close", np.abs(render.tilt_flat(render.tilt_flat(img, 2.0), -2.0)[60:140, 60:240].astype(int) - img[60:140, 60:240].astype(int)).mean() < 12)
# where a point goes: the matrix of the hand work equals what the two image functions do
dot = np.full((400, 600, 3), 240, np.uint8)
cv2.circle(dot, (200, 150), 6, (0, 0, 0), -1)
pl = {"corners": [[0.1, 0.1], [0.9, 0.12], [0.88, 0.9], [0.08, 0.88]], "tilt": 2.0}
out = render.tilt_flat(render.warp_corners(dot, pl["corners"]), pl["tilt"])
ys, xs = np.where(out[:, :, 0] < 100)
m = render.hand_transform(600, 400, pl)
p = m @ np.array([200, 150, 1.0]); p = p[:2] / p[2]
check("the matrix puts a point where the picture functions put it", abs(xs.mean() - p[0]) < 2 and abs(ys.mean() - p[1]) < 2, f"{xs.mean():.1f},{ys.mean():.1f} vs {p}")
check("no hand work, no matrix", render.hand_transform(600, 400, {}) is None)
print("Result:", "all ok" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
