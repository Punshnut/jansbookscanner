"""Deleting raw pictures for good: only with finished files, only when everything is confirmed, and nothing can spoil the finished book afterwards."""
import os
import sys
import tempfile
from pathlib import Path

TMP = tempfile.TemporaryDirectory()
os.environ["JBS_HOME"] = str(Path(TMP.name) / "home")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bookscan.core import archive, clean, freeing, places, rawgone, storage, trash  # noqa: E402
from bookscan.core.project import Project  # noqa: E402
from bookscan.output import export, stale, todos  # noqa: E402

bad = 0


def check(name, ok, info=""):
    global bad
    bad += not ok
    print("OK  " if ok else "FAIL", name, "" if ok else info)


def refused(fn, *a):
    try:
        fn(*a)
    except ValueError:
        return True
    return False


p = Project.create("Book")
root, YES = p.root, list(rawgone.CONFIRM)
for _ in range(2):
    p.add_capture(os.urandom(200_000), None, "manual", "single")
p.rebuild_pages_dir()
n = len(p.pages())
check("a book without finished files is refused", rawgone.look(p)["why_not"] == "never" and refused(rawgone.delete, p, rawgone.state(root), YES))
pdf = root / "pdf" / "Book_bw.pdf"
pdf.write_bytes(b"%PDF finished")
seen = rawgone.state(root)
check("every point has to be confirmed", refused(rawgone.delete, p, seen, YES[:-1]))
pdf.write_bytes(b"%PDF finished anew")
check("files that changed have to be looked at again", refused(rawgone.delete, p, seen, YES))
check("until then everything is there", len(list((root / "raw").rglob("*.jpg"))) == 2 and not rawgone.gone(root))
check("no clean-up offers them", "raw" not in freeing.KINDS and refused(freeing.free, root, ["raw"]))
mb = freeing.book(root)["raw"]["mb"]
check("it gives the room it promised", abs(rawgone.delete(p, rawgone.state(root), YES) - mb) < 0.11 and mb > 0.3)
check("the pictures are gone, the book and its files stay", not list((root / "raw").rglob("*.jpg")) and pdf.is_file() and len(p.pages()) == n)
check("nothing exports, scans, packs or cleans it any more", all(refused(*x) for x in ((export._prepare, p, None), (p.lock,), (p.add_capture, b"x", None, "manual", "single"), (archive.pack, p), (clean.run, root, "all"), (storage.remove_parts, root, ["render"]))))
p.check_consistency()
check("the pages stay when it is opened", len(p.pages()) == n)
freeing.keep(root, False)
check("the finished files are never offered, even without the lock", refused(freeing.free, root, ["pdf_bw"]) and pdf.is_file() and "pdf_bw" not in freeing.book(root)["cells"])
check("nothing is asked of it", stale.changes(p) == [] and todos.of_project(p) == [])
p.db.close()
far = Path(TMP.name) / "far"
far.mkdir()
places.add(str(far))
root = places.move("Book", str(far))
check("it can still be moved and thrown away", rawgone.gone(root) and (root / "pdf/Book_bw.pdf").is_file())
trash.move_to_bin(root)
trash.purge(root)
check("(gone)", not root.exists())
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
