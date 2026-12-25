#!/usr/bin/env python3
"""Draws the wordmarks "jbs" and "jansbookscanner" as SVG outlines (no text, no font needed to show them) from Libertinus Serif Bold, which is
free (SIL Open Font License, bundled in bookscan/fonts). The outlines use `currentColor`, so the colour comes from the page.

    python3 scripts/make_wordmark.py        writes bookscan/web/wordmark-jbs.svg and wordmark.svg (colour from the page) and, for the README
                                            on GitHub (which cannot pass a colour into an image), assets/wordmark-light.svg and wordmark-dark.svg
"""
from __future__ import annotations

from pathlib import Path

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent.parent
FONT = ROOT / "bookscan" / "fonts" / "LibertinusSerif-Bold.ttf"


def outline(text: str, tracking: int = 0) -> tuple[str, float, float, float, float]:
    """(path data, x0, y0, width, height) of the text, y down, in font units."""
    font = TTFont(FONT)
    cmap, glyphs, hmtx = font.getBestCmap(), font.getGlyphSet(), font["hmtx"]
    x, parts, box = 0, [], [1e9, 1e9, -1e9, -1e9]
    for ch in text:
        name = cmap[ord(ch)]
        pen = SVGPathPen(glyphs)
        glyphs[name].draw(TransformPen(pen, (1, 0, 0, -1, x, 0)))        # flip: font units go up, SVG goes down
        parts.append(pen.getCommands())
        bp = BoundsPen(glyphs)
        glyphs[name].draw(TransformPen(bp, (1, 0, 0, -1, x, 0)))
        if bp.bounds:
            box = [min(box[0], bp.bounds[0]), min(box[1], bp.bounds[1]), max(box[2], bp.bounds[2]), max(box[3], bp.bounds[3])]
        x += hmtx[name][0] + tracking
    return " ".join(p for p in parts if p), box[0], box[1], box[2] - box[0], box[3] - box[1]


def write(text: str, target: Path, label: str, color: str = "currentColor") -> None:
    d, x0, y0, w, h = outline(text)
    pad = 0.04 * h
    target.write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x0 - pad:.0f} {y0 - pad:.0f} {w + 2 * pad:.0f} {h + 2 * pad:.0f}" role="img" aria-label="{label}">'
        f'<title>{label}</title><path fill="{color}" d="{d}"/></svg>\n', encoding="utf-8")
    print("wrote", target)


def sprite() -> str:
    """The wordmarks as <symbol>s for the web page (inline, so that they take the colour of the text around them: `fill: currentColor`)."""
    out = []
    for sid, text in (("wm-jbs", "jbs"), ("wm-full", "jansbookscanner")):
        d, x0, y0, w, h = outline(text)
        pad = 0.04 * h
        out.append(f'<symbol id="{sid}" viewBox="{x0 - pad:.0f} {y0 - pad:.0f} {w + 2 * pad:.0f} {h + 2 * pad:.0f}"><path d="{d}"/></symbol>')
    return '<svg width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false">' + "".join(out) + "</svg>"


def put_sprite() -> None:
    """Writes the sprite into index.html between the two marker comments."""
    f = ROOT / "bookscan" / "web" / "index.html"
    s = f.read_text(encoding="utf-8")
    a, b = s.index("<!--wordmarks-->"), s.index("<!--/wordmarks-->")
    f.write_text(s[:a] + "<!--wordmarks-->" + sprite() + s[b:], encoding="utf-8")
    print("wrote the wordmark sprite into", f)


if __name__ == "__main__":
    put_sprite()
    write("jbs", ROOT / "bookscan" / "web" / "wordmark-jbs.svg", "jbs")
    write("jansbookscanner", ROOT / "bookscan" / "web" / "wordmark.svg", "jansbookscanner")
    (ROOT / "assets").mkdir(exist_ok=True)
    write("jansbookscanner", ROOT / "assets" / "wordmark-light.svg", "jansbookscanner", "#1d2433")        # for a light page: the ink of the interface
    write("jansbookscanner", ROOT / "assets" / "wordmark-dark.svg", "jansbookscanner", "#ebe6da")         # for a dark page: its paper white
