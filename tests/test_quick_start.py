"""The start page and the bar of a book ask little of the disk, however many pages a book has; what is remembered never outlives a change."""
import json
import os
import tempfile

os.environ["JBS_HOME"] = tempfile.mkdtemp()

from bookscan.core import prefs  # noqa: E402
from bookscan.core.project import Project  # noqa: E402
from bookscan.output import stale  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


reads = []
real = prefs._read
prefs._read = lambda f: reads.append(f) or real(f)
prefs.change({"out_dpi": 300})
p = Project.create("Quick")
for _ in range(30):
    p.add_capture(b"\xff\xd8\xff\xe0" + os.urandom(200), None, "single", "")
(p.root / "pdf").mkdir(exist_ok=True)
(p.root / "pdf" / "Quick_color.pdf").write_bytes(b"%PDF-1.4")
(p.root / "cache").mkdir(exist_ok=True)
p.set_setting("ocr", False)
stale.record(p)
reads.clear()
check("nothing is behind after an export", stale.changes(p) == [], stale.changes(p))
check("the settings of all books are read at most once for a whole book", len(reads) <= 1, len(reads))
looks = []
inner = stale._by_group
stale._by_group = lambda q: looks.append(1) or inner(q)
stale.by_group(p), stale.by_group(p), stale.changes(p)
check("asked again without a change, no page is looked at", not looks, len(looks))
stale.by_group(p)["pdf"].append("spoiled")
check("nobody can spoil the remembered answer", stale.by_group(p)["pdf"] == [])
pg = p.pages()[4]
p.update_page(pg.id, overrides={"erase": [[0.1, 0.1, 0.2, 0.2]]})
check("an edit is seen at once", [(c["kind"], c["positions"]) for c in stale.changes(p)] == [("erase", [5])], stale.changes(p))
p.update_page(pg.id, overrides={})
check("and gone when it is taken back", stale.changes(p) == [], stale.changes(p))
prefs.change({"out_dpi": 400})
check("a setting for all books counts at once", "settings" in [c["kind"] for c in stale.changes(p)], stale.changes(p))
(prefs._path()).write_text(json.dumps({"out_dpi": 300}))
check("also when the file is changed by hand", prefs.load() == {"out_dpi": 300} and stale.changes(p) == [], (prefs.load(), stale.changes(p)))
(p.root / "corrections.json").write_text('{"pages": {"x": {"1": "y"}}}')
check("a corrected word counts", "text" in [c["kind"] for c in stale.changes(p)])
print("Result:", "all ok" if ok else "FAILED")
raise SystemExit(not ok)
