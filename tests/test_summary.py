"""The one-page summary of a book is made from what the export left, and nothing is computed."""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.output import summary as S  # noqa: E402

ok = True


def check(name, cond):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name)


class Fake:
    name = "Buch"

    def __init__(self, root):
        self.root = root

    def metadata(self):
        return {"title": "Ein Buch", "author": "A. Autor", "year": "2020"}

    def pages(self):
        return [1] * 12


with tempfile.TemporaryDirectory() as d:
    root = Path(d)
    (root / "cache").mkdir()
    (root / "pdf").mkdir()
    (root / "pdf" / "Buch_color.pdf").write_bytes(b"x" * 2_500_000)
    (root / "pdf" / ".DS_Store").write_bytes(b"x")
    (root / "cache" / "issues.json").write_text(json.dumps([
        {"pos": 3, "code": "page_missing", "severity": "warn", "message": "2 page(s) missing between page 4 and 7"},
        {"pos": 5, "code": "text_lost_at_fold", "severity": "warn", "message": "m"},
        {"pos": 9, "code": "soft_shot", "severity": "info", "message": "m"}]))
    (root / "cache" / "ocr_conf.json").write_text(json.dumps({"mean": 0.91}))
    md = S.markdown(Fake(root))
    check("title, author and year", "# Ein Buch" in md and "A. Autor" in md and "2020" in md)
    check("state: warnings counted without the notes, confidence, completeness", "0 errors, 2 warnings" in md and "91 %" in md and "Complete: no" in md)
    check("to do lists the positions of what can be repaired by a rescan", "text lost at fold: positions 5" in md)
    check("files with sizes, no hidden files", "Buch_color.pdf` (2.5 MB)" in md and ".DS_Store" not in md)
    path = S.write(Fake(root))
    check("written next to the files", path == root / "pdf" / "Buch_summary.md" and path.read_text(encoding="utf-8") == md.replace(md.split("\n")[4], path.read_text(encoding="utf-8").split("\n")[4]))
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
