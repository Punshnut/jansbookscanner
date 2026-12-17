"""The web scripts share one scope: two top-level functions of the same name silently replace each other."""
import re
from collections import Counter
from pathlib import Path

names = Counter()
for f in sorted((Path(__file__).parent.parent / "bookscan" / "web").glob("*.js")):
    names.update(re.findall(r"^(?:async )?function (\w+)|^(?:const|let) (\w+)", f.read_text(encoding="utf-8"), re.M))
flat = Counter()
for (a, b), n in names.items():
    flat[a or b] += n
twice = sorted(k for k, n in flat.items() if n > 1)
print(("ok  " if not twice else "FAIL"), "no name is defined twice", twice or "")
print("Result:", "all ok" if not twice else "FAILED")
