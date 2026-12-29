"""A path on a drive that is not plugged in is refused, never created."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.core import places
from bookscan.core.project import Project

bad = 0


def ok(name, cond):
    global bad
    print(("OK   " if cond else "FAIL ") + name)
    bad += 0 if cond else 1


ok("mount point on macOS", places.mount_point(Path("/Volumes/Data Disk/Scans/Book")) == Path("/Volumes/Data Disk"))
ok("mount point on Linux", places.mount_point(Path("/media/jan/Disk/Scans")) == Path("/media/jan/Disk"))
ok("a path on the inside disk has none", places.mount_point(Path("/Users/someone/Scans")) is None)
try:
    Project(Path("/Volumes/Not Plugged In 4711/Scans/Book"))
    ok("a missing drive is refused", False)
except FileNotFoundError as e:
    ok("a missing drive is refused", "not connected" in str(e))
ok("and nothing was created", not Path("/Volumes/Not Plugged In 4711").exists())
with tempfile.TemporaryDirectory() as t:
    Project(Path(t) / "Book")
    ok("a normal folder works", (Path(t) / "Book" / "project.db").is_file())
sys.exit(1 if bad else 0)
