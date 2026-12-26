"""Words set into the picture: they sit on the baseline of their line, have the ink of the line, and the old word is gone."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from bookscan.imaging import retype

fails = 0
def check(name, ok, detail=""):
    global fails
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f" -> {detail}"))
    fails += 0 if ok else 1

W, H = 1200, 400
font = ImageFont.truetype(str(retype.FONTS / "LibertinusSans-Regular.ttf"), 44)
im = Image.new("RGB", (W, H), (245, 245, 245)); d = ImageDraw.Draw(im)
words, x = [], 60
line = "the quick brown fox jumps over the lazy dog and packs many big jugs"
for n, w in enumerate(line.split()):
    if x + d.textlength(w, font=font) > W - 60:
        break
    d.text((x, 200), w, font=font, fill=(30, 30, 30), anchor="ls")
    l, t, r, b = d.textbbox((x, 200), w, font=font, anchor="ls")
    words.append([w, l / W, t / H, r / W, b / H])
    x += d.textlength(w + " ", font=font)
img = cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR)
paper = np.array([245, 245, 245])
target = next(w for w in words if w[0] == "brown")
def ink_rows(a):
    al = retype.ink_alpha(cv2.cvtColor(a, cv2.COLOR_BGR2GRAY), 245.0)
    return retype.body_band(al)
for mode in ("glyphs", "font"):
    out = img.copy()
    retype.apply(out, [{"rect": target[1:5], "text": "jumps", "mode": mode}], words, paper)
    x0, y0, x1, y1 = [int(v) for v in (target[1] * W, 0.2 * H, target[3] * W + 60, 0.75 * H)]
    band_new = ink_rows(out[y0:y1, x0:x1]); band_old = ink_rows(img[y0:y1, int(words[0][1] * W):int(words[0][3] * W)])
    check(f"{mode}: the new word is on the baseline of the line", band_new and band_old and abs(band_new[1] + y0 - (200 - 0)) <= 3, f"{band_new} {y0}")
    check(f"{mode}: the old word is gone", (out[y0:y1, x0:int(target[1] * W) + 20] != img[y0:y1, x0:int(target[1] * W) + 20]).any())
    check(f"{mode}: the picture outside the word is not touched", (out[:, :int(target[1] * W) - 4] == img[:, :int(target[1] * W) - 4]).all())
    ink = out[y0:y1, x0:x1].reshape(-1, 3).min(axis=0)
    check(f"{mode}: ink is as dark as the line", int(ink.mean()) < 80, str(ink))
check("glyph mode finds letters on the page", len(retype.harvest(img, words, [0, 0, 0, 0], 245.0)[0]) >= 10)
print("Result:", "all ok" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
