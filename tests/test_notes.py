"""Notes on pages: stored in the project, Markdown and card export, notes follow the page."""
import shutil
import tempfile
from pathlib import Path
from types import SimpleNamespace

from bookscan.core.project import Project
from bookscan.output import notes as NT

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


tmp = Path(tempfile.mkdtemp())
try:
    p = Project.create("nt", base=tmp, layout="single")
    a = NT.add(p, "s1_F", "Wichtig fuer Kapitel 3", "Die Akte liegt heute im Landesarchiv")
    b = NT.add(p, "s2_F", "nur eine Notiz")
    check("notes are stored in the project", (p.root / "notes.json").is_file() and len(NT.load(p)) == 2)
    for bad_args in (("s1_F", "   "), ("s1_F", "x" * 6000)):
        try:
            NT.add(p, *bad_args); check("empty or huge note refused", False)
        except ValueError:
            pass
    check("empty or huge note refused", len(NT.load(p)) == 2)
    pages = [SimpleNamespace(key="s2_F"), SimpleNamespace(key="s1_F")]            # the book order changed: s1 is now second
    labels = [("12", 1.0), ("13", 1.0)]
    meta = {"title": "Der Bauernkrieg", "author": "Hans Meier", "year": "2011", "language": "de"}
    md = NT.markdown(meta, NT.load(p), pages, labels)
    check("markdown follows the page, with quote and citation", md.index("nur eine Notiz") < md.index("Wichtig fuer Kapitel 3") and "> Die Akte liegt heute im Landesarchiv" in md
          and "**p. 13** (scan page 2)" in md and "Meier, Hans (2011): Der Bauernkrieg" in md, md)
    tsv = NT.anki_csv(meta, NT.load(p), pages, labels).splitlines()
    check("one card per note: quote on the front, note and source on the back", len(tsv) == 2 and tsv[1].startswith("Die Akte liegt heute im Landesarchiv\tWichtig fuer Kapitel 3<br>") and "S. 13" in tsv[1], tsv)
    check("a note of a deleted page is left out", "nur eine Notiz" not in NT.markdown(meta, NT.load(p), pages[1:], labels[1:]))
    check("delete", NT.delete(p, a["id"]) and len(NT.load(p)) == 1 and not NT.delete(p, "nope"))
    p.db.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
