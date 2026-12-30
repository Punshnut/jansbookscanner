"""Notes that need nothing from the user are settled by jbs and logged, not shown as findings."""
import os
import sys
import tempfile
from pathlib import Path

os.environ["JBS_HOME"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bookscan.core import autofix as AF  # noqa: E402
from bookscan.output.verify import Issue  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info if not cond else "")


def issue(code, sev, pos=1, **params):
    return Issue(pos, f"s{pos:06d}_L", pos, sev, code, code, "", None, {}, params)


items = [issue("gutter_corrected", "info", 1, variant="edge"), issue("fragments_removed", "info", 2), issue("fragments_left", "info", 3),
         issue("fragments_left", "warn", 4), issue("light_changed", "warn", 5, b=186, ref=183), issue("light_changed", "warn", 6, b=150, ref=183),
         issue("object_on_text", "warn", 7, pct=9)]
shown, notes = AF.split(items)
check("the notes jbs settled are taken out of the findings", [i.code for i in shown] == ["fragments_left", "light_changed", "object_on_text"] and [i.pos for i in shown] == [4, 6, 7], [(i.code, i.pos) for i in shown])
check("each one says what was done", len(notes) == 4 and all(n["what"] for n in notes), notes)
more = [issue("size_deviates", "warn", 8, same_type_area=True), issue("size_deviates", "warn", 9), issue("cropped", "warn", 10, margin_ok=True), issue("cropped", "warn", 11, sides="left"),
        issue("few_lines", "warn", 12, lines_ok=True), issue("few_lines", "warn", 13, n=2)]
shown2, notes2 = AF.split(more)
check("size, border and few lines are settled only where the facts say so", [i.pos for i in shown2] == [9, 11, 13] and len(notes2) == 3, [i.pos for i in shown2])
# the facts themselves
from bookscan.output import verify as V  # noqa: E402
tb = [100, 200, 1500, 2400]
feats = {f"s{n:06d}_L": {"ok": True, "measure": {"ptype": "text", "mode": "normal", "text_box": tb, "W": 1700, "H": 2700, "edges": {}}} for n in range(1, 13)}
sample = [Issue(1, "s000001_L", 1, "warn", "cropped", "x", "", None, {}, {"sides": "left, bottom"}), Issue(2, "s000002_L", 2, "warn", "size_deviates", "x", "", None, {}, {})]
V.annotate(sample, feats)
check("a cut border with the print well inside is marked", sample[0].params.get("margin_ok") is True, sample[0].params)
check("a sheet with the usual type area is marked", sample[1].params.get("same_type_area") is True, sample[1].params)
feats["s000001_L"]["measure"]["text_box"] = [20, 200, 1500, 2400]
sample = [Issue(1, "s000001_L", 1, "warn", "cropped", "x", "", None, {}, {"sides": "left, bottom"})]
V.annotate(sample, feats)
check("print close to the cut border is not marked", not sample[0].params.get("margin_ok"), sample[0].params)
root = Path(tempfile.mkdtemp())
(root / "cache").mkdir()


class P:
    pass


P.root = root
AF.save(P, notes)
s = AF.summary(root)
check("the summary counts by kind", sum(e["count"] for e in s) == 4 and any(e["code"] == "light_changed" for e in s), s)
check("the report says it once", len(AF.lines(root)) == 1 and "4 notes" in AF.lines(root)[0], AF.lines(root))
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)

# measured, not guessed: squeezed letters, print taken away beside the type area, a finger that stayed
from types import SimpleNamespace as _NS

from bookscan.output import verify as _V


def _words(squeeze):
    ws = []
    for row in range(12):
        for k in range(6):
            wide = 60 * (squeeze if k == 5 else 1.0)
            ws.append(("Wort", 95, 100 + k * 80, 100 + row * 30, int(100 + k * 80 + wide), 120 + row * 30))
    return _NS(words=ws, page=(0, 0, 700, 1000), lines=[])


def _settled(code, params, light=None, hocr=None, picture=None):
    i = _V.Issue(1, "s000001_L", 1, "warn", code, "", "", None, {}, dict(params))
    _V.annotate([i], {"s000001_L": {"ok": True, "light": light or {}, "measure": {"W": 700, "H": 1000}}}, {"s000001_L": hocr} if hocr else {}, {"s000001_L": {"color": picture}} if picture else {})
    from bookscan.core import autofix as _AF
    return _AF.split([i])[0]


assert not _settled("text_compressed", {"pct": 30}, hocr=_words(1.0)) and _settled("text_compressed", {"pct": 30}, hocr=_words(0.6))
assert not _settled("print_removed", {"pct": 3}, light={"occluded_core": 0.0}) and _settled("print_removed", {"pct": 3}, light={"occluded_core": 0.1})
import tempfile as _T

import cv2 as _cv
import numpy as _np

with _T.TemporaryDirectory() as _d:
    _p = _np.full((1600, 1100, 3), 250, _np.uint8)
    _cv.ellipse(_p, (1060, 900), (90, 60), 0, 0, 360, (120, 150, 210), -1)
    _cv.imwrite(_d + "/p.jpg", _p)
    _left = _settled("print_removed", {"pct": 3}, light={"occluded_core": 0.0}, picture=_d + "/p.jpg")
assert [i.code for i in _left] == ["finger_left"]
print("ok   squeezed letters, print beside the type area, a finger that stayed")
