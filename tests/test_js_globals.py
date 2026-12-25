"""No two scripts of the web page may declare the same global name: the later script would silently replace the earlier one (a function called `shown`
in the progress bars once replaced the reader's `shown` and the reading view showed no pages)."""
import re
import sys
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "bookscan" / "web"
DECL = re.compile(r"^(?:async\s+)?function\s+(\w+)|^(?:const|let|var)\s+(\w+)\s*[=;,]", re.M)
SKIP = {"use strict"}

seen: dict[str, str] = {}
clash = []
for f in sorted(WEB.glob("*.js")):
    for m in DECL.finditer(f.read_text(encoding="utf-8")):
        name = m.group(1) or m.group(2)
        if name in seen and seen[name] != f.name:
            clash.append(f"{name}: {seen[name]} and {f.name}")
        seen.setdefault(name, f.name)
for c in clash:
    print("FAIL", c)
print("OK   no global name is declared twice" if not clash else "Result: FAILURES")
sys.exit(1 if clash else 0)
