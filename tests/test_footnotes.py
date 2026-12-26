"""Footnotes: the small numbered block at the foot of a page is told from the running text and stands under it."""
import sys

from bookscan.output import verify as V
from bookscan.text import ocr as O

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


def hocr(notes):
    """A page of eight lines of text, the last one unfinished, with `notes` in small print below."""
    h = O._Hocr()
    h.page = (0, 0, 2000, 3000)
    rows = [(400 + 100 * i, 50, "and the story went on and on over the years" if i < 7 else "until one day the") for i in range(8)]
    rows += [(2200 + 50 * i, 32, text) for i, text in enumerate(notes)]
    for y, size, text in rows:
        words = text.split()
        h.lines.append({"bbox": (200, y, 1800, y + size), "words": words, "confs": [95] * len(words), "par": 1})
        h.words += [(w, 95, 200, y, 300, y + size) for w in words]
    return h


page = hocr(["1 See the chronicle, p. 12, and the long discus-", "sion there.", "2 Ibid., p. 40."])
paras = O.page_paragraphs(page)
notes = [p["text"] for p in paras if p["kind"] == "footnote"]
check("the two notes are found, the broken line joined", notes == ["1 See the chronicle, p. 12, and the long discussion there.", "2 Ibid., p. 40."], notes)
check("they are not part of the text", not any("chronicle" in p["text"] for p in paras if p["kind"] == "body"))
overleaf = [{"text": "morning came again.", "kind": "body", "lines": 1, "indent": False}]
md = O.fulltext_markdown("t", [("1", paras), ("2", overleaf)])
check("the sentence goes on overleaf, the notes stay with their page", "until one day the morning came again." in md and "> 2 Ibid., p. 40." in md, md)
plain = [p for p in O.page_paragraphs(hocr(["and more of the same text in small print at the end"])) if p["kind"] == "footnote"]
check("small print without a number is no footnote", plain == [], plain)
gaps = V.caption_gaps([hocr(["1 One."]), hocr(["2 Two."]), hocr(["4 Four."])])
check("a missing footnote number is reported", [g[1]["kind"] + " " + g[1]["missing"] for g in gaps] == ["Footnote 3"], gaps)
again = V.caption_gaps([hocr(["1 One."]), hocr(["2 Two."]), hocr(["1 One."]), hocr(["2 Two."]), hocr(["4 Four."])])
check("footnotes that start again are no running count", not [g for g in again if g[1]["kind"] == "Footnote"], again)
P = lambda k, t: {"kind": k, "text": t, "lines": 1, "indent": False, "level": 1}
md = O.fulltext_markdown("T", [("12", [P("body", "A sentence.3 Then CO2 and more."), P("footnote", "3 See chapter 4."), P("footnote", "9 No mark here.")])])
check("a footnote mark in the text becomes [^id] with its definition", "sentence.[^12-3] Then" in md and "[^12-3]: See chapter 4." in md, md)
check("CO2 is no mark and a note without a mark stays a quotation", "CO2" in md and "> 9 No mark here." in md, md)
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
