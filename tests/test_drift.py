"""Early hint when the book wanders across the table."""
from bookscan.capture.quality import drift_hint

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


still = [[0.5, 0.5], [0.51, 0.5], [0.5, 0.49], [0.5, 0.5], [0.51, 0.51], [0.5, 0.5]]
up = [[0.5, 0.5 - 0.03 * i] for i in range(6)]
left = [[0.5 - 0.025 * i, 0.5] for i in range(6)]
check("a book that stays put gives no hint", drift_hint(still) is None)
check("drifting up: move it down", drift_hint(up) == "Move the book slightly to the bottom", drift_hint(up))
check("drifting left: move it right", drift_hint(left) == "Move the book slightly to the right", drift_hint(left))
check("too few captures: no hint", drift_hint(up[:3]) is None)
print("Result:", "all ok" if ok else "FAILED")
raise SystemExit(0 if ok else 1)
