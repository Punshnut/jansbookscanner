"""Placement of pages: type area on the same place (text) or following the paper edges (paper)."""
from bookscan.core.project import Page
from bookscan.imaging.layout import book_layout

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


def pg(i, part):
    return Page(id=i, capture_id=i, part=part, sort_key=float(i), label=None, label_conf=None, ptype="text", overrides={}, file="raw/x.jpg")


def feat(w, h, tb):
    return {"ok": True, "measure": {"W": w, "H": h, "ptype": "text", "text_box": tb, "pitch": 40.0, "mode": "normal"}, "model": {"edges": {"top": True, "bottom": True}}}


pages, feats = [], {}
for i in range(1, 13):
    part = "L" if i % 2 else "R"
    p = pg(i, part)
    pages.append(p)
    w = 1000 + (i % 4) * 12                                         # the paper is a little wider or narrower on every page
    tb = (110 + (i % 3) * 9, 150, w - 120 - (i % 5) * 6, 1850)       # and the type area sits a little differently in it
    feats[p.key] = feat(w, 2000, tb)
t = book_layout(pages, feats, 300.0, None, "text")
pp = book_layout(pages, feats, 300.0, None, "paper")


def text_left(lay, p):
    pl = lay["place"][p.key]
    return pl["dx"] + feats[p.key]["measure"]["text_box"][0] * pl["scale"]


lefts_t = [text_left(t, p) for p in pages if p.part == "R"]
lefts_p = [text_left(pp, p) for p in pages if p.part == "R"]
check("text mode: the type area starts at nearly the same place on every right-hand page", max(lefts_t) - min(lefts_t) < 8, (min(lefts_t), max(lefts_t)))
check("paper mode: the type area moves with the margins of the print", max(lefts_p) - min(lefts_p) > 12, (min(lefts_p), max(lefts_p)))
check("paper mode: right-hand pages start at the left edge of the sheet", all(abs(pp["place"][p.key]["dx"]) < 1e-6 for p in pages if p.part == "R"))
check("paper mode: left-hand pages end at the right edge (gutter side)", all(abs(pp["place"][p.key]["dx"] + feats[p.key]["measure"]["W"] * pp["place"][p.key]["scale"] - pp["canvas"][0]) < 1.0 for p in pages if p.part == "L"))
check("paper mode: the sheet is large enough, nothing of the paper is cut", pp["canvas"][0] >= 1000 and pp["canvas"][1] >= 1900, pp["canvas"])
check("paper mode is marked in the layout", pp["crop_to"] == "paper" and all(v["anchor"] == "paper" for v in pp["place"].values()))
check("a canvas fixed earlier is kept if it fits", book_layout(pages, feats, 300.0, [pp["canvas"][0] + 5, pp["canvas"][1] + 5], "paper")["canvas"] == [pp["canvas"][0] + 5, pp["canvas"][1] + 5])
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
