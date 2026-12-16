"""Compact PDF pages (mixed raster content, the way the Internet Archive does it, without extra programs): the text of a page
is a 1-bit mask (CCITT Group 4) painted in black, the paper and everything else is a low-resolution JPEG behind it.
A text page shrinks to a fraction of its size and the letters stay as sharp as in the black-and-white PDF.
Pages with pictures keep their normal colour image: nothing that matters is thinned out."""
from __future__ import annotations

import io

import cv2
import img2pdf
import numpy as np
import pikepdf
from PIL import Image


def _mask_object(pdf: pikepdf.Pdf, bw_path: str):
    """The black-and-white render as an image mask (CCITT G4, text = painted), as an object of `pdf`."""
    bw = np.array(Image.open(bw_path).convert("L"))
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


def usable(entry_measure: dict, renders: dict) -> bool:
    """Only plain text pages are split into mask and background."""
    return (entry_measure.get("ptype") in ("text", "chapter", "toc", "blank") and not entry_measure.get("image_boxes")
            and "bw" in renders and "color" in renders)


def page(pdf: pikepdf.Pdf, renders: dict, dpi_color: float, factor: int = 4, quality: int = 55) -> None:
    """Appends one compact page to `pdf` (the page has the size of the colour render).

    Mixed raster content: a small JPEG background with the 1-bit text mask painted on top in black.
    """
    cw, ch = Image.open(renders["color"]).size
    mask, msize = _mask_object(pdf, renders["bw"])
    if abs(msize[0] / msize[1] - cw / ch) > 0.01:                 # the two renders do not match: no risk, use the colour image
        raise ValueError("render sizes differ")
    jpg, (bw_, bh_) = _background(renders["color"], factor, quality)
    w, h = cw * 72.0 / dpi_color, ch * 72.0 / dpi_color
    bg = pdf.make_stream(jpg)
    bg.Type, bg.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
    bg.Width, bg.Height, bg.ColorSpace, bg.BitsPerComponent, bg.Filter = bw_, bh_, pikepdf.Name.DeviceRGB, 8, pikepdf.Name.DCTDecode
    content = f"q {w:.3f} 0 0 {h:.3f} 0 0 cm /Bg Do Q\nq 0 g {w:.3f} 0 0 {h:.3f} 0 0 cm /Fg Do Q\n".encode()
    pg = pikepdf.Dictionary(Type=pikepdf.Name.Page, MediaBox=[0, 0, w, h], Contents=pdf.make_stream(content),
                            Resources=pikepdf.Dictionary(XObject=pikepdf.Dictionary(Bg=bg, Fg=mask)))
    pdf.pages.append(pikepdf.Page(pg))
