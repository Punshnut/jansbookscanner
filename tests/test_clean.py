"""Cleaning up: levels, protection of the irreplaceable, automatic rules."""
import os
import shutil
import tempfile
import time
from pathlib import Path

tmp = Path(tempfile.mkdtemp())
os.environ["JBS_HOME"] = str(tmp / "Scans")
from bookscan.core import clean   # noqa: E402
from bookscan.core.project import Project   # noqa: E402

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


def fill(root, rel, mb):
    d = Path(root) / rel
    d.mkdir(parents=True, exist_ok=True)
    (d / "x.bin").write_bytes(b"0" * int(mb * 1024 * 1024))


try:
    p = Project.create("cl", base=tmp / "Scans", layout="single")
    r = p.root
    for rel, mb in (("debug", 2), ("cache/thumbs", 1), ("cache/ocr2", 1), ("cache/pdfchunks", 1), ("cache/pdfparts", 3), ("cache/render", 5), ("cache/processed", 7), ("cache/geometry", 1), ("cache/ocr", 2)):
        fill(r, rel, mb)
    (r / "raw" / "keep.jpg").write_bytes(b"raw")
    (r / "corrections.json").write_text("{}")
    (r / "notes.json").write_text("[]")
    (r / "pdf").mkdir(exist_ok=True)
    (r / "pdf" / "b_gray.pdf").write_bytes(b"%PDF")
    s = clean.summary(r)
    check("sizes per level add up", abs(s["light"] - 8) < 0.2 and abs(s["medium"] - 13) < 0.2 and abs(s["all"] - 23) < 0.3, s)
    check("light removes diagnostics and temporary files, not the renderings", clean.run(r, "light") > 7.5 and (r / "cache/render").exists() and not (r / "debug").exists())
    check("medium removes the renderings too", clean.run(r, "medium") > 4.5 and not (r / "cache/render" / "x.bin").exists())
    check("all removes straightened pages, geometry and text", clean.run(r, "all") > 9 and not (r / "cache/processed" / "x.bin").exists())
    check("the folders the pipeline expects exist again", (r / "cache/geometry").is_dir() and (r / "cache/render").is_dir())
    check("raw pictures, corrections, notes, finished files and the database are never touched",
          (r / "raw" / "keep.jpg").exists() and (r / "corrections.json").exists() and (r / "notes.json").exists() and (r / "pdf" / "b_gray.pdf").exists() and (r / "project.db").exists())
    try:
        clean.run(r, "everything"); check("unknown level refused", False)
    except ValueError:
        check("unknown level refused", True)
    for rel, mb in (("debug", 1), ("cache/second", 0), ("cache/ocr2", 1), ("cache/pdfchunks", 1), ("cache/pdfparts", 3), ("cache/render", 4)):
        fill(r, rel, mb)
    freed = clean.auto_after_export(r, parts_gb_limit=2.0, low_disk_gb=0.0)
    check("after an export: diagnostics and temporary files go, PDF blocks and renderings stay", 2.5 < freed < 3.6 and (r / "cache/pdfparts" / "x.bin").exists() and (r / "cache/render" / "x.bin").exists(), freed)
    freed2 = clean.auto_after_export(r, parts_gb_limit=0.001, low_disk_gb=0.0)
    check("PDF blocks go as well when they are big", freed2 > 2.5 and not (r / "cache/pdfparts" / "x.bin").exists(), freed2)
    fill(r, "cache/pdfparts", 1)
    old = time.time() - 40 * 86400
    os.utime(r / "project.db", (old, old))
    base = tmp / "Scans"
    check("the monthly sweep frees what idle projects keep", clean.monthly_sweep(base) > 0.5 and not (r / "cache/pdfparts" / "x.bin").exists())
    fill(r, "cache/pdfparts", 1)
    check("and runs only once a month", clean.monthly_sweep(base) == 0.0 and (r / "cache/pdfparts" / "x.bin").exists())
    (base / ".last-sweep").unlink()
    (base / ".no-auto-clean").write_text("")
    check("a file switches the automatic cleaning off", clean.monthly_sweep(base) == 0.0)
    check("overview of all projects", [x["name"] for x in clean.all_projects(base)] == ["cl"])
    p.db.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
