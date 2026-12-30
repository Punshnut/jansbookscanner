"""Book details from the German National Library (DNB), by ISBN. Runs only when a person asks for it (button or
`jbs bib --online`), never on its own. Only the ISBN leaves the computer."""
from __future__ import annotations

import re
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from ..core import persons as PE
from .bibinfo import clean_isbn

URL = "https://services.dnb.de/sru/dnb"
NAME = "DNB"
ROLE_OF = {code: field for field, code in PE.ROLES.items()} | {"win": "foreword", "wpr": "foreword", "pht": "illustrator", "art": "illustrator"}
LANGUAGES = {"ger": "de", "eng": "en", "fre": "fr", "spa": "es", "ita": "it", "dut": "nl", "por": "pt", "pol": "pl", "cze": "cs", "dan": "da", "swe": "sv", "fin": "fi",
             "gle": "ga", "gre": "el", "hun": "hu", "rum": "ro", "rus": "ru", "tur": "tr", "ukr": "uk", "bul": "bg"}


def _text(s: str | None) -> str:
    """Composed letters, without the marks a catalogue puts round words it does not sort by, and without the brackets of what was inferred."""
    t = unicodedata.normalize("NFC", re.sub(r"[\x80-\x9f]", "", s or ""))
    return re.sub(r"\s+", " ", re.sub(r"[\[\]]", "", t)).strip(" /:;,=")


def parse(xml: bytes) -> dict[str, str]:
    """The first record of an SRU answer in MARC 21, as fields of the project; {} where the library does not know the number."""
    record = next((e for e in ET.fromstring(xml).iter() if e.tag.endswith("}record") and any(c.tag.endswith("}datafield") for c in e)), None)
    if record is None:
        return {}
    rows = [(f.get("tag", ""), [(s.get("code", ""), _text(s.text)) for s in f if s.text]) for f in record if f.tag.endswith("}datafield")]

    def first(tag: str, code: str) -> str:
        return next((v for t, subs in rows if t == tag for c, v in subs if c == code and v), "")

    out = {"title": first("245", "a"), "subtitle": first("245", "b"), "edition": first("250", "a"), "publisher": first("264", "b") or first("260", "b"),
           "place": re.sub(r"\s+u\.\s?a\.$", "", first("264", "a") or first("260", "a")), "series": first("490", "a"), "volume": first("490", "v") or first("245", "n"),
           "original_title": first("240", "a"), "doi": next((dict(subs).get("a", "") for t, subs in rows if t == "024" and dict(subs).get("2") == "doi"), "")}
    if first("245", "p"):                                            # a volume with a title of its own: the work, then the part
        out["subtitle"] = first("245", "p")
    year = re.search(r"(1[5-9]|20)\d{2}", first("264", "c") or first("260", "c"))
    out["year"] = year.group(0) if year else ""
    out["language"] = LANGUAGES.get(first("041", "a"), "")
    out["keywords"] = ", ".join(dict.fromkeys(dict(subs)["a"] for t, subs in rows if t in ("650", "689") and dict(subs).get("a")))[:300]
    people: dict[str, list[str]] = {}
    for tag, subs in rows:
        if tag in ("100", "700") and dict(subs).get("a") and not dict(subs).get("t"):
            codes = [v for c, v in subs if c == "4"] or ["aut" if tag == "100" else "ctb"]
            for role in dict.fromkeys(ROLE_OF[c] for c in codes if c in ROLE_OF):
                people.setdefault(role, []).append(PE.natural(dict(subs)["a"]))
    if not people.get("author") and not people.get("editor") and people.get("contributor"):       # older records call every author a contributor
        people["author"] = people.pop("contributor")
    out |= {role: PE.join(names) for role, names in people.items()}
    return {k: v for k, v in out.items() if v}


def lookup(isbn: str) -> dict[str, str]:
    bare = clean_isbn(isbn)
    if not bare:
        raise ValueError("Not a correct ISBN (check digit)")
    query = urllib.parse.urlencode({"version": "1.1", "operation": "searchRetrieve", "query": f"isbn={bare}", "recordSchema": "MARC21-xml", "maximumRecords": "1"})
    req = urllib.request.Request(f"{URL}?{query}", headers={"User-Agent": "book-scanner"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:           # noqa: S310 (a fixed https address)
            return parse(r.read(1_000_000))
    except (OSError, ET.ParseError) as e:
        raise ValueError("The library could not be reached") from e
