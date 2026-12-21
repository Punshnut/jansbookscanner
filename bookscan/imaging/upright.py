"""Turns a capture the right way up before anything else is done with it (a book or sheet laid upside down or sideways).

Tesseract's orientation detection on a reduced picture, and only acted on where it is sure: turning a good page by
mistake would be far worse than leaving a turned one, which the check still reports."""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np

from ..core.system import tool
from ..text import orient

SURE = 7.0               # Tesseract's orientation confidence; upright captures are reported as upright at any confidence
LONG_SIDE = 2200
TURNS = {180: cv2.ROTATE_180, 90: cv2.ROTATE_90_CLOCKWISE, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}


def _read_words(gray: np.ndarray, psm: str = "3") -> int:
    """How many words of three letters and more are read with confidence."""
    with tempfile.TemporaryDirectory() as tmp:
        probe = Path(tmp) / "words.png"
        cv2.imwrite(str(probe), gray)
        try:
            r = subprocess.run([tool("tesseract"), str(probe), "stdout", "--psm", psm, "tsv"], capture_output=True, text=True, timeout=45)
        except (OSError, subprocess.SubprocessError):
            return 0
    rows = (line.split("\t") for line in r.stdout.splitlines()[1:])
    return sum(1 for c in rows if len(c) >= 12 and len(c[11]) >= 3 and c[11].isalpha() and float(c[10]) >= 75)


def turn_of(img: np.ndarray, sideways: bool) -> int:
    """0, 90, 180 or 270: how far the picture has to be turned clockwise. sideways: whether quarter turns may apply
    (an open double page is always lying across the picture)."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    f = LONG_SIDE / max(gray.shape)
    if f < 1:
        gray = cv2.resize(gray, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    with tempfile.TemporaryDirectory() as tmp:
        probe = Path(tmp) / "probe.png"
        cv2.imwrite(str(probe), gray)
        found = orient.detect(probe, 150)
    if not found or found["conf"] < SURE or found["rotate"] not in TURNS or (found["rotate"] != 180 and not sideways):
        return 0
    # pages of digits, formulas or tables can look upside down to the detector: the turned picture has to read better
    turned = cv2.rotate(gray, TURNS[found["rotate"]])
    if _read_words(turned, "6") <= 1.3 * _read_words(gray, "6") + 10:      # one block: no turning on its own account
        return 0
    return found["rotate"]


def upright(img: np.ndarray, sideways: bool) -> np.ndarray:
    turn = turn_of(img, sideways)
    return cv2.rotate(img, TURNS[turn]) if turn else img
