"""Several separate scans of one book: another project with the same details, one group, details shared, each scan stands alone."""
import os
import sys
import tempfile
from pathlib import Path

os.environ["JBS_HOME"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bookscan.core import scans as SC  # noqa: E402
from bookscan.core.project import Project  # noqa: E402

a = Project.create("Buch", Path(os.environ["JBS_HOME"]), layout="double")
a.set_meta("title", "Ein Buch")
a.set_meta("author", "Jemand")
a.set_setting("ocr_langs", "deu")
other = Project.create("Anderes", Path(os.environ["JBS_HOME"]), layout="single")
checks = [("a lone book has one entry", [m["name"] for m in SC.members(a)] == ["Buch"])]
b = SC.add_scan(a, "Webcam im Juli")
checks += [("a second project was made", b.name != a.name and (b.root / "project.db").exists()),
           ("same details", b.get_meta("title") == "Ein Buch" and b.get_meta("author") == "Jemand"),
           ("same setup", b.setting("layout") == "double" and b.setting("ocr_langs") == "deu"),
           ("one group", SC.group_of(a) == SC.group_of(b) == "Buch"),
           ("labels", SC.label_of(a) == "Scan 1" and SC.label_of(b) == "Webcam im Juli"),
           ("no pictures taken over", len(b.pages()) == 0)]
c = SC.add_scan(a)
checks.append(("a third one is Scan 3", SC.label_of(c) == "Scan 3"))
names = [m["name"] for m in SC.members(b)]
checks.append(("every scan lists all three", names == [m["name"] for m in SC.members(a)] and len(names) == 3 and "Anderes" not in names))
SC.share_details(a, {"title": "Neuer Titel", "scan_label": "x"})
checks.append(("a new title reaches the others, the label stays", Project(b.root).get_meta("title") == "Neuer Titel" and SC.label_of(Project(b.root)) == "Webcam im Juli"))
SC.detach(c)
checks.append(("detached: a book of its own", len(SC.members(c)) == 1 and len(SC.members(a)) == 2 and other.name not in [m["name"] for m in SC.members(a)]))
bad = 0
for name, ok in checks:
    print("OK  " if ok else "FAIL", name)
    bad += not ok
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
