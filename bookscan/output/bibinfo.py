"""What the book says about itself: ISBN, title, author, publisher and year, read off the barcode, the imprint and the
title page. Only suggestions, each with the scan it comes from; nothing is taken over without a click (or `jbs bib --take`).

Everything runs on this computer, from the text already recognised. An ISBN is offered only with a correct check digit."""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import date

import cv2

from ..core.log import swallowed
from ..text import ocr as O

FIRST, LAST = 14, 8                 # pages at both ends that may carry these details
FIELDS = ("isbn", "title", "author", "publisher", "year")
PUBLISHERS = {                      # a word on the page -> the publisher's name as it is written
    "springer vieweg": "Springer Vieweg", "springer spektrum": "Springer Spektrum", "springer gabler": "Springer Gabler", "springer": "Springer",
    "hanser": "Carl Hanser Verlag", "c.h.beck": "C.H.Beck", "c. h. beck": "C.H.Beck", "suhrkamp": "Suhrkamp", "reclam": "Reclam", "rowohlt": "Rowohlt",
    "dtv": "dtv", "klett-cotta": "Klett-Cotta", "de gruyter": "De Gruyter", "wiley-vch": "Wiley-VCH", "wiley": "Wiley", "o'reilly": "O'Reilly",
    "dpunkt": "dpunkt.verlag", "rheinwerk": "Rheinwerk", "mitp": "mitp", "vandenhoeck": "Vandenhoeck & Ruprecht", "transcript": "transcript",
    "campus verlag": "Campus", "s. fischer": "S. Fischer", "kiepenheuer": "Kiepenheuer & Witsch", "piper": "Piper", "kohlhammer": "Kohlhammer",
    "oxford university press": "Oxford University Press", "cambridge university press": "Cambridge University Press", "mit press": "MIT Press",
    "propyläen": "Propyläen", "propylaeen": "Propyläen", "ullstein": "Ullstein", "droemer": "Droemer Knaur", "heyne": "Heyne", "goldmann": "Goldmann",
    "thieme": "Thieme", "beltz": "Beltz", "herder": "Herder", "mohr siebeck": "Mohr Siebeck", "böhlau": "Böhlau", "cornelsen": "Cornelsen",
    "brockhaus": "Brockhaus", "insel verlag": "Insel", "harpercollins": "HarperCollins", "macmillan": "Macmillan",
    "mcgraw": "McGraw Hill", "morgan kaufmann": "Morgan Kaufmann", "no starch": "No Starch Press", "packt": "Packt", "apress": "Apress",
    "penguin": "Penguin", "routledge": "Routledge", "addison-wesley": "Addison-Wesley", "pearson": "Pearson", "elsevier": "Elsevier"}
ISBN_AFTER = re.compile(r"ISBN(?:[\s-]*1[03])?\s*[:.]?\s*([0-9OoIl][0-9OoIlXx\s\-\u2010-\u2015]{8,24})", re.I)
EBOOK = re.compile(r"e-?book|e-?pub|\bpdf\b|online", re.I)
NEAR_RIGHTS = re.compile(r"(?:©|\(c\)|copyright)(.{0,200})", re.I)
YEAR = re.compile(r"(?<![\d\-/.])((?:19|20)\d{2})(?![\d\-/])")
RIGHTS = re.compile(r"(?:©|\(c\)|copyright)\s*(?:\d{4}\s*[,/\-–]\s*)*((?:19|20)\d{2})", re.I)
EDITION = re.compile(r"auflage|edition|édition|edición", re.I)
NAME = re.compile(r"^(?:(?:Prof|Dr|Dipl)[.\-][\w.\- ]*?\s)?([A-ZÄÖÜ][\w'’\-]+(?:\s+(?:[A-Z]\.|von|van|de|der|[A-ZÄÖÜ][\w'’\-]+)){1,3})$")
NOT_A_TITLE = re.compile(r"^(vorwort|inhalt|contents|preface|impressum|autor|autoren|einleitung|index|widmung)\b", re.I)
NOT_A_NAME = re.compile(r"verlag|press|auflage|edition|band|bibliografi|information|universit|hochschule|isbn|mit \d", re.I)


def isbn_ok(digits: str) -> bool:
    if len(digits) == 13 and digits.isdigit() and digits[:3] in ("978", "979"):
        return sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(digits)) % 10 == 0
    if len(digits) == 10 and digits[:9].isdigit() and (digits[9].isdigit() or digits[9] == "X"):
        return sum((10 - i) * (10 if d == "X" else int(d)) for i, d in enumerate(digits)) % 11 == 0
    return False


def clean_isbn(text: str) -> str:
    """The bare digits of an ISBN (no spaces, no hyphens), or "" if it is not a correct one."""
    t = re.sub(r"^\s*ISBN(?:[\s-]*1[03])?\s*[:.]?", "", str(text), flags=re.I)
    digits = re.sub(r"[\s\-\u2010-\u2015.]", "", t).upper()
    return digits if isbn_ok(digits) else ""


def hyphenated(run: str, bare: str) -> str:
    """The ISBN with its hyphens as they are printed; without any hyphen there, just the digits. A space where a hyphen
    was lost by the recognition becomes one, a space inside a group goes."""
    t = re.sub(r"[\u2010-\u2015]", "-", run.strip())
    t = re.sub(r"\s*-\s*", "-", t)
    out, seen = "", 0
    for c in t:                                     # only as far as the number itself goes
        if c in "-" or c.isspace():
            out += c
            continue
        if seen == len(bare):
            break
        out += bare[seen]
        seen += 1
    out = out.strip(" -")
    if "-" not in out:
        return bare
    groups = 4 if len(bare) == 13 else 3
    out = re.sub(r"\s+", "" if out.count("-") >= groups else "-", out)
    return out if re.sub(r"-", "", out) == bare and "--" not in out else bare


def _isbn_in(run: str) -> str:
    """The first correct ISBN at the start of what follows the word "ISBN", with 0/O and 1/l read the right way, with its
    hyphens as printed."""
    read = run.upper().replace("O", "0").replace("I", "1").replace("L", "1")
    digits = re.sub(r"[^0-9X]", "", read)
    for n in (13, 10):
        if isbn_ok(digits[:n]):
            return hyphenated(read, digits[:n])
    return ""


def clean(text: str) -> str:
    """A name or title without the debris of text recognition; words all in capitals are written normally."""
    t = unicodedata.normalize("NFKC", text)
    t = "".join(c for c in t if c.isalnum() or c in " .,:;!?'’&()/+-–")
    t = re.sub(r"\s+", " ", t).strip(" .,:;-–/+&'’(")
    return " ".join(w.capitalize() if len(w) > 3 and w.isupper() else w for w in t.split())


def _lines(h) -> list[tuple[str, int, int]]:
    """(text, height, confidence) of the lines of a page that can be believed."""
    out = []
    for line in h.lines:
        conf = sum(line["confs"]) / max(1, len(line["confs"]))
        text = " ".join(line["words"]).strip()
        if text and conf >= 75:
            out.append((text, line["bbox"][3] - line["bbox"][1], int(conf)))
    return out


def _could_be_title(text: str) -> bool:
    letters = sum(c.isalpha() for c in text)
    return (letters >= 0.6 * len(text.replace(" ", "")) and letters >= 4 and not text.rstrip().endswith("!")
            and not any(re.search(r"(?<![\w])" + re.escape(k) + r"(?![\w])", text.lower()) for k in PUBLISHERS))


def _names(lines: list, head: list, title: str) -> list[str]:
    """The lines of a title page that look like the names of people."""
    out, words = [], set(title.lower().split())
    for text, _, _ in lines:
        m = NAME.match(clean(text))
        if text not in head and m and not NOT_A_NAME.search(text) and not words & set(m.group(1).lower().split()):
            out.append(clean(m.group(1)))
    return out


def from_pages(pages: list[tuple[int, int, list]]) -> dict[str, list[dict]]:
    """pages: (scan number, place in the book, lines) of the first and last pages."""
    found: dict[str, list[tuple[float, dict]]] = {k: [] for k in FIELDS}

    def offer(field: str, value: str, score: float, scan: int, page: int, how: str):
        if value:
            found[field].append((score, {"value": value, "scan": scan, "page": page, "how": how}))

    titles = []
    for scan, pos, lines in pages:
        whole = " ".join(t for t, _, _ in lines)
        imprint = bool(re.search(r"ISBN|©|copyright|bibliografi", whole, re.I))
        for text, _, _ in lines:
            m = ISBN_AFTER.search(text)
            if m:
                offer("isbn", _isbn_in(m.group(1)), 1.0 if EBOOK.search(text) else 3.0, scan, pos, "imprint, e-book" if EBOOK.search(text) else "imprint")
            r = RIGHTS.search(text)
            if r and int(r.group(1)) <= date.today().year + 1:
                offer("year", r.group(1), 3.0, scan, pos, "imprint")
        if not any(f["how"] == "imprint" for _, f in found["year"] if f["scan"] == scan):
            near = NEAR_RIGHTS.search(whole)                   # "© Ullstein Buchverlage GmbH, Berlin 2024": the year stands further off
            y = YEAR.search(near.group(1)) if near else None
            if y and int(y.group(1)) <= date.today().year + 1:
                offer("year", y.group(1), 2.5, scan, pos, "imprint")
        low = whole.lower()
        for key, name in PUBLISHERS.items():
            if re.search(r"(?<![\w])" + re.escape(key) + r"(?![\w])", low):
                offer("publisher", name, 3.0 if imprint else 1.0, scan, pos, "imprint" if imprint else "page")
                break
        if imprint or not lines or len(lines) > 16:
            continue
        lines = [x for x in lines if _could_be_title(x[0])]                  # publisher's mark, rulers and slogans are none
        if not lines:
            continue
        tall = max(h for _, h, _ in lines)
        head = [t for t, h, _ in lines if h >= 0.8 * tall]
        title = clean(" ".join(head))
        if 4 <= len(title) <= 120 and len(head) <= 3 and not NOT_A_TITLE.match(title) and len(lines) > len(head):
            names = _names(lines, head, title)
            bonus = (2.0 if any(EDITION.search(t) for t, _, _ in lines) else 0.0) + (1.5 if names else 0.0)
            titles.append((bonus + tall / 200.0 - (pos / 100.0 if pos <= FIRST else 5.0), scan, pos, title, names))
    for score, scan, pos, title, names in sorted(titles, key=lambda x: -x[0])[:3]:
        offer("title", title, score, scan, pos, "title page")
        if names and len(names) <= 4:
            offer("author", ", ".join(names), score, scan, pos, "title page")
    out = {}
    for field, hits in found.items():
        seen: list[str] = []
        for _, hit in sorted(hits, key=lambda x: -x[0]):
            same = clean_isbn(hit["value"]) if field == "isbn" else hit["value"].lower()
            if same not in seen:
                seen.append(same)
                out.setdefault(field, []).append(hit)
        if field == "publisher":                       # "Springer" beside "Springer Vieweg" is the same publisher, named in full on the other page
            names = [h["value"].lower() for h in out.get(field, [])]
            out[field] = [h for h in out.get(field, []) if not any(n != h["value"].lower() and n.startswith(h["value"].lower() + " ") for n in names)]
        out[field] = out.get(field, [])[:3]
    return out


def _barcode(img) -> str:
    """The ISBN of the barcode on a picture (back cover), or ""."""
    if img is None or not hasattr(cv2, "barcode"):
        return ""
    try:
        ok, codes, _, _ = cv2.barcode.BarcodeDetector().detectAndDecodeWithType(img)
    except (cv2.error, ValueError):
        swallowed("bibinfo.barcode")
        return ""
    return next((d for d in (clean_isbn(c) for c in (codes if ok else ())) if len(d) == 13), "")


def take(project, chosen: dict[str, dict]):
    """Writes suggestions into the project and notes where each came from."""
    for field, hit in chosen.items():
        project.set_meta(field, hit["value"])
    note_sources(project, chosen)


def note_sources(project, chosen: dict[str, dict]):
    """Kept with the project: from which scan a value was read. A value changed by hand loses its note."""
    have = sources(project)
    have.update({k: {x: h[x] for x in ("value", "scan", "page", "how") if x in h} for k, h in chosen.items() if k in FIELDS})
    meta = project.metadata()
    project.set_meta("sources", json.dumps({k: h for k, h in have.items() if h.get("value") == meta.get(k)}, ensure_ascii=False))


def sources(project) -> dict:
    try:
        return json.loads(project.metadata().get("sources") or "{}")
    except ValueError:
        return {}


def checked(field: str, value: str) -> str:
    """A value as it is stored: an ISBN only with a correct check digit, with the hyphens it was given and without spaces,
    everything else trimmed."""
    value = " ".join(str(value).split())
    if field == "isbn" and value:
        bare = clean_isbn(value)
        if not bare:
            raise ValueError("Not a correct ISBN (check digit)")
        return hyphenated(re.sub(r"^\s*ISBN(?:[\s-]*1[03])?\s*[:.]?", "", value, flags=re.I), bare)
    return value


def detect(project) -> dict[str, list[dict]]:
    """Suggestions for the fields of the project, from what has been read and photographed so far."""
    pages = project.pages()
    ends = [(i, p) for i, p in enumerate(pages, 1) if i <= FIRST or i > len(pages) - LAST or (p.overrides or {}).get("mode") == "cover"]
    read = []
    for i, p in ends:
        f = project.root / "cache" / "ocr" / f"{p.key}.hocr"
        if f.is_file() and not (p.overrides or {}).get("redact"):
            read.append((p.capture_id, i, _lines(O.parse_hocr(f))))
    out = from_pages(read)
    for i, p in ends:
        if (p.overrides or {}).get("mode") != "cover":
            continue
        flat = project.root / "cache" / "processed" / f"{p.key}_flat.jpg"
        code = _barcode(cv2.imread(str(flat if flat.is_file() else project.root / p.file)))
        if code:                  # the barcode is the surest source there is; its hyphens come from the print, if found there
            printed = next((h["value"] for h in out["isbn"] if clean_isbn(h["value"]) == code), code)
            out["isbn"] = [{"value": printed, "scan": p.capture_id, "page": i, "how": "barcode"}] + [h for h in out["isbn"] if clean_isbn(h["value"]) != code]
            break
    return out
