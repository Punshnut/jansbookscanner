"""Reading order of two-column pages (synthetic lines, no OCR run)."""
from bookscan.text.ocr import reading_order, column_gap, _Hocr, page_paragraphs

PW, PH = 1000, 1500


def line(x0, y0, x1, w):
    return {"bbox": (x0, y0, x1, y0 + 30), "words": [w], "confs": [90], "par": 1}


def two_cols():
    """Synthetic lines of a two-column page with headings and a full-width line."""
    ls = [line(100, 60, 900, "HEAD"), line(100, 200, 900, "TITLE")]
    for i in range(10):
        ls.append(line(100, 300 + i * 50, 470, f"L{i}"))
        ls.append(line(530, 300 + i * 50, 900, f"R{i}"))
    ls.append(line(100, 1000, 900, "WIDE"))
    for i in range(6):
        ls.append(line(100, 1080 + i * 50, 470, f"M{i}"))
        ls.append(line(530, 1080 + i * 50, 900, f"N{i}"))
    return ls


def main():
    ls = two_cols()
    assert column_gap(ls, PW, PH) is not None
    got = [l["words"][0] for l in reading_order(ls, PW, PH)]
    want = ["HEAD", "TITLE"] + [f"L{i}" for i in range(10)] + [f"R{i}" for i in range(10)] + ["WIDE"] \
        + [f"M{i}" for i in range(6)] + [f"N{i}" for i in range(6)]
    assert got == want, got
    one = [line(100, 300 + i * 50, 900, f"A{i}") for i in range(12)]
    assert column_gap(one, PW, PH) is None
    assert [l["words"][0] for l in reading_order(one, PW, PH)] == [f"A{i}" for i in range(12)]
    h = _Hocr(); h.page = (0, 0, PW, PH); h.lines = ls
    txt = " ".join(p["text"] for p in page_paragraphs(h))
    assert txt.index("L9") < txt.index("R0"), txt
    print("all ok")


if __name__ == "__main__":
    main()
