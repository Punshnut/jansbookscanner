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
# a stretch of pages whose whole block of print sits 90 px lower (the book lay tilted): held by their text like the others
pages2, feats2 = [], {}
for i in range(1, 25):
    p = pg(100 + i, "R" if i % 2 == 0 else "L")
    pages2.append(p)
    shift = 90 if (i % 2 == 0 and 8 <= i <= 20) else 0
    feats2[p.key] = {"ok": True, "measure": {"W": 1000, "H": 2000, "ptype": "text", "text_box": (110, 150 + shift, 880, 1850 + shift), "pitch": 40.0, "mode": "normal"}, "model": {"edges": {"top": False, "bottom": False}}}
lay2 = book_layout(pages2, feats2, 300.0, None, "text")
tops = [feats2[p.key]["measure"]["text_box"][1] * lay2["place"][p.key]["scale"] + lay2["place"][p.key]["dy"] for p in pages2]
check("a stretch of pages with the print 90 px lower is held by its text", max(tops) - min(tops) < 25, (min(tops), max(tops)))
# the running head on one place, the body below it starting at different heights (a heading, a figure): the heads line up
pages3, feats3 = [], {}
for i in range(1, 25):
    p = pg(200 + i, "R" if i % 2 == 0 else "L")
    pages3.append(p)
    body = 250 + (i * 37) % 70                        # the first line of the body varies from page to page
    feats3[p.key] = {"ok": True, "measure": {"W": 1000, "H": 2000, "ptype": "text", "text_box": (110, 120, 880, 1850), "body_box": (110, body, 880, 1850),
                                              "header": [110, 120, 880, 146], "pitch": 40.0, "mode": "normal"}, "model": {"edges": {"top": False, "bottom": False}}}
lay3 = book_layout(pages3, feats3, 300.0, None, "text")
heads = [120 * lay3["place"][p.key]["scale"] + lay3["place"][p.key]["dy"] for p in pages3]
check("the running head stands on the same place of every page, whatever the body below it", max(heads) - min(heads) < 3, (min(heads), max(heads)))
# narrow blocks: an indented table goes where its page goes, not to the edge of the column (its page number went over the edge of the sheet);
# a block flush right is held by its right side
pages4, feats4 = [], {}
for i in range(1, 31):
    p = pg(300 + i, "L")
    pages4.append(p)
    w = 1000 + (i % 5) * 40                                         # outside a hand widens the cut now and then
    box = {12: (w - 640, 150, w - 160, 1200), 20: (w - 640, 150, w - 100, 1200)}.get(i, (w - 850, 150, w - 100, 1850))
    feats4[p.key] = feat(w, 2000, box)
lay4 = book_layout(pages4, feats4, 300.0, None, "text")
fold = {p.capture_id - 300: lay4["place"][p.key]["dx"] + feats4[p.key]["measure"]["W"] * lay4["place"][p.key]["scale"] for p in pages4}
check("a page with an indented table lies like its neighbours", abs(fold[12] - fold[11]) < 4 and abs(fold[20] - fold[19]) < 4, (fold[11], fold[12], fold[20]))
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
