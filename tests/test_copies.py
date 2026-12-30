"""Copies of the finished files on other disks: where they go, and that what is blacked out later goes from every one of them."""
import os
import shutil
import sys
import tempfile
from pathlib import Path

TMP = tempfile.TemporaryDirectory()
T = Path(TMP.name).resolve()
os.environ["JBS_HOME"] = str(T / "home")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bookscan.core import copies as C  # noqa: E402
from bookscan.output import cleared  # noqa: E402

bad = 0


def check(name, ok, detail=""):
    global bad
    bad += not ok
    print("OK  " if ok else "FAIL", name, "" if ok else detail)


def book(where, name="Book"):
    root = T / where / name
    (root / "pdf").mkdir(parents=True)
    (root / "cache" / "reads").mkdir(parents=True)
    (root / "project.db").write_bytes(b"x")
    for f in (f"{name}_color.pdf", f"{name}.epub", f"{name}.jbs", "other.txt"):
        (root / "pdf" / f).write_bytes(b"12345")
    return root


def fails(run, text):
    try:
        run()
    except OSError as e:
        return text in str(e)
    return False


root = book("home")
for d in ("usb", "nas"):
    (T / d).mkdir()
files = C.finished(root / "pdf", "Book")
check("only the finished files of this book, never the archive", [f.name for f in files] == ["Book.epub", "Book_color.pdf"], files)
a, b = C.put(files, T / "usb", "Book", root), C.put(files, T / "nas", "Book", root)
check("a copy lies in a folder of the book", a == T / "usb" / "Book" and len(list(a.iterdir())) == 2 and not list(a.glob("*.part")))
check("an unplugged disk stays unplugged", fails(lambda: C.put(files, T / "gone", "Book", root), "not there") and not (T / "gone").exists())
check("beside a book of the same name the copy gets a folder of its own", C.put(files, T / "home", "Book", root).name == "Book_files")
check("files are never copied onto themselves", fails(lambda: C.put(C.finished(a, "Book"), T / "usb", "Book", root), "already"))

twin = T / "twin" / "Book"
shutil.copytree(root, twin)
cleared.purge(twin, "Book", "s000001_L", [])
check("a copied book leaves the copies of the original alone", (a / "Book.epub").exists())

(T / "nas").rename(T / "nas_away")
(a / "mine.txt").write_text("not from jbs")
cleared.purge(root, "Book", "s000001_L", [])
check("blacking out removes the files from every copy that can be reached", not C.finished(a, "Book") and not C.finished(T / "home" / "Book_files", "Book"))
check("files that are not from jbs stay", (a / "mine.txt").exists())
(T / "nas_away").rename(T / "nas")
gone = C.tidy(root, "Book")
check("and from the others as soon as their disk is back", len(gone) == 2 and not C.finished(b, "Book"), gone)
C.put([root / "project.db"], T / "nas", "Book", root)
check("a fresh copy is not taken for an old one", C.tidy(root, "Book") == [])

ran = []
C.show(root, ran.append)
check("the file manager is asked to show the folder", len(ran) == 1 and str(root) in ran[0][-1], ran)
ran, pdf = [], root / "a b.pdf"
pdf.write_bytes(b"%PDF-")
C.open_pdf(pdf, ran.append)
check("a finished PDF is given to the PDF program", len(ran) == 1 and ran[0][-1] == str(pdf), ran)
try:
    C.open_pdf(root / "project.db", ran.append)
    check("nothing but a PDF is opened", False)
except OSError:
    check("nothing but a PDF is opened", len(ran) == 1)
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
