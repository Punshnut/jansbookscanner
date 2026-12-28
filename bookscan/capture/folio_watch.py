"""Pages skipped while turning are noticed at once: the page numbers are read straight from the camera picture of the open
book. Only a pair that fits a double page (left even, right the next one) is believed, so a misread stays silent."""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np

from ..core.project import is_extra
from ..core.system import tool
from .presence import paper_mask
from .shrink import shrink

WIDTH = 2200              # the picture is read at this width
BAND = 0.17               # head and foot strip of the book, as shares of its height
MAX_JUMP = 60             # more pages at once: another part of the book, or a misread
SURE_JUMP = 8             # up to four leaves turned at once are believed on the first number, anything further only when the next one agrees
PAPER = 0.6               # a page number stands on paper: the ground around it is at least this bright, measured by the paper of the strip


def _digits(strip: np.ndarray) -> list[tuple[int, float]]:
    """(number, x of its centre as a share of the strip) for every number standing by itself."""
    with tempfile.TemporaryDirectory() as tmp:
        probe = Path(tmp) / "strip.png"
        cv2.imwrite(str(probe), strip)
        try:
            r = subprocess.run([tool("tesseract"), str(probe), "stdout", "--psm", "11", "-l", "eng", "tsv"], capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.SubprocessError):
            return []
    out, white = [], float(np.percentile(strip, 85))
    for line in r.stdout.splitlines()[1:]:
        cells = line.split("\t")
        if len(cells) < 12:
            continue
        word = cells[11].strip("|[]().,:;·-—– ")
        if word.isdigit() and len(word) <= 4 and float(cells[10]) >= 60:
            x, y, w, h = (int(c) for c in cells[6:10])
            ground = strip[max(0, y - h // 2):y + h + h // 2, max(0, x - h // 2):x + w + h // 2]
            if ground.size and float(np.median(ground)) < PAPER * white:      # the ruler of a cutting mat, a dark thing beside the book
                continue
            out.append((int(word), (int(cells[6]) + int(cells[8]) / 2) / strip.shape[1]))
    return out


def candidates(img: np.ndarray) -> list[tuple[int, str]]:
    """What the head and the foot of the open double page offer as number of its left page: [(number, how)], how = "pair" (left and right fit
    together) or "lone" (one number at the very outer corner of one page). Head and foot count alike: which of them carries the page numbers and which the
    numbers of chapters differs from book to book."""
    small = shrink(img, WIDTH)
    mask = paper_mask(small)
    ys, xs = np.nonzero(mask)
    if len(xs) < 0.05 * mask.size:
        return []
    x0, x1, y0, y1 = int(np.percentile(xs, 1)), int(np.percentile(xs, 99)), int(np.percentile(ys, 1)), int(np.percentile(ys, 99))
    book = cv2.cvtColor(small[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
    h, out = book.shape[0], []
    for strip in (book[: int(BAND * h)], book[h - int(BAND * h):]):
        found = _digits(strip)
        left = {n for n, x in found if x < 0.45 and n % 2 == 0}
        right = {n for n, x in found if x > 0.55 and n % 2 == 1}
        out += [(n, "pair") for n in sorted(left) if n + 1 in right]
        out += [(n - n % 2, "lone") for n, x in found if (x < 0.15 and n % 2 == 0) or (x > 0.85 and n % 2 == 1)]
    return out


def choose(found: list[tuple[int, str]], expected: int | None = None) -> int | None:
    """One number out of the candidates. A pair goes before a single number; among several the one next to the number that should come (`expected`); two that
    contradict each other without that are no number at all. A number that lost its first digit (108 for 1108) is completed when that fits."""
    if not found:
        return None
    near = [n for n, _ in found if expected is not None and abs(n - expected) <= SURE_JUMP]
    if near:
        return min(near, key=lambda n: abs(n - expected))
    if expected is not None:
        for n, _ in found:
            for m in sorted(range(expected - SURE_JUMP, expected + SURE_JUMP + 1, 2), key=lambda m: abs(m - expected)):
                if n >= 10 and str(m).endswith(str(n)) and len(str(m)) == len(str(n)) + 1:
                    return m
    for how in ("pair", "lone"):
        rest = {n for n, h in found if h == how}
        if rest:
            return rest.pop() if len(rest) == 1 else None
    return None


def read_pair(img: np.ndarray, expected: int | None = None) -> int | None:
    """The number of the left page of the open double page in this camera picture, or None."""
    return choose(candidates(img), expected)


class FolioWatch:
    """Follows the numbers from capture to capture. seen() returns the page numbers that were skipped, if any."""

    def __init__(self, last: int | None = None, unread: int = 0):
        """`last`: number of the left page the book ended with in an earlier session, `unread`: double pages after it without a number."""
        self.last = last
        self.unread = unread             # captures since the last one with a number
        self.odd: int | None = None      # a number far off: believed only when the next one agrees
        self.known: set[int] = set()     # numbers seen in this session: who turned back for a page does not hear about the ones behind it again
        self.open: set[int] = set()      # skipped and not captured yet

    @property
    def expected(self) -> int | None:
        """The number of the left page that should come now."""
        return None if self.last is None else self.last + 2 * (self.unread + 1)

    def seen(self, number: int | None) -> list[int]:
        if number is None:
            self.unread += 1
            return []
        expected = self.expected
        top = max(self.known, default=0)                        # behind this everything was judged already
        jump = 0 if expected is None else number - expected
        if number not in self.open and abs(jump) > SURE_JUMP:      # a misread or far away (also far back, 728 for 788): counts as not read, unless the next one agrees
            if self.odd is None or not 1 <= number - self.odd <= 4:      # (the same number again is a chapter number, not a page)
                self.odd, self.unread = number, self.unread + 1
                return []
            jump = self.odd - (expected - 2)                    # where the jump really happened: one capture ago
            expected -= 2
            self.known |= {self.odd, self.odd + 1}
        self.odd = None
        self.known |= {number, number + 1}
        skipped = [n for n in range(expected, expected + jump) if n not in self.known and n > top] if expected is not None and 2 <= jump <= MAX_JUMP else []
        self.open = (self.open | set(skipped)) - self.known
        self.last, self.unread = number, 0                      # paging back is fine and moves the mark back
        return skipped


def from_book(pages: list) -> FolioWatch:
    """The watch for a book that is scanned on: it goes on from the last page number of the earlier sessions, so leaves skipped between two
    sessions are noticed as well. Only a number that was read surely (or set by hand) near the end counts."""
    order: list[int] = []                                       # captures from the end of the book backwards
    for pg in reversed(pages):
        if is_extra(pg):
            continue
        if pg.capture_id not in order:
            order.append(pg.capture_id)
        if len(order) > 5:
            break
        by_hand = (pg.overrides or {}).get("label")
        label = str(by_hand or pg.label or "")
        if label.isdigit() and (by_hand or (pg.label_conf or 0) >= 0.9):
            return FolioWatch(int(label) - int(label) % 2, len(order) - 1)
    return FolioWatch()
