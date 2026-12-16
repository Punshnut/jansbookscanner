"""Printable calibration mat (jbs mat): a 10 mm grid with 50 mm marks, a 100 mm scale bar, a grey step wedge and tilted squares
(for measuring sharpness along a slanted edge). Anyone with a printer and a webcam gets what the cutting mat of the CZUR gives:
the program reads the scale (one cell = 1 cm) from the grid next to the book. Plain vector PDF, no font files."""
from __future__ import annotations

from pathlib import Path
import math

import pikepdf

MM = 72 / 25.4
SIZES = {"a3": (420, 297), "a4": (297, 210), "letter": (279.4, 215.9)}      # landscape, in mm


def _text(x, y, s, size=6, gray=0.2):
    s = s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return f"BT /F1 {size} Tf {gray} g {x * MM:.2f} {y * MM:.2f} Td ({s}) Tj ET\n"


def content(w: float, h: float) -> str:
    """PDF content stream of the calibration mat: 10/50 mm grid, 100 mm scale bar, step wedge and slanted squares."""
    out = ["q\n"]
    for step, width, gray in ((10, 0.25, 0.62), (50, 0.6, 0.35)):       # light 10 mm lines, darker 50 mm lines
        out.append(f"{width} w {gray} G\n")
        for i in range(int(w // step) + 1):
            out.append(f"{i * step * MM:.2f} 0 m {i * step * MM:.2f} {h * MM:.2f} l S\n")
        for j in range(int(h // step) + 1):
            out.append(f"0 {j * step * MM:.2f} m {w * MM:.2f} {j * step * MM:.2f} l S\n")
    # scale bar of 100 mm with ticks, bottom left, on a white strip
    x0, y0 = 12, 8
    out.append(f"1 g {(x0 - 3) * MM:.2f} {(y0 - 5) * MM:.2f} {112 * MM:.2f} {20 * MM:.2f} re f\n0 G 0.8 w\n")
    out.append(f"{x0 * MM:.2f} {y0 * MM:.2f} m {(x0 + 100) * MM:.2f} {y0 * MM:.2f} l S\n")
    for k in range(11):
        tick = 4 if k % 5 == 0 else 2.5
        out.append(f"{(x0 + 10 * k) * MM:.2f} {y0 * MM:.2f} m {(x0 + 10 * k) * MM:.2f} {(y0 + tick) * MM:.2f} l S\n")
    out.append(_text(x0, y0 + 6, "100 mm - print at 100 % (actual size), check with a ruler", 6, 0))
    # grey step wedge, bottom right: 11 steps from white to black
    sx, sy, sw = w - 12 - 11 * 8, 8, 8
    out.append(f"1 g {(sx - 3) * MM:.2f} {(sy - 5) * MM:.2f} {(11 * sw + 6) * MM:.2f} {20 * MM:.2f} re f\n")
    for k in range(11):
        out.append(f"{1 - k / 10:.2f} g {(sx + k * sw) * MM:.2f} {sy * MM:.2f} {sw * MM:.2f} {8 * MM:.2f} re f\n")
    out.append(_text(sx, sy + 10, "step wedge (exposure and contrast)", 6, 0))
    # tilted squares (5 degrees) in two corners: slanted edges for the sharpness measurement
    for cx, cy in ((22, h - 22), (w - 22, h - 22)):
        a = math.radians(5)
        pts = [(cx + dx * math.cos(a) - dy * math.sin(a), cy + dx * math.sin(a) + dy * math.cos(a))
               for dx, dy in ((-8, -8), (8, -8), (8, 8), (-8, 8))]
        out.append(f"1 g {(cx - 12) * MM:.2f} {(cy - 12) * MM:.2f} {24 * MM:.2f} {24 * MM:.2f} re f 0 g\n")
        out.append(f"{pts[0][0] * MM:.2f} {pts[0][1] * MM:.2f} m " + " ".join(f"{x * MM:.2f} {y * MM:.2f} l" for x, y in pts[1:]) + " h f\n")
    out.append("Q\n")
    return "".join(out)


def build(path: str | Path, size: str = "a3") -> Path:
    """Writes the calibration mat as PDF (landscape) and returns the path."""
    w, h = SIZES[size]
    pdf = pikepdf.new()
    font = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica))
    cs = pdf.make_stream(content(w, h).encode("latin-1"))
    page = pikepdf.Dictionary(Type=pikepdf.Name.Page, MediaBox=[0, 0, w * MM, h * MM], Contents=cs,
                              Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font)))
    pdf.pages.append(pikepdf.Page(page))
    pdf.docinfo["/Title"] = f"jansbookscanner calibration mat ({size.upper()}, 10 mm grid)"
    path = Path(path)
    pdf.save(path)
    return path
