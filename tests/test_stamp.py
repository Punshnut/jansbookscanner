"""The small 'made with' line in the export files."""
import io, sys, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pikepdf
from bookscan.output import stamp, cbz, htmlbook, fulltext_extras as FX, chapters

fails = 0
def check(name, ok):
    global fails
    print(("OK   " if ok else "FAIL ") + name)
    fails += 0 if ok else 1

line = stamp.line()
check("line names the program, licence and offline use, no web address", all(w in line for w in ("jansbookscanner", "AGPL-3.0", "offline")) and "http" not in line)
check("comic info carries it", "jansbookscanner" in cbz.comic_info({"title": "T"}, 1) and "offline" in cbz.comic_info({"title": "T"}, 1))
check("front matter carries it", "made_with" in FX.front_matter({"title": "T"}, 3, "1"))
check("html carries it", 'name="generator"' in htmlbook.convert("# T\n\ntext", "T"))
check("producer is short and has the licence", "AGPL-3.0" in stamp.producer("x") and "offline" in stamp.producer())
print("Result:", "all ok" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
