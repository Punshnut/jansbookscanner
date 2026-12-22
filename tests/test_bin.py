"""The bin for books: simulated by a marker; listed nowhere while it is there, back when taken out, deleted for good only from the bin."""
import os
import sys
import tempfile
from pathlib import Path

os.environ["JBS_HOME"] = tempfile.mkdtemp()

from bookscan.core import places, trash  # noqa: E402
from bookscan.core.project import Project  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


a = Project.create("Alpha", Path(os.environ["JBS_HOME"]), layout="double")
b = Project.create("Beta", Path(os.environ["JBS_HOME"]), layout="double")
a.db.close(); b.db.close()
names = lambda: sorted(p.name for p in Project.list_all())      # noqa: E731
check("both are listed", names() == ["Alpha", "Beta"], names())
trash.move_to_bin(places.find("Beta"))
check("a book in the bin drops out of the lists", names() == ["Alpha"], names())
check("but its folder is still there", (places.find("Beta") / "project.db").is_file())
check("the bin lists it", [d.name for d in trash.listing()] == ["Beta"])
try:
    trash.purge(places.find("Alpha"))
    check("a book that is not in the bin cannot be deleted", False)
except ValueError:
    check("a book that is not in the bin cannot be deleted", (places.find("Alpha") / "project.db").is_file())
trash.restore(places.find("Beta"))
check("taken out of the bin it is listed again", names() == ["Alpha", "Beta"], names())
trash.move_to_bin(places.find("Beta"))
trash.purge(trash.find("Beta"))
check("deleted for good: the folder is gone", places.find("Beta") is None and not trash.listing())
check("the other book is untouched", names() == ["Alpha"])

# emptying: only what is due, only the books that are not busy
import json as _json  # noqa: E402
import time as _time  # noqa: E402
c = Project.create("Gamma", Path(os.environ["JBS_HOME"]), layout="double"); c.db.close()
d = Project.create("Delta", Path(os.environ["JBS_HOME"]), layout="double"); d.db.close()
for name, days_ago in (("Gamma", 40), ("Delta", 3)):
    trash.move_to_bin(places.find(name))
    (places.find(name) / ".trashed").write_text(_json.dumps({"at": _time.time() - days_ago * 86400}))
check("nothing is due when the setting is 0", trash.due(0) == [])
check("after 30 days only the old one is due", [x.name for x in trash.due(30)] == ["Gamma"], [x.name for x in trash.due(30)])
check("the bin says when a book will go", abs(trash.purge_at(places.find("Delta"), 30) - (_time.time() - 3 * 86400 + 30 * 86400)) < 5 and trash.purge_at(places.find("Delta"), 0) is None)
check("a busy book is left alone", trash.sweep(30, busy=lambda n: n == "Gamma") == [] and places.find("Gamma") is not None)
check("the sweep deletes what is due", trash.sweep(30) == ["Gamma"] and places.find("Gamma") is None and places.find("Delta") is not None)
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
