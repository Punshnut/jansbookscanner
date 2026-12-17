"""Misread fragments leave the text, real words stay; text beside a picture is one paragraph."""
import sys

import numpy as np

from bookscan.text import clean_read as C
from bookscan.text import ocr as O

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


def hocr(lines):
    """lines: [(x, y, [(word, confidence)])]"""
    h = O._Hocr()
    h.page = (0, 0, 2000, 3000)
    for x, y, words in lines:
        at = x
        for text, conf in words:
            h.words.append((text, conf, at, y, at + 20 * len(text), y + 40))
            at += 20 * len(text) + 20
        h.lines.append({"bbox": (x, y, at, y + 40), "words": [w for w, _ in words], "confs": [c for _, c in words], "par": 1})
    return h


h = hocr([(100, 100, [("The", 95), ("harbour", 91), ("|", 22), ("lay", 93), ("still.", 90)]),
          (100, 160, [("|N", 12), ("u", 8), ("~", 5), ("I", 30), ("CO", 25)])])
C.clean(h)
check("litter goes, the sentence stays", [w[0] for w in h.words] == ["The", "harbour", "lay", "still."], [w[0] for w in h.words])
mask = np.zeros((3000, 2000), bool)
mask[:1000] = True
h = hocr([(100, 100, [("Leipzig", 92), ("aaa", 40), ("Senn", 50)])])
C.clean(h, mask)
check("inside a picture only what was read surely stays", [w[0] for w in h.words] == ["Leipzig"], [w[0] for w in h.words])
wrap = [(700, 100 + 60 * i, [("words", 95)] * 6) for i in range(5)] + [(100, 400 + 60 * i, [("words", 95)] * 10) for i in range(5)]
paras = [p for p in O.page_paragraphs(hocr(wrap)) if p["kind"] == "body"]
check("lines set beside a picture are not each a paragraph of their own", len(paras) <= 2, len(paras))
md = O.fulltext_markdown("t", [("1", [{"text": t, "kind": "body", "lines": 1, "indent": False} for t in ("One 9", "Two 15", "Three 27")])])
check("entries of a list stand line under line", "One 9  \nTwo 15  \nThree 27" in md, repr(md))
paras = [{"kind": "running", "text": "head"}, {"kind": "body", "text": "second"}, {"kind": "body", "text": "first"}, {"kind": "footnote", "text": "1"}]
check("a reading order set by hand moves only the paragraphs", [p["text"] for p in O.reorder(paras, [1, 0])] == ["head", "first", "second", "1"])
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
