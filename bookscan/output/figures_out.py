"""The pictures of a book as files of their own, with their captions: <book>/pdf/<name>_figures/ and <name>_figures.md.

A picture is taken from the finished page (where the text layer's coordinates fit), the caption from the text lines
directly below or above it that starts like one ("Abb. 3", "Fig. 2", "Plate IV"); without that, none is guessed."""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import cv2
import numpy as np

from ..imaging.figures import figure_mask

MIN_SHARE = 0.03          # of the page: smaller dark patches are stamps, signs and initials
CAPTION = re.compile(r"^(abb|abbildung|fig|figure|bild|tafel|plate|karte|map)\b\.?", re.I)


def boxes_of(img: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Pictures on a page image, top to bottom, as (x0, y0, x1, y1)."""
    small = cv2.resize(img, (1000, int(img.shape[0] * 1000 / img.shape[1])), interpolation=cv2.INTER_AREA)
    mask = (figure_mask(small) > 0).astype(np.uint8)
    n, _, st, _ = cv2.connectedComponentsWithStats(mask, 8)
    k = img.shape[1] / small.shape[1]
    found = [(int(x * k), int(y * k), int((x + w) * k), int((y + h) * k)) for x, y, w, h, _a in st[1:n]
             if w * h >= MIN_SHARE * small.shape[0] * small.shape[1]]
    return sorted(found, key=lambda b: (b[1], b[0]))


SLIVER = 0.07             # a picture touching the page edge and narrower than this share of the page is a rest of the neighbouring picture


def sliver(box: tuple, size: tuple) -> bool:
    """True if the box is a thin strip at a page edge: the rim of a picture that goes on over the fold or the next page. box: (x0, y0, x1, y1);
    size: (width, height) of the page picture. A strip along the top or bottom edge counts the same way."""
    (x0, y0, x1, y1), (W, H) = box, size
    edge = 0.015
    wide, high = (x1 - x0) / W, (y1 - y0) / H
    at_side = x0 <= edge * W or x1 >= (1 - edge) * W
    at_top = y0 <= edge * H or y1 >= (1 - edge) * H
    return (at_side and wide < SLIVER and high > wide) or (at_top and high < SLIVER and wide > high)


OWN_NUMBER = re.compile(r"^(abb|abbildung|fig|figure|bild|tafel|plate|karte|map|tab|tabelle|table)\b\.?\s*(\d+(?:\.\d+)*[a-z]?|[IVXL]+)\b", re.I)
SMALLER = 0.9             # a caption without "Abb." is set smaller than the running text
MAX_CAPTION_LINES = 4


def drawings_of(img: np.ndarray, words: list[tuple], known: list[tuple]) -> list[tuple[int, int, int, int]]:
    """Line drawings and diagrams: strokes spread over a large area that are not print. words: boxes of recognised words
    on this picture of the page; known: pictures already found. Returns further boxes."""
    W = 1000
    f = W / img.shape[1]
    gray = cv2.cvtColor(cv2.resize(img, (W, int(img.shape[0] * f)), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    H = gray.shape[0]
    ink = cv2.adaptiveThreshold(gray, 1, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 18)
    for x0, y0, x1, y1 in list(words) + list(known):                          # what is explained already goes
        cv2.rectangle(ink, (int(x0 * f) - 4, int(y0 * f) - 4), (int(x1 * f) + 4, int(y1 * f) + 4), 0, -1)
    mx, my = int(0.06 * W), int(0.05 * H)                                     # page edges and their shadows do not count
    ink[:my], ink[H - my:], ink[:, :mx], ink[:, W - mx:] = 0, 0, 0, 0
    joined = cv2.dilate(ink, np.ones((15, 15), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(joined, 8)
    found = []
    for i in range(1, n):
        x, y, w, h, _a = st[i]
        if w < 0.2 * W or h < 0.1 * H or w * h < 0.04 * W * H:
            continue
        strokes = ink[y: y + h, x: x + w][lab[y: y + h, x: x + w] == i].sum() / float(w * h)
        if 0.008 <= strokes <= 0.5:
            found.append((int(x / f), int(y / f), int((x + w) / f), int((y + h) / f)))
    return sorted(found, key=lambda b: (b[1], b[0]))


def litter(crop: np.ndarray) -> str:
    """"" if the crop can be a picture of the book, else why not: "band" (all the ink lies in a strip at one end: a rest of the underlay
    or its ruler, which the cleaning left) or "skin" (a finger or hand left on the page). Both were taken for pictures."""
    if crop.size == 0:
        return "empty"
    g = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    rows = (g < 120).sum(axis=1).astype(float)
    total = rows.sum()
    quarter = max(1, len(rows) // 4)
    if total > 0 and max(rows[:quarter].sum(), rows[-quarter:].sum()) > 0.9 * total and total / g.size < 0.12:
        return "band"
    if crop.ndim == 3 and min(crop.shape[:2]) >= 40:
        hsv = cv2.cvtColor(cv2.resize(crop, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2HSV)
        skin = (hsv[..., 0] <= 22) & (hsv[..., 1] >= 40) & (hsv[..., 1] <= 190) & (hsv[..., 2] >= 90)
        if skin.mean() > 0.5 and float(hsv[..., 1][skin].std()) < 22:        # mostly one even skin tone: a hand (a painting of people is not)
            return "skin"
    return ""


def saved(root: Path) -> list[dict]:
    """The pictures of the last export (cache/figures.json): number, page key, place on the page as shares, file, caption."""
    try:
        return json.loads((Path(root) / "cache" / "figures.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def boxes_by_page(root: Path) -> dict[str, list]:
    """Where the pictures of the last export stand, per page key (shares of the page). A cover or full-page plate is left out: no part of such
    a page is text to be set against it. Used to keep the labels of a diagram out of the measures of how well the text was read."""
    out: dict[str, list] = {}
    for f in saved(root):
        sh = f.get("share") or []
        if f.get("page") and len(sh) == 4 and (sh[2] - sh[0]) * (sh[3] - sh[1]) < 0.85:
            out.setdefault(f["page"], []).append(sh)
    return out


def own_number(caption: str) -> str:
    """The number the book itself gives the picture ("Abb. 3"), or ""."""
    m = OWN_NUMBER.match(caption)
    return m.group(0) if m else ""


def caption_lines(lines: list[tuple[str, tuple]], box: tuple, height: int) -> list[str]:
    """lines: (text, (x0, y0, x1, y1)) of the page. The lines of the caption that belongs to the picture at `box`.

    A line that names itself ("Abb. 3", "Fig. 2", "Map IV") directly below or above it; without that, small print
    standing directly below and apart from the running text. Ordinary running text is never taken for a caption."""
    x0, y0, x1, y1 = box
    sizes = sorted(d - b for _t, (a, b, c, d) in lines)
    body = sizes[int(len(sizes) * 0.7)] if sizes else 0                       # the size of the running text
    across = [(t, bb) for t, bb in lines if min(bb[2], x1) - max(bb[0], x0) > 0]
    below = sorted((l for l in across if -0.005 * height <= l[1][1] - y1 <= 0.06 * height), key=lambda l: l[1][1])
    above = sorted((l for l in across if -0.005 * height <= y0 - l[1][3] <= 0.06 * height), key=lambda l: -l[1][3])

    def follow(first):
        """The caption goes on in the lines set closely under its first one, in the same size."""
        got = [first]
        for t, bb in sorted(across, key=lambda l: l[1][1]):
            last = got[-1][1]
            tall = last[3] - last[1]
            if bb[1] > last[1] and bb[1] - last[3] < 0.7 * tall and abs((bb[3] - bb[1]) - tall) < 0.2 * tall and len(got) < MAX_CAPTION_LINES:
                got.append((t, bb))
        return got

    for near in (below, above):
        named = next((l for l in near if CAPTION.match(l[0])), None)
        if named:
            return [t for t, _ in follow(named)]
    if below and body and len(lines) > 3:
        first = below[0]
        if first[1][3] - first[1][1] <= SMALLER * body:
            got = follow(first)
            after = [bb for t, bb in across if bb[1] > got[-1][1][1]]
            apart = not after or min(b[1] for b in after) - got[-1][1][3] > 0.6 * body
            if apart:
                return [t for t, _ in got]
    return []


def caption_of(lines: list[tuple[str, tuple]], box: tuple, height: int) -> str:
    return " ".join(caption_lines(lines, box, height))


def write(pdf_dir: Path, name: str, figures: list, labels: dict[str, str], cache: Path | None = None) -> Path | None:
    """figures: text/figures_text.Figure in book order; labels: printed page number by page key. Returns the list file,
    None if there are no pictures."""
    folder = pdf_dir / f"{name}_figures"
    shutil.rmtree(folder, ignore_errors=True)
    rows, index = [], []
    for fig in figures:
        img = cv2.imread(fig.flat)
        if img is None:
            continue
        h, w = img.shape[:2]
        x0, y0, x1, y1 = fig.share
        folder.mkdir(parents=True, exist_ok=True)
        file = folder / (f"{fig.part.lower()}.jpg" if fig.part else f"figure{fig.number:03d}.jpg")
        cv2.imwrite(str(file), img[int(y0 * h): int(y1 * h), int(x0 * w): int(x1 * w)], [cv2.IMWRITE_JPEG_QUALITY, 92])
        what = fig.part if fig.part else f"{fig.number}, page {labels.get(fig.page, '-')}"
        rows.append(f"- {what}: [{file.name}]({folder.name}/{file.name}) {fig.caption}".rstrip())
        index.append({"number": fig.number, "part": fig.part, "page": fig.page, "share": [round(v, 4) for v in fig.share], "file": f"{folder.name}/{file.name}",
                      "caption": fig.caption, "own": fig.own, "size": [int(x1 * w) - int(x0 * w), int(y1 * h) - int(y0 * h)]})
    cache = cache or pdf_dir.parent / "cache"
    if cache.is_dir():                                              # the reader enlarges them on click: where they stand and which file shows them
        (cache / "figures.json").write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
    if not rows:
        return None
    out = pdf_dir / f"{name}_figures.md"
    out.write_text("# Pictures\n\n" + "\n".join(rows) + "\n", encoding="utf-8")
    return out
