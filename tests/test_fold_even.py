"""Choosing between fold candidates: two pages of print are as wide as each other; a map, a flap or a blank page may be of any width.
And the chip that says what the scan does must not take the layout of a card with the same class name.
Run: python -m tests.test_fold_even"""
import re
import sys
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np  # noqa: E402

from bookscan.imaging import pipeline as P  # noqa: E402

bad = 0


def check(name: str, ok: bool, detail=""):
    global bad
    bad += not ok
    print("OK  " if ok else "FAIL", name, "" if ok else f"-> {detail}")


def chosen(tries: list[tuple[float, float]], lines=(30, 30)) -> int:
    """Which candidate wins when the tries come out with these (cut, imbalance)."""
    cands = [(0.0, float(i), 1.0, "fold" if not i else "edge") for i in range(len(tries))]
    P.G.capture_spine_candidates = lambda img: cands
    P._sideways = lambda stage: False
    page = [None, np.zeros((4, 4, 3), np.uint8), None, 0, None]

    def attempt(img, keys, layout, settings, priors, cand):
        i = int(cand[1])
        cut, imb = tries[i]
        return cut + max(0, imb - 0.25), [NS(ok=True, n_lines=n) for n in lines], i, None, [page, page], {"cut": cut, "imbalance": imb}
    P._try_gutter = attempt
    return P._fit_gutter(None, ["a_L", "a_R"], "double", {}, None)[0][2]


check("an even fold replaces one that gives a page a strip of its neighbour", chosen([(0.0, 0.62), (0.01, 0.08)]) == 1)
check("one that cuts print does not, the next one may", chosen([(0.0, 0.6), (0.04, 0.08), (0.0, 0.02)]) == 2)
check("without a better one the fold that was seen stays", chosen([(0.0, 0.4), (0.0, 0.35), (0.3, 0.0), (0.0, 0.3)]) == 0)
check("a map or a flap beside a blank page keeps its width", chosen([(0.0, 0.56), (0.0, 0.02)], lines=(0, 25)) == 0)
check("even pages are not tried a second time", chosen([(0.0, 0.1), (0.0, 0.0)]) == 0)

web = Path(__file__).resolve().parent.parent / "bookscan" / "web"
css = re.sub(r"/\*.*?\*/", "", (web / "style.css").read_text(encoding="utf-8"), flags=re.S)
body = re.search(r"function paintActivity\(\).*?\n}", (web / "work.js").read_text(encoding="utf-8"), re.S).group(0)
states = set(re.findall(r'\["(\w+)", ', body))
loose = [s for s in states if re.search(rf"(?:^|[}},])\s*\.{s}\s*[,{{]", css)]
check("no state of the activity chip is also the name of a card", {"shot", "watch", "think"} <= states and not loose, (states, loose))
print("Result:", "all ok" if not bad else f"{bad} failed")
sys.exit(1 if bad else 0)
