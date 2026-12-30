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
check("only the printed book's ISBN, not the e-book's", [h["value"] for h in got["isbn"]] == ["978-3-446-45468-2"], got["isbn"])
check("title", first["title"] == "Angewandte Kryptographie", first)
check("authors", first["author"] == "Wolfgang Ertel; Ekkehard Löhmann", first)
check("the edition is no title", first["edition"] == "5., überarbeitete und erweiterte Auflage" and len(got["title"]) == 1, got["title"])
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
L = lambda *rows: [(t, h, 92) for t, h in rows]   # noqa: E731
many = L(("Autoren Eva Adam, Karl Berg, Ute von Cramm,", 48), ("Max Dorn und Ada Ernst", 48), ("Lektorat Paul Fink", 48), ("Satz Karl Berg", 44), ("Übersetzung: Rita Gans", 44),
         ("ISBN 978-3-446-45468-2 ISBN 978-3-446-45704-1 (eBook)", 40), ("4., aktualisierte Auflage 2026", 40), ("© Rheinwerk Verlag, Bonn 2026", 40),
         ("Das Original erschien 2005 unter dem Titel The Big Book bei Example Press.", 40), ("Autoren und Verlag übernehmen keine Haftung.", 40))
front = L(("Adam, Berg, Cramm, Dorn, Ernst", 98), ("Das große Buch", 180), ("Alles über", 90), ("Beispiele", 90), ("Rheinwerk", 100))
noise = L(("a Mühlh 3 Merseburg Heutige Grenzen", 95), ("ve Schweiz Innsbruck", 97), ("Vom Aufstand erfasste Gebiete", 70))
toc = L(("Auf einen Blick", 100), ("Einführung und Werkzeuge", 76), ("Rheinwerk", 40))
late = L(("Weitere Bücher von Ullstein", 90), ("ISBN 978-3-549-10051-6", 50), ("© 1987 Ullstein", 50))
got3 = B.from_pages([(3, 3, noise), (4, 4, front), (5, 5, toc), (6, 6, many), (300, 300, late)])
one = {k: [h["value"] for h in v] for k, v in got3.items()}
check("many authors, over two lines", one["author"] == ["Eva Adam; Karl Berg; Ute von Cramm; Max Dorn; Ada Ernst"], one["author"])
check("the publisher's editor and the translator by their label", (one["lector"], one["translator"]) == (["Paul Fink"], ["Rita Gans"]), one)
check("no title from a map or an overview", one["title"] == ["Das große Buch"], one["title"])
check("the subtitle stands below the title", one["subtitle"] == ["Alles über Beispiele"], one["subtitle"])
check("two numbers on one line: the printed one", one["isbn"] == ["978-3-446-45468-2"], one["isbn"])
check("nothing from the advertisements at the end; the year of this edition", (one["publisher"], one["year"], one["place"]) == (["Rheinwerk"], ["2026"], ["Bonn"]), one)
check("the title of the original", one["original_title"] == ["The Big Book"], one["original_title"])
got4 = B.from_pages([(3, 3, L(("ISBN: Print 978-3-86490-737-1 PDF 978-3-96088-990-8 ePub 978-3-96088-991-5", 40), ("Copyright 2020 dpunkt.verlag GmbH", 40),
                              ("Authorized German translation of the English original 2012 by A. Writer, ISBN 978-1-59184-640-6.", 40)))])
check("'Print' before the number; not the number of the book it was translated from", [h["value"] for h in got4["isbn"]] == ["978-3-86490-737-1"], got4["isbn"])
split = B.from_pages([(3, 3, L(("Bibliografische Information der Nationalbibliothek, Copyright 2020 dpunkt.verlag GmbH", 40), ("Authorized German translation of the English original", 40),
                               ("»Turn The Ship Around« 2012 by Louis David Marquet, ISBN 978-1-59184-640-6.", 40)))])
check("also when the sentence runs over two lines", not split["isbn"], split["isbn"])
ship = [(1, 1, L(("Eine wahre Geschichte vom Führen", 120), ("Aus dem Englischen von Ralf Lethmate und Urs Reupke", 85), ("dpunkt.verlag", 91))),
        (4, 4, L(("Ralf Lethmate flog als Schüler", 70), ("und lernte das Rudern.", 70))),
        (5, 5, L(("L. David Marquet", 77), ("Reiß das Ruder rum!", 170), ("Eine wahre Geschichte vom Führen", 99), ("von Ralt Lethwnate und Urs Reupke", 87)))]
got5 = {k: [h["value"] for h in v] for k, v in B.from_pages(ship).items() if v}
check("a title with an exclamation mark, the subtitle ends before the people", (got5["title"], got5["subtitle"]) == (["Reiß das Ruder rum!"], ["Eine wahre Geschichte vom Führen"]), got5)
check("an author with an initial in front; 'von' beside the author's name translated it; spelled as most pages do",
      (got5["author"], got5["translator"]) == (["L. David Marquet"], ["Ralf Lethmate; Urs Reupke"]), got5)
alone = B.from_pages([(3, 3, L(("Das große Buch", 180), ("Alles über Beispiele", 90), ("von Eva Meier", 80)))])
check("'von' below a title with nobody else on the page wrote it", [h["value"] for h in alone["author"]] == ["Eva Meier"] and not alone["translator"], alone["author"])
listed = B.from_pages([(3, 3, L(("ISBN:", 40), ("Print 978-3-86490-737-1", 40), ("PDF 978-3-96088-990-8", 40), ("Copyright 2020 dpunkt.verlag GmbH", 40),
                                ("Authorized German translation of the English original", 40), ("2012 by A. Writer, ISBN 978-1-59184-640-6.", 40)))])
check("a list of numbers below the word ISBN", [h["value"] for h in listed["isbn"]] == ["978-3-86490-737-1"], listed["isbn"])
below = B.from_pages([(3, 3, L(("Titel der englischen Originalausgabe: The Big Book", 40), ("ISBN 978-3-86490-737-1", 40), ("Copyright 2020 dpunkt.verlag GmbH", 40)))])
check("the book's own number below the title of the original stays", [h["value"] for h in below["isbn"]] == ["978-3-86490-737-1"], below["isbn"])
check("a number the picture cuts off is none", B._isbn_in("978-3-527-5099 ") == "" and B._isbn_in("978-3-527-50") == "")
check("degrees and places of work go", B.person("Prof. Dr. rer. nat. Eva Meier, Hochschule X") == "Eva Meier" and B.person("Dipl.-Ing. (FH) Jo Kern") == "Jo Kern")
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
