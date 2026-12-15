"""Black point per page: steady inside one light, follows a stretch with other light, ignores pictures."""
from types import SimpleNamespace

from bookscan.imaging.pipeline import black_points

bad = 0


def check(n, ok):
    global bad
    print(("OK  " if ok else "FAIL"), n)
    bad += not ok


pages = [SimpleNamespace(key=f"p{i}") for i in range(60)]
steady = {p.key: 30.0 + (i % 3) for i, p in enumerate(pages)}
out = black_points(pages, steady, 31.0)
check("steady light: the book-wide value everywhere", set(out.values()) == {31.0})
step = {p.key: (30.0 if i < 30 else 48.0) for i, p in enumerate(pages)}
out = black_points(pages, step, 39.0)
check("a stretch in other light gets its own value", out["p2"] < 35 and out["p57"] > 43 and out["p2"] != out["p57"])
check("the change is local (no drift far from the step)", out["p0"] == out["p10"] or abs(out["p0"] - out["p10"]) < 1)
with_pic = {k: v for k, v in step.items() if k not in ("p5", "p6")}
out = black_points(pages, with_pic, 39.0)
check("pages without a measurement take their neighbours' value", "p5" in out and abs(out["p5"] - out["p4"]) < 1)
from bookscan.imaging.pipeline import tone_gains
feats = {}
for i, pg in enumerate(pages):
    warm = i >= 40                                       # a stretch scanned in warmer light
    feats[pg.key] = {"ok": True, "measure": {"ptype": "text"}, "light": {"tone": [0.80, 0.93, 1.0] if warm else [0.88, 0.96, 1.0]}}
feats["p3"]["measure"]["ptype"] = "image"
g = tone_gains(pages, feats)
check("a warmer stretch is pulled towards the common tone (blue up against red)", "p45" in g and "p10" not in g and g["p45"][0] > g["p45"][2])
check("the common tone stays as it is", "p5" not in g and "p20" not in g)
check("gains stay within 10 percent and below white", all(0.9 <= x <= 1.0 + 1e-9 for v in g.values() for x in v))
check("a picture page is left alone", "p3" not in g)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(1 if bad else 0)
