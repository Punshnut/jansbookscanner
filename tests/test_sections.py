"""Section numbers of a contents list follow one another; what the reading made of them is mended, merged lines are told apart."""
from types import SimpleNamespace as NS

from bookscan.text import sections as S
from bookscan.text import toc as T


def check(name, ok, info=""):
    print(("ok   " if ok else "FAIL ") + name, "" if ok else info)
    assert ok, name


got = S.mend(["6.4 Eins", "6.4.1 Zwei", "6.4.2 Drei", "6.43 Vier", "6.5 Sechs", "6.6 Sieben", "7 Message", "6.8 Neun", "7 Neu", "73 Falsch", "7.1 Zehn"])
check("6.43 is 6.4.3, a bare 7 between 6.6 and 6.8 is 6.7, a true chapter stays", got[3:9] == ["6.4.3 Vier", "6.5 Sechs", "6.6 Sieben", "6.7 Message", "6.8 Neun", "7 Neu"], got)
plain = ["1914 Der Krieg", "Zwei Brüder", "3 Wochen", "Ende"]
check("a list without section numbers is left alone", S.mend(plain) == plain)
check("lines that ran into one entry are told apart", S.split("1.1.1 Erstes Thema 1.1.2 Zweites Thema") == ["1.1.1 Erstes Thema", "1.1.2 Zweites Thema"])
check("also where the first number is misread, when the entry before vouches for the second", S.split("211.3 Lesen 7.2 Bausteine", (7,)) == ["211.3 Lesen", "7.2 Bausteine"])
check("a reference inside a title is none", S.split("5.1 Nachtrag zu 3.2 Tabellen") == ["5.1 Nachtrag zu 3.2 Tabellen"])

row = [T.Entry(title=f"Teil {n}", number=str(n)) for n in (3, 9, 14, 22, 31, 40, 1, 55, 60, 71)]
check("a page number that breaks the rising order counts as not read", [e.number for e in T.drop_misread_numbers(row)][6] == "" and sum(bool(e.number) for e in row) == 9)


def page(*lines):
    ls = [{"words": t.split(), "bbox": (0, y, 500, y + 20)} for y, t in lines]
    return NS(page=(0, 0, 600, 1000), lines=ls, words=[(w, 90, 10, ln["bbox"][1], 60, ln["bbox"][3]) for ln in ls for w in ln["words"]])


book = [page((300, "2.2 Aufbau der Geräte")), page((50, "2.2 Aufbau der Geräte 11"), (400, "2.3 Verwandte Bauteile")), page((50, "2.3 Verwandte Bauteile"), (500, "2.4 Messung"))]
es = [T.Entry(title="2.2 Aufbau der Geräte", number="10"), T.Entry(title="2.3 Verwandte Bauteile", number=""), T.Entry(title="2.4 Messung", number="12")]
T.resolve_targets(es, ["10", "11", "12"], book, set())
check("the heading counts, not the running head that repeats its number; a lost page number is filled in", [(e.target, e.number) for e in es] == [(0, "10"), (1, "11"), (2, "12")], es)
