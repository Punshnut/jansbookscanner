"""A paragraph edited as a whole: words taken out by hand leave the words and the lines, added words ride on a neighbour."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.text import ocr as O

fails = 0
def check(name, ok, detail=""):
    global fails
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f" -> {detail}"))
    fails += 0 if ok else 1

h = O._Hocr()
words = ["The", "quick", "brown", "fox", "jumps", "over"]
h.words = [(w, 90, 10 * i, 0, 10 * i + 8, 10) for i, w in enumerate(words)]
h.lines = [{"bbox": (0, 0, 30, 10), "words": words[:3], "confs": [90] * 3, "par": 1, "at": 0}, {"bbox": (30, 0, 60, 10), "words": words[3:], "confs": [90] * 3, "par": 1, "at": 3}]
fixes = {"1": ["quick", ""], "2": ["brown", "red brown"], "4": ["jumps", "leaps"]}
n = O.apply_manual(h, fixes)
check("corrections counted", n == 3, str(n))
check("the word taken out is gone from the words", [w[0] for w in h.words] == ["The", "red brown", "fox", "leaps", "over"], str([w[0] for w in h.words]))
check("and from the lines", h.lines[0]["words"] == ["The", "red brown"] and h.lines[1]["words"] == ["fox", "leaps", "over"], str(h.lines))
check("the lines still point at their words", h.lines[0]["at"] == 0 and h.lines[1]["at"] == 2, str([ln["at"] for ln in h.lines]))
check("confidences stay in step", len(h.lines[0]["confs"]) == 2 and len(h.lines[1]["confs"]) == 3)
print("Result:", "all ok" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
