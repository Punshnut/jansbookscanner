"""Displayed formulas: found by how they stand and what they are made of, pictured, and turned into LaTeX if an engine for
that is set up. The text recognition itself cannot read formulas; without an engine the picture stands in the full text.

Engines, in this order (all optional, none is part of the program):
  JBS_FORMULA_CMD   a command of your own; it gets the picture file as last argument and prints LaTeX
  JBS_FORMULA_URL   an HTTP service; the PNG is sent as POST body, the answer is LaTeX or JSON {"latex": "..."}
  rapid_latex_ocr   the Python package, if it is installed (runs on the processor, on your computer)
The first two come from the environment only, never from a project or the web page: they run commands and send pictures."""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import tempfile
import urllib.request
from pathlib import Path

import cv2
import numpy as np

from ..core.log import swallowed
from ..core.memo import Memo, key
from .blocks import Block

SIGNS = re.compile(r"[=≤≥≠≈≡→⇒↔∑∫∏√∂∇∞∈∉⊂⊆∪∩±×÷·∘⊕⊗<>+^]|\bmod\b|[\u0370-\u03ff]")
TAG = re.compile(r"\(\s?\d{1,3}(?:[.\-]\d{1,3}){0,2}[a-z]?\s?\)$")
STOP = {"ist", "es", "die", "der", "das", "und", "oder", "wenn", "falls", "mit", "dass", "wird", "man", "the", "is", "if", "and", "or", "of", "to", "we",
        "are", "be", "may", "can", "do", "in", "für", "von", "bei", "ein", "eine", "d.h.", "z.b.", "also"}
WORD = re.compile(r"^[^\W\d_]{4,}[.,;:]?$")


def looks_like_formula(line: dict, left: float, right: float, height: float) -> bool:
    """A line of its own, set in from the margin, with mathematical signs and hardly any ordinary words."""
    x0, y0, x1, y1 = line["bbox"]
    text = " ".join(line["words"]).strip()
    tag = TAG.search(text)
    body = text[: tag.start()] if tag else text
    signs = len(SIGNS.findall(body))
    words = sum(1 for w in body.split() if WORD.match(w))
    letters = sum(c.isalnum() or c.isspace() for c in body)
    strong = re.search(r"[=≤≥≈≡→⇒↔∑∫∏√∂∇∈]|\bmod\b", body)
    plain = sum(1 for w in body.lower().split() if w.strip(".,;:()") in STOP)
    if not strong or words > 1 or plain >= 2 or len(body) < 5 or letters < 0.55 * len(body):      # two small words of a sentence: running text
        return False
    set_in = x0 - left > 1.5 * height and (right - x1 > 1.5 * height or bool(tag))
    return set_in and (signs >= 2 or bool(tag) or "=" in body)


def candidates(page: str, hocr) -> list[Block]:
    lines = [line for line in hocr.lines if line["words"]]
    if len(lines) < 3:
        return []
    H = hocr.page[3]
    heights = sorted(line["bbox"][3] - line["bbox"][1] for line in lines)
    height = heights[len(heights) // 2]
    left = sorted(line["bbox"][0] for line in lines)[len(lines) // 5]
    right = sorted(line["bbox"][2] for line in lines)[int(len(lines) * 0.8)]
    hits = [line for line in sorted(lines, key=lambda x: x["bbox"][1])
            if 0.085 * H < line["bbox"][3] and line["bbox"][1] < 0.915 * H and looks_like_formula(line, left, right, height)]
    groups: list[list] = []
    for line in hits:
        if groups and line["bbox"][1] - groups[-1][-1]["bbox"][3] < 1.2 * height:
            groups[-1].append(line)
        else:
            groups.append([line])
    out = []
    for g in groups:
        box = (min(x["bbox"][0] for x in g), min(x["bbox"][1] for x in g), max(x["bbox"][2] for x in g), max(x["bbox"][3] for x in g))
        text = " ".join(" ".join(x["words"]) for x in g)
        tag = TAG.search(text)
        out.append(Block("formula", page, box, text=text[: tag.start()].strip() if tag else text, tag=tag.group(0) if tag else ""))
    return out


def engine() -> tuple[str, object] | None:
    """(name, function: picture file -> LaTeX) of the first engine that is set up."""
    cmd = os.environ.get("JBS_FORMULA_CMD")
    if cmd:
        def run(path: Path) -> str:
            return subprocess.run([*shlex.split(cmd), str(path)], capture_output=True, text=True, timeout=120, check=True).stdout
        return "command", run
    url = os.environ.get("JBS_FORMULA_URL")
    if url and url.startswith(("http://", "https://")):
        def post(path: Path) -> str:
            req = urllib.request.Request(url, data=path.read_bytes(), headers={"Content-Type": "image/png", "User-Agent": "jansbookscanner"})
            with urllib.request.urlopen(req, timeout=120) as r:        # noqa: S310 (the scheme is checked above)
                body = r.read(20000).decode("utf-8", errors="replace")
            try:
                return str(json.loads(body)["latex"])
            except (ValueError, KeyError, TypeError):
                return body
        return "url", post
    try:
        from rapid_latex_ocr import LaTeXOCR
    except ImportError:
        return None
    model = LaTeXOCR()
    return "rapid_latex_ocr", lambda path: model(path.read_bytes())[0]


def picture(gray: np.ndarray, box: tuple) -> np.ndarray:
    x0, y0, x1, y1 = (int(v) for v in box)
    pad = max(8, (y1 - y0) // 6)
    return gray[max(0, y0 - pad): y1 + pad, max(0, x0 - pad): x1 + pad]


def read(block: Block, gray: np.ndarray, how, memo: Memo | None = None) -> str:
    """LaTeX of one formula, "" if the engine fails or answers nonsense. The same picture is asked only once per engine."""
    crop = picture(gray, block.box)
    return (memo or Memo(None)).get(key("formula", how[0], crop.shape, crop.tobytes()), lambda: _ask(crop, how))


def _ask(crop: np.ndarray, how) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "formula.png"
        cv2.imwrite(str(path), crop)
        try:
            latex = str(how[1](path)).strip().strip("$").strip()
        except Exception:  # noqa: BLE001
            swallowed("science.formulas")
            return ""
    return latex if 0 < len(latex) <= 2000 and "\n\n" not in latex else ""
