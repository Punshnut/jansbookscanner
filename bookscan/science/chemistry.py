"""Chemical formulas: the text recognition mixes up 0 and O, 1, l and I, and reads small low digits badly. Known compounds
are set right, so that a search finds them. Only tokens that match a known formula except for these mix-ups are touched."""
from __future__ import annotations

import json
import re
from pathlib import Path

KNOWN = json.loads((Path(__file__).parent / "compounds.json").read_text(encoding="utf-8"))
ALIKE = str.maketrans({"0": "O", "o": "O", "1": "l", "I": "l", "|": "l", "₀": "O", "₁": "l", "₂": "2", "₃": "3", "₄": "4", "₅": "5", "₆": "6", "₇": "7"})
BY_SHAPE = {k.translate(ALIKE): k for k in KNOWN}
EDGES = re.compile(r"^([(\[\"„»«']*)(.*?)([)\]\"“«».,;:!?'+\-−]*)$")


def fix(token: str) -> str:
    head, core, tail = EDGES.match(token).groups()
    if core.count("(") > core.count(")") and tail.startswith(")"):           # Ca(OH)2 keeps its own brackets
        core, tail = core + ")", tail[1:]
    if len(core) < 2 or not any(c.isdigit() or c in "₀₁₂₃₄₅₆₇" for c in core) and core not in ("HCl", "NaC1", "NaCl"):
        return token
    known = BY_SHAPE.get(core.translate(ALIKE))
    return head + known + tail if known else token


def apply(hocr) -> int:
    """Sets the known compounds right in the words of a page; returns how many were changed."""
    changed, run = 0, 0
    for line in hocr.lines:
        start = line.get("at", run)
        run = start + len(line["words"])
        for i in range(len(line["words"])):
            k = start + i                       # words outside any line shift a running count; the line knows where it starts
            if k >= len(hocr.words):
                break
            word = hocr.words[k]
            new = fix(word[0])
            if new != word[0]:
                hocr.words[k] = (new, *word[1:])
                line["words"][i] = new
                changed += 1
    return changed
