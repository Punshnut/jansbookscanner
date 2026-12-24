"""The headings as PDF bookmarks: nested by depth, corrections applied, page positions inside the document; and the API that corrects them."""
import os
import sys
import tempfile
from pathlib import Path

os.environ["JBS_HOME"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pikepdf  # noqa: E402

from bookscan.text import outline as OL  # noqa: E402

rows = [{"level": 1, "text": "1 Einleitung", "label": "1", "pos": 1}, {"level": 2, "text": "1.1 Ziel", "label": "2", "pos": 2}, {"level": 2, "text": "1.2 Falsch", "label": "3", "pos": 3},
        {"level": 1, "text": "2 Verfahren", "label": "5", "pos": 5}, {"level": 3, "text": "2.1.1 Tief", "label": "6", "pos": 6}, {"level": 1, "text": "99 Weit weg", "label": "x", "pos": 99}]
checks = []
eff = OL.effective(rows, {"drop": ["1.2 Falsch"], "level": {"2.1.1 Tief": 2}})
checks += [("a dropped heading is gone", [r["text"] for r in eff] == ["1 Einleitung", "1.1 Ziel", "2 Verfahren", "2.1.1 Tief", "99 Weit weg"]), ("a depth that was set", [r["level"] for r in eff][3] == 2),
           ("without edits nothing changes", OL.effective(rows, None) == rows)]
pdf = pikepdf.Pdf.new()
for _ in range(8):
    pdf.add_blank_page(page_size=(200, 300))
n = OL.apply_to_pdf(pdf, eff, ("Inhaltsverzeichnis", 0))
with pdf.open_outline() as ol:
    top = list(ol.root)
    tree = [(i.title, [c.title for c in i.children]) for i in top]
checks += [("contents first, then the chapters", [t for t, _ in tree][:3] == ["Inhaltsverzeichnis", "1 Einleitung", "2 Verfahren"]), ("sections nested", tree[1][1] == ["1.1 Ziel"] and tree[2][1] == ["2.1.1 Tief"]),
           ("a page outside the document is skipped", all(t != "99 Weit weg" for t, _ in tree) and n == 5)]
# the API
from bookscan.app import server  # noqa: E402
from bookscan.core import sample  # noqa: E402
p = sample.create("Ueb")
OL.save(p.root, rows)
H = server.Handler
sent = {}
h = H.__new__(H)
h._json = lambda data, status=200: sent.update(data=data, status=status) or data
h._body = lambda: BODY
BODY = {"action": "level", "text": "1.1 Ziel", "level": 3}
h._p_headings(p, "POST", ["headings"], {})
BODY = {"action": "drop", "text": "2 Verfahren"}
h._p_headings(p, "POST", ["headings"], {})
h._p_outline(p, "GET", ["outline"], {})
got = {r["text"]: r for r in sent["data"]}
checks += [("the outline shows the corrections", got["1.1 Ziel"]["level"] == 3 and got["1.1 Ziel"]["original"] == 2 and got["2 Verfahren"]["dropped"]),
           ("others stay as found", got["1 Einleitung"]["level"] == 1 and not got["1 Einleitung"]["dropped"])]
BODY = {"action": "level", "text": "x", "level": 9}
try:
    h._p_headings(p, "POST", ["headings"], {})
    refused = False
except ValueError:
    refused = True
BODY = {"action": "reset"}
h._p_headings(p, "POST", ["headings"], {})
h._p_outline(p, "GET", ["outline"], {})
checks += [("a depth outside 1 to 5 is refused", refused), ("reset brings everything back", all(not r["dropped"] and r["level"] == r["original"] for r in sent["data"]))]
from types import SimpleNamespace as _NS
from bookscan.text import toc as _T
_page = _NS(lines=[{"words": ["11.12", "Die", "Arbeit", "eines", "Miners:", "Proof", "of", "Work", "(PoW)", "159"]}])
_e1, _e2, _e3 = _T.Entry("Ath ej eines Miners: Proof of Work (PoW)", "159", target=0), _T.Entry("11.12 Die Arbeit eines Miners", "159", target=0), _T.Entry("x" * 120, "159", target=0)
_T.refine_titles([_e1, _e2, _e3], [_page])
checks.append(("a misread section number is mended from the target page", _e1.title == "11.12 Die Arbeit eines Miners: Proof of Work (PoW)"))
checks.append(("a right title stays as printed", _e2.title == "11.12 Die Arbeit eines Miners"))
checks.append(("a long run of noise is cleared", _e3.title == ""))
bad = 0
for name, ok in checks:
    print("OK  " if ok else "FAIL", name)
    bad += not ok
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
