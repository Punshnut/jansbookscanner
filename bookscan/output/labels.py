"""Labels for the real shelf: one sheet of A4 with a QR code per book. The code opens the book in the reader of this program
on the computer that holds it; title, author and ISBN stand beside it in plain print."""
from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

import cv2
import img2pdf
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from ..core import persons as PE

COLS, ROWS = 2, 5
DPI = 300
A4 = (2480, 3508)


def _font(size: int):
    for name in ("Helvetica.ttc", "Arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def link(name: str, port: int = 8765) -> str:
    return f"http://127.0.0.1:{port}/#project={quote(name)}&view=read"


def _qr(text: str, side: int) -> np.ndarray:
    code = cv2.QRCodeEncoder_create().encode(text)
    code = cv2.copyMakeBorder(code, 4, 4, 4, 4, cv2.BORDER_CONSTANT, value=255)        # the quiet zone scanners need
    return cv2.resize(code, (side, side), interpolation=cv2.INTER_NEAREST)


def sheet(books: list[dict], out: Path) -> Path:
    """books: {name, title, author, year, isbn}. As many pages as needed, ten labels each."""
    if not books:
        raise ValueError("No books")
    w, h = A4[0] // COLS, A4[1] // ROWS
    pages = []
    for start in range(0, len(books), COLS * ROWS):
        page = Image.new("L", A4, 255)
        draw = ImageDraw.Draw(page)
        for n, b in enumerate(books[start: start + COLS * ROWS]):
            x, y = (n % COLS) * w, (n // COLS) * h
            draw.rectangle([x + 40, y + 40, x + w - 40, y + h - 40], outline=200, width=2)
            side = 380
            page.paste(Image.fromarray(_qr(link(b["name"]), side)), (x + 80, y + (h - side) // 2))
            tx, limit = x + 80 + side + 40, w - side - 200
            lines = [(str(b.get("title") or b["name"]), 46), (", ".join(str(v) for v in (PE.line(b), b.get("year")) if v), 34),
                     (f"ISBN {b['isbn']}" if b.get("isbn") else "", 30)]
            ty = y + 120
            for text, size in lines:
                font, row = _font(size), ""
                for word in text.split():
                    if row and draw.textlength(row + " " + word, font=font) > limit:
                        draw.text((tx, ty), row, font=font, fill=0)
                        ty, row = ty + size + 8, word
                    else:
                        row = f"{row} {word}".strip()
                if row:
                    draw.text((tx, ty), row, font=font, fill=0)
                    ty += size + 22
        pages.append(page)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = [out.with_name(f".{out.stem}-{i}.png") for i in range(len(pages))]
    try:
        for p, f in zip(pages, tmp):
            p.save(f, dpi=(DPI, DPI))
        out.write_bytes(img2pdf.convert([str(f) for f in tmp]))
    finally:
        for f in tmp:
            f.unlink(missing_ok=True)
    return out
