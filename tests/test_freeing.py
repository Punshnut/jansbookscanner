"""Free up space: what counts, what it gives, what is spared, and that nothing irreplaceable can be chosen."""
import os
import sys
import tempfile
from pathlib import Path

TMP = tempfile.TemporaryDirectory()
os.environ["JBS_HOME"] = str(Path(TMP.name) / "home")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bookscan.core import clean, finished, freeing, places  # noqa: E402
from bookscan.core.project import Project  # noqa: E402

bad = 0
MB = 2**20


def check(name, ok, info=""):
    global bad
    bad += not ok
    print("OK  " if ok else "FAIL", name, "" if ok else info)


def refused(fn):
    try:
        fn()
    except ValueError:
        return True
    return False


def put(f: Path, mb: float):
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(os.urandom(int(mb * MB)))
    return f


p = Project.create("Book")
root = p.root
p.db.close()
raw = put(root / "raw/s00/a.jpg", 2)
os.link(raw, root / "pages/0001.jpg")
for rel, mb in (("cache/render/p_color.jpg", 3), ("cache/processed/p.jpg", 2), ("cache/ocr/p.hocr", 1), ("debug/d.jpg", 1), ("pdf/Book_color.pdf", 3), ("pdf/Book_color_pdfa.pdf", 1),
                ("pdf/Book_bw.pdf", 1), ("pdf/Book.epub", 1), ("pdf/Book.jbs", 2), ("pdf/mine.pdf", 1), ("duplicates/20260101-000000-000.jpg", 1)):
    put(root / rel, mb)
os.link(raw, root / "duplicates" / "same.jpg")
for i in range(5):
    os.utime(put(root / f"backup/project_2026010{i}-000000.db", 0.2), (1000 + i, 1000 + i))
for rel in ("raw/s00/.DS_Store", "cache/fp/s000001.npz", "cache/fp2/s000001.npz", "cache/fp/s000002.npz", "cache/render/x.tmp", "cache/reflow/a.png", "raw/s00/mine.tmp"):
    put(root / rel, 0.02)
cells = freeing.book(root)["cells"]
size = {k: round(c["mb"]) for k, c in cells.items()}
check("every kind with its size", size == {"small": 1, "temp": 1, "render": 3, "ocr": 1, "processed": 2, "pdf_color": 4, "pdf_bw": 1, "files_rest": 1, "aside": 1}, size)
check("a second name of a raw picture gives no room", cells["aside"]["mb"] < 1.1, cells["aside"])
check("only known kinds", refused(lambda: freeing.free(root, ["raw"])) and refused(lambda: freeing.free(root, ["render", "../raw"])) and raw.exists() and (root / "cache/render/p_color.jpg").exists())
freeing.free(root, ["small"])
check("odds and ends go, the newest copies and what is still needed stay", sorted(f.name[8:16] for f in (root / "backup").iterdir()) == ["20260103", "20260104"]
      and [f.name for f in (root / "cache/fp").iterdir()] == ["s000002.npz"] and (root / "cache/fp2/s000001.npz").exists() and (root / "raw/s00/mine.tmp").exists()
      and not any((root / f).exists() for f in ("raw/s00/.DS_Store", "cache/render/x.tmp", "cache/reflow")) and "small" not in freeing.book(root)["cells"])
log = places.config.SCANS_ROOT / "_flight"
os.utime(put(log / "2026-01-01.jsonl", 0.1), (1, 1)); os.utime(put(log / "frames/a.jpg", 0.1), (1, 1)); put(log / "today.jsonl", 0.1)
check("old logs go, those of today stay", freeing.free_logs() > 0.1 and [f.name for f in log.rglob("*") if f.is_file()] == ["today.jsonl"])
freeing.keep(root, True)
check("a kept book is refused", refused(lambda: freeing.free(root, ["temp"])) and freeing.book(root)["kept"])
os.utime(root / "project.db", (1, 1))
check("nor does the monthly clean-up touch it", clean.monthly_sweep() == 0 and (root / "debug/d.jpg").exists())
freeing.keep(root, False)
gone = freeing.free(root, ["render", "pdf_color"])
check("what was promised is what it gives", abs(gone - cells["render"]["mb"] - cells["pdf_color"]["mb"]) < 0.2, gone)
check("the rest stands", all((root / f).exists() for f in ("cache/processed/p.jpg", "pdf/Book_bw.pdf", "pdf/Book.jbs", "pdf/mine.pdf", "pages/0001.jpg", "cache/render")) and not (root / "pdf/Book_color.pdf").exists())
freeing.free(root, list(freeing.KINDS))
check("even with everything chosen the irreplaceable stays", all((root / f).exists() for f in ("raw/s00/a.jpg", "project.db", "pdf/Book.jbs", "pdf/mine.pdf")))

far = Path(TMP.name) / "far"
far.mkdir()
places.add(str(far))
put(root / "pdf/Book_gray.pdf", 1)
finished.move(root, far)
put(far / ".Lost.moving" / "raw" / "x.jpg", 1)
put(far / ".Book.moved" / "raw" / "x.jpg", 1)
put(far / ".Only.moved" / "raw" / "x.jpg", 1)
left = {d.name for d in freeing.leftovers()}
check("remains: half copies, and originals only when the book is there", left == {".Lost.moving", ".Book.moved"}, left)
check("while something is moved there are none", freeing.plan(moving=True)["leftovers"] == [])
check("they go", freeing.free_leftovers() > 1.9 and (far / ".Only.moved").is_dir() and not (far / ".Lost.moving").exists())
check("finished files elsewhere are found there", round(freeing.free(root, ["pdf_gray"])) == 1 and not list((far / "_exports" / "Book").glob("*gray*")))
(far.with_name("gone")).exists() or far.rename(far.with_name("gone"))
check("on a disk that is not connected nothing is claimed", refused(lambda: freeing.free(root, ["pdf_bw"])) and "pdf_bw" not in freeing.book(root)["cells"])
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
