"""Several documents in one sitting: the finished PDFs are cut into one file per document.

A new document begins at a page marked so (button while scanning, or in the page window), or after a separator sheet:
a printed sheet with a QR code that is scanned between two documents. The sheet belongs to no document. The whole PDF
stays as it is beside the parts, separator sheets included.
"""
from __future__ import annotations

import shutil
from pathlib import Path

import cv2
import img2pdf
import pikepdf
from PIL import Image, ImageDraw

SEPARATOR = "jbs:new-document"


def is_separator(picture) -> bool:
    img = cv2.imread(str(picture), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return False
    scale = 1200 / max(img.shape)
    if scale < 1:
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    try:
        return cv2.QRCodeDetector().detectAndDecode(img)[0] == SEPARATOR
    except cv2.error:
        return False


def ranges(starts: list[bool], separators: list[bool]) -> list[list[int]]:
    """The page numbers (from 0) of every document. An empty list of one document means: no cut anywhere."""
    docs, current = [], []
    for n, (start, sep) in enumerate(zip(starts, separators)):
        if (start or sep) and current:
            docs.append(current)
            current = []
        if not sep:
            current.append(n)
    if current:
        docs.append(current)
    return docs if len(docs) > 1 or any(separators) else []


def split(folder: Path, name: str, pdfs: dict[str, Path], docs: list[list[int]]) -> list[Path]:
    """Write <folder>/<name>_NN_<variant>.pdf for every document; the parts of an earlier export are removed first."""
    shutil.rmtree(folder, ignore_errors=True)
    if not docs:
        return []
    folder.mkdir(parents=True)
    out = []
    for variant, pdf in pdfs.items():
        with pikepdf.open(pdf) as whole:
            for k, pages in enumerate(docs, 1):
                part = folder / f"{name}_{k:02d}_{variant}.pdf"
                with pikepdf.Pdf.new() as doc:
                    doc.pages.extend([whole.pages[n] for n in pages])
                    doc.save(part)
                out.append(part)
    return out


def separator_sheet(out: Path) -> Path:
    """A4 with the separator code twice (so it is found whichever way up the sheet lies)."""
    from .labels import A4, _font, _qr
    page = Image.new("L", A4, 255)
    draw = ImageDraw.Draw(page)
    code = Image.fromarray(_qr(SEPARATOR, 700))
    for y in (350, A4[1] - 1050):
        page.paste(code, ((A4[0] - 700) // 2, y))
    text = "jansbookscanner - a new document begins after this sheet"
    draw.text(((A4[0] - draw.textlength(text, font=_font(52))) / 2, A4[1] // 2), text, font=_font(52), fill=0)
    png = out.with_suffix(".png")
    page.save(png, dpi=(300, 300))
    out.write_bytes(img2pdf.convert(str(png)))
    png.unlink()
    return out
