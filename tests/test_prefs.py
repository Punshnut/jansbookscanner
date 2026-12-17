"""Settings on two levels: for all books and for one, each to be taken back."""
import os
import sys
import tempfile
from pathlib import Path

TMP = tempfile.TemporaryDirectory()
os.environ["JBS_HOME"] = str(Path(TMP.name))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bookscan.core import prefs  # noqa: E402
from bookscan.core.project import Project  # noqa: E402

bad = 0


def check(name, got, want):
    global bad
    bad += got != want
    print("OK  " if got == want else "FAIL", name, "" if got == want else got)


a, b = Project.create("A"), Project.create("B")
check("the built-in default counts first", a.setting("settle_s"), 0.8)
prefs.change({"settle_s": 1.5})
check("a value for all books reaches every book", (a.setting("settle_s"), b.settings()["settle_s"]), (1.5, 1.5))
a.set_setting("settle_s", 2.0)
check("a book's own value goes before it", (a.setting("settle_s"), b.setting("settle_s")), (2.0, 1.5))
a.reset_settings(["settle_s"])
check("taking it back returns to the value for all", a.setting("settle_s"), 1.5)
prefs.change(reset=["settle_s"])
check("taking that back returns to the default", a.setting("settle_s"), 0.8)
try:
    prefs.change({"settle_s": "lots"})
    check("a wrong value is refused", "accepted", "refused")
except ValueError:
    check("a wrong value is refused", "refused", "refused")
(prefs.places.main() / "settings.json").write_text('{"settle_s": "broken", "sound": false, "unknown": 1}')
check("a broken entry in the file is ignored, the rest counts", (a.setting("settle_s"), a.setting("sound")), (0.8, False))
a.db.close()
b.db.close()
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
