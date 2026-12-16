"""Orientation and script detection: parsing and recommendations (pure functions)."""
from collections import Counter

from bookscan.text import orient

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


OUT = """Page number: 0
Orientation in degrees: 180
Rotate: 180
Orientation confidence: 24.50
Script: Fraktur
Script confidence: 6.10
"""
r = orient.parse_osd(OUT)
check("parses rotation, confidence and script", r == {"rotate": 180, "conf": 24.5, "script": "Fraktur", "script_conf": 6.1}, r)
check("garbage gives None", orient.parse_osd("Too few characters. Skipping this page") is None)
check("Latin needs no advice", orient.recommend(Counter({"Latin": 200}), "deu+eng", ["deu", "eng"]) == [])
a = orient.recommend(Counter({"Fraktur": 50, "Latin": 3}), "deu+eng", ["deu", "eng", "frk"])
check("Fraktur: recommends the installed data and how to set it", len(a) == 1 and "frk" in a[0] and "installed" in a[0], a)
a = orient.recommend(Counter({"Greek": 10}), "deu+eng", ["deu", "eng"])
check("Greek not installed: says what to install", "install" in a[0] and "ell" in a[0], a)
a = orient.recommend(Counter({"Fraktur": 40}), "frk+deu", ["frk", "deu"])
check("matching language data in use: says it fits", "fits" in a[0], a)
check("a few odd pages are ignored", orient.recommend(Counter({"Fraktur": 2}), "deu", ["frk"]) == [])
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
