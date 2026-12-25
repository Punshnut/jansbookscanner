"""ISBN, title, author, publisher and year from the recognised text: cleaned, checked, and only where it is sound."""
import sys

from bookscan.output import bibinfo as B

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


check("spaces and hyphens go", B.clean_isbn("ISBN: 978-3-446-45468-2") == "9783446454682")
check("typed hyphens stay, spaces go", B.checked("isbn", "ISBN: 978-3-446-45468-2") == "978-3-446-45468-2")
check("typed without hyphens stays bare", B.checked("isbn", "978 3 446454682") == "9783446454682")
check("a wrong check digit is refused", B.clean_isbn("978-3-446-45468-3") == "")
check("ten digits with X", B.clean_isbn("0-8044-2957-X") == "080442957X")
title = [("Wolfgang Ertel", 73, 92), ("Ekkehard Löhmann", 58, 92), ("Angewandte", 189, 96), ("Kryptographie", 193, 96),
         ("5., überarbeitete und erweiterte Auflage", 58, 95), ("HANSER", 114, 96)]
imprint = [("ISBN: 978-3-446-45468-2", 37, 91), ("E-Book-ISBN: 978-3-446-457 04-1", 38, 80), ("© 2018 Carl Hanser Verlag München", 45, 95)]
got = B.from_pages([(7, 7, title), (8, 8, imprint)])
first = {k: (v[0]["value"] if v else "") for k, v in got.items()}
check("the printed book's ISBN before the e-book's", [h["value"] for h in got["isbn"]] == ["978-3-446-45468-2", "978-3-446-45704-1"], got["isbn"])
check("title", first["title"] == "Angewandte Kryptographie", first)
check("authors", first["author"] == "Wolfgang Ertel, Ekkehard Löhmann", first)
check("publisher and year", (first["publisher"], first["year"]) == ("Carl Hanser Verlag", "2018"), first)
check("with the scan it comes from", got["isbn"][0]["scan"] == 8 and got["title"][0]["scan"] == 7)
check("O read for 0", B.from_pages([(1, 1, [("ISBN 978-3-446-45468-2".replace("446", "446").replace("0", "O"), 30, 90)])])["isbn"][0]["value"] == "978-3-446-45468-2")
check("capitals are written normally", B.clean("  ANGEWANDTE |KRYPTOGRAPHIE_ ") == "Angewandte Kryptographie")
check("nothing from running text", not any(B.from_pages([(1, 1, [("Das ist ein Satz wie jeder andere.", 40, 95)] * 30)]).values()))
far = [("Propyläen ist ein Verlag der Ullstein Buchverlage GmbH.", 40, 90), ("© Ullstein Buchverlage GmbH, Berlin 2024", 41, 90), ("ISBN 978-3-549-10051-6", 42, 90)]
got2 = B.from_pages([(9, 9, far)])
check("a year that stands further from the copyright sign", got2["year"] and got2["year"][0]["value"] == "2024", got2["year"])
check("a publisher that was not in the list", got2["publisher"] and got2["publisher"][0]["value"] == "Propyläen", got2["publisher"])
nothing = B.from_pages([(9, 9, [("© Verlag, ISBN 978-3-8362-2018-4", 40, 90), ("Der Aufbau des Buches", 41, 90)])])
check("no year from the digits of an ISBN, no publisher from a common word", not nothing["year"] and not nothing["publisher"], nothing)
both = B.from_pages([(1, 1, [("Springer Vieweg", 30, 90), ("ISBN 978-3-8362-2018-4 © 2020", 20, 90)]), (2, 2, [("Springer", 30, 90), ("Impressum ISBN 978-3-8362-2018-4", 20, 90)])])
check("'Springer' beside 'Springer Vieweg' is one publisher, the full name", [h["value"] for h in both["publisher"]] == ["Springer Vieweg"], both["publisher"])
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
