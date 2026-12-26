"""Search and replace over the words of a book (the editor's Text tool): a preview counts, applying stores corrections, a second run puts them back."""
import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.text import corrections as CO

fails = 0
def check(name, ok, detail=""):
    global fails
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f" -> {detail}"))
    fails += 0 if ok else 1

class P:
    root = Path(tempfile.mkdtemp())
p = P()
def book():
    yield 1, "k1", [(0, "Alice", "Alice"), (1, "was", "was"), (2, "Alicexx", "Alicexx")]
    yield 2, "k2", [(0, "Alice", "Alice"), (1, "Alice,", "Alice,")]
r = CO.replace_in_book(p, "Alice", "Alicia", True, False, book())
check("whole words: two hits on two pages, a part of a word is left", r["n"] == 2 and r["pages"] == 2, str(r))
check("a preview stores nothing", CO.count(p) == 0)
r = CO.replace_in_book(p, "Alice", "Alicia", False, True, book())
check("parts of words: four hits", r["n"] == 4, str(r))
check("applying stores the corrections", CO.count(p) == 4)
def book2():
    yield 1, "k1", [(0, "Alice", "Alicia"), (1, "was", "was")]
r = CO.replace_in_book(p, "Alicia", "Alice", True, True, book2())
check("putting the original back removes the correction", CO.load(p)["pages"].get("k1", {}).get("0") is None)
CO.set_many(p, "k9", [(3, "teh", "the"), (4, "a", "a")])
check("several words of a page at once, an unchanged one is not stored", list(CO.load(p)["pages"]["k9"]) == ["3"])
print("Result:", "all ok" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
