"""Scan coach rules."""
from bookscan.core import coach as C

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


def seq(start, n, every):
    return [start + i * every for i in range(n)]


t0 = 1_000_000.0
cur = seq(t0, 30, 40.0)                                   # a steady run, one capture every 40 s (90 per hour)
now = cur[-1] + 20
check("nothing to say when all is steady", C.hints(cur, [200.0] * 30, now, 60, 0) is None)
check("not scanning right now: no hint", C.hints(cur, [200.0] * 30, cur[-1] + 3600, 60, 0) is None)
check("too few captures: no hint", C.hints(cur[:4], [200.0] * 4, now, 8, 0) is None)
check("the lamp got darker", C.hints(cur, [220.0] * 20 + [190.0] * 10, now, 60, 0)["key"] == "light_darker")
check("the lamp got brighter", C.hints(cur, [190.0] * 20 + [220.0] * 10, now, 60, 0)["key"] == "light_brighter")
check("a small change is no change", C.hints(cur, [200.0] * 20 + [208.0] * 10, now, 60, 0) is None)
long_run = seq(t0, 80, 40.0)                              # 53 minutes without a pause
check("a break after 45 minutes", C.hints(long_run, [200.0] * 80, long_run[-1] + 10, 160, 0) == {"key": "break", "n": 52})
earlier = seq(t0 - 86400, 40, 30.0)                       # yesterday: faster (120 per hour)
today = seq(t0, 30, 50.0)                                 # today: 72 per hour
h = C.hints(earlier + today, [200.0] * 70, today[-1] + 10, 140, 0)
check("slower than usual is said once, with the pages per hour", h and h["key"] == "slower" and h["n"] >= 25 and h["pages_h"] == 144, h)
today2 = seq(t0, 30, 24.0)                                # faster: 150 per hour against 120
h = C.hints(earlier + today2, [200.0] * 70, today2[-1] + 10, 140, 0)
check("faster than usual", h and h["key"] == "faster", h)
check("the halfway mark", C.hints(cur, [200.0] * 30, now, 160, 320) == {"key": "mark", "n": 50, "pages": 160, "of": 320})
check("no mark between the marks", C.hints(cur, [200.0] * 30, now, 200, 320) is None)
check("runs are split by a gap of ten minutes", C.runs([0, 60, 120, 1000, 1060]) == [[0, 1, 2], [3, 4]])
check("pace needs eight captures", C.pace([0, 10, 20], [0, 1, 2]) is None)
g = C.hints(cur, [200.0] * 30, now, 60, 0, 2, ["44", "45", "46", "49", "50"])
check("printed numbers that jump: was a page skipped?", g == {"key": "gap", "a": 46, "b": 49}, g)
check("a normal step of two (left and right page) is no jump", C.hints(cur, [200.0] * 30, now, 60, 0, 2, ["44", "45", "46", "47", "48"]) is None)
check("unnumbered pages do not confuse it", C.hints(cur, [200.0] * 30, now, 60, 0, 2, ["44", None, None, "47"]) is None)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
