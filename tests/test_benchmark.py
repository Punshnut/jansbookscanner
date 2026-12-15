"""Reading benchmark: figures per page and the comparison between runs."""
import shutil
import tempfile
from pathlib import Path

from bookscan.core.project import Project
from bookscan.output import benchmark
from bookscan.text import ocr as O

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


def hocr(words):
    spans = " ".join(f"<span class='ocrx_word' title='bbox {10 + 60 * i} 10 {60 + 60 * i} 40; x_wconf {c}'>{w}</span>" for i, (w, c) in enumerate(words))
    return f"<html><body><div class='ocr_page' title='bbox 0 0 2000 400'><span class='ocr_line' title='bbox 10 10 1990 40'>{spans}</span></div></body></html>"


GOOD = [(w, 96) for w in "dieser wunderbare satz steht oft genug damit alle woerter bekannt sind weil sie mehrfach vorkommen".split()]
BAD = [("xqzvt", 40), ("kkjhg", 35), ("wwrtz", 30)] * 6
tmp = Path(tempfile.mkdtemp())
try:
    p = Project.create("bm", base=tmp, layout="single")
    d = p.root / "cache" / "ocr"
    d.mkdir(parents=True, exist_ok=True)
    (d / "a.hocr").write_text(hocr(GOOD * 2))
    (d / "b.hocr").write_text(hocr(GOOD * 2))
    (d / "c.hocr").write_text(hocr(BAD))
    (d / "t.hocr").write_text(hocr(GOOD[:3]))                  # too few words: a title page, not measured
    r = benchmark.run(p, "first")
    s = r["now"]
    check("three text pages are measured, the title page is not", s["pages"] == 3, s)
    check("weak page is counted", s["weak"] == 1 and s["conf_p10"] < 60, s)
    check("no run before: no comparison line", r["before"] is None and len(benchmark.delta(s, None)) == 1)
    (d / "c.hocr").write_text(hocr(GOOD * 2))                  # the weak page now reads well
    r2 = benchmark.run(p, "better")
    check("second run compares with the first", r2["before"]["label"] == "first" and r2["now"]["conf_mean"] > s["conf_mean"] and r2["now"]["weak"] == 0, r2)
    line = benchmark.delta(r2["now"], r2["before"])[1]
    check("comparison line shows the gain", "weak pages -1" in line and "(first)" in line, line)
    check("nothing recognised: says so", "export the project first" in benchmark.delta(None, None)[0])
    p.db.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
