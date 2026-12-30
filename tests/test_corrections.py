"""Corrections by hand: stored in the project, applied only while the word is still the one corrected, names kept."""
import shutil
import tempfile
from pathlib import Path

from bookscan.core.project import Project
from bookscan.text import corrections as CO
from bookscan.text import ocr as O

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


HOCR = """<html><body><div class='ocr_page' title='bbox 0 0 1000 400'><span class='ocr_line' title='bbox 10 10 990 60'>
<span class='ocrx_word' title='bbox 10 10 200 60; x_wconf 95'>Der</span> <span class='ocrx_word' title='bbox 220 10 500 60; x_wconf 40'>Feuerbaeher</span> <span class='ocrx_word' title='bbox 520 10 800 60; x_wconf 90'>kam</span></span></div></body></html>"""
tmp = Path(tempfile.mkdtemp())
try:
    p = Project.create("co", base=tmp, layout="single")
    CO.set_word(p, "s1_F", 1, "Feuerbaeher", "Feuerbacher", name=True)
    d = CO.load(p)
    check("correction and name are stored", d["pages"]["s1_F"]["1"] == ["Feuerbaeher", "Feuerbacher"] and d["names"] == ["Feuerbacher"], d)
    check("kept in the project folder, not in the cache", (p.root / "corrections.json").is_file() and CO.count(p) == 1)
    f = tmp / "h.hocr"; f.write_text(HOCR)
    h = O.parse_hocr(f)
    n = O.apply_manual(h, d["pages"]["s1_F"])
    check("applied to the words and the lines, as sure", n == 1 and h.words[1][0] == "Feuerbacher" and h.words[1][1] == 100 and h.lines[0]["words"][1] == "Feuerbacher", h.words)
    h2 = O.parse_hocr(f)
    check("the fix does not apply when the word at that place is another one", O.apply_manual(h2, {"1": ["Anderes", "X"]}) == 0 and h2.words[1][0] == "Feuerbaeher")
    CO.set_word(p, "s1_F", 1, "Feuerbaeher", "Feuerbaeher")
    check("the original text removes the correction", CO.count(p) == 0)
    read = "Der alte Bauer und der alte Kneeht gehen in der Naeht heim".split()
    CO.set_word(p, "s2_F", 5, "alte", "junge", words=read)
    CO.set_word(p, "s2_F", 6, "Kneeht", "Knecht", words=read)
    page = CO.load(p)["pages"]["s2_F"]
    now = lambda ws: {i: f[1] for i, f in CO.placed(page, ws).items()}                      # noqa: E731
    check("a correction goes with its word when words before it are gone, also a word that stands twice", now(read[2:]) == {3: "junge", 4: "Knecht"}, now(read[2:]))
    check("and when a word came in", now(["Kap."] + read) == {6: "junge", 7: "Knecht"}, now(["Kap."] + read))
    gone = read[:4] + read[8:]
    check("a word that is gone takes its correction out, the other one like it is left alone", now(gone) == {}, now(gone))
    CO.set_word(p, "s2_F", 6, "Naeht", "Nacht", words=gone)                             # the number 6 belonged to a correction that waits now
    page = CO.load(p)["pages"]["s2_F"]
    check("a waiting correction is not lost to a new one with its number", now(read) == {5: "junge", 6: "Knecht", 10: "Nacht"}, page)
    old = {"6": ["Kneeht", "Knecht"], "4": ["der", "X"], "11": ["fehlt", "X"]}
    check("corrections from before: only where the word stands once", {i: f[1] for i, f in CO.placed(old, ["der", *read[2:]]).items()} == {5: "Knecht"})
    # second opinion: the same page read from a picture twice as large, one word read differently
    HB = HOCR.replace("bbox 0 0 1000 400", "bbox 0 0 2000 800").replace("bbox 10 10 200 60", "bbox 20 20 400 120").replace("bbox 220 10 500 60", "bbox 440 20 1000 120") \
        .replace("bbox 520 10 800 60", "bbox 1040 20 1600 120").replace("Feuerbaeher", "Feuerbacher")
    (tmp / "h2.hocr").write_text(HB)
    diff = O.compare_readings(O.parse_hocr(f), O.parse_hocr(tmp / "h2.hocr"))
    check("second opinion finds the word read differently, across picture sizes", diff == [[1, "Feuerbaeher", "Feuerbacher"]], diff)
    check("identical readings agree", O.compare_readings(O.parse_hocr(f), O.parse_hocr(f)) == [])
    p.db.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
