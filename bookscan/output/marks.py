"""Harvest the reader's own colour marks: highlighter strokes and coloured underlines become quotes with page numbers.

Only colour is looked for, on the flat page pictures: what stands out clearly from the paper's own tint, is a long
horizontal shape and not part of a colour picture. Pencil and black ink are not found. Each found place is read on its
own with Tesseract, so no positions have to be carried between the page picture and the text layer.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import cv2
import numpy as np

from ..core.system import tool

CHROMA = 28            # distance from the paper's tint in Lab a/b that counts as colour (yellowed paper stays below)
PICTURE_SHARE = 0.12   # more colour than this on a page is a colour plate, not marks
HUES = (("red", 0, 10), ("orange", 10, 22), ("yellow", 22, 38), ("green", 38, 90), ("blue", 90, 135), ("pink", 135, 181))


def find(page: np.ndarray) -> list[tuple[str, tuple[int, int, int, int], bool]]:
    """(colour, (x, y, w, h), is_underline) of every mark on the page, top to bottom."""
    H, W = page.shape[:2]
    lab = cv2.cvtColor(page, cv2.COLOR_BGR2LAB).astype(np.float32)
    paper = np.median(lab[::8, ::8, 1:].reshape(-1, 2), axis=0)
    mask = (np.hypot(lab[..., 1] - paper[0], lab[..., 2] - paper[1]) > CHROMA).astype(np.uint8) * 255
    if (mask > 0).mean() > PICTURE_SHARE:
        return []
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (max(3, W // 60), 3)))
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    hue = cv2.cvtColor(page, cv2.COLOR_BGR2HSV)[..., 0]
    grey = cv2.cvtColor(page, cv2.COLOR_BGR2GRAY)
    light = np.percentile(grey[::8, ::8], 75)
    paper = (grey > light - 45) & (mask == 0)
    ink = grey < light - 90
    found = []
    for x, y, w, h, area in stats[1:n]:
        if w < 0.05 * W or w < 3 * h or h > 0.05 * H or area < 0.25 * w * h:
            continue
        underline = bool(h < 0.008 * H)
        if not _on_a_text_page(paper, ink, (x, y, w, h), underline):
            continue
        inside = mask[y:y + h, x:x + w] > 0
        if np.median(page[y:y + h, x:x + w].max(axis=2)[inside]) < 110:
            continue                                        # nearly black with a tint: the mat, a ruler, a clamp
        value = float(np.median(hue[y:y + h, x:x + w][inside]))
        name = next((nm for nm, lo, hi in HUES if lo <= value < hi), "red")
        found.append((name, (int(x), int(y), int(w), int(h)), underline))
    return sorted(found, key=lambda m: (m[1][1], m[1][0]))


def _on_a_text_page(paper: np.ndarray, ink: np.ndarray, box: tuple, underline: bool) -> bool:
    """A mark stands in a text: inside the margins, with paper around it and print in it (or just above an underline).
    This keeps out maps, paintings, a fingertip at the edge and dark bars."""
    H, W = paper.shape
    x, y, w, h = box
    if x < 0.04 * W or x + w > 0.96 * W or y < 0.04 * H or y + h > 0.96 * H:
        return False
    line = int(0.025 * H)
    words = ink[y - line:y, x:x + w] if underline else ink[y:y + h, x:x + w]
    if not 0.03 < words.mean() < 0.4:
        return False
    y0, y1, x0, x1 = max(0, y - 4 * line), min(H, y + h + 4 * line), max(0, x - line), min(W, x + w + line)
    return float(paper[y0:y1, x0:x1].mean()) > 0.6


def read(page: np.ndarray, box: tuple[int, int, int, int], underline: bool, langs: str) -> str:
    """The words of one mark. An underline is read from the line above it."""
    H, W = page.shape[:2]
    x, y, w, h = box
    top, bottom = (y - int(0.028 * H), y) if underline else (y - int(0.004 * H), y + h + int(0.004 * H))
    crop = page[max(0, top):min(H, bottom), max(0, x - W // 60):min(W, x + w + W // 60)]
    if crop.size == 0:
        return ""
    grey = crop.max(axis=2)                                # the brightest channel: the marker's colour fades, the print stays
    grey = cv2.copyMakeBorder(grey, 16, 16, 16, 16, cv2.BORDER_CONSTANT, value=255)
    ok, png = cv2.imencode(".png", grey)
    r = subprocess.run([tool("tesseract"), "stdin", "stdout", "-l", langs, "--psm", "6"], input=png.tobytes(), capture_output=True, timeout=120)
    return " ".join(r.stdout.decode("utf-8", "replace").split())


def harvest(pictures: list[tuple[str, Path]], langs: str) -> list[dict]:
    """Quotes of all pages, given as (printed page number, flat page picture). Lines of one marked passage are joined."""
    out: list[dict] = []
    for label, path in pictures:
        page = cv2.imread(str(path))
        if page is None:
            continue
        last = None
        for colour, box, underline in find(page):
            text = read(page, box, underline, langs)
            if not text:
                continue
            gap = box[1] - (last[1] + last[3]) if last else None
            if last and out[-1]["colour"] == colour and out[-1]["page"] == label and gap < 0.03 * page.shape[0]:
                q = out[-1]["text"]
                out[-1]["text"] = q[:-1] + text if q.endswith("-") and text[:1].islower() else f"{q} {text}"
            else:
                out.append({"page": label, "colour": colour, "text": text})
            last = box
    return out


def anki(title: str, quotes: list[dict]) -> str:
    """One card per passage (Anki import, tab separated): the passage in front, book and page behind."""
    return "".join(f"{q['text']}\t{title}, p. {q['page']}\n".replace("<", "&lt;") for q in quotes)


def markdown(title: str, quotes: list[dict]) -> str:
    lines = [f"# Marked passages - {title}", "", "Read from the colour marks by text recognition: check a quote against the page before using it.", ""]
    for q in quotes:
        lines += [f"> {q['text']}", ">", f"> p. {q['page']} ({q['colour']})", ""]
    if not quotes:
        lines.append("No colour marks were found.")
    return "\n".join(lines) + "\n"
