"""Self-check rules: cropped only when the page is cut, one report per capture."""
from bookscan.output import verify as V

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


ALL = ["left", "top", "right", "bottom"]
check("all page edges seen -> not cut", not V._page_cut({"part": "L", "edges": {"top": True, "bottom": True, "outer": True, "spine": True}}, ALL))
check("top edge missing -> cut", V._page_cut({"part": "L", "edges": {"top": False, "bottom": True, "outer": True}}, ["top"]))
check("the border on the other page's side does not count", not V._page_cut({"part": "R", "edges": {"top": True, "bottom": False, "outer": True}}, ["left"]))
check("no edge knowledge -> trust the capture", V._page_cut({}, ["left"]))
def codes(nums):
    labels = [(str(n), 0.9) for n in nums]
    return [(i, c) for i, _, c, _ in V.label_issues([None] * len(nums), labels)]


check("swapped block reported once", codes([10, 11, 14, 15, 12, 13, 16, 17]) == [(3, "pages_swapped")], codes([10, 11, 14, 15, 12, 13, 16, 17]))
late = list(range(1, 20)) + list(range(22, 120)) + [20, 21] + list(range(120, 125))
check("a block caught up at the end of the book is one finding", [c for _, c in codes(late)] == ["pages_swapped"], codes(late))
check("a real gap stays a gap", [c for _, c in codes([10, 11, 14, 15])] == ["page_missing"])
check("clean sequence has no findings", codes(list(range(5, 15))) == [])
iss = [V.Issue(pos=n, key=f"s{n}_L", capture=n, severity="warn", code="glare", message="m", action="a") for n in (2, 3, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48)]
md = V.issues_markdown(iss, "X", [(1, "One"), (30, "Two")])
check("findings grouped by chapter in a long book", sum(1 for l in md if l.startswith("### ")) == 2, [l for l in md if l.startswith("###")])
same = [(i, 200.0, 0.02) for i in range(1, 9)]
changed = same + [(9, 160.0, 0.02), (10, 158.0, 0.02), (11, 200.0, 0.02)]
check("steady light: nothing", V.light_shifts(same) == [])
soft = [(i, 100.0 + i % 3) for i in range(20)]
soft[9] = (9, 30.0)
check("one soft shot is found", [c for c, _ in V.soft_shots(soft)] == [9], V.soft_shots(soft))
check("even sharpness: nothing", V.soft_shots([(i, 100.0) for i in range(20)]) == [])
check("new light reported once at its first capture", [c for c, _ in V.light_shifts(changed)] == [9], V.light_shifts(changed))
msg, act = V.describe("book_small", {"pct": 22.0})
check("small-book finding has text with the number", "22 %" in msg and "Cover or spine" in act, msg)
from types import SimpleNamespace as _NS  # noqa: E402

pages_ = [_NS(lines=[{"words": t.split()}]) for t in ("Abb. 1: a", "Abb. 2: b", "Abb. 5: c", "as Abb. 9 shows")]
gap = V.caption_gaps(pages_)
check("missing caption numbers are named", gap == [(3, {"kind": "Figure", "missing": "3, 4", "a": 2, "b": 5})], gap)
check("a mention in running text is no caption", V.caption_gaps(pages_[3:] * 3) == [])
chap_ = [_NS(lines=[{"words": t.split()}]) for t in ("Tabelle 1.1 a", "Tabelle 3.1 b", "Tabelle 4.1 c", "Tabelle 7.1 d")]
check("the chapter in front of a caption number is no caption number", V.caption_gaps(chap_) == [], V.caption_gaps(chap_))
import cv2  # noqa: E402
import numpy as np  # noqa: E402

from bookscan.imaging.pipeline import print_lost, print_lost_share  # noqa: E402

page_ = np.full((1200, 900, 3), 235, np.uint8)
for i in range(14):
    cv2.putText(page_, "lines of print that must survive processing", (60, 100 + 75 * i), 0, 1.1, (20, 20, 20), 3)
none = np.zeros(page_.shape[:2], np.uint8)
holed = page_.copy()
holed[300:600, 100:700] = 245
check("an untouched page loses nothing", print_lost(page_, page_, none) == 0.0)
check("the share of print is reported too", 0.0 < print_lost_share(page_, page_, none)[1] < 1.0)
check("a filled hole in the text is noticed", print_lost(page_, holed, none) > 0.1, print_lost(page_, holed, none))
# pages to scan again are named by their printed number, a presumed one with a tilde
from types import SimpleNamespace as NS  # noqa: E402
from bookscan.output import verify as V_  # noqa: E402
pg_ = [NS(label="12", label_conf=0.95, label_src="ocr", capture_id=9), NS(label="14", label_conf=0.3, label_src="infer", capture_id=10), NS(label=None, label_conf=None, label_src="", capture_id=11)]
iss_ = [V_.Issue(i + 1, f"k{i}", 9 + i, "warn", "text_lost_at_fold", "", "", None, {}, {"pct": 20.0}) for i in range(3)]
line_ = " ".join(V_.rescan_lines(iss_, pg_))
check("pages to scan again are named, presumed numbers with a tilde", "12 (scan 9)" in line_ and "~14 (scan 10)" in line_ and "no.3 (scan 11)" in line_, line_)
print("Result:", "all ok" if ok else "FAILED")
raise SystemExit(0 if ok else 1)
