"""The development export tracker (the long record of exports): a finished job leaves one row, the rows add up, the summary has stages with core use."""
import json
import sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.core import timeline as TLN, tracker as TR

fails = 0
def check(name, ok, detail=""):
    global fails
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f" -> {detail}"))
    fails += 0 if ok else 1

root = Path(tempfile.mkdtemp())
rows = [{"t": 0, "ev": "start", "kind": "export", "at": "2026-12-27 01:00:00", "cpus": 8, "units": {"OCR": 100, "Dewarping pages": 50}},
        {"t": 0.1, "ev": "cb", "stage": "Dewarping pages", "done": 1, "total": 50}]
rows += [{"t": 0.25 * i, "ev": "s", "stage": "Dewarping pages", "load": 4.0, "scan": False} for i in range(2, 40)]
rows += [{"t": 10.0, "ev": "cb", "stage": "OCR", "done": 1, "total": 100}]
rows += [{"t": 10 + 0.25 * i, "ev": "s", "stage": "OCR", "load": 7.5, "scan": False} for i in range(1, 40)]
rows += [{"t": 20.0, "ev": "end", "state": "done", "seconds": 20.0}]
a = TLN.analyse(rows)
TR.record(root, rows, a, {"warn": 3})
TR.record(root, rows, a)
h = TR.history(root)
check("each finished job adds a row", len(h) == 2)
check("the row has the stages with seconds and core use", [s["stage"] for s in h[0]["stages"]] == ["Dewarping pages", "OCR"] and abs(h[0]["stages"][0]["core_use"] - 0.5) < 0.05, str(h[0]["stages"]))
check("busy and idle stages differ", h[0]["stages"][1]["core_use"] > h[0]["stages"][0]["core_use"])
check("the overlap guess is positive and below half the run", 0 < h[0]["overlap_guess_s"] <= 10, str(h[0]["overlap_guess_s"]))
check("findings and version are kept", h[0]["issues"] == {"warn": 3} and h[0]["version"])
check("an empty record writes nothing", (TR.record(root, [], {}) or True) and len(TR.history(root)) == 2)
prev = {"state": "done", "kind": "export", "pages": 100, "seconds": 200.0, "issues": {"warn": 10}, "stages": [{"stage": "Rendering pages (3 variants)", "cached_share": 0.0}]}
(root / "cache" / "export_history.jsonl").write_text(json.dumps(prev) + "\n", encoding="utf-8")
check("the same speed and findings raise nothing", TR.watch(root, 210, 100, {"warn": 11}) == [])
check("a clearly slower export is noted", [n["kind"] for n in TR.watch(root, 400, 100, {"warn": 10})] == ["slower"])
check("clearly more findings are noted", [n["kind"] for n in TR.watch(root, 200, 100, {"warn": 20})] == ["findings"])
prev["stages"][0]["cached_share"] = 0.9
(root / "cache" / "export_history.jsonl").write_text(json.dumps(prev) + "\n", encoding="utf-8")
check("no time comparison against a run that came from the cache", TR.watch(root, 400, 100, {"warn": 10}) == [])
print("Result:", "all ok" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
