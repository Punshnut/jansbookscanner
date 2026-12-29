"""Books in more than one folder: listing, the folder for new books, moving with checksums, a disk that is not there."""
import os
import sys
import tempfile
from pathlib import Path

TMP = tempfile.TemporaryDirectory()
os.environ["JBS_HOME"] = str(Path(TMP.name) / "home")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bookscan.core import places  # noqa: E402
from bookscan.core.project import Project  # noqa: E402

bad = 0


def check(name, ok):
    global bad
    bad += not ok
    print("OK  " if ok else "FAIL", name)


def raises(fn):
    try:
        fn()
    except ValueError:
        return True
    return False


far = Path(TMP.name) / "disk"
far.mkdir()
Project.create("Here").db.close()
places.add(str(far))
places.set_default(str(far))
p = Project.create("There")
p.db.close()
check("a new book goes to the chosen folder", p.root.parent == far.resolve())
check("both folders are listed", {x.name for x in Project.list_all()} == {"Here", "There"})
(places.main() / "Here" / "raw" / "one.jpg").write_bytes(b"picture")
moved = places.move("Here", str(far))
check("a move takes every file and removes the original", (moved / "raw" / "one.jpg").read_bytes() == b"picture" and not (places.main() / "Here").exists())
check("the moved book opens by its name", Project.open("Here").root == moved.resolve())
one = places.volumes(moved, {"export": str(far / "later" / "files"), "backup": "/Volumes/jbs-no-such-disk/x"})
check("folders on one disk are one entry, with books and uses", one[0]["books"] == 2 and one[0]["uses"] == ["books", "export"] and one[0]["here"] and one[0]["free_gb"] > 0)
check("a disk that is not plugged in is listed as such", len(one) == 2 and not one[1]["ok"] and one[1]["free_gb"] is None and one[1]["name"] == "jbs-no-such-disk")
check("looking at the disks writes nothing", not (far / "later").exists())
away = far.with_name("unplugged")
far.rename(away)
check("a folder that is gone is reported, its books are not listed", not places.table()[1]["ok"] and Project.list_all() == [])
check("a new book is not silently put somewhere else", raises(lambda: Project.create("Lost")))
check("a folder that does not exist cannot be added", raises(lambda: places.add("/no/such/folder")))
away.rename(far)

# the finished files on a disk of their own
import shutil  # noqa: E402

from bookscan.core import finished as FIN, trash  # noqa: E402
from bookscan.output import cleared, library  # noqa: E402

other = Path(TMP.name) / "other" / "Scans"
other.mkdir(parents=True)
places.add(str(other))
book = places.find("Here")
(book / "pdf" / "Here_bw.pdf").write_bytes(b"old")
(book / "pdf" / "Here_fulltext.md").write_text("<!-- Page 1 -->\nan unusual word\n")
os.link(book / "raw" / "one.jpg", book / "pages" / "0001.jpg")
places.set_finished(str(other))
check("a choice for all books does nothing by itself", FIN.folder(book) == book / "pdf")
p = Project.open("Here")
out = FIN.ready(p)
check("the next export goes there and takes the files along", out == other / "_exports" / "Here" and (out / "Here_bw.pdf").read_bytes() == b"old" and not list((book / "pdf").iterdir()))
check("the book counts as exported", p.summary()["exported"])
check("the search finds the text there", [h["project"] for h in library.search("unusual word")] == ["Here"])
check("the folder is no book", "_exports" not in {x.name for x in places.projects()})
p.db.close()
book = places.move("Here", str(places.main()))
check("the book moves, its finished files stay", FIN.folder(book) == out and (out / "Here_bw.pdf").is_file())
check("two names of one picture stay one file", (book / "raw" / "one.jpg").samefile(book / "pages" / "0001.jpg"))
check("nothing half is left behind", not [x for r in (places.main(), far) for x in r.iterdir() if x.name.startswith(".Here")])
twin = places.main() / "Twin"
shutil.copytree(book, twin)
check("a copy of the book does not write into the files of the original", FIN.folder(twin) == twin / "pdf")
shutil.rmtree(twin)
hidden = other.with_name("pulled")
other.rename(hidden)
check("a disk that is gone: the files exist, writing is an error", FIN.exported(book) and raises(lambda: FIN.need(book)) and not other.exists())
cleared.purge(book, "Here", "s000001_L", [])
trash.move_to_bin(book)
check("a book is not deleted for good without its finished files", raises(lambda: trash.purge(book)) and book.is_dir())
trash.restore(book)
hidden.rename(other)
p = Project.open("Here")
FIN.ready(p)
check("blacked out meanwhile: the old files go before the next export", not (out / "Here_bw.pdf").exists())
(out / "Here_bw.pdf").write_bytes(b"new")
p.db.close()
back = FIN.move(book, "")
check("back to the book", back == book / "pdf" and (back / "Here_bw.pdf").read_bytes() == b"new" and not out.exists())
p = Project.open("Here")
check("a book with a choice of its own keeps it", FIN.ready(p) == (book / "pdf").resolve())
p.db.close()
places.set_finished(str(far))
p = Project.open("Here")
check("until all books are told a new place", FIN.ready(p) == far / "_exports" / "Here")
p.db.close()
FIN.move(book, str(other))
trash.move_to_bin(book)
trash.purge(book)
check("deleted for good: also the finished files elsewhere", not book.exists() and not out.exists() and other.is_dir())

# drives that are found
drives = Path(TMP.name) / "Volumes"
for d in ("With/scans", "Without", "Time/Backups.backupdb"):
    (drives / d).mkdir(parents=True)
places._drives = lambda: sorted(drives.iterdir())
places.folders, real = (lambda: []), places.folders
offered = {x["name"]: x for x in places.found()}
places.folders = real
check("drives are offered with their folder scans, a backup drive is not", set(offered) == {"With", "Without"} and offered["With"]["path"].endswith("/scans") and offered["With"]["exists"] and offered["Without"]["path"].endswith("/Scans"))
check("looking makes nothing", not (drives / "Without" / "Scans").exists())
check("a folder nobody offered is refused", raises(lambda: places.adopt("/no/such/Scans")))
places.found = lambda: list(offered.values())
check("a chosen drive gets its folder and is on the list", places.adopt(offered["Without"]["path"]).is_dir() and places.adopt(offered["Without"]["path"]) in places.folders())

# the work files on a disk of their own
from bookscan.core import freeing, storage, workplace as WORK  # noqa: E402

two = Path(TMP.name) / "two"
two.mkdir()
places.add(str(two))
places.set_default(str(places.main()))
w = Project.create("Bench")
root = w.root
(root / "cache/render").mkdir()
(root / "cache/render/a.jpg").write_bytes(b"x" * 300_000)
w.db.close()
WORK.move(root, two)
there = two / "_work" / "Bench"
check("the work files move and the book still finds them", (root / "cache/render/a.jpg").stat().st_size == 300_000 and (there / "render/a.jpg").is_file() and (root / "cache").is_symlink() and not (root / ".cache.old").exists())
check("they are counted, and cleaned up at their new place", storage.total_mb(root, 0) >= 0.3 and freeing.free(root, ["render"]) >= 0.28 and (there / "render").is_dir())
(root / "cache/render/a.jpg").write_bytes(b"y")
shutil.copytree(root, root.with_name("Bench_copy"), symlinks=True)
Project(root.with_name("Bench_copy")).db.close()
check("a copy of the book works in files of its own", not (root.with_name("Bench_copy") / "cache").is_symlink() and (root / "cache/render/a.jpg").read_bytes() == b"y")
root = places.move("Bench", str(two))
check("a move of the book keeps them", (root / "cache/render/a.jpg").read_bytes() == b"y" and WORK._owner(there) == str(root.resolve()))
places.move("Bench", str(places.main()))
root = places.find("Bench")
two.rename(two.with_name("pulled"))
b = Project.open("Bench")
check("their disk is not there: the book opens, nothing works on it", raises(b.check_lock) and raises(b.lock) and WORK.away(root) and not two.exists())
b.db.close()
trash.move_to_bin(root)
check("nor is it deleted for good half", raises(lambda: trash.purge(root)) and (root / "project.db").exists())
trash.restore(root)
WORK.move(root, "")
check("it can start with empty ones", (root / "cache").is_dir() and not (root / "cache").is_symlink())
two.with_name("pulled").rename(two)
check("those left behind are offered for cleaning, once their disk is back", freeing.leftovers() == [there])
WORK.move(root, two)
WORK.move(root, "")
places.set_work(str(two))
WORK.ready(root)
check("a choice for all books takes the book along with its next export", WORK.place(root) == str(two))
WORK.move(root, "")
WORK.ready(root)
check("unless it was told to stay with the book", WORK.place(root) == "")
(root / "cache").rename(root / WORK.OLD)
WORK.settle(root)
check("an interrupted change is put right", (root / "cache").is_dir())
check("folders are suggested", {"list"} <= {f["why"] for f in places.suggest()} and any(f["path"] == str(two) for f in places.suggest(str(two)[:-1])) and places.suggest("/no/such/place") == places.suggest())
freeing.free_leftovers()
trash.move_to_bin(root)
WORK.move(root, two)
trash.purge(root)
check("deleted for good: the work files elsewhere go too", not root.exists() and not list((two / "_work").iterdir()))
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
