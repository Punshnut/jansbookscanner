"""BibTeX, CSL-JSON, citation line and methods text."""
import json
import shutil
import tempfile
from pathlib import Path
from types import SimpleNamespace

from bookscan.core.project import Project
from bookscan.output import cite

bad = 0


def check(n, ok):
    global bad
    print(("OK  " if ok else "FAIL"), n)
    bad += not ok


m = {"title": "Der Bauernkrieg", "author": "Hans Meier; Schulz, Eva", "year": "2011", "publisher": "Beck", "isbn": "9783406123450", "language": "de"}
a = cite.authors(m)
check("authors split and ordered", a == [{"family": "Meier", "given": "Hans"}, {"family": "Schulz", "given": "Eva"}])
b = cite.bibtex(m, "x")
check("bibtex has key, authors and year", b.startswith("@book{Meier2011Bauernkrieg") or b.startswith("@book{Meier2011Der") or "Meier2011" in b.split(",")[0])
check("bibtex author format", "author = {Meier, Hans and Schulz, Eva}" in b and "year = {2011}" in b)
c = json.loads(cite.csl_json(m, "x"))[0]
check("csl-json fields", c["type"] == "book" and c["issued"]["date-parts"] == [[2011]] and c["ISBN"] == m["isbn"])
check("citation German page", cite.citation(m, "143") == "Meier, Hans; Schulz, Eva (2011): Der Bauernkrieg. Beck. S. 143.")
check("citation English page", cite.citation({**m, "language": "en"}, "9").endswith("p. 9."))
check("missing data does not break", cite.bibtex({}, "Book1").startswith("@book{") and json.loads(cite.csl_json({}, "Book1"))[0]["title"] == "Book1")
tmp = Path(tempfile.mkdtemp())
try:
    p = Project.create("cit", base=tmp, layout="single")
    p.set_meta("title", "T"); p.set_meta("author", "A B")
    lines = cite.methods(p, SimpleNamespace(dpi=400.0), [1, 2, 3], "deu+eng")
    t = "\n".join(lines)
    check("methods text names software, dpi, languages", "jansbookscanner v" in t and "400 dpi" in t and "deu+eng" in t and "3 pages" in t)
    p.db.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)
from bookscan.output.verify import evenness
rows = [{"brightness": 200 + i % 3, "cast": 0.02, "sharpness": 10000 + i * 10} for i in range(20)] + [{"brightness": 150, "cast": 0.02, "sharpness": 10000}]
ev = evenness(rows)
check("evenness counts a dark capture as outlier", ev and ev["outliers"] == 1 and ev["n"] == 21)
check("evenness needs enough captures", evenness(rows[:3]) is None)
tmp2 = Path(tempfile.mkdtemp())
q = Project.create("fc", base=tmp2, layout="single")
fc = q.forecast()
check("forecast has free space and no need without expected_pages", fc["free_gb"] > 0 and fc["need_gb"] is None and fc["enough"])
q.db.close(); shutil.rmtree(tmp2, ignore_errors=True)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(1 if bad else 0)
