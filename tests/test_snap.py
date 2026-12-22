"""A sheet close to a common book format is set to it (margin added or taken where the print leaves room), never stretched."""
import sys
from types import SimpleNamespace as NS

from bookscan.imaging import layout as L

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


DPI = 300.0
mm = DPI / 25.4


def book(w_mm, h_mm, margin_mm, n=24):
    """n text pages (alternating sides) of w x h mm, the type area inside a margin; both edges known."""
    W, H = int(w_mm * mm), int(h_mm * mm)
    m = int(margin_mm * mm)
    pages, feats = [], {}
    for i in range(n):
        part = "L" if i % 2 == 0 else "R"
        key = f"s{i // 2 + 1:06d}_{part}"
        pages.append(NS(key=key, part=part, capture_id=i // 2 + 1, overrides={}))
        feats[key] = {"ok": True, "model": {"edges": {"top": True, "bottom": True}},
                      "measure": {"W": W, "H": H, "ptype": "text", "mode": "normal", "pitch": 50, "text_box": [m, m, W - m, H - m],
                                  "print_box": [m, m, W - m, H - m], "turned": 0}}
    return pages, feats


pages, feats = book(149.0, 211.5, 14)                              # about A5, a little over
lay = L.book_layout(pages, feats, DPI, None, "text", "auto")
w_mm, h_mm = lay["canvas"][0] / mm, lay["canvas"][1] / mm
check("set to A5", lay["format"] == "a5" and abs(w_mm - 148) < 0.1 and abs(h_mm - 210) < 0.1, (lay["format"], w_mm, h_mm))
check("off leaves the measured size", L.book_layout(pages, feats, DPI, None, "text", "off")["format"] == "" )
pages, feats = book(149.0, 211.5, 0.5)                             # print right up to the edge: nothing may be cut
lay = L.book_layout(pages, feats, DPI, None, "text", "auto")
check("margin is not taken where there is none", lay["format"] == "" or lay["canvas"][0] >= int(149 * mm) - 2, lay["canvas"])
pages, feats = book(190.0, 255.0, 14)                              # nothing standard
check("no format near: untouched", L.book_layout(pages, feats, DPI, None, "text", "auto")["format"] == "")
pages, feats = book(176.5, 250.5, 14)
lay = L.book_layout(pages, feats, DPI, None, "text", "b5")
check("one format asked for by name", lay["format"] == "b5", lay["format"])
check("the type area stays centred", abs(lay["place"][pages[0].key]["dx"] + 14 * mm - (lay["canvas"][0] - (lay["place"][pages[0].key]["dx"] + (176.5 - 14) * mm))) < 3)
sys.exit(0 if ok else 1)
