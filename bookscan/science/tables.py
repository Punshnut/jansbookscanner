"""Tables with rules (grids and the three-line tables of scientific books): found on the page picture, read once more with
the rules taken out, and laid into rows and columns.

A table without any rule (only space or a shaded ground) is not recognised: guessing columns in ordinary text would do
more harm than a missing table."""
from __future__ import annotations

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
        if rows and mid <= max(x[5] for x in rows[-1]) - 0.25 * (w[5] - w[3]):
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
    words = memo.get(key("table", crop.shape, crop.tobytes(), langs), lambda: _tesseract_block(crop, langs))
    return [(t, c, a + x0 - 20, b + y0 - 20, d + x0 - 20, e + y0 - 20) for t, c, a, b, d, e in words if t.strip("|_-—=.'")]


def _tesseract_block(crop: np.ndarray, langs: str) -> list:
    with tempfile.TemporaryDirectory() as tmp:
        probe = Path(tmp) / "table.png"
        cv2.imwrite(str(probe), crop)
        try:
            _tess(probe, Path(tmp) / "read", langs, 300, psm=6)
            return [list(w) for w in parse_hocr(Path(tmp) / "read.hocr").words]
        except Exception:  # noqa: BLE001
            swallowed("science.tables")
            return []


def _better(hocr, box: tuple, words: list[tuple]) -> list[tuple]:
    """The reading of this area that found more: the first one of the page, or the second one of the area alone."""
    old = [w for w in hocr.words if inside(box, (w[2] + w[4]) / 2, (w[3] + w[5]) / 2)]
    return old if sum(1 for w in words if w[1] >= SURE) <= sum(1 for w in old if w[1] >= SURE) else words


def _take_over(hocr, box: tuple, words: list[tuple]):
    """The words of a table replace those of the page's text in its area."""
    keep_words, keep_lines, k = [], [], 0
    for line in hocr.lines:
        items = hocr.words[k: k + len(line["words"])]
        k += len(line["words"])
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
        cells = grid(words, box, vertical)
        if cells:                              # only a table changes the page's text: what was not one keeps its first reading
            _take_over(hocr, box, words)
            out.append(Block("table", page, box, rows=cells, text=" ".join(c for r in cells for c in r if c)))
    return out
