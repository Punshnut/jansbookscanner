"""Italic and bold words from the shape of the print: a drawn page with leaning and heavy words, the marks in the paragraphs."""
import sys
from pathlib import Path
import cv2
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.text import emphasis as EM, ocr as O

ok = True
def check(name, cond, extra=""):
    global ok
    print(("OK   " if cond else "FAIL ") + name, extra)
    ok = ok and cond

# a page: 8 lines of 6 words; the words in `lean` are set slanted, those in `heavy` with a thick pen
words = "quick brown foxes jumped wizards quietly liquor boxes dozen packed sphinx black".split()
W, H = 1400, 900
img = np.full((H, W), 255, np.uint8)
lean, heavy = {5, 20, 21, 33}, {9, 28, 40}
h = O._Hocr(); h.page = (0, 0, W, H)
x, y, k = 40, 80, 0
SCALE = 1.6
for i in range(48):
    w = words[i % len(words)]
    face = cv2.FONT_HERSHEY_DUPLEX
    th = 1
    (tw, thh), base = cv2.getTextSize(w, face, SCALE, th)
    if x + tw > W - 40:
        x, y = 40, y + 100
    if i in lean:                                       # the same letters sheared to the right, as an italic leans
        patch = np.full((thh + base + 8, tw + 40), 255, np.uint8)
        cv2.putText(patch, w, (4, thh + 2), face, SCALE, 0, th, cv2.LINE_AA)
        sh = np.float32([[1, -0.25, 0.25 * patch.shape[0]], [0, 1, 0]])
        patch = cv2.warpAffine(patch, sh, (patch.shape[1], patch.shape[0]), borderValue=255)
        img[y - thh - 2:y - thh - 2 + patch.shape[0], x - 4:x - 4 + patch.shape[1]] = np.minimum(img[y - thh - 2:y - thh - 2 + patch.shape[0], x - 4:x - 4 + patch.shape[1]], patch)
        tw += 8
    else:
        for dx in ((0, 1, 2, 3, 4, 5, 6) if i in heavy else (0,)):       # heavy: the same letters drawn again a little to the right, as a pen that is wider
            cv2.putText(img, w, (x + dx, y), face, SCALE, 0, th, cv2.LINE_AA)
        tw += 6 if i in heavy else 0
    h.words.append((w, 95, x, y - thh - 2, x + tw, y + base + 2)); h.angles.append(0)
    x += tw + 30; k += 1
rows_ = {}
for j, wd in enumerate(h.words):
    rows_.setdefault((wd[3] + wd[5]) // 2 // 100, []).append(j)
for js in rows_.values():
    h.lines.append({"bbox": (h.words[js[0]][2], min(h.words[j][3] for j in js), h.words[js[-1]][4], max(h.words[j][5] for j in js)), "words": [h.words[j][0] for j in js], "confs": [95] * len(js), "par": 1, "at": js[0], "angle": 0})
m = EM.measure(img, h)
v = EM.verdicts(h, m)
found_i = {k for k, s in v.items() if "i" in s}; found_b = {k for k, s in v.items() if "b" in s}
check("leaning words are found", lean <= found_i, f"{sorted(found_i)}")
check("roman words are not called leaning", not (found_i - lean), f"{sorted(found_i - lean)}")
check("heavy words are found", heavy <= found_b, f"{sorted(found_b)}")
check("light words are not called heavy", not (found_b - heavy), f"{sorted(found_b - heavy)}")
lonely = {k for k in range(48) if len(words[k % len(words)]) < 5}
check("a short word is only marked beside another", not (set(v) & lonely))
check("a page with little text is left alone", EM.verdicts(h, m[:10]) == {})

s = EM.marked(["a", "b", "c", "d"], [(1,), (2,), (3,), (4,)], {(2,): "i", (3,): "i", (4,): "bi"})
check("runs are marked", EM.to_markdown(s) == "a *b c* ***d***", EM.to_markdown(s))
check("plain text is what was there", EM.plain(s) == "a b c d")
joined = EM.to_markdown(EM.marked(["x", "y"], [(1,), (2,)], {(1,): "i", (2,): "i"}) + " " + EM.marked(["z"], [(3,)], {(3,): "i"}))
check("a run that goes on in the next line is one run", joined == "*x y z*", joined)

# paragraphs: the marks come along, a hyphen at the end of a line is resolved in both texts
h2 = O._Hocr(); h2.page = (0, 0, 1000, 1000)
rows = [("The Kryp-", [(100, 100, 150, 130), (160, 100, 250, 130)], 100), ("tographie is *new*", [(100, 140, 220, 170), (230, 140, 260, 170), (270, 140, 330, 170)], 140)]
h2.words = [("The", 90, 100, 100, 150, 130), ("Kryp-", 90, 160, 100, 250, 130), ("tographie", 90, 100, 140, 220, 170), ("is", 90, 230, 140, 260, 170), ("new", 90, 270, 140, 330, 170)]
h2.angles = [0] * 5
h2.lines = [{"bbox": (100, 100, 250, 130), "words": ["The", "Kryp-"], "confs": [90, 90], "par": 1, "at": 0, "angle": 0},
            {"bbox": (100, 140, 330, 170), "words": ["tographie", "is", "new"], "confs": [90] * 3, "par": 1, "at": 2, "angle": 0}]
marks = {(160, 100, 250, 130): "i", (100, 140, 220, 170): "i", (270, 140, 330, 170): "b"}
paras = O.page_paragraphs(h2, strip_running=False, marks=marks)
check("a paragraph keeps its plain text", paras[0]["text"] == "The Kryptographie is new", paras[0]["text"])
check("and has the marked text", paras[0].get("md") == "The *Kryptographie* is **new**", paras[0].get("md"))
check("without marks there is no marked text", "md" not in O.page_paragraphs(h2, strip_running=False)[0])
md = O.fulltext_markdown("T", [("1", paras)])
check("the full text carries the marks", "The *Kryptographie* is **new**" in md, md)
# short words: one between two of a kind takes the kind, a short one alone is dropped
h3 = O._Hocr(); h3.page = (0, 0, 100, 100)
txt = ["wordlike"] * 30; txt[10], txt[11], txt[12], txt[20] = "Neu", "in", "Auflage", "Ihr"
h3.words = [(w, 90, i, 0, i + 1, 1) for i, w in enumerate(txt)]; h3.angles = [0] * 30
h3.lines = [{"bbox": (0, 0, 30, 1), "words": txt, "confs": [90] * 30, "par": 1, "at": 0, "angle": 0}]
mm = [(0.0, 3.0, 40.0)] * 30
mm[10], mm[12], mm[20] = (0.3, 3.0, 40.0), (0.3, 3.0, 40.0), (0.3, 3.0, 40.0); mm[11] = None
v3 = EM.verdicts(h3, mm)
check("a short word between two leaning ones leans too", v3.get(10) == "i" and v3.get(11) == "i" and v3.get(12) == "i", str(v3))
check("a short word that leans alone is dropped", 20 not in v3, str(v3))
# a line that names more words than the page has (words outside any line shift the count) does not stop the page
h4 = O._Hocr(); h4.page = (0, 0, 100, 100)
h4.words = h3.words[:30]; h4.angles = [0] * 30
h4.lines = [{"bbox": (0, 0, 30, 1), "words": txt[:30] + ["extra"] * 4, "confs": [90] * 34, "par": 1, "at": 0, "angle": 0}]
try:
    EM.verdicts(h4, mm); fine = True
except IndexError:
    fine = False
check("a line that names more words than the page has does not fail", fine)
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
