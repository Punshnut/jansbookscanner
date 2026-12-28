"""Tables with rules (grids and the three-line tables of scientific books): found on the page picture, read once more with
the rules taken out, and laid into rows and columns.

A table without any rule (only space or a shaded ground) is taken only where several lines in a row fall apart into cells by
wide gaps and the cells stand under one another with numbers in them: guessing columns in ordinary text would do more harm
than a missing table."""
from __future__ import annotations

import re
import tempfile
from pathlib import Path

import cv2
import numpy as np

from ..core.log import swallowed
from ..core.memo import Memo, key
from ..text.ocr import _tess, parse_hocr
from .blocks import Block, inside

MIN_RULE = 0.22          # of the page width: a shorter line is part of a drawing or a fraction
MAX_GAP = 0.3            # of the page height between two rules of one table
MIN_FILLED = 0.6         # share of cells with something in them: boxes and arrows of a diagram leave most empty
READABLE = 60            # mean confidence of the words: screen shots and drawings read as noise
MAX_CELL_WORDS = 9       # on average: more is running text set in columns, not a table
ON_PAPER = 0.75          # a table stands on paper: the middle grey of its area against that of the paper
CELL_GAP = 2.2           # median word heights of free space between two cells of a line
MIN_ROWS = 4             # lines of a table without rules
NUMERIC = 0.3            # share of cells that are numbers: a list of words and their explanations is not asked for
TALL = 2.5               # a sideways word: its blob is this many times higher than wide
SURE = 45                # confidence from which a word counts when the two readings are compared


def rules(gray: np.ndarray) -> tuple[list, list, np.ndarray]:
    """Horizontal and vertical lines of the page as boxes (x0, y0, x1, y1), and the mask of their pixels."""
    H, W = gray.shape
    ink = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 41, 12)
    out, mask = [], np.zeros_like(gray)
    for size, long_enough in (((max(15, W // 30), 1), lambda w, h: w >= MIN_RULE * W and h <= max(12, H // 120)),
                              ((1, max(15, H // 60)), lambda w, h: h >= 0.025 * H and w <= max(12, W // 100))):
        lines = cv2.morphologyEx(cv2.dilate(ink, np.ones((3, 3), np.uint8)), cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, size))
        n, lab, st, _ = cv2.connectedComponentsWithStats(lines)
        found = []
        for i in range(1, n):
            x, y, w, h = (int(v) for v in st[i, :4])
            if long_enough(w, h) and W * 0.02 < x + w / 2 < W * 0.98:        # the very edge: shadow of the page, not print
                found.append((x, y, x + w, y + h))
                mask[lab == i] = 255
        out.append(found)
    return out[0], out[1], mask


def regions(horizontal: list, height: int) -> list[tuple]:
    """Areas framed by at least two rules of about the same width, close enough to belong together."""
    groups: list[list] = []
    for r in sorted(horizontal, key=lambda b: b[1]):
        for g in groups:
            last = g[-1]
            shared = min(r[2], last[2]) - max(r[0], last[0])
            if shared > 0.8 * max(r[2] - r[0], last[2] - last[0]) and r[1] - last[3] < MAX_GAP * height:
                g.append(r)
                break
        else:
            groups.append([r])
    return [(min(b[0] for b in g), g[0][1], max(b[2] for b in g), g[-1][3]) for g in groups if len(g) >= 2 and g[-1][1] - g[0][3] > 0.02 * height]


def _rows(words: list[tuple]) -> list[list[tuple]]:
    """Words (text, conf, x0, y0, x1, y1) gathered into the lines they stand on."""
    rows: list[list] = []
    for w in sorted(words, key=lambda w: (w[3] + w[5]) / 2):
        mid = (w[3] + w[5]) / 2
        last = rows[-1] if rows else []
        centre = sum((x[3] + x[5]) / 2 for x in last) / len(last) if last else 0.0
        tall = sorted(x[5] - x[3] for x in last + [w])[(len(last) + 1) // 2]          # median word height of the line
        if rows and abs(mid - centre) <= 0.5 * tall:                # one word with a long stem or a stray box does not make a line of its own
            rows[-1].append(w)
        else:
            rows.append([w])
    return [sorted(r, key=lambda w: w[2]) for r in rows]


def separators(rows: list[list[tuple]], box: tuple, vertical: list) -> list[float]:
    """x positions between the columns: the vertical rules inside, else the corridors that run free through the rows."""
    drawn = sorted((v[0] + v[2]) / 2 for v in vertical if box[0] + 8 < v[0] and v[2] < box[2] - 8 and min(v[3], box[3]) - max(v[1], box[1]) > 0.5 * (box[3] - box[1]))
    if drawn:
        return [x for i, x in enumerate(drawn) if not i or x - drawn[i - 1] > 10]
    heights = sorted(w[5] - w[3] for r in rows for w in r)
    if not heights:
        return []
    wide = 1.1 * heights[len(heights) // 2]
    crossed = np.zeros(int(max([box[2]] + [w[4] for r in rows for w in r])) + 2)
    for r in rows:
        taken = np.zeros_like(crossed, dtype=bool)
        for w in r:
            taken[max(0, int(w[2])): int(w[4]) + 1] = True
        crossed += taken
    allowed = max(0, int(0.12 * len(rows)))             # a heading that spans two columns may cross a corridor
    out, start = [], None
    left = min(w[2] for r in rows for w in r)
    right = max(w[4] for r in rows for w in r)
    for x in range(int(left), int(right) + 1):
        if crossed[x] <= allowed:
            start = x if start is None else start
        else:
            if start is not None and x - start >= wide:
                out.append((start + x) / 2)
            start = None
    return out


def grid(words: list[tuple], box: tuple, vertical: list) -> list[list[str]] | None:
    """Rows of cells, or None if the words in this area do not stand like a table."""
    words = [w for w in words if any(c.isalnum() for c in w[0]) or w[0] in ("-", "+", "=", "–", "−", "%")]
    if not words or sum(w[1] for w in words) / len(words) < READABLE:
        return None
    rows = _rows(words)
    if len(rows) < 2:
        return None
    seps = separators(rows, box, vertical)
    if not seps:
        return None
    cells = [[[] for _ in range(len(seps) + 1)] for _ in rows]
    for i, row in enumerate(rows):
        for w in row:
            cells[i][sum((w[2] + w[4]) / 2 > s for s in seps)].append(w[0])
    used = [c for c in range(len(seps) + 1) if any(r[c] for r in cells)]
    out = [[" ".join(r[c]) for c in used] for r in cells]
    filled = [c for r in out for c in r if c]
    two = sum(1 for r in out if sum(1 for c in r if c) >= 2)
    if len(used) < 2 or two < 0.5 * len(out) or len(filled) < MIN_FILLED * len(out) * len(used) or sum(len(c.split()) for c in filled) / len(filled) > MAX_CELL_WORDS:
        return None
    if len(out) < 3 and len(filled) < len(out) * len(used):           # two rows with a hole are a drawing more often than a table
        return None
    return out


def _read_again(gray: np.ndarray, mask: np.ndarray, box: tuple, langs: str, memo: Memo) -> list[tuple]:
    """The table alone without its rules, read as one block: cells and single digits are found far more often."""
    x0, y0, x1, y1 = box
    crop = gray[y0:y1, x0:x1].copy()
    crop[cv2.dilate(mask[y0:y1, x0:x1], np.ones((5, 5), np.uint8)) > 0] = 255
    crop = cv2.copyMakeBorder(crop, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)
    try:                                                   # nothing found is an answer too, only a failure is tried again next time
        words = memo.get(key("table", crop.shape, crop.tobytes(), langs), lambda: _tesseract_block(crop, langs), keep_empty=True)
    except Exception:  # noqa: BLE001
        swallowed("science.tables")
        words = []
    return [(t, c, a + x0 - 20, b + y0 - 20, d + x0 - 20, e + y0 - 20) for t, c, a, b, d, e in words if t.strip("|_-—=.'")]


def _tesseract_block(crop: np.ndarray, langs: str) -> list:
    with tempfile.TemporaryDirectory() as tmp:
        probe = Path(tmp) / "table.png"
        cv2.imwrite(str(probe), crop)
        _tess(probe, Path(tmp) / "read", langs, 300, psm=6)
        return [list(w) for w in parse_hocr(Path(tmp) / "read.hocr").words]


def _tilt_read(crop: np.ndarray, langs: str, memo: Memo | None = None) -> tuple[str, float]:
    """One word set on its side: read turned both ways, the reading with the better confidence wins. The same pixels are read once (an export does not read them again)."""
    if memo is not None:
        return tuple(memo.get(key("tilt", crop.shape, crop.tobytes(), langs), lambda: _tilt_read(crop, langs), keep_empty=True))
    best = ("", 0.0)
    for turn in (cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_90_COUNTERCLOCKWISE):
        line = cv2.copyMakeBorder(cv2.rotate(crop, turn), 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)
        with tempfile.TemporaryDirectory() as tmp:
            probe = Path(tmp) / "tilt.png"
            cv2.imwrite(str(probe), line)
            try:
                _tess(probe, Path(tmp) / "read", langs, 300, psm=7)
                words = parse_hocr(Path(tmp) / "read.hocr").words
            except Exception:  # noqa: BLE001
                swallowed("science.tables")
                continue
        text = " ".join(w[0] for w in words)
        conf = sum(w[1] for w in words) / len(words) if words else 0.0
        if len(text.strip()) >= 2 and conf > best[1]:
            best = (text.strip(), conf)
    return best


def sideways(gray: np.ndarray, box: tuple, words: list[tuple], langs: str, horizontal: list, vertical: list, memo: Memo | None = None) -> list[tuple]:
    """Headers set on their side (circuit tables, narrow columns): the tall blobs of ink are turned and read; the
    noise the first reading made there is replaced by the word, set on the lowest line of the header."""
    x0, y0, x1, y1 = box
    ink = cv2.adaptiveThreshold(gray[y0:y1, x0:x1], 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 41, 12)
    for r in horizontal + [v for v in vertical if v[3] - v[1] >= 0.5 * (y1 - y0)]:            # the rules, but not the strokes of letters turned on their side
        ink[max(0, r[1] - y0 - 3): max(0, r[3] - y0 + 3), max(0, r[0] - x0 - 3): max(0, r[2] - x0 + 3)] = 0
    heights = sorted(w[5] - w[3] for w in words if w[1] >= SURE)
    line = heights[len(heights) // 2] if heights else 20
    blobs = cv2.dilate(ink, cv2.getStructuringElement(cv2.MORPH_RECT, (3, max(5, int(line * 0.8)))))
    n, _, st, _ = cv2.connectedComponentsWithStats(blobs)
    found = []
    for i in range(1, n):
        x, y, w, h = (int(v) for v in st[i, :4])
        if h >= TALL * w and h >= 2.5 * line and w >= 0.5 * line and y < 0.5 * (y1 - y0):
            text, conf = _tilt_read(gray[y0 + y: y0 + y + h, x0 + x: x0 + x + w], langs, memo)
            if text and conf >= READABLE:
                found.append((text, conf, x0 + x, y0 + y, x0 + x + w, y0 + y + h))
    if not found:
        return words
    keep = [w for w in words if not any(inside(f[2:], (w[2] + w[4]) / 2, (w[3] + w[5]) / 2) for f in found)]
    low = min(f[5] for f in found)
    return keep + [(f[0], f[1], f[2], low - int(line), f[4], low) for f in found]


def _better(hocr, box: tuple, words: list[tuple]) -> list[tuple]:
    """The reading of this area that found more: the first one of the page, or the second one of the area alone."""
    old = [w for w in hocr.words if inside(box, (w[2] + w[4]) / 2, (w[3] + w[5]) / 2)]
    return old if sum(1 for w in words if w[1] >= SURE) <= sum(1 for w in old if w[1] >= SURE) else words


def _take_over(hocr, box: tuple, words: list[tuple]):
    """The words of a table replace those of the page's text in its area."""
    keep_words, keep_lines, k = [], [], 0
    for line in hocr.lines:
        at = line.get("at", k)                                  # words that stand outside any line shift a running count
        items = hocr.words[at: at + len(line["words"])]
        k = at + len(line["words"])
        x0, y0, x1, y1 = line["bbox"]
        if not inside(box, (x0 + x1) / 2, (y0 + y1) / 2):
            keep_words += items
            keep_lines.append(line)
    for row in _rows(words):
        keep_words += row
        keep_lines.append({"bbox": (min(w[2] for w in row), min(w[3] for w in row), max(w[4] for w in row), max(w[5] for w in row)),
                           "words": [w[0] for w in row], "confs": [w[1] for w in row], "par": -2})
    order = sorted(range(len(keep_lines)), key=lambda i: keep_lines[i]["bbox"][1])
    starts, n = [], 0
    for line in keep_lines:
        starts.append(n)
        n += len(line["words"])
    hocr.words = [w for i in order for w in keep_words[starts[i]: starts[i] + len(keep_lines[i]["words"])]]
    hocr.lines = [keep_lines[i] for i in order]
    n = 0
    for line in hocr.lines:                                     # the words are in line order now, without strays
        line["at"] = n
        n += len(line["words"])


def _cells(row: list[tuple], gap: float) -> list[list[tuple]]:
    """One line of words cut into cells wherever the free space is wide."""
    out = [[row[0]]]
    for w in row[1:]:
        if w[2] - out[-1][-1][4] > gap:
            out.append([w])
        else:
            out[-1].append(w)
    return out


def _is_number(text: str) -> bool:
    if re.fullmatch(r"\(\d+\.\d+\)", text):                     # the number of an equation, not a value
        return False
    t = text.strip("()[]%$€±≈<>~").replace(",", ".").replace("−", "-").replace("–", "-")
    t = t.rstrip(".")
    try:
        float(t)
        return True
    except ValueError:
        return t.count("-") == 1 and all(p.replace(".", "").isdigit() for p in t.split("-") if p)


def unruled(hocr, taken: list[tuple], size: tuple[int, int]) -> list[tuple]:
    """Boxes of tables set without rules: at least MIN_ROWS lines in a row that fall apart into two or more cells, with
    numbers among them. Areas of ruled tables (taken) are left out; size is (width, height) of the picture."""
    words = [w for w in hocr.words if w[1] >= SURE and w[4] <= size[0] and w[5] <= size[1] and any(c.isalnum() for c in w[0])
             and not any(inside(b, (w[2] + w[4]) / 2, (w[3] + w[5]) / 2) for b in taken)]
    if len(words) < 12 or sum(1 for w in hocr.words if w[0].count(".") >= 6) >= 3:       # a contents page runs on dot leaders
        return []
    heights = sorted(w[5] - w[3] for w in words)
    height = heights[len(heights) // 2]
    rows = _rows(words)
    cells = [_cells(r, CELL_GAP * height) for r in rows]
    mid = [(min(w[3] for w in r) + max(w[5] for w in r)) / 2 for r in rows]
    pitch = float(np.median(np.diff(mid))) if len(mid) > 2 else 2 * height
    out, run = [], []

    def close():
        if len(run) >= MIN_ROWS:
            span = [w for i in run for c in cells[i] for w in c]
            number = [c for i in run for c in cells[i] if all(_is_number(w[0]) for w in c)]
            total = sum(len(cells[i]) for i in run)
            sure = sum(w[1] for w in span) / len(span)
            lists = sum(1 for i in run if len(cells[i][-1]) >= 2 and cells[i][-1][0][0].rstrip().endswith(",")
                        and all(_is_number(w[0]) for w in cells[i][-1]))
            if lists >= 0.4 * len(run) or sum(1 for w in span if w[0].endswith(",")) >= 0.25 * len(span):                                           # "Walchner, Kasimir 245, 292": an index
                run.clear()
                return
            doubt = sum(1 for w in span if w[1] < 80) / len(span)
            if len(number) >= NUMERIC * total and sure >= 70 and doubt <= 0.5:                      # the garbage of a drawing reads with doubt
                out.append((min(w[2] for w in span), min(w[3] for w in span), max(w[4] for w in span), max(w[5] for w in span)))
        run.clear()

    for i, row in enumerate(cells):
        short = len(row) >= 2 and all(len(c) <= 6 for c in row)
        if short and (not run or mid[i] - mid[run[-1]] <= 2.2 * max(pitch, 1.6 * height)):
            run.append(i)
        else:
            close()
            if short:
                run.append(i)
    close()
    return out


def find(page: str, gray: np.ndarray, hocr, langs: str, memo: Memo | None = None) -> list[Block]:
    """gray: the page picture at the size the hOCR coordinates refer to. May improve the words of `hocr` in place."""
    horizontal, vertical, mask = rules(gray)
    out = []
    paper = float(np.percentile(gray, 90))
    for box in regions(horizontal, gray.shape[0]):
        if np.median(gray[box[1]:box[3], box[0]:box[2]]) < ON_PAPER * paper:      # a toned picture has edges and labels too
            continue
        again = _read_again(gray, mask, box, langs, memo or Memo(None)) if langs else []
        words = _better(hocr, box, again)
        words = sideways(gray, box, words, langs, horizontal, vertical, memo) if langs else words
        cells = grid(words, box, vertical)
        if cells:                              # only a table changes the page's text: what was not one keeps its first reading
            _take_over(hocr, box, words)
            out.append(Block("table", page, box, rows=cells, text=" ".join(c for r in cells for c in r if c)))
    for box in unruled(hocr, [b.box for b in out], (gray.shape[1], gray.shape[0])):                  # tables that are only set in space
        pad = 12
        box = (max(0, box[0] - pad), max(0, box[1] - pad), min(gray.shape[1], box[2] + pad), min(gray.shape[0], box[3] + pad))
        again = _read_again(gray, np.zeros_like(gray), box, langs, memo or Memo(None)) if langs else []
        words = _better(hocr, box, again)
        cells = grid(words, box, [])
        if cells and sum(1 for r in cells for c in r if c) >= 6:
            _take_over(hocr, box, words)
            out.append(Block("table", page, box, rows=cells, text=" ".join(c for r in cells for c in r if c)))
    return out
