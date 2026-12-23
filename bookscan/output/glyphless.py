"""An embedded font without any glyph shapes, for the invisible text layer. PDF/A wants every font embedded, and the text is never drawn
(render mode 3), so the shapes can be empty: only the characters (WinAnsi) and an advance of half an em for each stay. A few kilobytes."""
from __future__ import annotations

import io
from functools import lru_cache
from pathlib import Path

FONT = Path(__file__).resolve().parent.parent / "fonts" / "LibertinusSans-Regular.ttf"


@lru_cache(maxsize=1)
def font_bytes() -> bytes:
    from fontTools import subset
    from fontTools.ttLib import TTFont
    from fontTools.ttLib.tables._g_l_y_f import Glyph
    opts = subset.Options()
    opts.layout_features, opts.hinting, opts.name_IDs, opts.notdef_outline = [], False, [1, 2, 4, 6], False
    f = TTFont(str(FONT))
    sub = subset.Subsetter(opts)
    sub.populate(unicodes=[ord(bytes([b]).decode("cp1252", "ignore") or "?") for b in range(32, 256) if bytes([b]).decode("cp1252", "ignore")])
    sub.subset(f)
    upm = f["head"].unitsPerEm
    glyf = f["glyf"]
    for name in glyf.keys():
        glyf[name] = Glyph()
    for name in f["hmtx"].metrics:
        f["hmtx"].metrics[name] = (upm // 2, 0)
    for t in ("GSUB", "GPOS", "GDEF", "kern", "hdmx", "VDMX", "LTSH", "fpgm", "prep", "cvt "):
        if t in f:
            del f[t]
    out = io.BytesIO()
    f.save(out)
    return out.getvalue()


def make(pdf):
    """The font object (TrueType, WinAnsi, embedded) in `pdf`; every character is half an em wide, as the text layer assumes."""
    from pikepdf import Array, Dictionary, Name
    data = font_bytes()
    ff = pdf.make_stream(data)
    ff.Length1 = len(data)
    desc = pdf.make_indirect(Dictionary(Type=Name.FontDescriptor, FontName=Name("/JBSGlyphless"), Flags=32, FontBBox=Array([0, -200, 500, 800]), ItalicAngle=0,
                                        Ascent=800, Descent=-200, CapHeight=700, StemV=80, FontFile2=ff))
    return pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.TrueType, BaseFont=Name("/JBSGlyphless"), FirstChar=32, LastChar=255,
                                        Widths=Array([500] * 224), Encoding=Name.WinAnsiEncoding, FontDescriptor=desc))
