"""Storage: sizes sorted into kept / can be made again / rest; hard links count once; parts are cleared on request."""
import os
import sys
import tempfile
from pathlib import Path

os.environ["JBS_HOME"] = tempfile.mkdtemp()

from bookscan.core import storage  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


root = Path(tempfile.mkdtemp()) / "Book"
MB = 1024 * 1024
for rel, n in (("raw/s00/a.jpg", 3), ("raw/s00/b.jpg", 2), ("pdf/Book_color.pdf", 4), ("cache/render/p1.jpg", 5), ("cache/processed/p1.jpg", 2),
               ("cache/pdfparts/x.pdf", 6), ("cache/fp/f.bin", 1), ("debug/d.jpg", 1), ("duplicates/dup.jpg", 2), ("project.db", 1)):
    f = root / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(b"x" * (n * MB))
(root / "pages").mkdir()
os.link(root / "raw/s00/a.jpg", root / "pages/0001.jpg")        # a name for a raw picture: no space of its own
os.link(root / "raw/s00/b.jpg", root / "pages/0002.jpg")

t = storage.tree(root)
by = {p["name"]: p for p in t["parts"]}
check("the hard links add nothing", by["pages"]["mb"] == 0 and by["pages"]["kind"] == "links", by["pages"])
check("kept: raw, pdf, database", t["kept_mb"] == 3 + 2 + 4 + 1, t["kept_mb"])
check("can be made again: render, processed, pdf blocks, diagnostics", t["rebuild_mb"] == 5 + 2 + 6 + 1, t["rebuild_mb"])
check("the rest: doubles set aside and the small cache file", t["other_mb"] == 2 + 1, t["other_mb"])
check("the total is all of it", t["total_mb"] == 27, t["total_mb"])
cache = by["cache"]
check("a folder lists what is inside, the biggest first", [c["name"] for c in cache["children"]][:2] == ["pdfparts", "render"], [c["name"] for c in cache["children"]])
check("what can be made again says what it is", next(c for c in cache["children"] if c["name"] == "render")["key"] == "render")
check("the total of a book is measured too", storage.total_mb(root) == 27.0, storage.total_mb(root))

freed = storage.remove_parts(root, ["render", "pdfparts"])
check("clearing two parts frees their size", freed == 11.0, freed)
check("and nothing else goes", (root / "raw/s00/a.jpg").exists() and (root / "pdf/Book_color.pdf").exists() and (root / "cache/processed/p1.jpg").exists())
check("the folders the pipeline expects are back", (root / "cache/render").is_dir())
try:
    storage.remove_parts(root, ["raw"])
    check("raw cannot be cleared", False)
except ValueError:
    check("raw cannot be cleared", True)
(root / "duplicates").mkdir(exist_ok=True)
(root / "duplicates" / "d.jpg").write_bytes(b"x" * 1048576)
freed_ = storage.empty_aside(root, "duplicates")
check("doubles can be emptied", freed_ >= 1.0 and not list((root / "duplicates").iterdir()), freed_)
check("and the raw pictures stay", (root / "raw").exists())
try:
    storage.empty_aside(root, "raw")
    check("only the set-aside folders", False)
except ValueError:
    check("only the set-aside folders", True)
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
