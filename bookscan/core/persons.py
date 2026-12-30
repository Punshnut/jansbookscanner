"""The people behind a book: how their names are stored, read and written, one rule for every file jbs makes.

One metadata field per role (ROLES); several people in a field are separated by ";". Older projects and typed lists use "," or "and":
`split` reads those too, and tells "Wolfgang Ertel, Ekkehard Löhmann" (two people) from "Ertel, Wolfgang" (one)."""
from __future__ import annotations

import re

# field -> MARC relator code (EPUB, library catalogues)
ROLES = {"author": "aut", "editor": "edt", "translator": "trl", "illustrator": "ill", "foreword": "aui", "lector": "red", "contributor": "ctb"}
PARTICLES = {"von", "van", "de", "der", "den", "del", "della", "di", "da", "du", "la", "le", "zu", "zur", "zum", "ten", "ter", "af", "av"}


def split(raw: str | None) -> list[str]:
    """The names of a field, in their order. A name keeps the way it is written ("Meier, Hans" or "Hans Meier")."""
    text = " ".join(str(raw or "").split())
    if ";" in text:
        return [x.strip(" ,") for x in text.split(";") if x.strip(" ,")]
    out: list[str] = []
    for part in re.split(r"\s+(?:and|und)\s+|\s*&\s*", text):
        bits = [x.strip() for x in part.split(",") if x.strip()]
        whole = [len(b.split()) > 1 and b.split()[0] not in PARTICLES for b in bits]
        if len(bits) > 2 or (len(bits) == 2 and all(whole)):
            out += bits
        elif bits:
            out.append(", ".join(bits))
    return out


def join(names) -> str:
    """The names as one field. A single name that would be read as two ("Johnson & Johnson") keeps a ";" behind it."""
    out = list(dict.fromkeys(n.strip() for n in names if n and n.strip()))
    return "; ".join(out) + (";" if len(out) == 1 and split(out[0]) != out else "")


def parts(name: str) -> dict[str, str]:
    """{family, given} of one name; "von" and its like belong to the family name."""
    if "," in name:
        fam, _, giv = name.partition(",")
        return {"family": fam.strip(), "given": giv.strip()}
    words = name.split()
    if len(words) < 2:
        return {"family": name.strip(), "given": ""}
    at = next((i for i, w in enumerate(words[1:-1], 1) if w in PARTICLES), len(words) - 1)
    return {"family": " ".join(words[at:]), "given": " ".join(words[:at])}


def natural(name: str) -> str:
    """"Meier, Hans" -> "Hans Meier"."""
    p = parts(name)
    return f"{p['given']} {p['family']}".strip()


def of(meta: dict, role: str = "author") -> list[str]:
    return [natural(n) for n in split(meta.get(role))]


def line(meta: dict, most: int = 3) -> str:
    """The people on one line, for lists, covers and labels: the authors, or the editors where there are none; a long list is cut."""
    names = of(meta) or of(meta, "editor") or [n for n in (meta.get("sender"),) if n]
    return ", ".join(names) if len(names) <= most else f"{names[0]} et al."


def full_title(meta: dict) -> str:
    """Title and subtitle as a library writes them."""
    title, sub = (meta.get("title") or "").strip(), (meta.get("subtitle") or "").strip()
    return title + (("" if title.endswith((":", "?", "!")) else ":") + " " + sub if title and sub else "")
