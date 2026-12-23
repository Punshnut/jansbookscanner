"""Page numbers: a stretch of running-head numbers (chapter numbers read as folios) must not send the labels backwards."""
from bookscan.text import ocr as O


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


if __name__ == "__main__":
    main()
    running_heads()
