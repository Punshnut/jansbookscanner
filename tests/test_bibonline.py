"""The answer of the library catalogue is read correctly; nothing is asked without a correct ISBN. No network here."""
import sys

from bookscan.output import bibonline

XML = """<?xml version="1.0"?><searchRetrieveResponse xmlns="http://www.loc.gov/zing/srw/"><records><record><recordData>
<record xmlns="http://www.loc.gov/MARC21/slim" type="Bibliographic">
<datafield tag="041"><subfield code="a">ger</subfield></datafield><datafield tag="100"><subfield code="a">Mustermann, Erika</subfield><subfield code="4">aut</subfield></datafield>
<datafield tag="245"><subfield code="a">\u0098Das\u009c Beispiel</subfield><subfield code="b">mit Untertitel</subfield></datafield><datafield tag="250"><subfield code="a">2. Auflage</subfield></datafield>
<datafield tag="264"><subfield code="a">[Berlin]</subfield><subfield code="a">Wien</subfield><subfield code="b">Example Press</subfield><subfield code="c">[2019]</subfield></datafield>
<datafield tag="490"><subfield code="a">Reihe</subfield><subfield code="v">7</subfield></datafield><datafield tag="650"><subfield code="a">Beispiel</subfield></datafield>
<datafield tag="700"><subfield code="a">Someone, Else</subfield><subfield code="4">trl</subfield></datafield><datafield tag="700"><subfield code="a">Zweite, Zoe</subfield><subfield code="4">aut</subfield></datafield>
</record></recordData></record></records></searchRetrieveResponse>""".encode()
ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


got = bibonline.parse(XML)
check("title, people with their role, edition, publisher, series", got == {"title": "Das Beispiel", "subtitle": "mit Untertitel", "edition": "2. Auflage", "publisher": "Example Press", "place": "Berlin",
      "series": "Reihe", "volume": "7", "year": "2019", "language": "de", "keywords": "Beispiel", "author": "Erika Mustermann; Zoe Zweite", "translator": "Else Someone"}, got)
old = bibonline.parse(XML.replace(b">aut<", b">ctb<"))
check("older records call the authors contributors", old["author"] == "Erika Mustermann; Zoe Zweite" and "contributor" not in old, old)
check("an unknown number gives nothing", bibonline.parse(b'<searchRetrieveResponse xmlns="http://www.loc.gov/zing/srw/"/>') == {})
try:
    bibonline.lookup("9783000000000")
    check("a wrong check digit is not sent", False)
except ValueError:
    check("a wrong check digit is not sent", True)
print("Result:", "all ok" if ok else "FAILURES")
sys.exit(0 if ok else 1)
