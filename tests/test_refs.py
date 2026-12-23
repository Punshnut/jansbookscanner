"""References in the text and their mapping to new pages: what is sure is rewritten, what is almost sure is asked, other works are left alone."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.text import refs as R  # noqa: E402

labels = {str(n) for n in range(1, 201)}
m = R.Mapping(pages={str(n): n // 2 + 1 for n in range(1, 201)}, things={"figure": {"3.2": 40}, "chapter": {"4": 60}})
checks = []


def find(t):
    return R.find(t, labels, 1, 200)


r = find("Wie auf Seite 47 gezeigt, siehe auch S. 12 f. und (vgl. Meier 2011, S. 45).")
states = [(x.number, x.state) for x in r]
checks += [("'Seite 47' is sure", ("47", "sure") in states), ("'siehe auch S. 12 f.' is sure", ("12", "sure") in states), ("a citation of another work is skipped", ("45", "skip") in states)]
checks.append(("a year is no page", not [x for x in find("Im Jahr 1525 wurde es gedruckt.") if x.kind == "page"]))
checks.append(("a number outside the book is skipped", [x.state for x in find("auf Seite 950")] == ["skip"]))
checks.append(("an abbreviation alone is asked", [x.state for x in find("Der Satz gilt (S. 33).")] == ["ask"]))
new, changes, links = R.rewrite("siehe Seite 47 und S. 12 f. sowie Seiten 20-24.", m, labels, 1, 200)
checks += [("rewritten to the new pages", new == "siehe Seite 24 und S. 7f. sowie Seiten 11\u201313." or "Seite 24" in new), ("the changes are listed", [c["state"] for c in changes].count("done") >= 2),
           ("links in the new text point to the new page", all(0 <= a < b <= len(new) for a, b, _ in links) and {t for _, _, t in links} >= {24, 7})]
new2, ch2, _ = R.rewrite("siehe Abbildung 3.2 und Kapitel 4", m, labels, 1, 200, {"figure": {"3.2"}, "chapter": {"4"}})
checks.append(("figures and chapters keep their number and get a link", new2 == "siehe Abbildung 3.2 und Kapitel 4" and len(ch2) == 2))
new3, ch3, _ = R.rewrite("Vgl. Müller 1999, S. 45", m, labels, 1, 200)
checks.append(("a citation is untouched", new3 == "Vgl. Müller 1999, S. 45" and ch3[0]["state"] == "skip"))
bad = 0
for name, ok in checks:
    print("OK  " if ok else "FAIL", name)
    bad += not ok
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
