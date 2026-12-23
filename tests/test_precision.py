"""Equal precision: blocks from chapters or by page count, a stretch that stands out is named, and becomes findings of the check list."""
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.output import precision as PR  # noqa: E402
from bookscan.output import verify as V  # noqa: E402

pages = [types.SimpleNamespace(key=f"s{i}", capture_id=i, label=str(i), file=f"raw/s{i}.jpg") for i in range(1, 61)]
checks = [("blocks of 25 without chapters", PR.blocks(60, None) == [(1, 25, ""), (26, 50, ""), (51, 60, "")]),
          ("blocks from three chapters", PR.blocks(60, [(1, "A"), (20, "B"), (40, "C")]) == [(1, 19, "A"), (20, 39, "B"), (40, 60, "C")]),
          ("fewer than three chapters: blocks of pages", len(PR.blocks(60, [(10, "A")])) == 3)]
res = {"book": {"conf": 0.92, "top_mm": 20, "rms": 0.7, "issues_per_page": 0.3},
       "blocks": [{"first": 1, "last": 20, "title": "", "pages": 20, "conf": 0.93, "top_dev_mm": 0.5, "rms": 0.7, "issues_per_page": 0.2, "flags": []},
                  {"first": 21, "last": 40, "title": "B", "pages": 20, "conf": 0.7, "top_dev_mm": 6.0, "rms": 0.7, "issues_per_page": 0.2, "flags": ["read", "placed"]}]}
got = PR.as_issues(res, pages, Path("/x"), V.describe, V.Issue)
checks += [("two findings for the stretch", [i.code for i in got] == ["uneven_read", "uneven_placed"]), ("at its first page, as a hint", all(i.pos == 21 and i.severity == "info" for i in got)),
           ("the text names the numbers", "70 %" in got[0].message and "6.0 mm" in got[1].message), ("markdown lists the stretch", any("type area off" in line for line in PR.markdown(res)))]
bad = 0
for name, ok in checks:
    print("OK  " if ok else "FAIL", name)
    bad += not ok
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
