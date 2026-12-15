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
print("Result:", "all ok" if ok else "FAILED")
raise SystemExit(0 if ok else 1)
_s = Smooth(); _s.tick(0.0)
_a = [_s.fade("x", True) or _s.tick(i * 0.1) and _s.fade("x", True) for i in range(1, 6)]
check("a layer fades in step by step", 0 < _s.alpha["x"] <= 1)
