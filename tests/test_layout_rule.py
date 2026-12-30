"""A book held by the line under its running head: the same height, size and place on every page, however the single page was straightened; the text layer follows a page with a height of its own."""
import copy
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pikepdf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bookscan.imaging import layout as L  # noqa: E402
from bookscan.output import export as E  # noqa: E402
from bookscan.output import verify as V  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


def page(i, size=1.0, tall=1.0, crop=0):
    """Page i as the straightening leaves it: `size` how large it came out, `tall` how much too tall, `crop` pixels missing on the left."""
    part = "L" if i % 2 else "R"
    x = lambda v: int(round(v * size)) - crop      # noqa: E731
    y = lambda v: int(round(v * size * tall))      # noqa: E731
    m = {"W": x(1760), "H": y(2500), "ptype": "text", "mode": "normal", "pitch": 50.0 * size * tall, "phase": 0.0,
         "text_box": [x(220), y(180), x(1540), y(2200)], "header": None, "folio": [x(240), y(2380), x(300), y(2410)], "image_boxes": [[x(220), y(120), x(1540), y(128)]]}
    p = NS(key=f"s{i:06d}_{part}", part=part, overrides={}, capture_id=i, sort_key=i)
    return p, {"ok": True, "measure": m, "model": {"edges": {"top": True, "bottom": True, "outer": True, "spine": True}}}


rng = np.random.default_rng(3)
pages, feats = [], {}
for i in range(60):
    p, f = page(i, 1.0 + 0.12 * i / 60 + rng.normal(0, 0.004), 1.0 + (0.04 if i % 7 == 3 else 0.0), int(rng.integers(0, 60)))
    pages.append(p)
    feats[p.key] = f
m = feats[pages[20].key]["measure"]
m["image_boxes"], m["header"] = [[m["text_box"][0] + 300, 130, m["text_box"][2], 140]], None            # a line found only in part
feats[pages[31].key]["measure"]["image_boxes"].insert(0, [300, 10, 1500, 50])                                # a line of the mat above the page
feats[pages[33].key]["measure"]["text_box"][1] = -60                                                         # dirt above the head
feats[pages[40].key]["measure"]["image_boxes"] = []                                                          # no line at all


def stands(lay, key, box):
    return L._on_sheet(lay["place"][key], box)


lay = L.book_layout(pages, copy.deepcopy(feats), 254.0)
at = np.array([stands(lay, p.key, feats[p.key]["measure"]["text_box"]) for p in pages])
foot = np.array([stands(lay, p.key, feats[p.key]["measure"]["folio"])[1] for p in pages])
wide = at[:, 2] - at[:, 0]
check("every page is set in the same size", wide.max() / wide.min() < 1.02, (wide.min().round(), wide.max().round()))
check("the column stands on one place", np.ptp(at[:, 0]) < 25, np.ptp(at[:, 0]).round(1))
lines = [stands(lay, p.key, feats[p.key]["measure"]["image_boxes"][-1])[1] for p in pages if feats[p.key]["measure"]["image_boxes"] and p is not pages[20]]
check("the line has one height, left and right", np.ptp(lines) < 5, np.ptp(lines).round(1))
check("so has the page number, on the pages that came out too tall as well", np.ptp(foot) < 15, np.ptp(foot).round(1))
check("only those have a height of their own", 5 <= sum("scale_y" in pl for pl in lay["place"].values()) <= 30, sum("scale_y" in pl for pl in lay["place"].values()))
none = {k: {**f, "measure": {**f["measure"], "image_boxes": []}} for k, f in feats.items()}
check("a book without the line is left to the other way", L._hold_by_rule({"L": [p for p in pages if p.part == "L"], "R": [p for p in pages if p.part == "R"]}, none) is None)
frame = {"H": 2500, "W": 1760, "image_boxes": [[200, 300, 1550, 308], [200, 308, 1550, 800]]}
check("the upper edge of a figure is not the line", L._rule_of(frame) is None)

# print beyond the sheet: the words say it, not the box
sheet = {"canvas": [1000, 1500], "place": {"a": {"scale": 1.0, "dx": 0.0, "dy": -100.0}}}
f = {"measure": {"W": 1000, "H": 1700, "text_box": [50, 20, 900, 1400], "ptype": "text", "mode": "normal"}}
words = [("Wort", 90, 100, 200 + 40 * k, 200, 230 + 40 * k) for k in range(30)]
check("dirt above the page is no lost print", V._print_outside(f, sheet, "a") and V._print_outside(f, sheet, "a", NS(words=words + [("12", 90, 100, 20, 130, 50)] * 3, page=(0, 0, 1000, 1700))) is None)
check("words beyond the foot are", V._print_outside(f, sheet, "a", NS(words=words + [("unten", 90, 100, 1610, 200, 1640)] * 2, page=(0, 0, 1000, 1700))))

# the invisible text lies on the print, also on a page with a height of its own
with tempfile.TemporaryDirectory() as d:
    t = pikepdf.new()
    t.add_blank_page(page_size=(300, 400))
    t.pages[0].contents_add(b"0 0 300 400 re f")
    t.save(Path(d) / "t.pdf")
    out = pikepdf.new()
    out.add_blank_page(page_size=(360, 500))
    E._overlay_text(out, {"textpdf": str(Path(d) / "t.pdf"), "flat_size": (1000, 1400), "place": {"scale": 1.0, "scale_y": 0.9, "dx": 10.0, "dy": 20.0}}, (1200, 1500), 254.0)
    pt = 72 / 254
    a = [float(v) for op in pikepdf.parse_content_stream(out.pages[0]) if str(op.operator) == "cm" for v in op.operands]
    check("its frame is the frame of the page", np.allclose([a[0] * 300, a[3] * 400, a[4], a[5]], [1000 * pt, 1260 * pt, 10 * pt, (1500 - 20 - 1260) * pt], atol=0.01), a)

# a spine held up to the camera gets the height of the cover, its text layer with it; the pages and the pixels stay
def part(key, h):
    return {"key": key, "flat_size": (300, h), "place": {"scale": 1.0, "dx": 0.0, "dy": 0.0, "canvas": [300, h]}, "renders": {"color": key, "dpi_color": 400.0}}


roles = ["cover", None, "spine", "spine"]
made = E._true_height([part("c", 2700), part("p", 2600), part("s", 5400), part("t", 1700)], roles, 2600)
check("a spine is as high as its cover, a piece of it shrinks with it", [e["renders"]["dpi_color"] for e in made] == [400, 400, 800, 800], made)
check("its text lies on the smaller page", np.allclose(E._page_rect(made[2], (300, 2600), 254.0), [0, 0, 300 * pt / 2, 2700 * pt]))
check("half a spine is not stretched", "nearer" not in E._true_height([part("c", 2700), part("s", 1700)], ["cover", "spine"], 2600)[1])
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
