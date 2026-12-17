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
away = far.with_name("unplugged")
far.rename(away)
check("a folder that is gone is reported, its books are not listed", not places.table()[1]["ok"] and Project.list_all() == [])
check("a new book is not silently put somewhere else", raises(lambda: Project.create("Lost")))
check("a folder that does not exist cannot be added", raises(lambda: places.add("/no/such/folder")))
away.rename(far)
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
