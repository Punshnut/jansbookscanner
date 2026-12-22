"""The pause key: without a terminal nothing changes; with one, p toggles progress.paused."""
import sys

from bookscan.core import keys, progress

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


with keys.pause_key() as h:                       # the test runs without a terminal
    check("no terminal: nothing is read", h is None and progress.paused() is False)
handle = keys.PauseKey(lambda m: None)
progress.paused = lambda: handle.on
handle.toggle()
check("p pauses", progress.paused() is True)
handle.toggle()
check("p goes on", progress.paused() is False)
sys.exit(0 if ok else 1)
