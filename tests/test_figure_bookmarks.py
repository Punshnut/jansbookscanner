"""The bookmark group with the pictures of the book."""
import sys
from types import SimpleNamespace as NS

import pikepdf

from bookscan.output.export import _figure_bookmarks

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


pdf = pikepdf.new()
for _ in range(3):
    pdf.add_blank_page()
pages = [NS(key="a"), NS(key="b"), NS(key="c")]
fig = lambda n, own, cap, part="": NS(number=n, own=own, caption=cap, part=part)      # noqa: E731
project = NS(figures={"b": [fig(1, "Abb. 1", "Abb. 1 Das Vigenere-Quadrat"), fig(2, "", "")], "c": [fig(0, "", "", "Cover")]})
n = _figure_bookmarks(pdf, project, pages, "de")
check("two pictures, the cover part is none", n == 2, n)
with pdf.open_outline() as ol:
    group = ol.root[0]
    kids = [str(k.title) for k in group.children]
check("the group and its entries", str(group.title) == "Abbildungen", group.title)
check("number and caption", kids == ["Abb. 1 - Das Vigenere-Quadrat", "Abbildung 2"], kids)
check("nothing without pictures", _figure_bookmarks(pikepdf.new(), NS(figures={}), [], "de") == 0)
sys.exit(0 if ok else 1)
