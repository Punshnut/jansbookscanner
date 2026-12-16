"""Synthetic test book: generates raw captures like the ET13S (double pages, curved, shifted,
rotated, lamp cones, gutter shadow, picture page, chapter start) and creates a project.

Usage:  .venv/bin/python -m tests.synth <project name> [number of captures] [--weights] [--fingers]
"""
from __future__ import annotations

import sys
import textwrap

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from bookscan.capture.camera import encode_jpeg
from bookscan.core.project import Project

W, H = 4608, 3456
PAGE_W, PAGE_H = 1500, 2250        # flat page in pixels (≈ 150x225 mm at 254 dpi)
FONT = "/System/Library/Fonts/Supplemental/Times New Roman.ttf"

WORDS = ("Die Bauern zogen im Frühjahr durch das Land und forderten ihre alten Rechte zurück. "
         "In vielen Dörfern versammelten sich die Menschen, um über die zwölf Artikel zu beraten. "
         "The peasants gathered in the villages and discussed the twelve articles of Memmingen. "
         "Herrschaft, Abgaben und Frondienste wurden zum Gegenstand heftiger Auseinandersetzungen.").split()


def _poster(half: str) -> np.ndarray:
    """Picture across two pages (gradient + circles) reaching all borders; half = L or R."""
    wide = np.zeros((PAGE_H, PAGE_W * 2, 3), np.uint8)
    xx = np.linspace(0, 1, PAGE_W * 2)[None, :, None]
    yy = np.linspace(0, 1, PAGE_H)[:, None, None]
    wide[...] = (np.array([200, 120, 60]) * (1 - xx) + np.array([60, 140, 210]) * xx) * (0.6 + 0.4 * yy)
    for cx, cy, r, col in ((PAGE_W, 900, 380, (40, 200, 240)), (500, 1500, 260, (60, 60, 200)), (2400, 600, 300, (200, 60, 120))):
        cv2.circle(wide, (cx, cy), r, col, -1)
    return wide[:, :PAGE_W].copy() if half == "L" else wide[:, PAGE_W:].copy()


def make_toc_page(num: int, entries: list[tuple[int, str, int | None]], heading: str | None = "INHALT") -> np.ndarray:
    """Table-of-contents page: entries are (level, title, printed page or None); right-aligned numbers, indentation per level."""
    img = Image.new("RGB", (PAGE_W, PAGE_H), (238, 232, 218))
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, 34)
    left = 170 if num % 2 else 130
    y = 260
    if heading:
        d.text((left, 140), heading, font=ImageFont.truetype(FONT, 56), fill=(20, 20, 20))
    for level, title, page in entries:
        if level == 0:
            y += 40
        x = left + 60 * level
        d.text((x, y), title, font=f, fill=(25, 25, 25))
        if page is not None:
            s = str(page)
            d.text((PAGE_W - 170 - d.textlength(s, font=f), y), s, font=f, fill=(25, 25, 25))
        y += 58
    d.text((PAGE_W // 2 - 20, PAGE_H - 140), str(num), font=f, fill=(30, 30, 30))
    return np.asarray(img)[:, :, ::-1].copy()


def make_page(num: int, kind: str, rng: np.random.Generator, title: str | None = None) -> np.ndarray:
    """Draw one synthetic book page of the given kind."""
    if kind in ("posterL", "posterR"):
        return _poster(kind[-1])
    img = Image.new("RGB", (PAGE_W, PAGE_H), (238, 232, 218))
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, 34)
    fh = ImageFont.truetype(FONT, 30)
    left = 170 if num % 2 else 130
    top = 220
    d.text((left, 120), "DER BAUERNKRIEG", font=fh, fill=(60, 60, 60))
    y = top
    if title:
        d.text((left, 300), title, font=ImageFont.truetype(FONT, 56), fill=(20, 20, 20))
        y = 480
    if kind == "chapter":
        y = 700
        d.text((left, y - 200), f"Kapitel {num // 10}", font=ImageFont.truetype(FONT, 72), fill=(20, 20, 20))
    if kind == "image":
        d.rectangle([left, 300, PAGE_W - 150, 1700], fill=(90, 120, 150))
        for i in range(40):
            x0, y0 = rng.integers(left, PAGE_W - 300), rng.integers(300, 1500)
            d.ellipse([x0, y0, x0 + 150, y0 + 150], fill=tuple(int(v) for v in rng.integers(40, 220, 3)))
        y = 1780
        txt = "Abbildung: Bauernhaufen vor der Stadt (Holzschnitt, 1525)."
        d.text((left, y), txt, font=f, fill=(20, 20, 20))
    else:
        while y < PAGE_H - 260:
            line = " ".join(rng.choice(WORDS, 9))
            d.text((left, y), textwrap.shorten(line, 62), font=f, fill=(25, 25, 25))
            y += 52
    d.text((PAGE_W // 2 - 20, PAGE_H - 140), str(num), font=f, fill=(30, 30, 30))
    return np.asarray(img)[:, :, ::-1].copy()


def capture(left: np.ndarray, right: np.ndarray, shift=(0, 0), rot=0.0, lift=0.06, rng=None) -> np.ndarray:
    """Double page on a dark table, cylindrically curved towards the gutter, lamp cones + gutter shadow."""
    out = np.full((H, W, 3), (25, 22, 20), np.float32)
    cx, cy = W / 2 + shift[0], H / 2 + shift[1]
    f = 0.85 * W
    D = 1.0
    # target grid: determine the page coordinate for every image point (inverse mapping, iterative)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    a = np.deg2rad(rot)
    xr = (xx - cx) * np.cos(a) + (yy - cy) * np.sin(a)
    yr = -(xx - cx) * np.sin(a) + (yy - cy) * np.cos(a)
    # flat coordinates (gutter at x=0), height z(x) = lift * exp(-|x|/350)
    x0 = xr.copy()
    for _ in range(4):
        z = lift * np.exp(-np.abs(x0) / 380.0)
        k = D / (D - z)
        x0 = (xr + W / 2 - cx) / k - (W / 2 - cx)
    z = lift * np.exp(-np.abs(x0) / 380.0)
    k = D / (D - z)
    y0 = (yr + H / 2 - cy) / k - (H / 2 - cy)
    # arc length (the page is compressed towards the gutter)
    dz = np.gradient(lift * np.exp(-np.abs(np.linspace(-2400, 2400, 4801)) / 380.0)) * f
    s = np.cumsum(np.sqrt(1 + dz ** 2)) - 2400
    s -= s[2400]
    u = np.interp(x0, np.linspace(-2400, 2400, 4801), s)
    py = y0 + PAGE_H / 2
    for page, sign in ((left, -1), (right, 1)):
        px = (u + PAGE_W) if sign < 0 else u
        mx = px.astype(np.float32)
        my = py.astype(np.float32)
        valid = (mx >= 0) & (mx < PAGE_W) & (my >= 0) & (my < PAGE_H) & ((u < 0) if sign < 0 else (u >= 0))
        warped = cv2.remap(page, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
        out[valid] = warped[valid]
    # gutter shadow + 2 lamp cones
    shade = 1.0 - 0.55 * np.exp(-np.abs(x0) / 60.0)
    cone = 0.75 + 0.3 * np.exp(-(((xx - W * 0.35) / 1300) ** 2 + ((yy - H * 0.45) / 1100) ** 2)) \
        + 0.3 * np.exp(-(((xx - W * 0.65) / 1300) ** 2 + ((yy - H * 0.45) / 1100) ** 2))
    tint = np.array([0.92, 0.98, 1.05], np.float32)  # slightly warm
    out = out * (shade * cone)[..., None] * tint
    out += rng.normal(0, 3, out.shape)
    return np.clip(out, 0, 255).astype(np.uint8)


def add_weights(img: np.ndarray, rng: np.random.Generator, kind: int) -> np.ndarray:
    """Weights with shadow: clamps top/bottom, ruler, wooden strip."""
    out = img.astype(np.float32)
    H_, W_ = img.shape[:2]
    shapes = []
    if kind % 3 == 0:     # two black clamps at the top edge, two at the bottom edge
        for x in (W_ * 0.3, W_ * 0.68):
            shapes.append(("rect", (int(x), int(H_ * 0.12), int(x + 220), int(H_ * 0.2)), (30, 30, 35)))
            shapes.append(("rect", (int(x + 40), int(H_ * 0.82), int(x + 260), int(H_ * 0.9)), (40, 30, 160)))
    elif kind % 3 == 1:   # transparent ruler across the lower edge
        shapes.append(("rect", (int(W_ * 0.15), int(H_ * 0.8), int(W_ * 0.85), int(H_ * 0.84)), (200, 200, 190)))
    else:                 # wooden strip over the right side
        shapes.append(("rect", (int(W_ * 0.7), int(H_ * 0.1), int(W_ * 0.76), int(H_ * 0.92)), (60, 110, 170)))
    for _, (x0, y0, x1, y1), col in shapes:
        sh = np.zeros((H_, W_), np.float32)
        cv2.rectangle(sh, (x0 + 40, y0 + 40), (x1 + 40, y1 + 40), 1.0, -1)
        sh = cv2.GaussianBlur(sh, (0, 0), 25)
        out *= (1 - 0.45 * sh)[..., None]
        cv2.rectangle(out, (x0, y0), (x1, y1), col, -1)
        cv2.rectangle(out, (x0, y0), (x1, y1), tuple(min(255, c + 60) for c in col), 6)
    return np.clip(out, 0, 255).astype(np.uint8)


def add_fingers(img: np.ndarray, rng: np.random.Generator, kind: int) -> np.ndarray:
    """Invented fingers/thumbs at the edges: skin tone, nail, soft shadow, slightly slanted."""
    out = img.astype(np.float32)
    H_, W_ = img.shape[:2]
    skin = np.array([(120, 150, 215), (140, 170, 225), (95, 125, 190)][kind % 3], np.float32)   # BGR
    fingers = []
    if kind % 2 == 0:   # thumbs bottom left and bottom right, coming in from the side
        fingers.append(((int(W_ * 0.2), int(H_ * 0.62)), (int(W_ * 0.30), int(H_ * 0.67)), 130, -12))
        fingers.append(((int(W_ * 0.80), int(H_ * 0.60)), (int(W_ * 0.69), int(H_ * 0.66)), 120, 15))
    else:               # two fingers from below
        fingers.append(((int(W_ * 0.38), int(H_ * 0.95)), (int(W_ * 0.40), int(H_ * 0.80)), 95, 0))
        fingers.append(((int(W_ * 0.47), int(H_ * 0.97)), (int(W_ * 0.47), int(H_ * 0.82)), 90, 5))
    for (x0, y0), (x1, y1), wid, _ in fingers:
        sh = np.zeros((H_, W_), np.float32)
        cv2.line(sh, (x0 + 30, y0 + 30), (x1 + 30, y1 + 30), 1.0, wid + 20)
        sh = cv2.GaussianBlur(sh, (0, 0), 22)
        out *= (1 - 0.4 * sh)[..., None]
        body = np.zeros((H_, W_), np.float32)
        cv2.line(body, (x0, y0), (x1, y1), 1.0, wid)
        cv2.circle(body, (x1, y1), wid // 2, 1.0, -1)
        body = cv2.GaussianBlur(body, (0, 0), 1.5)
        tone = skin[None, None, :] * (0.85 + 0.25 * cv2.GaussianBlur(body, (0, 0), 25)[..., None])
        out = out * (1 - body[..., None]) + tone * body[..., None]
        nail = np.zeros((H_, W_), np.float32)
        cv2.circle(nail, (int(x1 + (x0 - x1) * 0.0), int(y1 + (y0 - y1) * 0.0)), wid // 3, 1.0, -1)
        nail = cv2.GaussianBlur(nail, (0, 0), 2)
        out = out * (1 - 0.45 * nail[..., None]) + np.array([190, 200, 235], np.float32) * 0.45 * nail[..., None]
    return np.clip(out, 0, 255).astype(np.uint8)


def main(name: str = "TestBook", n: int = 8, weights: bool = False, fingers: bool = False):
    """Create a project filled with synthetic captures: curved double pages with lighting and, optionally, objects."""
    rng = np.random.default_rng(1)
    p = Project.create(name, layout="double")
    p.set_meta("author", "Synthetic Author")
    sid = p.start_session("auto", "double", "synthetic")
    num = 1
    for i in range(n):
        kinds = ["text", "text"]
        if i == 3:
            kinds = ["image", "text"]
        if i == 5:
            kinds = ["text", "chapter"]
        if i == n - 1 and n >= 6:
            kinds = ["posterL", "posterR"]
        L = make_page(num, kinds[0], rng)
        R = make_page(num + 1, kinds[1], rng)
        shift = (rng.uniform(-120, 120), rng.uniform(-80, 80))
        rot = rng.uniform(-3, 3)
        img = capture(L, R, shift, rot, lift=0.05 + 0.03 * (i / n), rng=rng)
        if weights:
            img = add_weights(img, rng, i)
        if fingers:
            img = add_fingers(img, rng, i)
        p.add_capture(encode_jpeg(img, 95), sid, "auto", "double", {"synthetic": True, "shift": shift, "rot": rot})
        print(f"capture {i + 1}/{n}: pages {num}-{num + 1}, shift {shift[0]:+.0f}/{shift[1]:+.0f}, rotation {rot:+.1f}°")
        num += 2
    p.end_session(sid)
    p.rebuild_pages_dir()
    p.close()
    print(p.root)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "TestBook", int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 8,
         "--weights" in sys.argv, "--fingers" in sys.argv)
