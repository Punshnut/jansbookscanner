"""Regions: the words, currencies, dates and VAT of a place are data; the reading follows the region that fits, or the ones the project chose."""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["JBS_HOME"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bookscan.capture import bulk  # noqa: E402
from bookscan.core import regions as RG  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info if not cond else "")


check("the built-in regions are there", {"de", "ch", "en-gb", "en-us", "fr", "es", "ie"} <= set(RG.all_regions()), sorted(RG.all_regions()))
check("each has what reading needs", all(all(k in d for k in RG.REQUIRED) for d in RG.all_regions().values()))
check("they are described in the language asked for", next(r for r in RG.describe("de") if r["id"] == "de")["title"] == "Deutschland, Österreich")
check("the languages follow the regions", RG.ocr_langs(["de"]) == "deu+eng" and RG.ocr_langs(["fr", "es"]) == "fra+spa+eng" and RG.ocr_langs([]) == "deu+eng", RG.ocr_langs(["fr", "es"]))

us = """ACME Corp
Invoice No. INV-2025-77
Date: 03/14/2025
Subtotal 100.00
Sales tax 8 % 8.00
Total due $108.00
"""
f = bulk.fields(us)
check("a US invoice: region, month-first date, dollars, kind", f["region"] == "en-us" and f["date"] == "2025-03-14" and f["currency"] == "USD" and f["type"] == "Invoice" and f["total"] == "108.00", f)
check("its sums fit", bulk.check_sums(f, bulk.rates_of(f)) == "ok", (f, bulk.check_sums(f)))

uk = "Brightwater Ltd\nInvoice\n14 March 2025\nNet 200.00\nVAT 20 % 40.00\nTotal £240.00\n"
f = bulk.fields(uk)
check("a UK invoice: pounds, day first, VAT 20 %", f["region"] in ("en-gb", "ie") and f["currency"] == "GBP" and f["date"] == "2025-03-14" and f["vat_rate"] == "20", f)

fr = "Boulangerie Martin\nFacture n° 2025-0042\nDate : 14 mars 2025\nTotal HT 100,00\nTVA 20 % 20,00\nTotal TTC 120,00 €\n"
f = bulk.fields(fr)
check("a French invoice", f["region"] == "fr" and f["type"] == "Facture" and f["date"] == "2025-03-14" and f["total"] == "120.00" and f["net"] == "100.00" and f["vat"] == "20.00", f)

ch = "Muster AG\nRechnung\nDatum: 14.03.2025\nTotal CHF 1'234.50\nMwSt 8.1 % 92.50\n"
f = bulk.fields(ch, RG.active(["ch"]))
check("a Swiss invoice: apostrophe thousands, francs, rate 8.1", f["total"] == "1234.50" and f["currency"] == "CHF" and f["vat_rate"] == "8.1", f)

es = "Taller López\nFactura nº 2025/114\nFecha: 14 de marzo de 2025\nBase imponible 100,00\nIVA 21 % 21,00\nTotal a pagar 121,00 EUR\n"
f = bulk.fields(es)
check("a Spanish invoice", f["region"] == "es" and f["type"] == "Factura" and f["total"] == "121.00" and f["vat_rate"] == "21", f)

de = "Telekom\nRechnung\nDatum 14.03.2025\nGesamtbetrag 119,00 EUR\nIBAN DE89 3704 0044 0532 0130 00\n"
f = bulk.fields(de)
check("an IBAN with a right check number is read", f["iban"] == "DE89370400440532013000", f)
check("a wrong one is not", bulk.fields(de.replace("0532 0130 00", "0532 0130 01"))["iban"] == "")

check("the regions a project chose limit the reading", bulk.fields(us, RG.active(["de"]))["region"] == "de")
check("an unknown id is ignored, nothing chosen means all", set(RG.active(["xx"])) == set(RG.all_regions()) and list(RG.active(["fr"])) == ["fr"])
check("a rate that is not usual is said, only when everything else fits", bulk.check_sums({"total": "117.00", "net": "100.00", "vat": "17.00", "vat_rate": "17"}, [19, 7]).startswith("unusual"))

mine = bulk.fields("Gemeinde Musterstadt\nSchadensmeldung\nDatum 14.03.2025\n", RG.active(["de"]), bulk.extra_types("Schadensmeldung=Schaden; Kita"))
check("your own words for kinds come first", mine["type"] == "Schaden", mine)
check("a word without a label is its own label", bulk.extra_types("Kita; x=Y") == {"kita": "Kita", "x": "Y"})

# a region of your own: a new file, no code
folder = Path(os.environ["JBS_HOME"]) / "regions"
folder.mkdir()
nl = {"title": {"en": "Netherlands"}, "languages": ["nld"], "currency": "EUR", "currencies": {"EUR": ["€", "eur"]}, "decimal": ",", "date_order": "dmy",
      "months": {"maart": 3}, "types": {"invoice": {"label": "Factuur", "words": ["factuur"]}}, "total_keys": ["totaal te betalen", "totaal"], "net_keys": ["subtotaal"],
      "vat_keys": ["btw"], "vat_rates": [21, 9, 0], "number_keys": ["factuurnummer"], "stopwords": ["de", "het", "een", "en"]}
(folder / "nl.json").write_text(json.dumps(nl), encoding="utf-8")
check("a new file adds a region", "nl" in RG.all_regions() and RG.ocr_langs(["nl"]) == "nld+eng")
f = bulk.fields("Bakkerij Jansen\nFactuur\nFactuurnummer 2025-31\n14 maart 2025\nSubtotaal 100,00\nBTW 21 % 21,00\nTotaal te betalen 121,00 EUR\n", RG.active(["nl"]))
check("and it is read by it", f["region"] == "nl" and f["type"] == "Factuur" and f["date"] == "2025-03-14" and f["total"] == "121.00" and f["number"] == "2025-31", f)
(folder / "broken.json").write_text("{not json", encoding="utf-8")
check("a broken file is ignored", "broken" not in RG.all_regions())
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
