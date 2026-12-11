"""Synthetisches Testbuch: erzeugt Rohaufnahmen wie vom ET13S (Doppelseiten, gewölbt, verschoben,
gedreht, Lampenkegel, Falzschatten, Bildseite, Kapitelanfang) und legt ein Projekt an.

Aufruf:  .venv/bin/python -m tests.synth <projektname> [anzahl_aufnahmen]
"""
from __future__ import annotations

import sys
import textwrap

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from bookscan.camera import encode_jpeg
from bookscan.project import Project

W, H = 4608, 3456
PAGE_W, PAGE_H = 1500, 2250        # flache Seite in Pixeln (≈ 150x225 mm bei 254 dpi)
FONT = "/System/Library/Fonts/Supplemental/Times New Roman.ttf"

WORDS = ("Die Bauern zogen im Frühjahr durch das Land und forderten ihre alten Rechte zurück. "
         "In vielen Dörfern versammelten sich die Menschen, um über die zwölf Artikel zu beraten. "
         "The peasants gathered in the villages and discussed the twelve articles of Memmingen. "
         "Herrschaft, Abgaben und Frondienste wurden zum Gegenstand heftiger Auseinandersetzungen.").split()


def make_page(num: int, kind: str, rng: np.random.Generator) -> np.ndarray:
    img = Image.new("RGB", (PAGE_W, PAGE_H), (238, 232, 218))
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, 34)
    fh = ImageFont.truetype(FONT, 30)
    left = 170 if num % 2 else 130
    top = 220
    d.text((left, 120), "DER BAUERNKRIEG", font=fh, fill=(60, 60, 60))
    y = top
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
    """Doppelseite auf dunklem Tisch, zylindrisch gewölbt zum Falz, Lampenkegel + Falzschatten."""
    out = np.full((H, W, 3), (25, 22, 20), np.float32)
    cx, cy = W / 2 + shift[0], H / 2 + shift[1]
    f = 0.85 * W
    D = 1.0
    # Zielraster: für jeden Bildpunkt die Seitenkoordinate bestimmen (inverses Mapping, iterativ)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    a = np.deg2rad(rot)
    xr = (xx - cx) * np.cos(a) + (yy - cy) * np.sin(a)
    yr = -(xx - cx) * np.sin(a) + (yy - cy) * np.cos(a)
    # flache Koordinaten (Falz bei x=0), Höhe z(x) = lift * exp(-|x|/350)
    x0 = xr.copy()
    for _ in range(4):
        z = lift * np.exp(-np.abs(x0) / 380.0)
        k = D / (D - z)
        x0 = (xr + W / 2 - cx) / k - (W / 2 - cx)
    z = lift * np.exp(-np.abs(x0) / 380.0)
    k = D / (D - z)
    y0 = (yr + H / 2 - cy) / k - (H / 2 - cy)
    # Bogenlänge (Seite wird zum Falz hin gestaucht)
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
    # Falzschatten + 2 Lampenkegel
    shade = 1.0 - 0.55 * np.exp(-np.abs(x0) / 60.0)
    cone = 0.75 + 0.3 * np.exp(-(((xx - W * 0.35) / 1300) ** 2 + ((yy - H * 0.45) / 1100) ** 2)) \
        + 0.3 * np.exp(-(((xx - W * 0.65) / 1300) ** 2 + ((yy - H * 0.45) / 1100) ** 2))
    tint = np.array([0.92, 0.98, 1.05], np.float32)  # leicht warm
    out = out * (shade * cone)[..., None] * tint
    out += rng.normal(0, 3, out.shape)
    return np.clip(out, 0, 255).astype(np.uint8)


def main(name: str = "Testbuch", n: int = 8):
    rng = np.random.default_rng(1)
    p = Project.create(name, layout="double")
    p.set_meta("author", "Synthetischer Autor")
    sid = p.start_session("auto", "double", "synthetisch")
    num = 1
    for i in range(n):
        kinds = ["text", "text"]
        if i == 3:
            kinds = ["image", "text"]
        if i == 5:
            kinds = ["text", "chapter"]
        L = make_page(num, kinds[0], rng)
        R = make_page(num + 1, kinds[1], rng)
        shift = (rng.uniform(-120, 120), rng.uniform(-80, 80))
        rot = rng.uniform(-3, 3)
        img = capture(L, R, shift, rot, lift=0.05 + 0.03 * (i / n), rng=rng)
        p.add_capture(encode_jpeg(img, 95), sid, "auto", "double", {"synthetic": True, "shift": shift, "rot": rot})
        print(f"Aufnahme {i + 1}/{n}: Seiten {num}-{num + 1}, Versatz {shift[0]:+.0f}/{shift[1]:+.0f}, Drehung {rot:+.1f}°")
        num += 2
    p.end_session(sid)
    p.rebuild_seiten()
    p.close()
    print(p.root)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "Testbuch", int(sys.argv[2]) if len(sys.argv) > 2 else 8)
