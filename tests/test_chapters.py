"""Chapters: plan from table-of-contents entries, cutting pages out of a PDF."""
import shutil
import tempfile
from pathlib import Path

import pikepdf

from bookscan.core.project import Project
from bookscan.output import chapters as CH

bad = 0


def check(n, ok):
    global bad
    print(("OK  " if ok else "FAIL"), n)
    bad += not ok


E = lambda t, lv, tg, c=0.9: {"title": t, "level": lv, "target": tg, "confidence": c}   # noqa: E731
entries = [E("Intro", 0, 4), E("1. Start", 0, 9), E("1.1 Detail", 1, 12), E("2. End", 0, 30), E("Unsure", 0, 50, 0.2), E("Missing", 0, None)]
labels = [None] * 5 + [str(i) for i in range(1, 41)]
ch = CH.plan(entries, 40, labels)
check("top level chapters only", [c["title"] for c in ch] == ["Intro", "1. Start", "2. End"])
check("a chapter ends before the next one", ch[0]["from"] == 5 and ch[0]["to"] == 9 and ch[1]["to"] == 30 and ch[2]["to"] == 40)
check("printed numbers are reported", ch[1]["label_from"] == "5" and ch[2]["label_to"] == "35")
sub = CH.plan(entries, 40, labels, level=1)
check("a deeper level can be asked for", [c["title"] for c in sub] == ["1.1 Detail"] and sub[0]["to"] == 30)
check("no usable entries, no chapters", CH.plan([E("x", 0, None)], 10) == [])
tmp = Path(tempfile.mkdtemp())
try:
    p = Project.create("chap", base=tmp, layout="single")
    pdf = pikepdf.new()
    for _ in range(12):
        pdf.add_blank_page(page_size=(200, 300))
    (p.root / "pdf").mkdir(exist_ok=True)
    pdf.save(p.root / "pdf" / "chap_gray.pdf")
    out = CH.extract(p, 3, 7, "gray", "Chapter: One?", 1)
    with pikepdf.open(out) as r:
        check("pages cut out", len(r.pages) == 5 and out.name == "01_Chapter_One_gray.pdf")
    try:
        CH.extract(p, 5, 99, "gray")
        check("out of range is refused", False)
    except ValueError:
        check("out of range is refused", True)
    try:
        CH.extract(p, 1, 2, "bw")
        check("missing PDF is explained", False)
    except FileNotFoundError:
        check("missing PDF is explained", True)
    p.db.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(1 if bad else 0)
