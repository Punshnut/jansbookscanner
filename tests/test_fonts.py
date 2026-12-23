"""Fonts for the reflowed PDF: the reader's own folder first, the bundled ones only with their licence, a missing style falls back to regular."""
import os
import sys
import tempfile
from pathlib import Path

os.environ["JBS_HOME"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.core import fonts  # noqa: E402

checks = []
bundled = fonts.HERE
had_licence = (bundled / "OFL.txt").is_file()
checks.append(("the bundled folder is used only with its licence", (bundled in fonts.folders()) == had_licence))
own = Path(os.environ["JBS_HOME"]) / "fonts"
own.mkdir()
(own / "LibertinusSerif-Regular.ttf").write_bytes(b"\0")
(own / "LibertinusSerif-Italic.ttf").write_bytes(b"\0")
from bookscan.core import places  # noqa: E402
roots = places.roots()
found = fonts.find("serif", "I")
checks.append(("the own folder is looked at when it is in a Scans root", (found is not None and found.parent == own) or own.parent not in roots))
if own.parent in roots:
    checks += [("a missing style falls back to regular", fonts.find("serif", "BI") == own / "LibertinusSerif-Regular.ttf"), ("an unknown family finds nothing", fonts.find("nope") is None)]
checks.append(("no font, no crash", fonts.find("sans", "B") is None or fonts.find("sans", "B").is_file()))
bad = 0
for name, ok in checks:
    print("OK  " if ok else "FAIL", name)
    bad += not ok
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
