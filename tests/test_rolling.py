"""Rolling task pool: all results come, order free, parallelism shrinks to one when memory is short."""
import time
from concurrent.futures import ThreadPoolExecutor

from bookscan.imaging import pipeline as P

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


running = {"now": 0, "max": 0}


def work(x):
    """Dummy task that records how many run at the same time."""
    running["now"] += 1
    running["max"] = max(running["max"], running["now"])
    time.sleep(0.02)
    running["now"] -= 1
    return x * 2


with ThreadPoolExecutor(8) as ex:
    got = {k: f.result() for k, f in P.rolling(ex, [(i, work, (i,)) for i in range(40)], 4)}
check("every task answered", got == {i: i * 2 for i in range(40)})
check("never more than the allowed number in flight", running["max"] <= 4, running)
real = P.available_gb
P.available_gb = lambda: 0.5                         # the computer is short of memory
running.update(now=0, max=0)
with ThreadPoolExecutor(8) as ex:
    got = {k: f.result() for k, f in P.rolling(ex, [(i, work, (i,)) for i in range(12)], 4)}
check("short of memory: one at a time, nothing lost", got == {i: i * 2 for i in range(12)} and running["max"] == 1, running)
P.available_gb = lambda: None                        # unknown: the normal limit
running.update(now=0, max=0)
with ThreadPoolExecutor(8) as ex:
    list(P.rolling(ex, [(i, work, (i,)) for i in range(20)], 3))
check("memory unknown: normal limit", 1 <= running["max"] <= 3)
P.available_gb = real
check("an empty list is fine", list(P.rolling(None, [], 3)) == [])
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
