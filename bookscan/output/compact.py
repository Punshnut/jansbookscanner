"""Compact PDF pages (mixed raster content, the way the Internet Archive does it, without extra programs): the text of a page
is a 1-bit mask (CCITT Group 4) painted in black, the paper and everything else is a low-resolution JPEG behind it.
A text page shrinks to a fraction of its size and the letters stay as sharp as in the black-and-white PDF.
Pages with pictures keep their normal colour image: nothing that matters is thinned out."""
from __future__ import annotations

from pathlib import Path
import io

import cv2
import img2pdf
import numpy as np
import pikepdf
from PIL import Image

from .figures_out import boxes_of


def _mask_object(pdf: pikepdf.Pdf, bw_path: str, leave: list):
    """The black-and-white render as an image mask (CCITT G4, text = painted), as an object of `pdf`; nothing is painted
    in the areas `leave` (shares of the page)."""
    bw = np.array(Image.open(bw_path).convert("L"))
    for x0, y0, x1, y1 in leave:
        bw[int(y0 * bw.shape[0]): int(y1 * bw.shape[0]), int(x0 * bw.shape[1]): int(x1 * bw.shape[1])] = 255
    im = Image.fromarray(np.where(bw < 128, 0, 255).astype(np.uint8)).convert("1")
    buf = io.BytesIO()
    im.save(buf, format="TIFF", compression="group4")
    one = pikepdf.open(io.BytesIO(img2pdf.convert(buf.getvalue(), layout_fun=img2pdf.get_fixed_dpi_layout_fun((600, 600)))))
    src = one.pages[0].Resources.XObject["/Im0"]
    obj = pdf.copy_foreign(src)
    obj.ImageMask = True
    for k in ("/ColorSpace", "/Decode"):
        if k in obj:
            del obj[k]
    obj.Decode = pikepdf.Array([0, 1])                    # sample 0 (black) is painted
    return obj, im.size


def _background(color_path: str, factor: int, quality: int) -> tuple[bytes, tuple[int, int]]:
    """Paper without the letters: small, closed against dark strokes, then JPEG."""
    col = cv2.imread(color_path, cv2.IMREAD_COLOR)
    h, w = col.shape[:2]
    small = cv2.resize(col, (max(1, w // factor), max(1, h // factor)), interpolation=cv2.INTER_AREA)
    k = max(3, int(round(0.0125 * max(small.shape[:2]) / 1.0)) | 1)
    small = cv2.morphologyEx(small, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))          # dark strokes disappear into the paper
    ok, jpg = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, quality, cv2.IMWRITE_JPEG_OPTIMIZE, 1])
    return jpg.tobytes(), (small.shape[1], small.shape[0])


MAX_PICTURES = 0.6        # share of the page: beyond that the page is a picture and stays one image
PICTURE_QUALITY = 85


def usable(entry_measure: dict, renders: dict) -> bool:
    """Pages of text, also with pictures on them; covers, plates and maps stay one image."""
    return (entry_measure.get("ptype") in ("text", "chapter", "toc", "blank", "mixed")
            and entry_measure.get("mode", "normal") not in ("fullbleed", "spread") and "bw" in renders and "color" in renders)


def _image(pdf: pikepdf.Pdf, jpg: bytes, size: tuple[int, int]):
    obj = pdf.make_stream(jpg)
    obj.Type, obj.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
    obj.Width, obj.Height = size
    obj.ColorSpace, obj.BitsPerComponent, obj.Filter = pikepdf.Name.DeviceRGB, 8, pikepdf.Name.DCTDecode
    return obj


def page(pdf: pikepdf.Pdf, renders: dict, dpi_color: float, factor: int = 4, quality: int = 55) -> None:
    """Appends one compact page to `pdf` (the page has the size of the colour render).

    Mixed raster content: a small JPEG background with the 1-bit text mask painted on top in black.
    """
    cw, ch = Image.open(renders["color"]).size
    col = cv2.imread(renders["color"], cv2.IMREAD_COLOR)
    boxes = boxes_of(col)
    shares = [(x0 / cw, y0 / ch, x1 / cw, y1 / ch) for x0, y0, x1, y1 in boxes]
    if sum((x1 - x0) * (y1 - y0) for x0, y0, x1, y1 in shares) > MAX_PICTURES:
        raise ValueError("mostly pictures")
    mask, msize = _mask_object(pdf, renders["bw"], shares)
    if abs(msize[0] / msize[1] - cw / ch) > 0.01:                 # the two renders do not match: no risk, use the colour image
        raise ValueError("render sizes differ")
    jpg, size = _background(renders["color"], factor, quality)
    w, h = cw * 72.0 / dpi_color, ch * 72.0 / dpi_color
    images = pikepdf.Dictionary(Bg=_image(pdf, jpg, size), Fg=mask)
    content = [f"q {w:.3f} 0 0 {h:.3f} 0 0 cm /Bg Do Q", f"q 0 g {w:.3f} 0 0 {h:.3f} 0 0 cm /Fg Do Q"]
    for n, ((x0, y0, x1, y1), (sx0, sy0, sx1, sy1)) in enumerate(zip(boxes, shares)):      # pictures as they are, on top
        ok, part = cv2.imencode(".jpg", col[y0:y1, x0:x1], [cv2.IMWRITE_JPEG_QUALITY, PICTURE_QUALITY])
        images[f"/P{n}"] = _image(pdf, part.tobytes(), (x1 - x0, y1 - y0))
        content.append(f"q {(sx1 - sx0) * w:.3f} 0 0 {(sy1 - sy0) * h:.3f} {sx0 * w:.3f} {(1 - sy1) * h:.3f} cm /P{n} Do Q")
    pg = pikepdf.Dictionary(Type=pikepdf.Name.Page, MediaBox=[0, 0, w, h], Contents=pdf.make_stream(("\n".join(content) + "\n").encode()),
                            Resources=pikepdf.Dictionary(XObject=images))
    pdf.pages.append(pikepdf.Page(pg))


CLEAN_DPI = 300


def clean_jpeg(path: str, measure: dict, dpi: float = CLEAN_DPI) -> bytes:
    """The colour page without the structure of the paper: everything near paper white becomes plain white, which is what
    makes a camera scan big. A page without colour is stored in grey. Pictures and full-bleed pages stay as they are."""
    img = cv2.imread(str(path))
    k = min(1.0, CLEAN_DPI / dpi)
    if k < 0.99:
        img = cv2.resize(img, (round(img.shape[1] * k), round(img.shape[0] * k)), interpolation=cv2.INTER_AREA)
    if measure.get("ptype") == "image" or measure.get("mode") in ("fullbleed", "spread"):
        return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 88, cv2.IMWRITE_JPEG_OPTIMIZE, 1])[1].tobytes()
    img = cv2.LUT(img, np.clip((np.arange(256) - 12) * (243 / 216) + 12, 0, 255).astype(np.uint8))        # 228 and up: white
    small = cv2.cvtColor(cv2.resize(img, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2HSV)
    if float(np.mean((small[..., 1] > 60) & (small[..., 2] > 60))) < 0.002:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80, cv2.IMWRITE_JPEG_OPTIMIZE, 1])[1].tobytes()
