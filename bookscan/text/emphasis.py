"""Italic and bold words, read from the shape of the print (Tesseract's LSTM engine does not tell).

Italic: the letters lean. For every word the shear that makes the vertical strokes line up best is searched; the slant of the
roman text of the same page is taken away, so a page that was scanned a little skewed does not turn into italics.
Bold: the strokes are thicker. The thickness (twice the area over the length of the outline) of a word is compared with that of
the words of the same size on the same page, never with a figure that holds for all books.
A verdict needs company: a single short word that leans on its own is not enough, a run of words in a line is (see `_runs`)."""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

SHEARS = np.arange(-0.12, 0.481, 0.04)
MIN_LETTERS = 3                      # shorter words lean too little to be measured
MIN_H = 14                           # pixels of the word box (flat page): below, the shapes are too coarse
LEAN = 0.13                          # shear above the roman text of the page that counts as leaning
SHORT = 5                           # words with fewer letters are only marked in company
HEAVY = 1.28                         # stroke thickness against the words of the same size that counts as bold


def _ink(crop: np.ndarray) -> np.ndarray:
    _, b = cv2.threshold(crop, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    return b


def lean_of(ink: np.ndarray) -> float | None:
    """The shear (horizontal shift per row, upward leaning positive) that makes the vertical strokes most upright."""
    h, w = ink.shape
    if int(ink.sum() / 255) < 60 or h < MIN_H:
        return None
    best, score = 0.0, -1.0
    f = (ink > 0).astype(np.float32)
    for s in SHEARS:
        m = np.float32([[1, s, -s * h / 2], [0, 1, 0]])
        col = cv2.warpAffine(f, m, (w + int(abs(s) * h) + 2, h), flags=cv2.INTER_NEAREST).sum(axis=0)
        sc = float((col * col).sum())
        if sc > score:
            best, score = float(s), sc
    return best


def thickness_of(ink: np.ndarray) -> float | None:
    """Stroke thickness in pixels: twice the area over the length of the outline."""
    area = float((ink > 0).sum())
    cs, _ = cv2.findContours(ink, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    per = sum(cv2.arcLength(c, True) for c in cs)
    if area < 60 or per < 10:
        return None
    return 2 * area / per


def _letters(t: str) -> int:
    return sum(ch.isalpha() for ch in t)


def measure(gray: np.ndarray, hocr) -> list[tuple]:
    """Per word: (lean, thickness, size of the type) or None. Boxes are mapped from the OCR picture to `gray`."""
    _, _, W, H = hocr.page
    sx, sy = gray.shape[1] / max(1, W), gray.shape[0] / max(1, H)
    out = []
    size = {}                                            # the height of the line a word stands in: the size of the type, whatever letters the word has
    for ln in hocr.lines:
        for j in range(len(ln["words"])):
            size[ln.get("at", 0) + j] = (ln["bbox"][3] - ln["bbox"][1]) * sy
    for k, (txt, conf, x0, y0, x1, y1) in enumerate(hocr.words):
        ang = hocr.angles[k] if k < len(hocr.angles) else 0
        if ang or _letters(txt) < MIN_LETTERS or conf < 40:
            out.append(None)
            continue
        a, b, c, d = int(x0 * sx), int(y0 * sy), int(x1 * sx) + 1, int(y1 * sy) + 1
        crop = gray[max(0, b):d, max(0, a):c]
        if crop.shape[0] < MIN_H or crop.shape[1] < 8:
            out.append(None)
            continue
        ink = _ink(crop)
        out.append((lean_of(ink), thickness_of(ink), size.get(k) or crop.shape[0]))
    return out


def verdicts(hocr, m: list) -> dict[int, str]:
    """index of word -> "i", "b" or "bi", from the measurements of one page."""
    leans = [x[0] for x in m if x and x[0] is not None]
    if len(leans) < 25:                                             # too little text on the page to know what is roman
        return {}
    base = float(np.median(leans))
    marks: dict[int, str] = {}
    hs = np.array([x[2] if x and x[1] is not None else 0 for x in m], dtype=float)
    ts = np.array([x[1] if x and x[1] is not None else np.nan for x in m], dtype=float)
    for k, x in enumerate(m):
        if not x:
            continue
        s = ""
        if x[0] is not None and x[0] - base >= LEAN:
            s += "i"
        if x[1] is not None and hs[k]:
            same = ts[(np.abs(hs - hs[k]) <= 0.15 * hs[k]) & ~np.isnan(ts)]
            if len(same) >= 25 and x[1] / float(np.median(same)) >= HEAVY:
                s = "b" + s
        if s:
            marks[k] = s
    # short words (a number, "in", "of") cannot be measured: between two words of the same kind they take that kind
    runs = [(ln.get("at", 0), min(ln.get("at", 0) + len(ln["words"]), len(m))) for ln in hocr.lines]      # (a line may name words that the page does not have)
    for a, b in runs:
        for k in range(a + 1, b - 1):
            if k not in marks and m[k] is None and marks.get(k - 1) and marks.get(k - 1) == marks.get(k + 1):
                marks[k] = marks[k - 1]
    # a short word (a few letters carry little of the shape) is only taken when a word beside it is of the same kind
    for a, b in runs:
        for k in range(a, b):
            if k in marks and _letters(hocr.words[k][0]) < SHORT and not any(marks.get(j) == marks[k] for j in (k - 1, k + 1) if a <= j < b):
                del marks[k]
    return marks


VERSION = "v2"
I_OPEN, I_CLOSE, B_OPEN, B_CLOSE = "\u0001", "\u0002", "\u0003", "\u0004"        # the marks inside a paragraph until it is written out


def load(root: Path, key: str, hocr_file: Path, flat: Path, hocr) -> dict:
    """box of a word -> "i" / "b" / "bi" for one page; worked out once and kept in cache/emphasis (stamped by the two files it comes from)."""
    try:
        stamp = f"{VERSION}:{hocr_file.stat().st_size}:{int(hocr_file.stat().st_mtime)}:{flat.stat().st_size}:{int(flat.stat().st_mtime)}"
    except OSError:
        return {}
    cache = Path(root) / "cache" / "emphasis" / f"{key}.json"
    try:
        d = json.loads(cache.read_text(encoding="utf-8"))
        if d.get("stamp") == stamp:
            return {tuple(b["box"]): b["m"] for b in d["words"]}
    except (OSError, ValueError, KeyError):
        pass
    gray = cv2.imread(str(flat), cv2.IMREAD_GRAYSCALE)
    if gray is None:
        return {}
    marks = verdicts(hocr, measure(gray, hocr))
    out = {tuple(hocr.words[k][2:6]): m for k, m in marks.items()}
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"stamp": stamp, "words": [{"box": list(b), "m": m} for b, m in out.items()]}), encoding="utf-8")
    except OSError:
        pass
    return out


def marked(words: list[str], boxes: list, marks: dict) -> str:
    """The words of a line with the marks of the runs of italic and bold words around them."""
    out, cur = [], ""
    for w, box in zip(words, boxes):
        m = marks.get(tuple(box), "") if box else ""
        if m != cur:
            out.append((I_CLOSE if "i" in cur else "") + (B_CLOSE if "b" in cur else "") + (B_OPEN if "b" in m else "") + (I_OPEN if "i" in m else ""))
            cur = m
        out.append(w + " ")
    out.append((I_CLOSE if "i" in cur else "") + (B_CLOSE if "b" in cur else ""))
    return "".join(out).replace(" " + I_CLOSE, I_CLOSE + " ").replace(" " + B_CLOSE, B_CLOSE + " ").strip()


def to_markdown(s: str) -> str:
    """Runs that were cut at a line or a hyphen are joined, then the marks become * and **."""
    s = s.replace(I_CLOSE + " " + I_OPEN, " ").replace(B_CLOSE + " " + B_OPEN, " ")
    s = s.replace(I_CLOSE + I_OPEN, "").replace(B_CLOSE + B_OPEN, "")
    return s.replace(I_OPEN, "*").replace(I_CLOSE, "*").replace(B_OPEN, "**").replace(B_CLOSE, "**")


def plain(s: str) -> str:
    return s.replace(I_OPEN, "").replace(I_CLOSE, "").replace(B_OPEN, "").replace(B_CLOSE, "")
