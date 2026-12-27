"""What an unchanged export does not do again: looking for the pictures of a page, reading the strip at the fold and the strips of page numbers, checking the PDF
twice. The answers are the same as without the memory, and a page that changed is looked at again."""
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS

import cv2
import numpy as np

TMP = Path(tempfile.mkdtemp())
os.environ["JBS_HOME"] = str(TMP)

from bookscan.core.memo import Memo                       # noqa: E402
from bookscan.output import export as E, pdfa as PA       # noqa: E402
from bookscan.text import clean_read as C, figures_text as F, ocr as O, toc as T      # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


def counting(module, name):
    real, n = getattr(module, name), [0]

    def fn(*a, **k):
        n[0] += 1
        return real(*a, **k)
    if hasattr(real, "__defaults__"):
        fn.__defaults__ = None
    setattr(module, name, fn)
    return n


def page(path, picture):
    img = np.full((1400, 1000, 3), 245, np.uint8)
    for y in range(120, 700, 40):
        cv2.putText(img, "some words of plain print", (120, y), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (30, 30, 30), 2)
    if picture:
        rng = np.random.default_rng(3)
        img[800:1200, 200:800] = cv2.GaussianBlur(rng.integers(20, 200, (400, 600, 3), dtype=np.uint8), (0, 0), 5)
        cv2.rectangle(img, (200, 800), (800, 1200), (40, 40, 40), 4)
    cv2.imwrite(str(path), img)


def main():
    pages, hocrs, feats = [], {}, {}
    for i, pic in enumerate((False, True)):
        f = TMP / f"p{i}_flat.png"
        page(f, pic)
        pages.append(NS(key=f"p{i}"))
        h = O._Hocr()
        h.page = (0, 0, 1000, 1400)
        hocrs[f"p{i}"], feats[f"p{i}"] = h, {"flat": str(f), "measure": {"mode": "normal"}}
    memo = Memo(TMP / "reads")
    plain = F.find(pages, hocrs, feats)
    n = counting(F, "boxes_of")
    first, looked = F.find(pages, hocrs, feats, memo=memo), n[0]
    again = F.find(pages, hocrs, feats, memo=memo)
    check("pictures: found once, the same answer", plain == first == again and len(plain.get("p1", [])) >= 1 and "p0" not in plain and n[0] == looked == 2, (n[0], {k: len(v) for k, v in plain.items()}))
    page(TMP / "p0_flat.png", True)
    check("pictures: a changed page is looked at again", len(F.find(pages, hocrs, feats, memo=memo).get("p0", [])) >= 1 and n[0] == 3, n[0])

    page(TMP / "p0_flat.png", False)
    n = counting(C, "figure_mask")
    a = [C.picture_mask(feats[k]["flat"], (500, 700)) for k in ("p0", "p1")]
    base = n[0]
    for _ in range(2):
        b = [C.picture_mask(feats[k]["flat"], (500, 700), memo) for k in ("p0", "p1")]
    check("picture mask: the same with the memory", a[0] is None and b[0] is None and np.array_equal(a[1], b[1]))
    check("picture mask: a page without pictures is looked at once", n[0] - base == 3, n[0] - base)

    img = np.full((200, 400), 255, np.uint8)
    cv2.putText(img, "148", (250, 110), cv2.FONT_HERSHEY_SIMPLEX, 1.6, 0, 3)
    n = counting(T, "_read_strip")
    box = (220, 60, 380, 130)
    one, two = T._strip_once(img, box, memo), T._strip_once(img, box, memo)
    check("page number strip: read once, the same answer", one == two and one and one == T._strip_once(img, box) and n[0] == 2, (one[:2], n[0]))
    img[100, 300] = 90
    T._strip_once(img, box, memo)
    check("page number strip: another picture is read", n[0] == 3, n[0])

    # the fold: a word that is hardly sure at the inner edge
    line = np.full((300, 1000), 255, np.uint8)
    cv2.putText(line, "word", (900, 150), cv2.FONT_HERSHEY_SIMPLEX, 1.1, 0, 3)
    cv2.imwrite(str(TMP / "fold.png"), line)
    calls, got = [0], []

    def tess(png, base, *a, **k):
        calls[0] += 1
        x = [int((v - int(1000 * (1 - O.FOLD_STRIP))) * O.FOLD_STRETCH) for v in (905, 985)]           # where the word stands on the stretched strip
        box = f"bbox {x[0]} 110 {x[1]} 160"
        Path(str(base) + ".hocr").write_text(f"<div class='ocr_page' title='bbox 0 0 480 300'><span class='ocr_line' title='{box}'>"
                                             f"<span class='ocrx_word' title='{box}; x_wconf 96'>word</span></span></div>")
    O._tess, O.fold_ends = tess, lambda h, part: [(0, 0)]
    for _ in range(2):
        h = O._Hocr()
        h.page, h.words, h.angles = (0, 0, 1000, 300), [("vvord", 20, 905, 110, 985, 160)], [0]
        h.lines = [{"bbox": (905, 110, 985, 160), "words": ["vvord"], "confs": [20], "par": 0, "at": 0}]
        O.reread_fold(h, TMP / "fold.png", "L", "eng", 400, memo)
        got.append(list(h.words))
    check("fold strip: read once, the same words", calls[0] == 1 and got[0] == got[1] and got[0][0][0] == "word", (calls[0], got[0]))

    n, real = [0], PA.check

    def once(path):
        n[0] += 1
        return {"ok": True, "problems": [], "validator": None}
    PA.check = once
    f = TMP / "x.pdf"
    f.write_bytes(b"%PDF")
    lines = E._pdfa_lines({"color": f})
    PA.check = real
    check("the PDF is checked once for the report", n[0] == 1 and len(lines) == 1, n[0])
    print("ALL OK" if ok else "Result: FAILURES")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
