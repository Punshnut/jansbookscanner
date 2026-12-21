"""The answer of the library catalogue is read correctly; nothing is asked without a correct ISBN. No network here."""
import sys

from bookscan.output import bibonline

XML = b"""<?xml version="1.0"?><searchRetrieveResponse xmlns="http://www.loc.gov/zing/srw/"><records><record><recordData>
<dc xmlns="http://www.openarchives.org/OAI/2.0/oai_dc/" xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:title>Example book : with a subtitle / Erika Mustermann</dc:title><dc:creator>Mustermann, Erika [Verfasser]</dc:creator>
<dc:creator>Someone, Else [\xc3\x9cbersetzer]</dc:creator><dc:publisher>Berlin : Example Press</dc:publisher><dc:date>2019</dc:date></dc>
</recordData></record></records></searchRetrieveResponse>"""
ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


got = bibonline.parse(XML)
check("title, author, publisher, year", got == {"title": "Example book: with a subtitle", "author": "Erika Mustermann", "publisher": "Example Press", "year": "2019"}, got)
check("an unknown number gives nothing", bibonline.parse(b'<searchRetrieveResponse xmlns="http://www.loc.gov/zing/srw/"/>') == {})
try:
    bibonline.lookup("9783000000000")
    check("a wrong check digit is not sent", False)
except ValueError:
    check("a wrong check digit is not sent", True)
print("Result:", "all ok" if ok else "FAILURES")
sys.exit(0 if ok else 1)
