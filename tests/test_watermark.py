"""The small word at the foot of the page: where it goes by default (the imprint and the last page), on every page, nowhere; never over print,
never on a cover; the choice is checked and kept for all books. Synthetic, about a second."""
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
TMP = Path(tempfile.mkdtemp())
os.environ["JBS_HOME"] = str(TMP)
import cv2  # noqa: E402
import numpy as np  # noqa: E402
import pikepdf  # noqa: E402

from bookscan.core import config, prefs  # noqa: E402
from bookscan.output import watermark as WM  # noqa: E402

bad = 0


def check(name, cond, info=""):
    global bad
    bad += not cond
    print("OK  " if cond else "FAIL", name, info)


W, H = 420.0, 595.0
blank = np.full((1653, 1167), 244, np.uint8)
number = blank.copy()
cv2.putText(number, "123", (545, 1610), cv2.FONT_HERSHEY_SIMPLEX, 1.4, 30, 4)        # a page number where the mark would stand
photo = cv2.GaussianBlur(np.random.default_rng(1).integers(0, 255, blank.shape, dtype=np.uint8), (0, 0), 6)
night = np.full_like(blank, 40)
for n, img in {"blank": blank, "number": number, "photo": photo, "night": night}.items():
    cv2.imwrite(str(TMP / f"{n}.jpg"), img)
spot = {n: WM.free_spot(str(TMP / f"{n}.jpg"), W, H) for n in ("blank", "number", "photo", "night")}
check("empty paper: middle of the foot", spot["blank"] == ("middle", "foot", "word"), spot)
check("a page number there: beside it", spot["number"] == ("right", "foot", "word"))
check("no place on a full-page picture or black paper", spot["photo"] is None and spot["night"] is None)

inside = list(range(1, 9))                    # 0 and 9 are the covers
texts = {3: "© 2018 Verlag\nISBN 978-3-446-45468-2"}
kind = {8: "photo"}


def plan(mode, pages=inside, text=texts):
    return sorted(WM.plan(mode, pages, lambda i: text.get(i, ""), lambda i: str(TMP / f"{kind.get(i, 'blank')}.jpg"), lambda i: (W, H)))


check("two: the imprint, and the last page with a free place", plan("two") == [3, 7], plan("two"))
check("two without an imprint: the second page", plan("two", text={}) == [2, 7])
check("every: all but the full-page picture and the covers", plan("every") == [1, 2, 3, 4, 5, 6, 7])
forms = {i: p[2] for i, p in WM.plan("every", inside, lambda i: texts.get(i, ""), lambda i: str(TMP / f"{kind.get(i, 'blank')}.jpg"), lambda i: (W, H)).items()}
check("the sign on the two pages, the word alone on the others", [i for i, f in forms.items() if f == "sign"] == [3, 7] and forms[4] == "word", forms)
check("off: none; a single page: one", plan("off") == [] and plan("two", [1]) == [1])

pdf = pikepdf.new()
for _ in range(3):
    pdf.add_blank_page(page_size=(W, H))
pdf.save(TMP / "t.pdf")
WM.on_typeset(TMP / "t.pdf", "two", (True, False))
with pikepdf.open(TMP / "t.pdf") as out:
    has = ["/JbsMark" in p.obj.get("/Resources", {}).get("/XObject", {}) for p in out.pages]
    check("the reflowed PDF: first and last page of the text, not the cover", has == [False, True, True], has)
    check("decoration for screen readers, no font", b"/Artifact" in b"".join(c.read_bytes() for c in out.pages[1].obj.Contents) and "/Font" not in out.pages[1].obj.Resources)

room = [(m, WM._box(("left", "foot", k), W, H, m * WM.MM)) for m in (6, 10, 16, 40) for k in ("sign", "word")]
check("in a typeset margin of any width it stays clear of the text", all(y > H - m * WM.MM and y + mh < H for m, (_, y, _, mh) in room))


def book(n, mode=None, meta=None, text="", first=None, **settings):
    """Would the standard setting mark a work of n pages (and one outer page of `mode`)?"""
    pages = [NS(key=str(i), overrides=dict(first or {}) if i == 1 else {}) for i in range(n)] + ([NS(key="c", overrides={"mode": mode})] if mode else [])
    return WM.is_book(pages, {"layout": "double", "ocr": True, **settings}, meta or {}, lambda key: text if key == "3" else "")


check("standard: thick bound works, and thinner ones with proof", book(80) and book(30, "cover") and book(30, text="ISBN 978") and book(30, meta={"publisher": "X"}))
check("standard: none on short or doubtful works", not (book(79) or book(23, "cover", {"isbn": "1"})))
check("standard: a thick folder of loose sheets is no book, a book scanned page by page is", not book(300, layout="single") and not book(300, sheet_format="auto") and book(300, "spine", layout="single"))
check("standard: a book with a blacked-out place stays a book", book(300, "cover", first={"redact": [1]}))
check("standard: none on notebooks, records, blacked-out files", not (book(200, "cover", ocr=False) or book(300, bulk_documents=True) or book(300, first={"redact": [1]}) or book(300, first={"doc_start": True})))
check("as delivered: standard", prefs.base()["watermark"] == "standard")
prefs.change({"watermark": "off"})
check("switched off once: off for all books", prefs.base()["watermark"] == "off")
try:
    config.validate_setting("watermark", "loud")
    check("only the three choices", False)
except ValueError:
    check("only the three choices", True)
sys.exit(1 if bad else 0)
