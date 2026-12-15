"""Find words and phrases on a page: boxes in shares of the page."""
from bookscan.text.ocr import _Hocr, find_boxes

bad = 0


def check(n, ok):
    global bad
    print(("OK  " if ok else "FAIL"), n)
    bad += not ok


h = _Hocr()
h.page = (0, 0, 1000, 2000)
words = ["Die", "Bauern", "forderten,", "im", "Frühjahr", "1525", "die", "Abschaffung", "der", "Leibeigenschaft."]
h.words = [(w, 90, 100 + 80 * i, 200, 150 + 80 * i, 240) for i, w in enumerate(words)]
b = find_boxes(h, "bauern")
check("one word, any case", len(b) == 1 and b[0] == [0.18, 0.1, 0.23, 0.12])
check("part of a word", len(find_boxes(h, "leibeigen")) == 1)
check("punctuation is ignored", len(find_boxes(h, "forderten")) == 1)
check("a phrase gives a box per word", len(find_boxes(h, "im frühjahr 1525")) == 3)
check("the last word of a phrase may be cut short", len(find_boxes(h, "die abschaff")) == 2)
check("wrong order finds nothing", find_boxes(h, "frühjahr im") == [])
check("empty query finds nothing", find_boxes(h, "  ") == [])
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(1 if bad else 0)
