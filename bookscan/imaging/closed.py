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
MAX_PAPER_END = 0.5      # among the first and last captures
NARROW = 0.6             # a standing spine with an outline this narrow is no cover
CHECK = 2                # raised when the judging changes, so that books are looked at again
UPRIGHT = 0.75           # width over height of the outline: below this it is one closed book (a double page is above 0.85)
SAME_SIDE = 0.05         # features two shots of one cover have in common (front against back: about 0.01)


def outline_aspect(img: np.ndarray) -> float | None:
    """Width over height of the outline of what lies on the table (None if there is no clear outline)."""
    q = cover_quad(img)
    if q is None:
        return None
    width = np.linalg.norm(q[1] - q[0]) + np.linalg.norm(q[2] - q[3])
    height = np.linalg.norm(q[3] - q[0]) + np.linalg.norm(q[2] - q[1])
    return float(width / max(height, 1.0))


def is_closed(img: np.ndarray) -> bool:
    a = outline_aspect(img)
    return a is not None and 0.45 < a < UPRIGHT


def looks_like_spine(img: np.ndarray) -> bool:
    """A standing spine, also a thick one whose outline could pass for a narrow cover."""
    if standing_spine(img) is None:
        return False
    a = outline_aspect(img)
    return a is None or a < NARROW or a >= UPRIGHT


def _side(img: np.ndarray):
    """Features of the straightened cover, to tell front from back and one shot from a second one."""
    flat = flatten_cover(img, quick=True)
    small = cv2.resize(flat, (600, int(flat.shape[0] * 600 / flat.shape[1])), interpolation=cv2.INTER_AREA)
    return cv2.SIFT_create(1500).detectAndCompute(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), None)


def _alike(a, b) -> float:
    if a[1] is None or b[1] is None or min(len(a[0]), len(b[0])) < 40:
        return 0.0
    return len(one_to_one(a[1], b[1])) / min(len(a[0]), len(b[0]))


def _thick_spines(project):
    """Spines that an earlier judging took for covers (a thick book stands as wide as a narrow cover): set right once."""
    rows = project.db.execute("SELECT c.id, c.file, c.info, p.id AS page, p.overrides FROM captures c JOIN pages p ON p.capture_id=c.id "
                              "WHERE c.status='ok' AND p.status='ok' AND p.part='F' AND c.layout='single'").fetchall()
    for row in rows:
        info, ov = json.loads(row["info"] or "{}"), json.loads(row["overrides"] or "{}")
        if info.get("cover_checked") is not True or ov.get("mode") != "cover" or ov.get("cover_side_by") == "hand":
            continue                                       # only what the automatic judging of before had decided
        img = cv2.imread(str(project.root / row["file"]))
        if img is None:
            continue
        info["cover_checked"] = CHECK
        project.db.execute("UPDATE captures SET info=? WHERE id=?", (json.dumps(info), row["id"]))
        if looks_like_spine(img):
            project.db.execute("UPDATE pages SET overrides=? WHERE id=?", (json.dumps({"mode": "spine"}), row["page"]))


def mark_covers(project) -> list[int]:
    """Looks once at every new double-page capture with little paper in it; returns the captures turned into covers."""
    rows = project.db.execute("SELECT id, file, info FROM captures WHERE status='ok' AND layout='double' ORDER BY id").fetchall()
    found, sides = [], []
    _thick_spines(project)
    for n, row in enumerate(rows):
        info = json.loads(row["info"] or "{}")
        paper = (info.get("report") or {}).get("coverage")
        at_end = n < ENDS or n >= len(rows) - ENDS
        limit = MAX_PAPER_END if at_end else MAX_PAPER            # a large book covers much of the picture, also closed
        by_hand = project.db.execute("SELECT 1 FROM pages WHERE capture_id=? AND overrides NOT IN ('', '{}') LIMIT 1", (row["id"],)).fetchone()
        if by_hand or info.get("cover_checked") == CHECK or paper is None or not (paper < limit or at_end):
            continue
        img = cv2.imread(str(project.root / row["file"]))
        if img is None:
            continue
        info["cover_checked"] = CHECK
        project.db.execute("UPDATE captures SET info=? WHERE id=?", (json.dumps(info), row["id"]))
        mode = "spine" if at_end and looks_like_spine(img) else "cover" if paper < limit and is_closed(img) else None
        if mode is None:
            continue
        project.db.execute("UPDATE captures SET layout='single' WHERE id=?", (row["id"],))
        project.db.execute("UPDATE pages SET part='F', label=NULL, overrides=? WHERE capture_id=? AND part='L'", (json.dumps({"mode": mode}), row["id"]))
        project.db.execute("UPDATE pages SET status='trash' WHERE capture_id=? AND part='R'", (row["id"],))
        was, now = f"s{row['id']:06d}_L", f"s{row['id']:06d}_F"            # the page changed its key: what was stitched to it follows
        for other in project.db.execute("SELECT id, overrides FROM pages WHERE overrides LIKE ?", (f"%{was}%",)).fetchall():
            project.db.execute("UPDATE pages SET overrides=? WHERE id=?", (other["overrides"].replace(was, now), other["id"]))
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
