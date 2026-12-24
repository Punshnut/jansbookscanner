"""The fatigue watch: quiet while the scanning holds, speaks when the score drops, says nothing after a long break."""
import sys
from bookscan.core import fatigue as F

BAD = []


def check(name, ok):
    print(("OK   " if ok else "FAIL ") + name)
    if not ok:
        BAD.append(name)


def feed(w, n, score, gap=15.0, t0=0.0, trouble=0):
    t = t0
    for _ in range(n):
        for _ in range(trouble):
            w.note("refused", "a hand covers the text", {}, t)
        t += gap
        w.note("capture", "saved", {"score": score}, t)
    return t


def main() -> int:
    w = F.Watch()
    t = feed(w, 100, 92.0)
    check("steady scanning is quiet", not w.verdict()["tired"])
    short = F.Watch()
    feed(short, 60, 80.0)
    check("too few captures: no verdict", not short.verdict()["tired"])
    t = feed(w, 40, 86.0, t0=t)
    v = w.verdict()
    check("a clear drop speaks", v["tired"] and "score" in v["reasons"])
    w2 = F.Watch()
    t = feed(w2, 100, 92.0)
    t = feed(w2, 30, 91.0, gap=20.0, t0=t, trouble=1)
    check("slower and more trouble speak without a big score drop", w2.verdict()["tired"])
    t = feed(w2, 5, 91.0, t0=t + 1200)
    check("a break of 20 minutes starts afresh", not w2.verdict()["tired"] and len(w2.rows) == 5)
    print("Result:", "all ok" if not BAD else f"{len(BAD)} failures")
    return 1 if BAD else 0


if __name__ == "__main__":
    sys.exit(main())
