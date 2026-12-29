"""Time left and percentage of a job: measured against the plan of the start, steadied, and a repeated export does not count text it will not read."""
import json
import tempfile
from pathlib import Path

from bookscan.core import estimate as E
from bookscan.core import progress as PG

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("OK   " if cond else "FAIL ") + name, "" if cond else info)


hist = {"Dewarping pages": 1.0, "Rendering pages (3 variants)": 0.5, "OCR": 2.0, "Text and page numbers": 0.02}
at_most = {"Dewarping pages": 100, "Rendering pages (3 variants)": 100, "OCR": 100, "Text and page numbers": 200}
GEO, WEAK, DRAW, OCR, TEXT = "Dewarping pages", "Weak pages with neighbour model", "Rendering pages (3 variants)", "OCR", "Text and page numbers"

# the parts of the bar: they fill it, the short stages have room, a stage without work has none
book = {GEO: 760, DRAW: 760, OCR: 760, "Tables and formulas": 760, TEXT: 760, "PDF color": 760, "PDF gray": 760, "PDF bw": 760, "Full text and extras": 760}
sh = PG.shares({n: book.get(n, 0) * PG.SECONDS[n] for n in PG.PHASES})
check("the parts fill the bar", abs(sum(sh.values()) - 100) < 1e-6 and sh[WEAK] == 0, sh)
check("the end of the bar is not crowded: drawing the pages is over before two thirds", sh[GEO] + sh[DRAW] < 60 and sh["Full text and extras"] >= 8, sh)

# a run through: no step back, the end at 100, the time left follows what the stages really turn out to have to do
PG.meter.reset()
tr = PG.Track(at_most, hist)
check("before it starts: the whole plan", abs(tr.planned() - 354) < 1, tr.planned())
seq = []
for stage, total in ((GEO, 100), (DRAW, 100), (WEAK, 4), (DRAW, 40), (OCR, 100), (TEXT, 200)):
    for d in range(0, total + 1, max(1, total // 20)):
        seq.append((stage, total, d, *tr.see(stage, d, total)))
check("the percentage never falls back, also when a stage runs again", all(b[3] >= a[3] for a, b in zip(seq, seq[1:])))
check("it ends at 100 with nothing left", seq[-1][3:] == (100.0, 0.0), seq[-1])
again = next(x for x in seq if x[:3] == (DRAW, 40, 0))
check("a stage that runs again counts in the time left", abs(again[4] - (40 * 0.5 + 200 + 4)) < 1, again)
tr = PG.Track(at_most, hist)
check("few pages to draw: few to read", abs(tr.see(DRAW, 0, 5)[1] - (2.5 + 10 + 4)) < 0.1, tr.see(DRAW, 0, 5))
tr = PG.Track(at_most, hist, same_drawing=True)
PG.meter.again = [50, 0]
check("pages that come out of the straightening as they were are not drawn again", abs(tr.see(GEO, 50, 100)[1] - (50 + 4)) < 1, tr.see(GEO, 50, 100))
PG.meter.reset()
tr = PG.Track(at_most, hist, read_first=True)
for stage in (GEO, OCR, TEXT):
    tr.see(stage, 100, 100)
at, left = tr.see(DRAW, 0, 100)
check("a book that is read first: drawing has its own part after it", at < 75 and left > 50 and tr.number(DRAW) == 4 and tr.see(DRAW, 100, 100)[0] > at + 10, (at, left))


# the pace measured in the first units is noisy and counts only a little; later it counts alone
PG.meter.reset()
PG.meter.stages["Dewarping pages"] = {"first": 0, "done": 4, "total": 100, "at": 0, "waited": 0.0, "units": 4, "seconds": 40.0, "base": (0, 0.0)}      # 10 s per unit after four units: history says 1
r4 = PG.meter.rate("Dewarping pages", hist)
check("four units hardly move the rate", 1.0 < r4 < 2.5, r4)
PG.meter.stages["Dewarping pages"].update(units=60, seconds=120.0, done=60)
check("after many units the measured rate counts alone", abs(PG.meter.rate("Dewarping pages", hist) - 2.0) < 0.01, PG.meter.rate("Dewarping pages", hist))
check("this run is twice as slow as the history: the pace says so", 1.9 < PG.pace(hist) < 2.1, PG.pace(hist))
PG.meter.reset()


class Pg:
    def __init__(self, key):
        self.key = key


class Proj:
    def __init__(self, root, n, hocr):
        self.root, self._pages = root, [Pg(f"s{i:06d}_L") for i in range(n)]
        (root / "cache" / "ocr").mkdir(parents=True, exist_ok=True)
        for pg in self._pages[:hocr]:
            (root / "cache" / "ocr" / f"{pg.key}.hocr").write_text("x")

    def pages(self):
        return self._pages


def perf(root, fp, ocr_units):
    stages = [{"stage": "Dewarping pages", "units": 10, "seconds": 1, "per_unit": 0.1}] + ([{"stage": "OCR", "units": ocr_units, "seconds": 1, "per_unit": 0.1}] if ocr_units else [])
    (root / "cache" / "perf.json").write_text(json.dumps([{"at": "x", "fp": fp, "stages": stages}]))


with tempfile.TemporaryDirectory() as d:
    root = Path(d)
    p = Proj(root, 10, 10)
    check("a first run counts every page", E.expected_units(p, "export", {"force": True}, {}) == {"OCR": 10})
    perf(root, E.fingerprint(), 0)
    check("same image code, last run read nothing: nothing is expected", E.expected_units(p, "export", {"force": True}, {}) == {"OCR": 0})
    perf(root, E.fingerprint(), 10)
    check("same image code: the pictures are the same, the text is in the cache", E.expected_units(p, "export", {"force": True}, {}) == {"OCR": 0})
    p6 = Proj(Path(d) / "c", 10, 6)
    perf(Path(d) / "c", E.fingerprint(), 10)
    check("same image code: only pages without text are read", E.expected_units(p6, "export", {"force": True}, {}) == {"OCR": 4})
    perf(root, "old|code", 0)
    check("another version of the image code: every page", E.expected_units(p, "export", {"force": True}, {}) == {"OCR": 10})
    perf(root, "", 0)
    check("a run from before the marks that read nothing is trusted", E.expected_units(p, "export", {"force": True}, {}) == {"OCR": 0})
    check("reading again on request counts every page", E.expected_units(p, "export", {"redo_ocr": True}, {}) == {})
    q = Proj(Path(d) / "b", 10, 6)
    check("pages without text count, also without a force", E.expected_units(q, "export", {}, {}) == {"OCR": 4})
# the last stage grows with the book: one unit per page, so a small and a large book get their own share of the bar; the old per-six-steps average is dropped
tmp_hist = Path(tempfile.mkdtemp()) / "perf.json"
PG.history_file = lambda: tmp_hist                      # (never the real file of the computer)
tmp_hist.write_text(json.dumps({"Full text and extras": 6.556, "OCR": 0.5}), encoding="utf-8")
check("a history value of the old kind (seconds per six steps of a whole book) is left out", "Full text and extras" not in PG.history() and PG.history()["OCR"] == 0.5)
small = PG.Track({"OCR": 80, "Full text and extras": 80}, {"OCR": 0.5, "Full text and extras": 0.08}).cost
large = PG.Track({"OCR": 800, "Full text and extras": 800}, {"OCR": 0.5, "Full text and extras": 0.08}).cost
check("the share of the last stage is the same for a small and a large book", abs(small["Full text and extras"] / sum(small.values()) - large["Full text and extras"] / sum(large.values())) < 1e-9)
print("Result:", "all ok" if ok else "FAILURES")
raise SystemExit(0 if ok else 1)
