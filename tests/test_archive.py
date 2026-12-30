"""A project as one file: what goes in comes out again, checked; damage and unsafe names are refused."""
import os
import sys
import tempfile
import zipfile
from pathlib import Path

os.environ["JBS_HOME"] = tempfile.mkdtemp()

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from bookscan.core import archive  # noqa: E402
from bookscan.core.project import Project  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


home = Path(os.environ["JBS_HOME"])
p = Project.create("Arch", home, layout="double")
p.add_capture(cv2.imencode(".jpg", np.full((40, 60, 3), 200, np.uint8))[1].tobytes(), None, "auto", "double", {})
(p.root / "corrections.json").write_text("{}")
(p.root / "reading.json").write_text('{"marks": []}')
(p.root / "redact").mkdir()
(p.root / "redact" / "s000001_L.jpg").write_bytes(b"x")
(p.root / "work.json").write_text("{}")
f = archive.pack(p)
back = archive.unpack(f, home / "restored")
q = Project(back)
check("the pages come back", [x.key for x in q.pages()] == [x.key for x in p.pages()])
raw = next((p.root / "raw").rglob("*.jpg"))
check("the raw picture is the same", raw.read_bytes() == (back / raw.relative_to(p.root)).read_bytes())
check("what was corrected, marked and noted by hand comes back too", all((back / n).is_file() for n in ("corrections.json", "reading.json", "redact/s000001_L.jpg")))
check("what only holds for the old place stays out", not any(n.startswith(("work.json", "cache/")) for n in zipfile.ZipFile(f).namelist()))
check("nothing is overwritten", archive.unpack(f, home / "restored").name == "Arch-2")


def refused(edit) -> bool:
    bad = home / "bad.jbs"
    with zipfile.ZipFile(f) as src, zipfile.ZipFile(bad, "w") as dst:
        for n in src.namelist():
            name, data = edit(n, src.read(n))
            dst.writestr(name, data)
    try:
        archive.unpack(bad, home / "bad")
    except ValueError:
        return not any((home / "bad").iterdir())
    return False


check("a damaged file is refused, nothing is left behind", refused(lambda n, d: (n, d + b"x" if n.endswith(".jpg") else d)))
check("a name leading outside is refused", refused(lambda n, d: (n, d.replace(b"  project.db", b"  ../evil.db") if n == archive.SUMS else d)))
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
