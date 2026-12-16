"""Lines whose words at the fold cannot be read are reported; an ordinary page is not."""
from types import SimpleNamespace

from bookscan.output.verify import fold_findings

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


def page(unsure_end: int, part: str = "L"):
    """20 full lines of a 1000 px wide page; in the first `unsure_end` of them the word at the fold is unsure."""
    lines = []
    for i in range(20):
        confs = [92] * 8
        if i < unsure_end:
            confs[-1 if part == "L" else 0] = 30
        lines.append({"bbox": (80, 40 * i, 920, 40 * i + 30), "words": ["w"] * 8, "confs": confs})
    return SimpleNamespace(page=(0, 0, 1000, 1400), lines=lines)


check("an ordinary page is quiet", fold_findings(page(1), "L") == [])
check("lost line ends on a left page are reported", fold_findings(page(9), "L")[0][1] == "text_lost_at_fold")
check("lost line starts on a right page are reported", fold_findings(page(9, "R"), "R")[0][2]["pct"] == 45.0)
check("a single sheet has no fold", fold_findings(page(9), "F") == [])
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
