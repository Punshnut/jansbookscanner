"""A page whose bottom edge was not found ends where the other page of the book ends; otherwise nothing changes."""
import sys
from types import SimpleNamespace

from bookscan.imaging import geometry as G

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


def page(top, bottom, y0, y1, lines=()):
    return SimpleNamespace(ok=True, edges={"top": top, "bottom": bottom}, y_top=y0, y_bottom=y1, _y0_lines=list(lines))


def run(a, b):
    G._height_from_partner([a, b])
    return a


a = run(page(True, False, 100, 1500), page(True, True, 100, 1200))
check("runs into the mat: cut back to the partner's end", 1200 <= a.y_bottom < 1230 and a.y_top == 100 and a.edges["from_partner"] == ["bottom"], a.y_bottom)
check("a little longer is left alone", run(page(True, False, 100, 1250), page(True, True, 100, 1200)).y_bottom == 1250)
check("never above the print found on the page", run(page(True, False, 100, 1600, [1400]), page(True, True, 100, 1200)).y_bottom >= 1400)
check("a found edge is trusted", run(page(True, True, 100, 1500), page(True, True, 100, 1200)).y_bottom == 1500)
check("nothing to go by, nothing changed", run(page(True, False, 100, 1500), page(True, False, 100, 1200)).y_bottom == 1500)
check("the top is never cut", run(page(False, True, 0, 1200), page(True, True, 300, 1200)).y_top == 0)
print("Result:", "all ok" if ok else "FAILURES")
sys.exit(0 if ok else 1)
