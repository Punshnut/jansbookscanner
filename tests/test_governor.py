"""The scan comes first: while the camera runs, an export may use fewer workers and a lower priority."""
import os

from bookscan.core import governor as GV

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("OK   " if cond else "FAIL ") + name, "" if cond else info)


GV.others_busy = lambda: 0.0          # the test does not depend on how busy the machine is
on = [False]
GV.watch_scan(lambda: on[0])
cores = os.cpu_count() or 4
check("idle: all asked workers", GV.allowed(cores) == cores and GV.niceness() == 0)
on[0] = True
check("scanning: a sixth of the cores for everything else", GV.allowed(cores) == max(1, cores // 6))
check("scanning: never below one", GV.allowed(1) == 1 and GV.allowed(0) == 1)
check("scanning: lower priority for new workers", GV.niceness() > 0)
on[0] = False
check("scan over: back to all", GV.allowed(cores) == cores)
GV.watch_scan(lambda: 1 / 0)
check("a failing probe means not scanning", not GV.scanning())
GV.others_busy = lambda: cores * 0.9
check("other programs busy: half the workers", GV.crowded() and GV.allowed(cores) == max(1, cores // 2))
GV.others_busy = lambda: 0.0
check("calm computer: all workers", not GV.crowded() and GV.allowed(cores) == cores)
cmd = GV.lowered(["tesseract", "a"])
check("the helper program runs at a lower priority", cmd[-2:] == ["tesseract", "a"] and (os.name != "posix" or cmd[0] == "nice"))
raise SystemExit(0 if ok else 1)
