"""What the book says about itself: title, people with their roles, publisher, year, ISBN, edition and more, read off the barcode, the
imprint and the title page. Only suggestions, each with the scan it comes from; nothing is taken over without a click (or `jbs bib --take`).

Few and sound rather than many: one suggestion per field, a second one only where two places in the book really differ. The imprint is ONE page
(the one with the most signs of it), so years and publishers of a bibliography or of advertisements never come in; a title needs a second
witness (people, publisher or edition on the same page, or the same words on another page or in the name of the project).

Everything runs on this computer, from the text already recognised. An ISBN is offered only with a correct check digit."""
from __future__ import annotations

import difflib
import json
import re
import unicodedata
from datetime import date

import cv2

from ..core.log import swallowed
from ..text import ocr as O
from ..core import persons as PE

FIRST, LAST = 14, 8                 # pages at both ends that may carry these details
FIELDS = ("isbn", "title", "subtitle", "author", "editor", "translator", "illustrator", "foreword", "lector", "edition", "publisher", "year", "place",
          "original_title", "doi")
MAIN = ("title", "subtitle", "author", "publisher", "year", "edition", "isbn", "language")             # always shown; every other field only where it is filled or asked for
MAIN_DOC = ("title", "sender", "date", "kind", "number", "language", "keywords")
DOC_FIELDS = ("title", "sender", "date", "number", "kind")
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
PRINTED = r"(?:print(?:ausgabe|ed)?|buch|hardcover|softcover|paperback|hardback|gebunden|broschiert|broschur|relié|broché|rilegato|tapa dura)"
ISBN_AFTER = re.compile(r"ISBN(?:[\s-]*1[03])?\s*[:.]?\s*(?:\(?" + PRINTED + r"\)?\s*[:.]?\s*)?([0-9OoIl][0-9OoIlXx\s\-\u2010-\u2015]{8,24})", re.I)
PRINT_FIRST = re.compile(r"ISBN(?:[\s-]*1[03])?\s*[:.]?\s*\(?" + PRINTED + r"\b", re.I)          # "ISBN: Print 978-... PDF 978-... ePub 978-...": the first number is the printed book's
# the number of the book this one was translated from is not the number of this book
OF_ORIGINAL = re.compile(r"translation of|(?:english|american|french|german|italian|spanish|japanese|original)\s+(?:language\s+)?(?:original|edition|title)|original(?:ly)? published|"
                         r"titel der (?:\w+ )?original|(?:englische|amerikanische|französische|italienische|spanische|\w+sprachige) original|titre original|título original|titolo originale", re.I)
EBOOK = re.compile(r"e-?book|e-?pub|\bpdf\b|online", re.I)
THIS_YEAR = r"((?:19|20)\d{2})"
YEAR = re.compile(r"(?<![\d\-/.])" + THIS_YEAR + r"(?![\d\-/])")
RIGHTS = re.compile(r"(?:©|\(c\)|copyright)", re.I)
EDITION = re.compile(r"\bauflage\b|\baufl\.|\bedition\b|\bédition\b|\bedición\b|\bedizione\b|\bdruck\b", re.I)
EDITION_IS = re.compile(r"((?:\d{1,2}(?:\.|st|nd|rd|th|e|ª)?|first|second|third|fourth|fifth|revised|erste|zweite|dritte)[.,]?\s*(?:,?\s*[a-zäöüßéó]+){0,6}?\s*"
                        r"(?:auflage|aufl\.|edition|édition|edición|edizione))\b", re.I)
SIGNS = ((r"ISBN", 3), (r"©|\(c\)|copyright", 2), (r"bibliogra(?:f|ph)i|cataloging|catalogue record", 2),
         (r"alle rechte|all rights reserved|tous droits|derechos reservados|urheberrechtlich", 1), (r"impressum|\bimprint\b", 1),
         (r"lektorat|satz\b|druck|printed in|umschlag|einband|typeset", 1))
DEGREE = re.compile(r"^(?:(?:Prof|Dr|Dipl|Ing|Mag|Priv|Doz|PD|MSc|BSc|PhD|Inform|Math|Phys|rer|nat|phil|med|jur|pol|habil|h|c|FH|TH|TU|em|Univ)\b[.\-)]*\s*|[(\-])+")
WORD = r"[A-ZÀ-ÖØ-Þ][\w'’]*[a-zà-öø-ÿ][\w'’]*(?:-[A-ZÀ-ÖØ-Þ][\w'’]+)*"
NAME = re.compile(rf"^((?:[A-Z]\.\s?){{0,3}}{WORD}(?:\s+(?:[A-Z]\.|von|van|de|der|den|di|da|du|zu|la|{WORD})){{0,3}}\s+{WORD}|(?:[A-Z]\.\s?){{1,3}}{WORD})$")          # Eva Meier, L. David Marquet, J.R.R. Tolkien
BY = re.compile(r"(?:von|by|par|por|di)\s+(?=[A-ZÀ-Þ])(.*)$")
TRANSLATED = re.compile(r"aus dem (?:\w+ )?\w+(?:en|ischen)\b|[üu]bersetz|translat|tradu(?:it|cido|zione|cción|ction|ttore)", re.I)
NOT_A_TITLE = re.compile(r"^(vorwort|inhalt|contents|table of|preface|foreword|impressum|imprint|autor|einleitung|einführung|index|widmung|anhang|appendix|auf einen blick|"
                         r"register|glossar|literatur|bibliogra|personenregister|ortsregister|danksagung|acknowledg|teil\b|part\b|kapitel|chapter|für\b|for\b|über d|about the)", re.I)
NOT_A_NAME = re.compile(r"verlag|press\b|auflage|edition|\bband\b|bibliografi|information|universit|hochschule|isbn|mit \d|gmbh|\bco\b|\bkg\b|\bag\b|\binc\b|\bltd\b|copyright|rechte|"
                        r"deutsch|computing|media|buch|books|druck|satz\b|service|\b(?:der|die|das|the|ein|eine|in|und|and|für|for|mit|with)\s", re.I)
LABELS = {                          # role -> what stands before the names in an imprint or on a title page, at the start of a line
    "author": r"autor(?:in|en|innen|\*innen)?|authors?|verfasser(?:in)?|auteurs?|autore|autori|autores",
    "editor": r"herausgeber(?:in|innen)?|hrsg\.?|herausgegeben von|edited by|editors?|a cura di|editado por|sous la direction de",
    "translator": r"aus dem \w+(?: \w+)?(?: [üu]bersetzt| [üu]bertragen)? von|(?:[üu]bersetzt|[üu]bertragen) von|[üu]bersetzung(?: von)?|[üu]bersetzer(?:in)?|translated by|translat(?:ion|ors?)|traduction(?: de)?|traduit par|"
                  r"traducción(?: de)?|traduzione(?: di)?",
    "illustrator": r"illustrationen(?: von)?|illustration(?:s)?(?: by)?|illustrator(?:in)?|illustriert von|illustrated by|zeichnungen(?: von)?",
    "foreword": r"(?:mit (?:einem )?)?(?:vorwort|geleitwort) von|(?:with a )?foreword by|préface de",
    "lector": r"(?:planung\s*/\s*)?lektorat|redaktion|commissioning editor|copy ?editors?|lector(?:ate)?"}
ORIGINAL = re.compile(r"(?:unter dem titel|originaltitel:?|titel der originalausgabe:?|original title:?|originally published (?:as|under the title)|titre original:?)\s+[»„\"“]?(.{4,140}?)"
                      r"(?:[«\"“”]|\s(?:bei|by|in|im|erschienen|published|copyright)\s|[.;©(]|$)", re.I)
DOI = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>]+)")
CITY = r"([A-ZÄÖÜ][a-zäöüß]+(?:[ -](?:am|an der|on|[A-ZÄÖÜ][a-zäöüß]+)){0,2})"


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
        if n == 10 and digits[:3] in ("978", "979"):         # a long number the picture cuts off can pass as a short one by chance
            break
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
    return (letters >= 0.6 * len(text.replace(" ", "")) and letters >= 4
            and not any(re.search(r"(?<![\w])" + re.escape(k) + r"(?![\w])", text.lower()) for k in PUBLISHERS))


def person(text: str) -> str:
    """The name in a line of a title page or an imprint ("Prof. Dr. rer. nat. Eva Meier, Hochschule X" -> "Eva Meier"), "" if there is none."""
    first = re.split(r",|\(|\s[–-]\s", text.strip(), maxsplit=1)[0] if not DEGREE.match(text.strip()) else re.split(r",|\s[–-]\s", text.strip(), maxsplit=1)[0]
    t = DEGREE.sub("", clean(DEGREE.sub("", first.strip()))).strip()
    t = " ".join(w.capitalize() if len(w) > 2 and w.isupper() else w for w in t.split())
    return t if NAME.match(t) and not NOT_A_NAME.search(t + " ") else ""


def _people(rest: str) -> list[str]:
    """The names of a list ("Eva Meier, Hans Schulz und Ada King"); the list ends where a piece is no name."""
    out = []
    for piece in re.split(r",|;|\s+(?:und|and|et|y|e)\s+|\s*&\s*|\s*/\s*", rest):
        if not piece.strip():
            continue
        name = person(piece)
        if not name:
            break
        out.append(name)
    return out


def labelled(lines: list) -> dict[str, list[str]]:
    """role -> the people an imprint or a title page names with their work ("Lektorat: ...", "Autoren ...", "Translated by ...")."""
    texts, out = [re.sub(r"^[^\w(©]+", "", t.strip()) for t, _, _ in lines], {}
    for i, text in enumerate(texts):                                                # "von Eva Meier" below a title wrote the book, below "Aus dem Englischen" translated it
        m = BY.match(text)
        names = _people(m.group(1)) if m and len(texts) <= 16 else []
        if names:
            above = " ".join(texts[max(0, i - 2):i])
            someone = any(person(t) for t in texts[:i])
            out.setdefault("translator" if TRANSLATED.search(above) or someone else "author", []).extend(names)
    for role, words in LABELS.items():
        label = re.compile(rf"^(?:{words})(?=[\s:]|$)\s*:?\s*(.*)$", re.I)
        for i, text in enumerate(texts):
            m = label.match(text)
            if not m:
                continue
            rest = m.group(1)
            if rest:
                k = i + 1
                while rest.endswith((",", " und", " and", "&")) and k < len(texts):       # the list goes on in the next line
                    rest += " " + texts[k]
                    k += 1
                names = _people(rest)
            else:                                                                   # the label stands alone, one person per line below it
                names = []
                for below in texts[i + 1:i + 25]:
                    name = person(below)
                    if not name:
                        break
                    names.append(name)
            if names:
                out.setdefault(role, []).extend(n for n in names if n not in out.get(role, []))
    return out


def _headed(texts: list[str]) -> list[str]:
    """"ISBN:" alone on a line, with "Print 978-...", "PDF 978-..." below it: every one of these lines gets the word in front."""
    out, under = [], False
    for t in texts:
        below = under and re.match(r"\W*(?:[\w-]+\W+){0,2}97[89][\s\d-]", t)
        out.append(f"ISBN: {t}" if below else t)
        under = bool(below or re.fullmatch(r"\W*ISBN\W*", t, re.I))
    return out


def _isbns(texts: list[str]) -> list[tuple[str, bool]]:
    """(number, is it the e-book's) of every correct ISBN; "ISBN 978-... ISBN 978-... (eBook)" on one line are two."""
    out, texts = [], _headed(texts)
    for n, text in enumerate(texts):
        at = [m.start() for m in re.finditer(r"(?:e-?book-?|print-?)?ISBN", text, re.I)]
        for i, start in enumerate(at):
            piece = text[0 if i == 0 else start:at[i + 1] if i + 1 < len(at) else len(text)]
            m = ISBN_AFTER.search(piece)
            number = _isbn_in(m.group(1)) if m else ""
            if number and not (i == 0 and _of_original(piece[:m.start()], texts[n - 1] if n else "")):
                out.append((number, not PRINT_FIRST.search(piece) and bool(EBOOK.search(piece))))
    return out


def _of_original(before: str, line_before: str = "") -> bool:
    """Whether the number after `before` belongs to the book this one was translated from: it stands inside that sentence, which may have begun on the
    line before. A number at the start of a line is the book's own, also below "Titel der Originalausgabe: ..."."""
    return len(re.findall(r"\w{2,}", before)) >= 2 and bool(OF_ORIGINAL.search(f"{line_before} {before}"))


def _is_publisher(text: str) -> str:
    low = text.lower()
    return next((name for key, name in PUBLISHERS.items() if re.search(r"(?<![\w])" + re.escape(key) + r"(?![\w])", low)), "")


def _signs(lines: list) -> int:
    whole = " ".join(t for t, _, _ in lines)
    return sum(n for rx, n in SIGNS if re.search(rx, whole, re.I))


def _imprint(pages: list) -> tuple | None:
    """The page that is the imprint: the one with the most signs of it; of two alike the earlier one."""
    best = max(pages, key=lambda p: (_signs(p[2]) + (1 if p[1] <= FIRST else 0), -p[1]), default=None)
    return best if best and _signs(best[2]) >= 3 else None


def _year(lines: list) -> str:
    """The year of this edition: the latest one of the lines about rights, the publisher or the edition; the year of the original does not count."""
    years, texts = [], [t for t, _, _ in lines]
    for i, text in enumerate(texts):
        if re.search(r"original|under the title|unter dem titel|first published|erstmals|19\d\d\s*[-–]\s*\d{4}", text, re.I):
            continue
        near = text
        if RIGHTS.search(text) and not YEAR.search(text):                          # "© Der Verlag, exklusiv lizenziert an ... 2022": it stands a line or two further on
            near = " ".join(texts[i:i + 3])
        elif not (RIGHTS.search(text) or _is_publisher(text) or EDITION.search(text)):
            continue
        years += [(bool(_is_publisher(near) or EDITION.search(near)), int(y)) for y in YEAR.findall(near) if int(y) <= date.today().year + 1]
    return str(max(years)[1]) if years else ""


def _place(lines: list) -> str:
    """The town of the publisher, from the line that names it."""
    for i, (text, _, _) in enumerate(lines):
        if not _is_publisher(text) or re.search(r"druck|satz\b|printed", text, re.I):
            continue
        after = lines[i + 1][0] if i + 1 < len(lines) and re.match(r".{0,40}\b\d{5}\s", lines[i + 1][0]) else ""
        text = f"{text} {after}" if after else text
        for rx in (rf"\b\d{{5}}\s+{CITY}", rf"(?:GmbH|Verlag|KGaA|Press|KG|AG)[^,]*,\s*{CITY}(?:\s+\d{{4}})?\s*$", rf"Verlag\s+{CITY}\s*$"):
            m = re.search(rx, text)
            if m and not NOT_A_NAME.search(m.group(1)):
                return m.group(1)
    return ""


def _edition(lines: list) -> str:
    for text, _, _ in lines:
        m = EDITION_IS.search(text)
        if m:
            return re.sub(r"\s+", " ", m.group(1)).strip()
    return ""


def _subtitle(lines: list, head: list, names: list[str]) -> str:
    """What stands below the title before anything else (publisher, edition, people) begins."""
    texts = [t for t, _, _ in lines]
    at = max((i for i, t in enumerate(texts) if t in head), default=len(texts))
    out: list[str] = []
    for text in texts[at + 1:at + 5]:
        if _is_publisher(text) or EDITION.search(text) or person(text) or not _could_be_title(text) or RIGHTS.search(text) or TRANSLATED.search(text) or text.rstrip().endswith("!") \
                or ((m := BY.match(text)) and _people(m.group(1))) or (names and any(n in clean(text) for n in names)):
            break
        out.append(text)
    got = clean(re.sub(r"(\w)-\s(?!(?:und|oder|and|or|et|y|e)\b)(?=[a-zäöü])", r"\1", " ".join(out)))
    return got if 6 <= len(got) <= 160 else ""


def _spelled(name: str, pages: list) -> str:
    """The name as most pages spell it: "Ralt Lethwnate" on the title page is the "Ralf Lethmate" the cover and the text about him name."""
    size, seen = len(name.split()), {}
    for _, _, lines in pages:
        here = set()
        for text, _, _ in lines:
            words = re.findall(r"[\w'’.-]+", text)
            for i in range(len(words) - size + 1):
                part = " ".join(words[i:i + size]).strip(".-")
                if part[:1].isupper() and (part == name or difflib.SequenceMatcher(None, part, name).ratio() >= 0.8):
                    here.add(part)
        for part in here:
            seen[part] = seen.get(part, 0) + 1
    best = max(seen, key=lambda k: (seen[k], k == name), default=name)
    return best if seen.get(best, 0) > max(1, seen.get(name, 0)) and person(best) == best else name


def _same(a: str, b: str) -> bool:
    x, y = (set(re.findall(r"\w{3,}", t.lower())) for t in (a, b))
    return bool(x and y) and len(x & y) >= 0.75 * min(len(x), len(y))


def _titles(pages: list, hint: str) -> list[dict]:
    """The title pages, the best first: {title, head, scan, page, lines, names}. `hint`: what the project is called."""
    found = []
    for scan, pos, lines in pages:
        if pos > FIRST or not lines or len(lines) > 16 or _signs(lines) >= 3:
            continue
        body = [x for x in lines if _could_be_title(x[0]) and not EDITION.search(x[0]) and x[2] >= 80]
        names = [n for n in (person(t) for t, _, _ in lines) if n]
        body = [x for x in body if not (person(x[0]) and len(body) > 1 and sum(1 for y in body if y[1] > x[1]))]
        if not body:
            continue
        tall = max(h for _, h, _ in body)
        head = [t for t, h, _ in body if h >= 0.8 * tall]
        title = clean(" ".join(head))
        if not 4 <= len(title) <= 140 or len(head) > 4 or NOT_A_TITLE.match(title):
            continue
        words = re.findall(r"\w+", title)
        if sum(len(w) < 3 for w in words) > 0.5 * len(words):                        # crumbs of a map or a picture
            continue
        names = [n for n in names if not _same(n, title)]
        by = any((m := BY.match(t.strip())) and _people(m.group(1)) for t, _, _ in lines)
        found.append({"title": title, "head": head, "scan": scan, "page": pos, "lines": lines, "names": names, "tall": tall,
                      "witness": bool(names or by) + any(_is_publisher(t) for t, _, _ in lines) + any(EDITION.search(t) for t, _, _ in lines)})
    known = re.sub(r"[_\-]+", " ", hint or "")
    for f in found:
        twice = sum(1 for g in found if g is not f and _same(f["title"], g["title"]))
        named = bool(known) and _same(f["title"], known)
        f["score"] = f["witness"] + 1.5 * min(2, twice) + 3 * named + (1.5 if f["page"] > 2 else 0) + min(1.0, f["tall"] / 200) - f["page"] / 50
        f["sure"] = f["witness"] > 0 or twice or named
    return sorted((f for f in found if f["sure"]), key=lambda f: -f["score"])


def from_pages(pages: list[tuple[int, int, list]], hint: str = "") -> dict[str, list[dict]]:
    """pages: (scan number, place in the book, lines) of the first and last pages; `hint`: the name of the project."""
    out: dict[str, list[dict]] = {k: [] for k in FIELDS}

    def offer(field: str, value: str, page: tuple, how: str):
        if value and len(out[field]) < 2 and not any(_same(value, h["value"]) or value.lower() == h["value"].lower() for h in out[field]):
            out[field].append({"value": value, "scan": page[0], "page": page[1], "how": how})

    titles, imprint = _titles(pages, hint), _imprint(pages)
    first = titles[0] if titles else None
    near = [(p, "title page") for p in pages if first and p[1] == first["page"]]
    if imprint:
        text = [t for t, _, _ in imprint[2]]
        whole = " ".join(text)
        hits = _isbns(text)
        printed, digital = [n for n, e in hits if n and not e], [n for n, e in hits if n and e]
        for n in (printed or digital)[:1]:
            offer("isbn", n, imprint, "imprint" if printed else "imprint, e-book")
        offer("year", _year(imprint[2]), imprint, "imprint")
        offer("publisher", next((p for p in (_is_publisher(t) for t in text if RIGHTS.search(t)) if p), "") if not re.search(r"ein verlag der|an imprint of|ist ein imprint", whole, re.I)
              else _is_publisher(whole), imprint, "imprint")
        offer("publisher", _is_publisher(whole) if not out["publisher"] else "", imprint, "imprint")
        offer("place", _place(imprint[2]), imprint, "imprint")
        m = DOI.search(whole)
        offer("doi", m.group(1).rstrip(".,;)") if m else "", imprint, "imprint")
        m = ORIGINAL.search(whole)
        offer("original_title", clean(m.group(1)) if m else "", imprint, "imprint")
        near.append((imprint, "imprint"))
    if not out["isbn"]:                                                            # no imprint, or none with a number: the cover, but only where one number stands alone
        others = {n: p for p in pages for n, digital in _isbns([t for t, _, _ in p[2]]) if not digital}
        if len(others) == 1:
            offer("isbn", *next(iter(others.items())), "page")
    if first:
        page = (first["scan"], first["page"])
        offer("title", first["title"], page, "title page")
        for f in titles[1:]:
            if f["score"] >= first["score"] - 0.7:
                offer("title", f["title"], (f["scan"], f["page"]), "title page")
        for f in titles:
            if _same(f["title"], first["title"]):
                offer("subtitle", _subtitle(f["lines"], f["head"], f["names"]), (f["scan"], f["page"]), "title page")
        out["subtitle"] = out["subtitle"][:1]
        if not out["publisher"]:
            offer("publisher", next((p for p in (_is_publisher(t) for t, _, _ in first["lines"]) if p), ""), page, "title page")
    for (scan, pos, lines), how in near:
        offer("edition", _edition(lines), (scan, pos), how)
    out["edition"] = out["edition"][:1]
    roles: dict[str, list] = {}
    for (scan, pos, lines), how in reversed(near):                                # the imprint first: it names everybody in full and says what they did
        for role, names in labelled(lines).items():
            roles.setdefault(role, []).append((names, (scan, pos), how))
    taken = {n for role, hits in roles.items() if role != "author" for n in hits[0][0]}
    for f in titles[:3]:
        names = [n for n in f["names"] if n not in taken]
        if 0 < len(names) <= 6 and _same(f["title"], first["title"]):
            roles.setdefault("author", []).append((names, (f["scan"], f["page"]), "title page"))
    for role, hits in roles.items():
        names, page, how = max(hits, key=lambda h: len(h[0])) if role == "author" else hits[0]
        offer(role, PE.join([_spelled(n, pages) for n in names]), page, how)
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
    have.update({k: {x: h[x] for x in ("value", "scan", "page", "how") if x in h} for k, h in chosen.items() if k in (*FIELDS, *DOC_FIELDS)})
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
    if field in PE.ROLES:
        return PE.join(PE.split(value))
    if field == "details" and value not in ("", "book", "document"):
        raise ValueError("details: book or document")
    if field == "doi":
        return re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", value, flags=re.I)
    return value


def is_document(project) -> bool:
    """Letters, contracts, receipts rather than a book: their details are another set of fields."""
    meta = project.metadata()
    if meta.get("details") in ("book", "document"):                  # said by the user, or by the material the project was made with
        return meta["details"] == "document"
    if project.setting("bulk_documents"):
        return True
    return bool(meta.get("sender") or meta.get("kind")) and not meta.get("isbn")


def _document(project) -> dict[str, list[dict]]:
    """What a letter or a contract says about itself, from its first page (capture/docfields.py). With several documents in one project each has
    its own name and fields in the list of documents; the project as a whole gets nothing."""
    from ..capture import bulk
    docs = bulk.documents(project)
    pages = project.pages()
    if len(docs) != 1 or not pages or (pages[0].overrides or {}).get("redact") or not (project.root / "cache" / "ocr" / f"{pages[0].key}.hocr").is_file():
        return {k: [] for k in DOC_FIELDS}
    regions, extra = bulk._ctx(project)
    f = bulk.read_document(bulk.first_page_text(project, docs[0]), regions, extra)
    said = {"title": f.get("subject"), "sender": f.get("sender"), "date": f.get("date"), "number": f.get("number"), "kind": f.get("type")}
    return {k: [{"value": " ".join(str(v).split())[:200], "scan": pages[0].capture_id, "page": 1, "how": "first page"}] if v else [] for k, v in said.items()}


def detect(project) -> dict[str, list[dict]]:
    """Suggestions for the fields of the project, from what has been read and photographed so far."""
    if is_document(project):
        return _document(project)
    pages = project.pages()
    ends = [(i, p) for i, p in enumerate(pages, 1) if i <= FIRST or i > len(pages) - LAST or (p.overrides or {}).get("mode") == "cover"]
    read = []
    for i, p in ends:
        f = project.root / "cache" / "ocr" / f"{p.key}.hocr"
        if f.is_file() and not (p.overrides or {}).get("redact"):
            read.append((p.capture_id, i, _lines(O.parse_hocr(f))))
    out = from_pages(read, project.name)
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
