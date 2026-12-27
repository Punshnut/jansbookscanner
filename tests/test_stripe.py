"""A vertical lamp stripe over a dark printed photograph is found (cone_share), a photograph without one is not."""
import sys
from pathlib import Path
import cv2
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.imaging import gloss as G


def page(stripe: bool):
    img = np.full((1600, 1200, 3), 235, np.uint8)
    rng = np.random.default_rng(3)
    pic = np.zeros((900, 900, 3), np.float32)
    pic[..., 0] = 60 + 40 * np.linspace(0, 1, 900)[None, :]       # a dark, coloured photograph with some texture
    pic[..., 1] = 80 + 40 * np.linspace(1, 0, 900)[:, None]
    pic[..., 2] = 40
    pic += rng.normal(0, 14, pic.shape)
    pic = cv2.GaussianBlur(pic, (0, 0), 3)
    if stripe:
        x = np.arange(900)
        band = np.exp(-((x - 520) / 45.0) ** 2)[None, :, None]    # pale and light: the lamp
        pic = pic * (1 - 0.65 * band) + 225 * 0.65 * band
    img[350:1250, 150:1050] = np.clip(pic, 0, 255).astype(np.uint8)
    return img


bad = 0
for name, ok in (("a stripe over a dark photograph is found", G.cone_share(page(True)) >= 0.04), ("a photograph without a stripe is not", G.cone_share(page(False)) < 0.02)):
    print("OK  " if ok else "FAIL", name)
    bad += not ok
print("Result:", "all ok" if not bad else "FAILED")
sys.exit(1 if bad else 0)
