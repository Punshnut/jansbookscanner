"""Book details from the German National Library (DNB), by ISBN. Runs only when a person asks for it (button or
`jbs bib --online`), never on its own. Only the ISBN leaves the computer."""
from __future__ import annotations

import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from .bibinfo import clean_isbn

URL = "https://services.dnb.de/sru/dnb"
DC = "{http://purl.org/dc/elements/1.1/}"
NAME = "DNB"


def parse(xml: bytes) -> dict[str, str]:
    """The first record of an SRU answer in Dublin Core; {} where the library does not know the number."""
    root = ET.fromstring(xml)
    record = next((e for e in root.iter() if e.tag.endswith("}dc") or e.tag == "dc"), None)
    if record is None:
        return {}

    def all_of(tag: str) -> list[str]:
        return [" ".join(e.text.split()) for e in record.findall(DC + tag) if e.text and e.text.strip()]

    out = {}
    if all_of("title"):
        out["title"] = all_of("title")[0].split(" / ")[0].replace(" : ", ": ").strip()     # what follows the slash names the authors
    people = [p for p in all_of("creator") if not re.search(r"\[(?!Verfasser|Author|Herausgeber)", p)]
    names = [" ".join(reversed([x.strip() for x in re.sub(r"\[.*?\]", "", p).strip().split(",", 1)])) for p in people]
    if names:
        out["author"] = ", ".join(dict.fromkeys(names))
    if all_of("publisher"):
        out["publisher"] = all_of("publisher")[0].split(" : ")[-1].strip()
    year = next((m.group(0) for d in all_of("date") if (m := re.search(r"(1[5-9]|20)\d{2}", d))), "")
    if year:
        out["year"] = year
    return out


def lookup(isbn: str) -> dict[str, str]:
    bare = clean_isbn(isbn)
    if not bare:
        raise ValueError("Not a correct ISBN (check digit)")
    query = urllib.parse.urlencode({"version": "1.1", "operation": "searchRetrieve", "query": f"isbn={bare}", "recordSchema": "oai_dc", "maximumRecords": "1"})
    req = urllib.request.Request(f"{URL}?{query}", headers={"User-Agent": "book-scanner"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:           # noqa: S310 (a fixed https address)
            return parse(r.read(1_000_000))
    except (OSError, ET.ParseError) as e:
        raise ValueError("The library could not be reached") from e
