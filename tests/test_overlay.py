"""The live overlay draws in all three styles, changes the picture and survives missing layers."""
import numpy as np

from bookscan.capture.overlay_draw import STYLES, Smooth, draw

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


base = np.full((540, 960, 3), 40, np.uint8)
data = {"book": [[.2, .15], [.8, .13], [.82, .85], [.18, .88]], "spine": [.5, .13, .5, .87], "objects": [[[.1, .5], [.16, .5], [.16, .58], [.1, .58]]]}
for st in STYLES:
    cfg = {"book": True, "objects": True, "spine": True, "style": st}
    out = draw(base.copy(), data, cfg, Smooth())
    check(f"style {st} draws", out.shape == base.shape and (out != base).any() and out.dtype == np.uint8)
none = draw(base.copy(), {"t": 0.0}, {"book": True, "objects": True, "spine": True, "style": "hud"}, Smooth())
check("nothing found: picture unchanged", (none == base).all())
off = draw(base.copy(), data, {"book": False, "objects": False, "spine": False, "style": "calm"}, Smooth())
check("all layers off: picture unchanged", (off == base).all())
sm = Smooth(0.3)
a = sm("k", [[0.2, 0.2]]); b = sm("k", [[0.3, 0.2]])
check("outline eases towards a new measurement", 0.2 < b[0][0] < 0.3, b)
check("a very different book is taken at once", sm("k", [[0.9, 0.9]])[0][0] == np.float32(0.9))
check("unknown style falls back to calm", (draw(base.copy(), data, {"book": True, "spine": True, "objects": True, "style": "nope"}, Smooth()) != base).any())
_s = Smooth(); _s.tick(0.0)
_a = [_s.fade("x", True) or _s.tick(i * 0.1) and _s.fade("x", True) for i in range(1, 6)]
check("a layer fades in step by step", 0 < _s.alpha["x"] <= 1)

# ---- what the live picture names (capture/look.py): a drawn double page on a dark mat, a clamp at its edge, a dark strip beside it, a hand
import cv2  # noqa: E402
from bookscan.capture.look import look  # noqa: E402


def table(hand=None):
    im = np.full((720, 960, 3), 38, np.uint8)
    cv2.rectangle(im, (130, 80), (830, 640), (236, 240, 240), -1)
    im[80:640, 474:488] = (np.abs(np.arange(14) - 7)[None, :, None] * 12 + 130).astype(np.uint8)
    for x in (180, 530):
        for y in range(130, 600, 14):
            for k in range(x, x + 250, 9):
                cv2.line(im, (k, y), (k + 5, y), (40, 40, 40), 3)
    cv2.rectangle(im, (105, 340), (150, 372), (30, 30, 200), -1)
    cv2.rectangle(im, (832, 90), (850, 600), (12, 12, 12), -1)
    if hand:
        cv2.fillPoly(im, [np.array(hand)], (120, 150, 205))
    return im


d = look(table(), details=True)
check("both pages are told apart, with their lines", [p["part"] for p in d["pages"]] == ["L", "R"] and all(25 <= p["lines"] <= 40 for p in d["pages"]), [p["lines"] for p in d["pages"]])
check("the clamp is a coloured thing, the dark strip beside the book is none", [o["kind"] for o in d["things"]] == ["coloured"], [(o["kind"], o["on"]) for o in d["things"]])
over = look(table([(560, 719), (560, 330), (620, 300), (690, 330), (700, 719)]))["things"]
check("a hand over the print is seen as one hand that covers print", [(o["kind"], o["on"]) for o in over if o["kind"] == "hand"] == [("hand", "print")], [(o["kind"], o["on"]) for o in over])
side = look(table([(959, 300), (822, 330), (815, 420), (959, 470)]))["things"]
check("a hand holding the edge covers no print", [o["on"] != "print" for o in side if o["kind"] == "hand"] == [True], [(o["kind"], o["on"]) for o in side])
check("a cover or a single sheet has no gutter", "spine" not in look(table(), spine=False, details=True))
again = look(table([(959, 300), (822, 330), (815, 420), (959, 470)]), before=d)
moved = look(np.roll(table(), 30, axis=1), before=d)
check("the gutter is taken over while the book lies still, and looked for again when it moved", again["fold"] is d["fold"] and moved["fold"] is not d["fold"] and 0.02 < moved["spine"][0] - d["spine"][0] < 0.045)


# ---- the outline follows the book: the dip at the gutter, rounded corners; neither a sleeve nor a hand pulls it along (capture/outline.py)
def spread(sleeve=False, hand=False, band=False):
    im = np.full((720, 960, 3), 12, np.uint8)
    x = np.arange(130, 831)
    dip = 26 * np.exp(-np.abs(x - 480) / 60.0)
    top, bottom = (80 + dip).astype(int), (640 - dip * 0.6).astype(int)
    for k, a, b in zip(x, top, bottom):
        im[a:b, k] = 225 - int(70 * np.exp(-abs(k - 480) / 8.0))
        if band:
            im[a:a + 24, k] = 105
    truth = np.zeros(im.shape[:2], np.uint8)
    truth[im[..., 0] > 60] = 1
    if sleeve:
        cv2.fillPoly(im, [np.array([(0, 560), (170, 610), (250, 645), (260, 719), (0, 719)])], (205, 200, 185))
    if hand:
        cv2.fillPoly(im, [np.array([(959, 380), (800, 400), (790, 450), (959, 560)])], (120, 150, 205))
    return im, truth


def apart(d, truth):
    """The share of the book by which the outline and the book differ."""
    m = np.zeros_like(truth)
    cv2.fillPoly(m, [(np.array(d["book"]) * [960, 720]).round().astype(np.int32)], 1)
    return float((m != truth).sum() / truth.sum())


for name, kw in (("the dip at the gutter", {}), ("a light sleeve that touches the page", {"sleeve": True}), ("a hand at the edge", {"hand": True}), ("a grey band across the head", {"band": True}),
                 ("sleeve, hand and band at once", {"sleeve": True, "hand": True, "band": True})):
    im, truth = spread(**kw)
    e = apart(look(im), truth)
    check(f"the outline lies on the book: {name}", e < 0.02, round(e, 4))
mat = np.full((720, 960, 3), 38, np.uint8)
mat[::22] = mat[:, ::22] = 150
check("an empty mat with its grid names nothing", look(mat, details=True) == {})


# ---- a closed book (capture/look_closed.py): a coloured cover on the grid, lying askew, with a clamp and a hand
def cover(colour, turn=8, clamp=False, hand=False, shine=False, dy=0):
    im = np.full((720, 960, 3), 38, np.uint8)
    im[::22] = im[:, ::22] = 150
    q = cv2.boxPoints(((480, 360 + dy), (300, 440), turn)).astype(np.int32)
    cv2.fillPoly(im, [q], colour)
    cv2.putText(im, "TITLE", (400, 330 + dy), 0, 1.6, (235, 235, 235), 4)
    if clamp:
        cv2.rectangle(im, (640, 385), (800, 412), (30, 30, 30), -1)
        cv2.rectangle(im, (612, 385), (640, 412), (30, 30, 200), -1)
    if hand:
        cv2.fillPoly(im, [np.array([(0, 300), (330, 330), (345, 380), (0, 420)])], (120, 150, 205))
    if shine:
        cv2.circle(im, (470, 420), 44, (215, 210, 205), -1)
        cv2.circle(im, (470, 420), 34, (255, 255, 255), -1)
        im = cv2.GaussianBlur(im, (5, 5), 0)
    return im, q / [960, 720]


def off(d, q):
    """The farthest corner, as a share of the picture."""
    return max(min(np.hypot(*(np.array(p) - r)) for p in d["book"]) for r in q)


for name, colour in (("blue", (130, 50, 35)), ("orange", (50, 120, 235)), ("white with a red band", (232, 232, 232))):
    im, q = cover(colour)
    if "band" in name:
        cv2.fillPoly(im, [np.array([q[0], q[1], q[1] + (q[2] - q[1]) * .3, q[0] + (q[3] - q[0]) * .3]).__mul__([960, 720]).astype(np.int32)], (40, 40, 190))
    d = look(im)
    check(f"a closed book is recognised by itself: {name}", d.get("closed") == "cover" and "spine" not in d and off(d, q) < 0.012 and abs(d["tilt"] - 8) < 1, (d.get("closed"), d.get("tilt")))
im, q = cover((34, 32, 32))
d = look(im, lies="cover")
check("a black cover is found where the grid is not, once somebody says that a cover lies there", d.get("closed") == "cover" and off(d, q) < 0.04, d.get("closed"))
im, q = cover((130, 50, 35), clamp=True, hand=True, shine=True)
d = look(im)
check("clamp, hand and reflection are told apart, and the outline stays", sorted((o["kind"], o["on"]) for o in d["things"]) == [("clamp", "edge"), ("glare", "print"), ("hand", "edge")] and off(d, q) < 0.015, [(o["kind"], o["on"]) for o in d["things"]])
check("a cover that reaches out of the picture says so", look(cover((130, 50, 35), dy=160)[0])["cut"] and not d["cut"])
check("a sheet in a book of single sheets is never a cover, an open book neither", "closed" not in look(cover((130, 50, 35))[0], lies="single") and "closed" not in look(table()))
check("somebody chose the spine: it is called one", look(cover((130, 50, 35))[0], lies="spine").get("closed") == "spine")
print("Result:", "all ok" if ok else "FAILED")
raise SystemExit(0 if ok else 1)
