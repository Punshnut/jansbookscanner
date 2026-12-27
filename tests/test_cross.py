"""Reading across scans: pages of two scans are matched by their rare words; an unsure word is taken from the surer reading."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.text import cross  # noqa: E402
from bookscan.text.ocr import _Hocr  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("OK   " if cond else "FAIL ") + name, "" if cond else info)


def page(words):
    h = _Hocr()
    h.words = [(w, c, 0, 0, 1, 1) for w, c in words]
    h.lines = [{"bbox": (0, 0, 1, 1), "words": [w for w, _ in words], "confs": [c for _, c in words], "par": 0}]
    return h


text = "harbour lighthouse evening mariner captain voyage anchored shipwreck lantern horizon".split()
a = page([(w, 95) for w in text])
b = page([(w, 95) for w in text])
a.words[3] = ("rnariner", 41, 0, 0, 1, 1)
a.lines[0]["words"][3], a.lines[0]["confs"][3] = "rnariner", 41
other = page([(w, 96) for w in "garden orchard blossom cherry meadow village chapel bakery mill river".split()])
m = cross.match({"s1": a}, {"t1": b, "t2": other})
check("the same page is found by its rare words", m == {"s1": "t1"}, m)
check("an unsure word is taken from the surer reading", cross.improve(a, b) == 1 and a.lines[0]["words"][3] == "mariner" and a.words[3][1] == 95)
c = page([(w, 90) for w in text])
d = page([(w, 70) for w in text])
d.words[2] = ("evenlng", 50, 0, 0, 1, 1)
check("a surer own reading is kept", cross.improve(c, d) == 0 and c.words[2][0] == "evening")
check("a page that is not in the other scan has no match", cross.match({"s1": a}, {"t2": other}) == {})
import json, tempfile  # noqa: E401
root = Path(tempfile.mkdtemp())
(root / "cache").mkdir()
(root / "cache" / cross.PAIRS).write_text(json.dumps({"Book_scan2": {"s000001_L": "s000004_R"}}))
check("where a page stands in the other scan is found", cross.pairs_of(root, "s000001_L") == [{"name": "Book_scan2", "key": "s000004_R"}] and cross.pairs_of(root, "s000009_L") == [])
sys.exit(0 if ok else 1)
