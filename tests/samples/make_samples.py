"""Makes the sample pages: tests/samples/pages/<code>.jpg (a page of the sample text of that language, set in a font and degraded like a
camera scan: paper tone, a little turn, shading, noise, blur) and <code>.txt (the text as it should be read). The result is always the same
(fixed random seed), so the pictures can be kept and compared across versions of the algorithms.

  python3 tests/samples/make_samples.py            makes the pages that are missing
  python3 tests/samples/make_samples.py --force    makes all of them again"""
from __future__ import annotations

import sys
import textwrap
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from texts import TEXTS  # noqa: E402

FONTS = ["/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf", "C:/Windows/Fonts/arial.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf", str(HERE.parent.parent / "fonts" / "NotoSans-Regular.ttf")]
SIZE = (1000, 700)


def font_file() -> str | None:
    return next((f for f in FONTS if Path(f).is_file()), None)


def page(code: str, title: str, body: str, font: str) -> Image.Image:
    img = Image.new("L", SIZE, 255)
    d = ImageDraw.Draw(img)
    d.text((70, 60), title, font=ImageFont.truetype(font, 44), fill=20)
    f = ImageFont.truetype(font, 32)
    y = 150
    for line in textwrap.wrap(body, 52):
        d.text((70, y), line, font=f, fill=25)
        y += 50
    return img


def scan_like(img: Image.Image, seed: int) -> Image.Image:
    rng = np.random.default_rng(seed)
    img = img.rotate(float(rng.uniform(-1.0, 1.0)), resample=Image.BICUBIC, fillcolor=255).filter(ImageFilter.GaussianBlur(0.7))
    a = np.asarray(img, dtype=np.float32)
    h, w = a.shape
    shade = 1.0 - 0.18 * np.linspace(0, 1, w)[None, :] ** 2 - 0.08 * np.linspace(0, 1, h)[:, None]       # shading toward the right and the bottom
    a = a * shade * 0.94 + rng.normal(0, 4.0, a.shape)
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def main(argv: list[str]) -> int:
    font = font_file()
    if not font:
        print("No font found: the pages cannot be made here.")
        return 1
    out = HERE / "pages"
    out.mkdir(exist_ok=True)
    made = 0
    for n, (code, (title, body)) in enumerate(TEXTS.items()):
        f = out / f"{code}.jpg"
        (out / f"{code}.txt").write_text(title + "\n" + body + "\n", encoding="utf-8")
        if f.exists() and "--force" not in argv:
            continue
        scan_like(page(code, title, body, font), 1000 + n).save(f, quality=82)
        made += 1
    print(f"{made} pages made, {len(TEXTS)} languages in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
