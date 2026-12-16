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
print("Result:", "all ok" if ok else "FAILED")
raise SystemExit(0 if ok else 1)
