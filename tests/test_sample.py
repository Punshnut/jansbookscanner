"""Sample book: made from drawn pages, opens again without duplicating."""
import os
import shutil
import tempfile
from pathlib import Path

tmp = Path(tempfile.mkdtemp())
os.environ["JBS_HOME"] = str(tmp / "Scans")
from bookscan.core import sample   # noqa: E402

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


try:
    p = sample.create("Probe")
    check("eight pages from four double-page captures", len(p.pages()) == 8 and p.capture_count() == 4, (len(p.pages()), p.capture_count()))
    m = p.metadata()
    check("title, author, year, language and rights are set", m["author"] == "Lewis Carroll" and m["year"] == "1865" and m["rights"] == "public domain" and m["language"] == "en", m)
    check("English text recognition and the length are set", p.setting("ocr_langs") == "eng" and p.setting("expected_pages") == 8 and p.setting("layout") == "double")
    p.db.close()
    q = sample.create("Probe")
    check("asking again opens the same project", q.capture_count() == 4)
    q.db.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
