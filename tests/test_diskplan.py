"""Which disk for what: the proposal for typical sets of disks, the measurement itself, and that a book keeps all its parts when it is shared out."""
import os
import sys
import tempfile
from pathlib import Path

TMP = tempfile.TemporaryDirectory()
os.environ["JBS_HOME"] = str(Path(TMP.name).resolve() / "home")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bookscan.core import diskplan as DP, finished, places, workplace  # noqa: E402
from bookscan.core.project import Project  # noqa: E402
from bookscan.app.server import move_book  # noqa: E402

bad = 0


def check(name, ok, detail=""):
    global bad
    bad += not ok
    print("OK  " if ok else "FAIL", name, "" if ok else detail)


def disk(path, read, write, both, **more):
    return {"path": path, "name": path, "disk": path, "free_gb": 500, "warn": "", "links": True, "speed": {"read": read, "write": write, "both": both}, **more}


HDD, SSD = (150, 140, 60), (2500, 2000, 1800)
at = lambda p: {"books": p, "work": p, "finished": p}  # noqa: E731

b = DP.best([disk("A", *HDD), disk("B", *HDD)], at("A"))
check("two hard disks: the work files go to the other one", b["change"] and b["best"] == {"books": "A", "work": "B", "finished": "A"} and b["seconds"] < b["seconds_now"] / 2, b)
b = DP.best([disk("A", *HDD), disk("S", *SSD)], at("A"))
check("hard disk and SSD: the work files on the SSD", b["best"]["work"] == "S", b)
b = DP.best([disk("S", *SSD), disk("A", *HDD)], at("S"))
check("all on the SSD already: nothing changes", not b["change"], b)
b = DP.best([disk("A", *HDD), disk("A2", *HDD, disk="A")], at("A"))
check("two volumes of one disk gain nothing", not b["change"], b)
b = DP.best([disk("A", *HDD), disk("B", *HDD, free_gb=5)], at("A"))
check("a full disk is not proposed", not b["change"], b)
b = DP.best([disk("A", *HDD), disk("B", *HDD, warn="FAT disk")], at("A"))
check("a FAT disk is not proposed", not b["change"], b)
b = DP.best([disk("A", *HDD, links=False), disk("B", *HDD, links=False)], at("A"))
check("where links are unknown books and work files stay together", b["best"]["work"] == b["best"]["books"], b)
b = DP.best([disk("A", *HDD), disk("B", *HDD)], at("away"))
check("the present disk was not measured: still a proposal", b["change"] and b["seconds_now"] is None and set(b["best"].values()) <= {"A", "B"}, b)

far = Path(TMP.name).resolve() / "far"
far.mkdir()
m = DP.measure(far, seconds=0.2, size_mb=16)
check("a disk is measured and nothing is left behind", all(m[k] > 0 for k in ("read", "write", "both")) and not any(far.iterdir()), m)
check("the hardware is told", bool(DP.facts(far)["disk"]))

p = Project.create("Book")
(p.root / "raw" / "a.jpg").write_bytes(b"raw")
(p.root / "cache").mkdir(exist_ok=True)
(p.root / "cache" / "w").write_bytes(b"work")
(p.root / "pdf").mkdir(exist_ok=True)
(p.root / "pdf" / "x.pdf").write_bytes(b"pdf")
p.db.close()
places.add(str(far))
home = str(places.main())


def lies():
    root = places.find("Book")
    f = finished.folder(root)
    return (str(root.parent), workplace.place(root) or str(root.parent), str(root.parent) if f.is_relative_to(root) else str(f.parent.parent),
            (root / "raw" / "a.jpg").read_bytes() + (root / "cache" / "w").read_bytes() + (f / "x.pdf").read_bytes())


DP.apply({"books": home, "work": str(far), "finished": home})
check("the choice for all books is set", DP.now() == {"books": home, "work": str(far), "finished": home} and places.finished() == "")
DP.apply(at(home))
two = [disk(home, *HDD), disk(str(far), *HDD)]
todo = DP.moves(two)
check("a book that is there keeps its photos, its work files go", len(todo) == 1 and todo[0]["work"] == str(far) and "finished" not in todo[0], todo)
check("no move without room", DP.moves([disk(home, *HDD), disk(str(far), *HDD, free_gb=DP.ROOM_GB - 1)]) == [])
move_book("Book", None, todo[0].get("finished"), todo[0].get("work"))
check("moved, whole, and nothing left to do", lies() == (home, str(far), home, b"rawworkpdf") and DP.moves(two) == [], lies())
move_book("Book", None, None, "")
move_book("Book", str(far), None, home)
check("the book goes, its work files stay on its old disk", lies() == (str(far), home, str(far), b"rawworkpdf"), lies())

print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(bool(bad))
