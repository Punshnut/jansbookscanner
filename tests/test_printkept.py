"""Every word that was read must still stand on the finished page; a page that lost some is drawn again without the cleaning of its margins."""
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS

import cv2
import numpy as np

from bookscan.imaging import pipeline as P
from bookscan.imaging import printkept as K


def check(name, ok, info=""):
    print(("ok   " if ok else "FAIL ") + name, "" if ok else info)
    assert ok, name


WORDS = [("Kopfzeile", 95, 100, 40, 300, 60), ("Kapitel", 96, 320, 40, 440, 60), ("Text", 95, 100, 300, 180, 320), ("12", 99, 5, 200, 20, 215)]
HOCR = NS(words=WORDS, page=(0, 0, 800, 1200))
PL = {"scale": 1.0, "dx": 0.0, "dy": 0.0, "keep": [90, 290, 700, 1100]}


def page(*texts):
    g = np.full((1200, 800), 250, np.uint8)
    for t, _c, x0, y0, x1, y1 in WORDS:
        if t in texts:
            cv2.rectangle(g, (x0, y0), (x1, y1), 30, 2)
    return g


look = lambda g, pl=PL, h=HOCR: K.missing_words(g, h, (800, 1200), pl, (800, 1200))      # noqa: E731
check("nothing is missing on a whole page", look(page("Kopfzeile", "Kapitel", "Text")) == [])
check("a running head that is gone is noticed, the ruler of a mat is not", look(page("Text")) == ["Kopfzeile", "Kapitel"])
check("one word alone says nothing", look(page("Text", "Kapitel")) == [])
check("what was rubbed out or cut off by hand is not missing", not look(page("Text"), {**PL, "erase": [[0, 0, 1, 0.1]]}) and not look(page("Text"), {**PL, "crop": [0, 0.2, 1, 1]}))
black = page("Text")
black[30:70, 90:450] = 0
check("nor is what was blacked out", look(black) == [])
check("a shifted page is looked at where its words went", look(np.roll(page("Kopfzeile", "Kapitel", "Text"), 100, 0), {**PL, "dy": 100.0}) == [])

with tempfile.TemporaryDirectory() as d:
    root = Path(d)
    (root / "cache" / "ocr").mkdir(parents=True)
    (root / "cache" / "ocr" / "a.hocr").write_text("x")
    gray = root / "a_gray.jpg"
    cv2.imwrite(str(gray), page("Text"))
    book = NS(root=root, setting=lambda k: False)
    res = NS(pages=[NS(key="a", overrides={})], feats={"a": {"ok": True, "measure": {"W": 800, "H": 1200}}}, renders={"a": {"gray": str(gray)}},
             layout={"canvas": [800, 1200], "place": {"a": PL}})
    drawn = []

    def draw(good):
        def go():
            drawn.append(K.gentle(root))
            cv2.imwrite(str(gray), page("Kopfzeile", "Kapitel", "Text") if good else page("Text"), [cv2.IMWRITE_JPEG_QUALITY, 90 - len(drawn)])
            return res
        return go
    check("a page that lost words is drawn again with its margins left alone", K.heal(book, res, {"a": HOCR}, draw(True)) == {"a": ["Kopfzeile", "Kapitel"]} and drawn == [{"a"}])
    check("and is whole then", K.look(book, res, {"a": HOCR}) == {} and K.heal(book, res, {"a": HOCR}, draw(True)) == {} and len(drawn) == 1)
    (root / "cache" / "kept.json").write_text(json.dumps({"pages": {}, "gentle": {}}))
    cv2.imwrite(str(gray), page("Text"))
    check("where it brings nothing back the page is cleaned as before", K.heal(book, res, {"a": HOCR}, draw(False)) == {} and drawn[-2:] == [{"a"}, set()])
    check("it stays a finding and is not tried again", K.look(book, res, {"a": HOCR}) and K.heal(book, res, {"a": HOCR}, draw(False)) == {} and len(drawn) == 3)
check("the renderer gets no order to clean the margins", not {"keep", "plate"} & set(K.spare(PL)) and P.printkept is K)

# pale print: strokes that are no darker than what shows through are not taken for it
rng = np.random.default_rng(1)
flat = np.full((1200, 800), 246, np.uint8)
for t, x, y in (("Papier", 100, 400), ("Verlag", 300, 400), ("Lethmate", 100, 500), ("Reupke", 420, 500)):
    cv2.putText(flat, t, (x, y), cv2.FONT_HERSHEY_SIMPLEX, 1.1, 190, 3, cv2.LINE_AA)
cv2.putText(flat, "Titel", (100, 200), cv2.FONT_HERSHEY_SIMPLEX, 2, 40, 5, cv2.LINE_AA)
FAINT = NS(page=(0, 0, 800, 1200), words=[("Papier", 90, 98, 370, 225, 412), ("Verlag", 90, 298, 370, 425, 412), ("Lethmate", 90, 98, 470, 270, 512), ("Reupke", 90, 418, 470, 555, 512), ("Titel", 95, 95, 145, 270, 205)])
plain = {"scale": 1.0, "dx": 0.0, "dy": 0.0}
half = flat.copy()
half[380:404, 90:600] = 246
half[478:496, 90:600] = 246
check("words that are eaten into are found, dark ones and whole ones are not", K.eaten(flat, half, FAINT, plain, (800, 1200)) == ["Papier", "Verlag", "Lethmate", "Reupke"] and K.eaten(flat, flat, FAINT, plain, (800, 1200)) == [])
check("the other page of the same shot is drawn as a pale one too, a single word elsewhere is not enough",
      K._pale_pages({"s1_L": ([], ["a", "b", "c"]), "s1_R": ([], ["d"]), "s2_L": ([], ["e"])}, {}) == {"s1_L": 3, "s1_R": 1})
with tempfile.TemporaryDirectory() as d:
    cv2.imwrite(d + "/flat.png", flat)
    from bookscan.imaging import render as R
    q = R.quality_params({"out_dpi": 300, "bw_dpi": 300, "denoise": 0, "paper_clean": "light"}, 300)
    grey = lambda pl: cv2.imread(R.render_page(d + "/flat.png", d + "/none.png", (800, 1200), pl, d + "/p", 40.0, False, q)["gray"], 0)      # noqa: E731
    check("drawn as a pale page its words are whole", K.eaten(flat, grey({**plain, "pale": True}), FAINT, plain, (800, 1200)) == [])
    (Path(d) / "cache").mkdir()
    (Path(d) / "cache" / "kept.json").write_text(json.dumps({"pages": {}, "gentle": {"a": False, "b": True}, "pale": {"a": True}}))
    placed = K.placer(Path(d))
    check("a page known as pale is placed so", placed("a", PL).get("pale") and "keep" not in placed("a", PL) and placed("b", PL).get("gentle") and placed("c", PL) is PL)

with tempfile.TemporaryDirectory() as d:
    root = Path(d)
    (root / "cache" / "ocr").mkdir(parents=True)
    keys = ["s000002_L", "s000002_R"]
    for k in keys:
        (root / "cache" / "ocr" / f"{k}.hocr").write_text("x")
        cv2.imwrite(str(root / f"{k}_flat.png"), flat)
        cv2.imwrite(str(root / f"{k}.png"), half)
    book = NS(root=root, setting=lambda k: False)
    res = NS(pages=[NS(key=k, overrides={}) for k in keys], feats={k: {"ok": True, "flat": str(root / f"{k}_flat.png"), "measure": {"W": 800, "H": 1200}} for k in keys},
             renders={k: {"gray": str(root / f"{k}.png")} for k in keys}, layout={"canvas": [800, 1200], "place": {k: plain for k in keys}})
    calls = []

    def redraw(cures):
        def go():
            calls.append(K.pale(root))
            if cures:
                for k in K.pale(root):
                    cv2.imwrite(str(root / f"{k}.png"), flat)
            return res
        return go
    read = {k: FAINT for k in keys}
    check("both pages of a pale shot are drawn again and whole", K.heal(book, res, read, redraw(True)) == {k: [] for k in keys} and calls == [set(keys)] and K.look(book, res, read) == {})
    (root / "cache" / "kept.json").write_text(json.dumps({"pages": {}, "gentle": {k: False for k in keys}}))
    for k in keys:
        cv2.imwrite(str(root / f"{k}.png"), half)
    heard = []

    def stop(n, total):
        heard.append((n, total))
        raise KeyboardInterrupt
    try:
        K._seen(book, res, read, stop)
    except KeyboardInterrupt:
        heard.append("stopped")
    check("the look tells how far it is, and a cancel ends it", heard == [(1, 2), "stopped"])
    check("where that brings nothing it is taken back, and the check says so", K.heal(book, res, read, redraw(False)) == {} and K.pale(root) == set() and set(K.look(book, res, read)) == set(keys))
