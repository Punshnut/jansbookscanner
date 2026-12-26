"""Scientific content: a ruled table becomes rows and columns, a sideways page is turned (an upright one is not),
chemical formulas are set right, a displayed formula is found, and the blocks reach Markdown, CSV and EPUB."""
import os
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

from bookscan.imaging import turned
from bookscan.output.library import _page_html
from bookscan.science import analyse, chemistry, formulas, tables
from bookscan.science.blocks import Block, markdown, table_csv
from bookscan.text.ocr import _tess, parse_hocr

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


def text(img, s, x, y, size=1.1):
    cv2.putText(img, s, (x, y), cv2.FONT_HERSHEY_DUPLEX, size, 0, 2, cv2.LINE_AA)


def table_page():
    img = np.full((1800, 1300), 255, np.uint8)
    for n in range(5):
        text(img, "The measured values are listed in the following table.", 110, 150 + n * 60)
    for y in (520, 610, 960):
        cv2.line(img, (110, y), (1190, y), 0, 3)
    rows = [("Metal", "Density", "Melting"), ("Iron", "7874", "1538"), ("Copper", "8960", "1085"), ("Silver", "10490", "962"), ("Gold", "19300", "1064")]
    for i, (a, b, c) in enumerate(rows):
        y = 585 if not i else 610 + i * 80
        text(img, a, 140, y)
        text(img, b, 560, y)
        text(img, c, 930, y)
    for n in range(4):
        text(img, "After the table the text of the book simply goes on.", 110, 1100 + n * 60)
    return img


with tempfile.TemporaryDirectory() as tmp:
    page = table_page()
    cv2.imwrite(f"{tmp}/p.png", page)
    _tess(Path(tmp) / "p.png", Path(tmp) / "p", "eng", 300)
    hocr = parse_hocr(Path(tmp) / "p.hocr")
    found = tables.find("s1", page, hocr, "eng")
    rows = found[0].rows if found else []
    check("the table is found once", len(found) == 1, found)
    check("with five rows and three columns", len(rows) == 5 and all(len(r) == 3 for r in rows), rows)
    check("and its cells", rows[:1] == [["Metal", "Density", "Melting"]] and rows[-1:] == [["Gold", "19300", "1064"]], rows)
    check("the words stay in the page's text", "Copper" in [w[0] for w in hocr.words] and sum(len(x["words"]) for x in hocr.lines) == len(hocr.words))
    check("plain text is no table", not tables.find("s2", page[:450], hocr, "eng"))
    # the same table without any rule
    bare = table_page()
    bare[500:1000] = 255
    for i, (a, b, c) in enumerate([("Metal", "Density", "Melting"), ("Iron", "7874", "1538"), ("Copper", "8960", "1085"), ("Silver", "10490", "962"), ("Gold", "19300", "1064")]):
        text(bare, a, 140, 585 + i * 80)
        text(bare, b, 560, 585 + i * 80)
        text(bare, c, 930, 585 + i * 80)
    cv2.imwrite(f"{tmp}/b.png", bare)
    _tess(Path(tmp) / "b.png", Path(tmp) / "b", "eng", 300)
    bhocr = parse_hocr(Path(tmp) / "b.hocr")
    bfound = tables.find("s3", bare, bhocr, "eng")
    brows = bfound[0].rows if bfound else []
    check("a table without rules is found", len(bfound) == 1 and len(brows) == 5 and all(len(r) == 3 for r in brows), brows)
    # headers set on their side
    turn = table_page()
    turn[480:1000] = 255
    for y in (500, 760, 1000):
        cv2.line(turn, (110, y), (1190, y), 0, 3)
    for x in (110, 330, 560, 790, 1190):
        cv2.line(turn, (x, 500), (x, 1000), 0, 2)
    for k, word in enumerate(("Voltage", "Current", "Power")):
        patch = np.full((60, 200), 255, np.uint8)
        cv2.putText(patch, word, (5, 42), cv2.FONT_HERSHEY_DUPLEX, 1.1, 0, 2, cv2.LINE_AA)
        patch = cv2.rotate(patch, cv2.ROTATE_90_COUNTERCLOCKWISE)
        turn[520:720, 360 + k * 230: 420 + k * 230] = patch
    for i, row in enumerate((("Iron", "12", "3", "36"), ("Gold", "24", "5", "120"))):
        for j, cell in enumerate(row):
            text(turn, cell, 140 + (0 if not j else 220 + (j - 1) * 230 + 40), 830 + i * 90)
    cv2.imwrite(f"{tmp}/t.png", turn)
    _tess(Path(tmp) / "t.png", Path(tmp) / "t", "eng", 300)
    thocr = parse_hocr(Path(tmp) / "t.hocr")
    tfound = tables.find("s5", turn, thocr, "eng")
    head = " ".join(tfound[0].rows[0]) if tfound else ""
    check("sideways headers are read", all(w in head for w in ("Voltage", "Current", "Power")), tfound[0].rows if tfound else tfound)
    check("a page of text only has none", not tables.find("s4", page[:450], parse_hocr(Path(tmp) / "p.hocr"), "eng"))
    if found:
        md = markdown(found[0])
        check("markdown table", md.splitlines()[:2] == ["| Metal | Density | Melting |", "| --- | --- | --- |"], md)
        check("csv", table_csv(found[0]).splitlines()[1] == "Iron,7874,1538")
        check("epub table", "<th>Metal</th>" in "".join(_page_html(1, "1", md, {}, [])))

    body = np.full((1800, 1300), 255, np.uint8)
    for n in range(24):
        line_ = "Turning a wide table by hand is tiresome for every single reader of this book."
        text(body, line_[n % 7 * 3:][:58], 80 + n % 5 * 9, 140 + n * 65)
    colour = cv2.cvtColor(body, cv2.COLOR_GRAY2BGR)
    check("an upright page stays", turned.turn_of_page(colour) == 0)
    check("a page lying to the left is turned right", turned.turn_of_page(cv2.rotate(colour, cv2.ROTATE_90_COUNTERCLOCKWISE)) == 90)
    check("a page lying to the right is turned left", turned.turn_of_page(cv2.rotate(colour, cv2.ROTATE_90_CLOCKWISE)) == 270)

check("H20 is water", chemistry.fix("H20,") == "H2O,")
check("H2S04 is sulphuric acid", chemistry.fix("(H2S04)") == "(H2SO4)")
check("Ca(0H)2 keeps its brackets", chemistry.fix("Ca(0H)2.") == "Ca(OH)2.")
check("years and words stay", [chemistry.fix(w) for w in ("2002", "Oil", "A4", "100", "No")] == ["2002", "Oil", "A4", "100", "No"])

line = lambda t, x0, x1, y: {"bbox": (x0, y, x1, y + 30), "words": t.split()}      # noqa: E731
check("a set-off equation is a formula", formulas.looks_like_formula(line("E = m c2 (2.1)", 400, 1180, 0), 100, 1200, 30))
check("a sentence with a sign is not", not formulas.looks_like_formula(line("where the value x = 2 is taken from above", 100, 1200, 0), 100, 1200, 30))
block = Block("formula", "s1", (0, 0, 1, 1), text="E = m c2", tag="(2.1)", number=1, latex="E = mc^2")
check("latex in markdown with its number", markdown(block) == "$$ E = mc^2 \\tag{2.1} $$", markdown(block))
os.environ["JBS_FORMULA_CMD"] = f"{sys.executable} -c \"print('$x^2$')\""
check("an engine of your own is used", formulas.read(block, np.full((50, 50), 255, np.uint8), formulas.engine()) == "x^2")
del os.environ["JBS_FORMULA_CMD"]
# a table that goes on over the foot of a page
from types import SimpleNamespace as NS
pg = lambda k: NS(key=k)      # noqa: E731
hp = NS(page=(0, 0, 1000, 1000))
found = {"a": [Block("table", "a", (50, 700, 900, 980), rows=[["h1", "h2"], ["1", "2"]], number=1)],
         "b": [Block("table", "b", (50, 20, 900, 300), rows=[["h1", "h2"], ["3", "4"]], number=2)]}
analyse._join_across_pages([pg("a"), pg("b")], {"a": hp, "b": hp}, found)
check("the table goes on at the head of the next page", found["b"][0].joins == 1, found["b"][0])
with tempfile.TemporaryDirectory() as tmp2:
    (Path(tmp2) / "cache").mkdir()
    outs = analyse.write(Path(tmp2), Path(tmp2), "bk", found, [pg("a"), pg("b")], {}, {}, {"a": "12", "b": "13"})
    md = outs["tables"].read_text()
    check("one table in the list, rows of both parts, the repeated head line once",
          md.count("## Table") == 1 and "page 12-13" in md and md.count("| h1 | h2 |") == 1 and "| 3 | 4 |" in md, md)
    saved = analyse.saved(Path(tmp2))
    check("the saved list holds only blocks (the rows of a joined table did not leak into it)", saved and all(isinstance(b, dict) for b in saved), saved)
check("nothing to save for an unread book", analyse.saved(Path("/nonexistent")) == [])
from bookscan.science import formula_edits
with tempfile.TemporaryDirectory() as tmp3:
    r3 = Path(tmp3)
    formula_edits.save(r3, "s000005_L", [0.2, 0.3, 0.6, 0.4], " x^2 + y^2 = z^2 ")
    got = formula_edits.for_formula(formula_edits.load(r3), "s000005_L", [0.21, 0.31, 0.61, 0.41])
    check("typed LaTeX is found again for the formula at that place", got == "x^2 + y^2 = z^2", got)
    check("another place of the page gets none", formula_edits.for_formula(formula_edits.load(r3), "s000005_L", [0.2, 0.7, 0.6, 0.8]) is None)
    formula_edits.save(r3, "s000005_L", [0.2, 0.3, 0.6, 0.4], "")
    check("an empty text forgets the correction and the file", formula_edits.load(r3) == [] and not (r3 / formula_edits.FILE).exists())
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
