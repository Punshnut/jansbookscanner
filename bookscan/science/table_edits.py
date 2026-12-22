"""Tables corrected by hand: <project>/table_edits.json. A table is found again at every export, so the correction is kept with the
page and the place of the table (as shares of the page) and put on the table that stands there."""
from __future__ import annotations

import json
import os
from pathlib import Path

FILE = "table_edits.json"
MAX_ROWS, MAX_COLS, MAX_CELL = 400, 40, 500


def load(root: Path) -> list[dict]:
    try:
        data = json.loads((Path(root) / FILE).read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def overlap(a, b) -> float:
    """Intersection over union of two boxes (x0, y0, x1, y1)."""
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    inter = w * h
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def clean(rows) -> list[list[str]]:
    if not isinstance(rows, list) or not rows or len(rows) > MAX_ROWS:
        raise ValueError(f"A table has 1 to {MAX_ROWS} rows")
    out = []
    for r in rows:
        if not isinstance(r, list) or not r or len(r) > MAX_COLS:
            raise ValueError(f"A row has 1 to {MAX_COLS} cells")
        out.append([str(c)[:MAX_CELL] for c in r])
    return out


def save(root: Path, page: str, share, rows) -> list[list[str]]:
    """Keeps the corrected rows of the table on `page` at `share`; an earlier correction of the same table is replaced."""
    rows = clean(rows)
    box = [float(v) for v in share]
    if len(box) != 4 or not all(0 <= v <= 1 for v in box) or box[2] <= box[0] or box[3] <= box[1]:
        raise ValueError("share: four numbers x0, y0, x1, y1 between 0 and 1")
    kept = [e for e in load(root) if not (e["page"] == page and overlap(e["share"], box) > 0.5)]
    kept.append({"page": page, "share": box, "rows": rows})
    tmp = Path(root) / (FILE + ".tmp")
    tmp.write_text(json.dumps(kept, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, Path(root) / FILE)
    return rows


def for_table(edits: list[dict], page: str, share) -> list[list[str]] | None:
    best = max((e for e in edits if e["page"] == page), key=lambda e: overlap(e["share"], share), default=None)
    return best["rows"] if best and overlap(best["share"], share) > 0.5 else None
