"""Skipped pages are noticed from the numbers, a misread is not."""
import sys

from bookscan.capture.folio_watch import FolioWatch

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


def run(numbers):
    w = FolioWatch()
    return [s for s in (w.seen(n) for n in numbers) if s]


check("in order: nothing", run([10, 12, 14, 16]) == [])
check("one double page passed over", run([82, 86, 88]) == [[84, 85]], run([82, 86, 88]))
check("unreadable pages in between are counted", run([10, None, 14]) == [] and run([10, None, 18]) == [[14, 15, 16, 17]])
check("a single misread stays silent", run([72, 6, 76, 78]) == [], run([72, 6, 76, 78]))
check("turning back and going on is fine", run([40, 42, 30, 32, 34]) == [], run([40, 42, 30, 32, 34]))
check("a jump elsewhere is followed once it repeats", run([10, 200, 202, 206]) == [[204, 205]], run([10, 200, 202, 206]))
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
