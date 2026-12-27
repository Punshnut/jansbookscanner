"""Synthetic pages with a known clean state, for judging the paper refinement (imaging/paperclean.py) against the truth: a page of text on paper with grain, and the same page
as a camera shows it on a bad day: shading across the page, cloudy stains, a tide line, a tint, and the light halos that sharpening puts around letters. Fixed random seed."""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from make_samples import font_file  # noqa: E402
from texts import TEXTS  # noqa: E402

SIZE = (1100, 1500)            # width, height of the page picture


def clean_page(seed: int = 3) -> tuple[np.ndarray, np.ndarray]:
    """(page BGR uint8 without faults, ink mask): white paper with a fine grain and three paragraphs of text."""
    rng = np.random.default_rng(seed)
    W, H = SIZE
    paper = np.full((H, W), 244.0, np.float32)
    grain = rng.normal(0, 1.6, (H, W)).astype(np.float32)
    fibre = cv2.GaussianBlur(rng.normal(0, 1.0, (H, W)).astype(np.float32), (0, 0), 1.1) * 3.0
    paper += grain + fibre
    img = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype(font_file(), 30)
    y = 140
    text = " ".join(t for _, t in list(TEXTS.values())[:6])
    words, line, lines = text.split(), "", []
    for wd in words:
        if d.textlength(line + " " + wd, font=font) > W - 220:
            lines.append(line)
            line = wd
        else:
            line = (line + " " + wd).strip()
    lines.append(line)
    for ln in lines[:24]:
        d.text((110, y), ln, font=font, fill=0)
        y += 46
    ink = (np.asarray(img) < 128).astype(np.uint8)
    cover = 1.0 - cv2.GaussianBlur(ink.astype(np.float32), (0, 0), 0.7)            # soft edges of the print
    page = paper * cover + 18.0 * (1.0 - cover)
    out = np.clip(np.dstack([page * 0.99, page * 0.995, page]), 0, 255).astype(np.uint8)
    return out, ink


def spoil(page: np.ndarray, seed: int = 5, halo: float = 1.4) -> np.ndarray:
    """The same page with shading, stains, a tide line and halos around the print."""
    rng = np.random.default_rng(seed)
    H, W = page.shape[:2]
    f = page.astype(np.float32)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    shade = 1.0 - 0.05 * (xx / W) ** 2 - 0.04 * (yy / H)                          # light falls off a little to one side and to the bottom (what is left after the tone correction)
    stains = np.zeros((H, W), np.float32)
    for _ in range(9):
        cx, cy, r = rng.uniform(0, W), rng.uniform(0, H), rng.uniform(25, 90)
        stains -= rng.uniform(5, 14) * np.exp(-(((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * r * r)))
    tide = -9.0 * np.exp(-(((yy - 0.62 * H) - 40 * np.sin(xx / 170.0)) ** 2) / (2 * 6.0 ** 2))
    f = f * shade[..., None] + (stains + tide)[..., None] * np.array([0.8, 0.9, 1.0], np.float32)
    f[..., 0] -= 5.0                                                              # a yellowish tint
    blurred = cv2.GaussianBlur(f, (0, 0), 2.2)
    f = f + halo * (f - blurred)                                                  # what an unsharp mask leaves around print: light halos
    return np.clip(f, 0, 255).astype(np.uint8)
