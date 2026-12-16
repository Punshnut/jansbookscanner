"""A closed book among the double pages: front cover, back cover and spine shot without pressing their buttons.

Judged by shape: a closed book stands upright in the picture, an open one is wider than high. Such a capture becomes one
page of its own (straightened to the book's outline, placed outside the page numbers); of two shots of the same side the
better one stays, the other goes to the trash."""
from __future__ import annotations

import json

import cv2
import numpy as np

from ..capture.presence import one_to_one
from .gloss import cover_quad, flatten_cover
from .spine import standing_spine

ENDS = 8                 # a standing spine is looked for among the first and last captures only
MAX_PAPER = 0.36         # an open book shows more paper than this: not worth looking for an outline
UPRIGHT = 0.75           # width over height of the outline: below this it is one closed book (a double page is above 0.85)
SAME_SIDE = 0.05         # features two shots of one cover have in common (front against back: about 0.01)


def is_closed(img: np.ndarray) -> bool:
    q = cover_quad(img)
    if q is None:
        return False
    width = np.linalg.norm(q[1] - q[0]) + np.linalg.norm(q[2] - q[3])
    height = np.linalg.norm(q[3] - q[0]) + np.linalg.norm(q[2] - q[1])
    return bool(0.45 < width / max(height, 1.0) < UPRIGHT)


def _side(img: np.ndarray):
    """Features of the straightened cover, to tell front from back and one shot from a second one."""
    flat = flatten_cover(img, quick=True)
    small = cv2.resize(flat, (600, int(flat.shape[0] * 600 / flat.shape[1])), interpolation=cv2.INTER_AREA)
    return cv2.SIFT_create(1500).detectAndCompute(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), None)


def _alike(a, b) -> float:
    if a[1] is None or b[1] is None or min(len(a[0]), len(b[0])) < 40:
        return 0.0
    return len(one_to_one(a[1], b[1])) / min(len(a[0]), len(b[0]))


def mark_covers(project) -> list[int]:
    """Looks once at every new double-page capture with little paper in it; returns the captures turned into covers."""
    rows = project.db.execute("SELECT id, file, info FROM captures WHERE status='ok' AND layout='double' ORDER BY id").fetchall()
    found, sides = [], []
    for n, row in enumerate(rows):
        info = json.loads(row["info"] or "{}")
        paper = (info.get("report") or {}).get("coverage")
        at_end = n < ENDS or n >= len(rows) - ENDS
        if info.get("cover_checked") or paper is None or not (paper < MAX_PAPER or at_end):
            continue
        img = cv2.imread(str(project.root / row["file"]))
        if img is None:
            continue
        info["cover_checked"] = True
        project.db.execute("UPDATE captures SET info=? WHERE id=?", (json.dumps(info), row["id"]))
        mode = "cover" if paper < MAX_PAPER and is_closed(img) else "spine" if at_end and standing_spine(img) is not None else None
        if mode is None:
            continue
        project.db.execute("UPDATE captures SET layout='single' WHERE id=?", (row["id"],))
        project.db.execute("UPDATE pages SET part='F', label=NULL, overrides=? WHERE capture_id=? AND part='L'", (json.dumps({"mode": mode}), row["id"]))
        project.db.execute("UPDATE pages SET status='trash' WHERE capture_id=? AND part='R'", (row["id"],))
        found.append(row["id"])
        if mode == "spine":
            continue
        side, score = _side(img), float((info.get("report") or {}).get("score") or 0.0)
        twin = next((s for s in sides if _alike(side, s[1]) > SAME_SIDE), None)
        if twin is None:
            sides.append([row["id"], side, score])
        else:                                                   # the same side again: the better shot stays
            worse = row["id"] if score <= twin[2] else twin[0]
            project.trash_capture(worse)
            if worse == twin[0]:
                twin[:] = [row["id"], side, score]
    return found
