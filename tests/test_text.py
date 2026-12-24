"""Full text clean-up, folio repair on double pages, double captures. Run: python -m tests.test_text"""
from __future__ import annotations

from types import SimpleNamespace

from bookscan.text import ocr as O
from bookscan.output.verify import repeated_pages

BAD: list[str] = []


def check(name: str, ok: bool):
    print(("OK   " if ok else "FAIL ") + name)
    if not ok:
        BAD.append(name)


def par(text: str, indent: bool = False) -> dict:
    return {"text": text, "kind": "body", "lines": 1, "indent": indent}


def main() -> int:
    md = O.fulltext_markdown("T", [("10", [par("Die Stadt"), par("oberen erbeten sich Zeit.", True), par("Neuer Absatz.", True)]),
                                   ("11", [par("und so weiter")])])
    check("broken sentence joined", "Die Stadt oberen erbeten sich Zeit.\n\nNeuer Absatz." in md)
    check("finished paragraph stays separate", "Neuer Absatz.\n\n<!-- Page 11 -->\nund so weiter" in md)
    def folios(reads: str, parts: bool = True, unpaged: tuple = ()) -> str:
        r = [(None if x == "-" else x.rstrip("!"), 0.9 if x != "-" else 0.0, x[:-1] if x.endswith("!") else None) for x in reads.split()]
        got = O.correct_labels(r, None, ["L", "R"] * (len(r) // 2) if parts else None, [i in unpaged for i in range(len(r))])
        return " ".join(lab or "-" for lab, _ in got)

    check("pages without a visible number count", folios("172 17 - - 176 177") == "172 173 174 175 176 177")
    check("lost digit repaired", folios("0 11 12 13") == "10 11 12 13")
    check("pages not scanned: numbers jump", folios("10 11 44 45") == "10 11 44 45")
    check("single misread ignored", folios("10 11 99 13 14 15") == "10 11 12 13 14 15")
    check("map between pages is not counted", folios("20 21 - 22 23 24", parts=False, unpaged=(2,)) == "20 21 - 22 23 24")
    check("picture page that counts keeps its number", folios("20 21 - 23 24 25", parts=False, unpaged=(2,)) == "20 21 22 23 24 25")
    check("clipped digits do not count against", folios("0 1 2 13") == "10 11 12 13")
    plates = folios("158 159 160 - - - - - - - - 161 162 163", unpaged=tuple(range(3, 11)))
    check("a section of plates is not counted", plates == "158 159 160 - - - - - - - - 161 162 163")
    check("manual number wins", folios("5! - - -") == "5 6 7 8")
    page = SimpleNamespace(words=[(f"wort{i}",) for i in range(80)])
    other = SimpleNamespace(words=[(f"anders{i}",) for i in range(80)])
    check("double capture found", repeated_pages([page, other, page]) == [(3, 1)])
    from bookscan.text.ocr import fix_token
    check("display-face T read as I is mended from the book's words", fix_token("Iruchsess", 60, {"truchsess"}) == "Truchsess" and fix_token("Ist", 60, {"ist"}) == "Ist")
    print("Result:", "all ok" if not BAD else f"{len(BAD)} failures")
    return 1 if BAD else 0


if __name__ == "__main__":
    raise SystemExit(main())
