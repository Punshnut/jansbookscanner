"""A table of contents changed by hand replaces the recognised one and keeps the places on the contents page."""
import sys
import tempfile
from pathlib import Path

from bookscan.text import toc_edit as TE
from bookscan.text.toc import Entry, TocResult

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


items = TE.parse("Introduction | 9\n  A sub | part | 12\n\nNo page\n")
check("lines are read with level and page", items == [{"title": "Introduction", "number": "9", "level": 0},
      {"title": "A sub | part", "number": "12", "level": 1}, {"title": "No page", "number": "", "level": 0}], items)
toc = TocResult(pages=[3], entries=[Entry("Introductlon", "9", page_index=3, bbox=(1, 2, 3, 4))])
TE.apply(toc, items)
check("a corrected title keeps the place of the line it corrects", toc.entries[0].bbox == (1, 2, 3, 4) and toc.entries[0].title == "Introduction")
check("a new line has none", toc.entries[2].bbox == (0, 0, 0, 0))
root = Path(tempfile.mkdtemp())
TE.save(root, items)
check("kept and read back", TE.load(root) == items)
TE.save(root, None)
check("taken back", TE.load(root) is None)
import pikepdf  # noqa: E402

from bookscan.text import toc as T  # noqa: E402

with pikepdf.Pdf.new() as pdf:
    for _ in range(12):
        pdf.add_blank_page()
    book = TocResult(pages=[1], entries=[Entry("One", "1", page_index=1, bbox=(10, 10, 90, 20))])
    TE.apply(book, TE.parse("One changed | 1\n  Added by hand | 3"))
    T.resolve_targets(book.entries, [None, None, "1", "2", "3", "4", "5", "6", "7", "8", "9", "10"], [None] * 12, {1})
    T.apply_to_pdf(pdf, book, lambda page, box: (0, 0, 10, 10))
    with pdf.open_outline() as outline:
        top = [o.title for o in outline.root]
        under = [c.title for o in outline.root for c in o.children]
    check("the edited list becomes the bookmarks, levels included", "One changed" in top and under == ["Added by hand"], (top, under))
    check("only the line that stands on the contents page is a link there", len(pdf.pages[1].obj.Annots) == 1
          and all("/Annots" not in pdf.pages[i].obj for i in (0, 2, 4)))
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
