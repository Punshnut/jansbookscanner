"""Formulas corrected by hand: <project>/formula_edits.json. Like the tables (table_edits.py): a formula is found again at every export, so the
LaTeX that was typed is kept with the page and the place of the formula (as shares of the page) and put on the formula that stands there."""
from __future__ import annotations

import json
import os
from pathlib import Path

from .table_edits import overlap

FILE = "formula_edits.json"
MAX_LATEX = 2000


def load(root: Path) -> list[dict]:
    try:
        data = json.loads((Path(root) / FILE).read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def save(root: Path, page: str, share, latex: str) -> str:
    """Keeps `latex` for the formula on `page` at `share`; an earlier correction of the same formula is replaced, an empty text forgets it."""
    latex = str(latex or "").strip()[:MAX_LATEX]
    box = [float(v) for v in share]
    if len(box) != 4 or not all(0 <= v <= 1 for v in box) or box[2] <= box[0] or box[3] <= box[1]:
        raise ValueError("share: four numbers x0, y0, x1, y1 between 0 and 1")
    kept = [e for e in load(root) if not (e["page"] == page and overlap(e["share"], box) > 0.5)]
    if latex:
        kept.append({"page": page, "share": box, "latex": latex})
    f = Path(root) / FILE
    if not kept:
        f.unlink(missing_ok=True)
        return latex
    tmp = Path(root) / (FILE + ".tmp")
    tmp.write_text(json.dumps(kept, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, f)
    return latex


def for_formula(edits: list[dict], page: str, share) -> str | None:
    best = max((e for e in edits if e["page"] == page), key=lambda e: overlap(e["share"], share), default=None)
    return best["latex"] if best and overlap(best["share"], share) > 0.5 else None
