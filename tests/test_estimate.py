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
really = {**at_most, "OCR": 0}
PG.meter.reset()
left_most, pct_most = PG.estimate("Rendering pages (3 variants)", 100, 100, at_most, hist)
left_real, pct_real = PG.estimate("Rendering pages (3 variants)", 100, 100, really, hist)
check("the time left counts only the text that will really be read", abs(left_most - 204) < 1 and abs(left_real - 4) < 1, (left_most, left_real))
check("the percentage is still worked out from the counts at most (as before)", pct_most < pct_real and abs(pct_most - 100 * 150 / 354) < 0.2, (pct_most, pct_real))


# the percentage against a plan: no step back, also when a stage turns out larger than planned; one unit is worth a known step
planned = {"Dewarping pages": 100, "Rendering pages (3 variants)": 100, "OCR": 0, "Text and page numbers": 200}
pl = PG.Plan(planned, hist)
seq, went_back = [], False
last = -1.0
for stage, total in (("Dewarping pages", 100), ("Rendering pages (3 variants)", 100), ("OCR", 100), ("Text and page numbers", 200)):
    for d in range(0, total + 1, max(1, total // 20)):
        v = pl.percent(stage, d, total)
        went_back |= v < last - 0.05
        last = v
check("the percentage never falls back, also when text had to be read after all", not went_back)
check("it ends at 100", last == 100.0, last)
pl2 = PG.Plan(at_most, hist)
check("one unit of a stage is worth its share of the plan", abs(pl2.step("Dewarping pages", 100) - 100 * 100 / sum(pl2.cost.values()) / 100) < 0.001, pl2.step("Dewarping pages", 100))
check("a stage of the plan: the percentage at its end is the share so far", abs(pl2.percent("Dewarping pages", 100, 100) - 100 * 100 / sum(pl2.cost.values())) < 0.1)


# the pace measured in the first units is noisy and counts only a little; later it counts alone
PG.meter.reset()
PG.meter.stages["Dewarping pages"] = {"first": 0, "done": 4, "total": 100, "at": 0, "waited": 0.0, "units": 4, "seconds": 40.0, "base": (0, 0.0)}      # 10 s per unit after four units: history says 1
r4 = PG.meter.rate("Dewarping pages", hist)
check("four units hardly move the rate", 1.0 < r4 < 2.5, r4)
PG.meter.stages["Dewarping pages"].update(units=60, seconds=120.0, done=60)
check("after many units the measured rate counts alone", abs(PG.meter.rate("Dewarping pages", hist) - 2.0) < 0.01, PG.meter.rate("Dewarping pages", hist))
check("this run is twice as slow as the history: the pace says so", 1.9 < PG.pace(hist) < 2.1, PG.pace(hist))
left = PG.left_seconds("Dewarping pages", 60, 100, at_most, hist)
check("the time left: the rest of the stage at its pace, later stages stretched by the pace", abs(left - (40 * 2.0 + (100 * 0.5 + 100 * 2.0 + 200 * 0.02) * PG.pace(hist))) < 1, left)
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
small = PG.plan_of({"OCR": 80, "Full text and extras": 80}, {"OCR": 0.5, "Full text and extras": 0.08})
large = PG.plan_of({"OCR": 800, "Full text and extras": 800}, {"OCR": 0.5, "Full text and extras": 0.08})
check("the share of the last stage is the same for a small and a large book", abs(small["Full text and extras"] / sum(small.values()) - large["Full text and extras"] / sum(large.values())) < 1e-9)
print("Result:", "all ok" if ok else "FAILURES")
raise SystemExit(0 if ok else 1)
