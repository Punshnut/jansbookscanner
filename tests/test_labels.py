"""Page numbers: a stretch of running-head numbers (chapter numbers read as folios) must not send the labels backwards."""
from bookscan.text import ocr as O


def plates():
    """A PDF does not count on over plates without a number."""
    import pikepdf

    from bookscan.output.export import _labels_to_pdf
    pdf = pikepdf.new()
    want = ["i", "ii", "1", "2", None, None, None, "3", "4", "Foldout 1", "5"]
    for _ in want:
        pdf.add_blank_page()
    _labels_to_pdf(pdf, want)
    got = [str(p.label) for p in pdf.pages]
    assert got == [w or "" for w in want], got
    print("plates have no number ok")


def main():
    n = 90
    raw = []
    for i in range(n):
        if i < 40 or i >= 60:
            raw.append((str(i + 5) if i % 3 == 0 else None, 0.95 if i % 3 == 0 else 0.0, None))
        else:
            raw.append((str(i - 30) if i in (45, 47, 52) else None, 0.94 if i in (45, 47, 52) else 0.0, None))   # three odd reads agreeing on a number going backwards
    out = O.correct_labels(raw, list(range(n)), None, None)
    got = [lab for lab, _ in out]
    assert got == [str(i + 5) for i in range(n)], [(i, g) for i, g in enumerate(got) if g != str(i + 5)][:5]
    print("labels stay in line ok")


def running_heads():
    """Left pages carry the chapter number in the head ("3 Title" on every left page), right pages a page number now and then."""
    n = 80
    parts = ["L" if i % 2 == 0 else "R" for i in range(n)]
    raw = []
    for i in range(n):
        if parts[i] == "L":
            raw.append((str(1 + i // 30), 0.94, None))                      # 1, 1, 1 ... 2, 2, 2 ...: the chapter, on every left page
        else:
            raw.append((str(i + 11), 0.96, None) if i % 4 == 1 else (None, 0.0, None))
    out = O.correct_labels(raw, list(range(n)), parts, None)
    got = [lab for lab, _ in out]
    assert got == [str(i + 11) for i in range(n)], [(i, g) for i, g in enumerate(got) if g != str(i + 11)][:5]
    print("running-head chapter numbers are no page numbers ok")


def plates_with_a_spread():
    """A section of plates in which one page is a merged double page (it takes two numbers): all of them are left out together."""
    idx = [0, 1, 2, 3, 4, 5, 6, 7, 8, 10, 11, 12, 13, 14, 15]
    unp = [False] * 6 + [True] * 3 + [False] * 6
    # after the plates (idx 10 ...) the printed numbers go on at 16: 6 pages from 10 to 15
    raw = [(str(idx[k] + 10), 0.96, None) if k < 6 else (None, 0.0, None) if k < 9 else (str(idx[k] + 6), 0.96, None) for k in range(15)]
    out = O.correct_labels(raw, idx, ["F"] * 15, unp)
    assert [lab for lab, _ in out[6:9]] == [None, None, None], out[6:9]
    assert out[9][0] == "16" and out[5][0] == "15", (out[5], out[9])
    print("plates with a double page are left out together ok")


def caught_up_block():
    """Two pages taken later sit at the end of the book; their own numbers are the ones missing at 153 / 156."""
    n = 60
    nums = [i + 100 if i < 30 else i + 102 for i in range(n - 2)] + [None, None]
    raw = [(str(v) if v else None, 0.95 if v else 0.0, None) for v in nums]
    raw[58], raw[59] = ("130", 0.97, None), ("131", 0.97, None)
    out = O.correct_labels(raw, list(range(n)), None, None)
    assert [out[58][0], out[59][0]] == ["130", "131"], out[56:]
    assert out[29][0] == "129" and out[30][0] == "132", (out[29], out[30])
    # a lone sure number that fits no hole does not take over
    raw[58], raw[59] = ("40", 0.97, None), (None, 0.0, None)
    out = O.correct_labels(raw, list(range(n)), None, None)
    assert out[58][0] != "40", out[58]
    print("caught-up block ok")


def stray_number_in_a_line():
    """The last line of a full page of code reads "TLSv1. 2 enabled" in the foot band: the number in the middle of a line is no folio, the 111 at the end of the foot line is."""
    h = O._Hocr()
    h.page = (0, 0, 3000, 4400)
    h.words = [("TLSv1.1", 84, 503, 3919, 800, 3960), ("disabled", 96, 855, 3918, 1100, 3966), ("TESVI.", 29, 503, 4000, 700, 4044),
               ("2", 94, 716, 4003, 738, 4044), ("enabled", 95, 856, 4001, 1086, 4048), ("111", 87, 2594, 4272, 2653, 4314)]
    h.angles = [0] * 6
    h.lines = [{"bbox": (503, 3918, 1120, 3966), "words": ["TLSv1.1", "disabled"], "at": 0}, {"bbox": (503, 4000, 1086, 4048), "words": ["TESVI.", "2", "enabled"], "at": 2},
               {"bbox": (2594, 4272, 2653, 4314), "words": ["111"], "at": 5}]
    assert O.page_label_candidate(h)[0] == "111", O.page_label_candidate(h)
    print("a number in the middle of a line is no folio ok")


def leaves_turned_at_once():
    """8 9 | 12 13 14 15 | 18 19: two double pages were not scanned. The count must show the gaps, not run over them, and one misread number makes none."""
    nums = [4, 5, 6, 7, 8, 9, 12, 13, 14, 15, 18, 19, 20, 21, 22, 23]
    parts = ["L", "R"] * 8
    sure = {7, 9, 13, 15, 19, 20, 22}
    raw = [(str(n) if n in sure else None, 0.96 if n in sure else 0.0, None) for n in nums]
    got = [lab for lab, _ in O.correct_labels(raw, list(range(16)), parts)]
    assert got == [str(n) for n in nums], got
    raw = [(("16" if i == 8 else str(i + 4)) if i % 2 == 0 else None, 0.96 if i % 2 == 0 else 0.0, None) for i in range(16)]
    got = [lab for lab, _ in O.correct_labels(raw, list(range(16)), parts)]
    assert got == [str(i + 4) for i in range(16)], got
    print("missing double pages leave a gap ok")


def no_roman_inside():
    """A stray "x" read on a page in the middle of the count is no roman number; in the front matter it is."""
    raw = [(r, 0.8, None) for r in ("viii", "ix", "x")] + [("x" if n == 20 else str(n), 0.84 if n == 20 else 0.95, None) for n in range(1, 41)]
    got = [lab for lab, _ in O.correct_labels(raw, list(range(43)))]
    assert got == ["viii", "ix", "x"] + [str(n) for n in range(1, 41)], got
    print("no roman number inside the count ok")


if __name__ == "__main__":
    no_roman_inside()
    leaves_turned_at_once()
    main()
    plates()
    stray_number_in_a_line()
    running_heads()
    plates_with_a_spread()
    caught_up_block()
    from bookscan.text.ocr import _confusable
    assert _confusable("58", "56") and _confusable("128", "123") and not _confusable("58", "59") and not _confusable("5", "56")
    print("mixed-up digits are a smaller contradiction ok")
