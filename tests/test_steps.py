"""Work in small steps: timed, paused, cancelled, estimated; a part can be done again; readings are remembered."""
import sys
import tempfile
import threading
import time
from pathlib import Path

from bookscan.core import progress as PG, redo
from bookscan.core.memo import Memo, key
from bookscan.core.project import Project
from bookscan.output.export import _blocks

ok = True
PG.TRUST_UNITS = 3        # the pace of a run counts alone after three units here (in use: 25), so that five short units are enough to measure it


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


seen = []
PG.meter.reset()
PG.callback = lambda s, d, n: seen.append(d)
state = {"paused": False, "stop": False}
PG.paused, PG.stopped = lambda: state["paused"], lambda: state["stop"]
for i in range(5):
    time.sleep(0.15)
    PG.report("OCR", i, 10)
rate = PG.meter.rate("OCR", {})
check("time per unit is measured", 0.1 < rate < 0.3, rate)
state["paused"] = True
threading.Timer(0.6, lambda: state.update(paused=False)).start()
t0 = time.monotonic()
PG.report("OCR", 5, 10)
check("a paused job waits between two units", time.monotonic() - t0 > 0.5)
check("waiting does not count as work", PG.meter.rate("OCR", {}) < 0.3, PG.meter.rate("OCR", {}))
pct, left = PG.Track({"OCR": 10, "PDF gray": 10}, {"PDF gray": 1.0}).see("OCR", 5, 10)
check("time left: the rest of this stage and the later ones", 10 < left < 13 and 0 < pct < 100, (left, pct))
state["stop"] = True
try:
    PG.report("OCR", 6, 10)
    check("a cancelled job stops at the next unit", False)
except PG.Cancelled:
    check("a cancelled job stops at the next unit", True)
PG.callback, PG.paused, PG.stopped = None, lambda: False, lambda: False

with tempfile.TemporaryDirectory() as tmp:
    p = Project.create("Steps", Path(tmp), layout="double")
    sid = p.start_session("manual", "double")
    for _ in range(3):
        p.add_capture(b"x", sid, "manual", "double", {})
    check("pages as ranges", redo.positions(p, "1,3-4,99") == [1, 3, 4])
    for d, names in (("geometry", ["s000001.json", "s000002.json"]), ("render", ["s000001_L.json", "s000001_L_color.jpg", "s000002_L.json"]), ("ocr", ["s000001_L.hocr", "s000002_L.hocr"])):
        (p.root / "cache" / d).mkdir(parents=True, exist_ok=True)
        for n in names:
            (p.root / "cache" / d / n).write_text("x")
    redo.forget(p, [1], "render")
    left = sorted(f.name for f in (p.root / "cache").rglob("*") if f.is_file())
    check("redo from render: that page's renderings and text, nothing else", left == ["s000001.json", "s000002.json", "s000002_L.hocr", "s000002_L.json"], left)
    redo.forget(p, [1], "geometry")
    check("redo from geometry takes the straightening too", not (p.root / "cache" / "geometry" / "s000001.json").exists())
    calls = []
    m = Memo(p.root / "cache" / "reads")
    for _ in range(2):
        m.get(key("t", b"pixels", "deu"), lambda: calls.append(1) or ["word"])
    check("the same piece is read once", len(calls) == 1 and m.hits == 1)
    check("another piece is read anew", m.get(key("t", b"other", "deu"), lambda: ["new"]) == ["new"])

blocks = _blocks(list(range(60)), 25, {10, 40})
check("PDF blocks begin with the chapters", [a for a, _ in blocks] == [0, 10, 35, 40], [a for a, _ in blocks])
check("and hold every page once", [x for _, b in blocks for x in b] == list(range(60)))
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
