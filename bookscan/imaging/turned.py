"""A page whose content is printed sideways (a wide table, a chart, a plate): found on the straightened page and turned,
so that the finished book shows it upright, the text recognition reads it and the PDF page is landscape."""
from __future__ import annotations

import cv2
import numpy as np

from .upright import TURNS, _read_words

LEAN = 1.25          # how much more line-like the columns must be than the rows before reading the page turned is worth it
LONG_SIDE = 1800


def _lineness(ink: np.ndarray) -> tuple[float, float]:
    """How strongly the ink is gathered in rows and in columns: between lines of print there is nothing, across them the
    ink is spread evenly. The strokes of the letters themselves are smoothed away."""
    out = []
    for axis in (1, 0):
        profile = ink.sum(axis=axis, dtype=np.float32) / ink.shape[axis]
        profile = np.convolve(profile, np.ones(7, np.float32) / 7, mode="valid")
        out.append(float(profile.std() / max(profile.mean(), 1e-3)))
    return out[0], out[1]


def lying(gray: np.ndarray) -> bool:
    """The cheap first look: do the lines of print run down the page instead of across it?"""
    f = 900 / max(gray.shape)
    small = cv2.resize(gray, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else gray
    ink = cv2.adaptiveThreshold(small, 1, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 15)
    for size in ((max(9, small.shape[1] // 12), 1), (1, max(9, small.shape[0] // 12))):      # rules of tables say nothing here
        ink[cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, size)) > 0] = 0
    h, w = ink.shape
    ink = ink[h // 20: h - h // 20, w // 20: w - w // 20]
    if ink.mean() < 0.005:
        return False
    rows, cols = _lineness(ink)
    return cols > LEAN * rows


def turn_of_page(img: np.ndarray) -> int:
    """0, 90 or 270: how far the straightened page has to be turned clockwise so that its content reads upright. Only where
    the turned page clearly reads better; a page turned by mistake would be far worse than one left lying."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    if not lying(gray):
        return 0
    f = LONG_SIDE / max(gray.shape)
    if f < 1:
        gray = cv2.resize(gray, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    as_is = _read_words(gray, "6")                  # read as one block: no turning on the recogniser's own account
    reads = {turn: _read_words(cv2.rotate(gray, TURNS[turn]), "6") for turn in (90, 270)}
    best = max(reads, key=reads.get)
    return best if reads[best] >= max(12, 2 * as_is + 8) else 0
