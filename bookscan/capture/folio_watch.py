"""Pages skipped while turning are noticed at once: the page numbers are read straight from the camera picture of the open
book. Only a pair that fits a double page (left even, right the next one) is believed, so a misread stays silent."""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np

from ..core.system import tool
from .presence import paper_mask

WIDTH = 2200              # the picture is read at this width
BAND = 0.17               # head and foot strip of the book, as shares of its height
MAX_JUMP = 60             # more pages at once: another part of the book, or a misread


def _digits(strip: np.ndarray) -> list[tuple[int, float]]:
    """(number, x of its centre as a share of the strip) for every number standing by itself."""
    with tempfile.TemporaryDirectory() as tmp:
        probe = Path(tmp) / "strip.png"
        cv2.imwrite(str(probe), strip)
        try:
            r = subprocess.run([tool("tesseract"), str(probe), "stdout", "--psm", "11", "-l", "eng", "tsv"], capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.SubprocessError):
            return []
    out = []
    for line in r.stdout.splitlines()[1:]:
        cells = line.split("\t")
        if len(cells) < 12:
            continue
        word = cells[11].strip("|[]().,:;·-—– ")
        if word.isdigit() and len(word) <= 4 and float(cells[10]) >= 60:
            out.append((int(word), (int(cells[6]) + int(cells[8]) / 2) / strip.shape[1]))
    return out


def read_pair(img: np.ndarray) -> int | None:
    """The number of the left page of the open double page in this camera picture, or None."""
    small = cv2.resize(img, (WIDTH, int(img.shape[0] * WIDTH / img.shape[1])), interpolation=cv2.INTER_AREA)
    mask = paper_mask(small)
    ys, xs = np.nonzero(mask)
    if len(xs) < 0.05 * mask.size:
        return None
    x0, x1, y0, y1 = int(np.percentile(xs, 1)), int(np.percentile(xs, 99)), int(np.percentile(ys, 1)), int(np.percentile(ys, 99))
    book = cv2.cvtColor(small[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
    h = book.shape[0]
    for strip in (book[: int(BAND * h)], book[h - int(BAND * h):]):
        found = _digits(strip)
        left = {n for n, x in found if x < 0.45 and n % 2 == 0}
        right = {n for n, x in found if x > 0.55 and n % 2 == 1}
        pairs = [n for n in left if n + 1 in right]
        if len(pairs) == 1:
            return pairs[0]
        # one side alone: only a number at the very outer corner is a page number
        lone = [n for n, x in found if (x < 0.15 and n % 2 == 0) or (x > 0.85 and n % 2 == 1)]
        if len(lone) == 1:
            return lone[0] - (lone[0] % 2)
    return None


class FolioWatch:
    """Follows the numbers from capture to capture. seen() returns the page numbers that were skipped, if any."""

    def __init__(self):
        self.last: int | None = None
        self.unread = 0                  # captures since the last one with a number
        self.odd: int | None = None      # a number far off: believed only when the next one agrees

    def seen(self, number: int | None) -> list[int]:
        if number is None:
            self.unread += 1
            return []
        if self.last is None:
            self.last, self.unread = number, 0
            return []
        expected = self.last + 2 * (self.unread + 1)
        jump = number - expected
        if jump < -MAX_JUMP or jump > MAX_JUMP:          # a misread (or far away): counts as not read, unless it repeats
            if self.odd is not None and 0 <= number - self.odd <= 4:
                self.last, self.odd, self.unread = number, None, 0
            else:
                self.odd, self.unread = number, self.unread + 1
            return []
        self.odd = None
        skipped = list(range(expected, number)) if 2 <= jump <= MAX_JUMP else []
        self.last = number                               # paging back is fine and moves the mark back
        self.unread = 0
        return skipped
