"""A closed book among the double pages: front cover, back cover and spine shot without pressing their buttons.

Judged by shape: a closed book stands upright in the picture, an open one is wider than high. Such a capture becomes one
page of its own (straightened to the book's outline, placed outside the page numbers); several shots of the same side become
one picture (covershot.py): the better one stays, the others lend it what the lamp washed out in it and go to the trash."""
from __future__ import annotations

import json
import threading
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

from ..capture.presence import one_to_one
from ..core import progress as PG
from .gloss import cover_quad
from .spine import standing_spine
from . import covershot

ENDS = 8                 # a standing spine is looked for among the first and last captures only
MAX_PAPER = 0.36         # an open book shows more paper than this: not worth looking for an outline
MAX_PAPER_END = 0.5      # among the first and last captures
NARROW = 0.6             # a standing spine with an outline this narrow is no cover
CHECK = 5                # raised when the judging changes, so that books are looked at again
UPRIGHT = 0.75           # width over height of the outline: below this it is one closed book (a double page is above 0.85)
SAME_SIDE = 0.05         # features two shots of one cover have in common (front against back: about 0.01)


_LAST = threading.local()


def _quad(img: np.ndarray) -> np.ndarray | None:
    """`cover_quad`, asked several times about the same picture: it takes seconds, so the last answer is kept."""
    if getattr(_LAST, "img", None) is not img:
        _LAST.quad = cover_quad(img)
        _LAST.img = img
    return _LAST.quad


def outline_aspect(img: np.ndarray) -> float | None:
    """Width over height of the outline of what lies on the table (None if there is no clear outline)."""
    q = _quad(img)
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


def _part_of_closed(img: np.ndarray, quad: np.ndarray) -> bool:
    """A black cover on a black mat: only its light part (the band with the barcode) was told from the mat, and that is wide like an open book. The outline
    of the whole book, drawn by its edges, stands upright around it."""
    q = _quad(img)
    if q is None or not is_closed(img):
        return False
    inside = cv2.intersectConvexConvex(np.float32(quad), np.float32(q))[0]
    part = cv2.contourArea(np.float32(quad))
    return inside > 0.9 * part and cv2.contourArea(np.float32(q)) > 1.5 * part


def judge(img: np.ndarray, at_end: bool, little_paper: bool) -> tuple[str | None, bool]:
    """(what lies there: "cover" | "spine" | None for an open book, whether a part of the cover was not told from the mat)."""
    c = covershot.look(img)
    if c is not None:
        return ("spine" if c["kind"] == "spine" or c["aspect"] < NARROW and at_end and standing_spine(img) is not None else "cover"), False
    dark = covershot.look(img, sure=True) if at_end else None
    if dark is not None and dark["aspect"] >= covershot.CLOSED:
        if little_paper and _part_of_closed(img, dark["quad"]):
            return "cover", False
        if dark["coloured"] >= covershot.NO_PAPER:               # no paper anywhere: a book lying across the picture is as wide as an open one
            if covershot.spine_across(dark):
                return "spine", False
            if covershot.lying(img, dark) is not None:
                return "cover", False
        return None, False                                       # an open book, also where its endpapers have a colour
    if at_end and looks_like_spine(img):
        return "spine", False
    if dark is not None and dark["aspect"] > covershot.NARROWEST and little_paper:
        return "cover", dark["aspect"] > UPRIGHT
    return ("cover" if little_paper and is_closed(img) else None), False


def _shape(project, rows) -> float:
    """Width over height of this book, from the shots of its covers that show all of it."""
    seen = []
    for row in {r["id"]: r for r in [*rows[:ENDS], *rows[-ENDS:]]}.values():
        img = cv2.imread(str(project.root / row["file"]), cv2.IMREAD_REDUCED_COLOR_4)
        c = covershot.look(img) if img is not None else None
        if c is not None and c["kind"] == "cover" and not c["cut"]:
            seen.append(c["aspect"])
    return round(float(np.median(seen)), 3) if seen else covershot.USUAL


def lend(project, best, other) -> None:
    """The shot `other` of the same cover goes to the trash, its picture helps the page `best` out where the lamp washed it out."""
    ov, theirs = dict(best.overrides or {}), (other.overrides or {}).get("glare_with") or []
    have = ov.get("glare_with") or []
    have, theirs = ([x] if isinstance(x, str) else list(x) for x in (have, theirs))
    ov["glare_with"] = list(dict.fromkeys([*have, other.file, *theirs]))
    project.update_page(best.id, overrides=ov)
    best.overrides = ov
    project.trash_capture(other.capture_id)


def _side(img: np.ndarray, ratio: float | None = None):
    """Features of the straightened cover, to tell front from back and one shot from a second one."""
    flat = covershot.cut_out(img, ratio)[0]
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


def _open_again(project) -> None:
    """Open books an earlier judging took for a spine (endpapers in one colour, with no paper to be seen): back to double pages, once."""
    rows = project.db.execute("SELECT c.id, c.file, c.info, p.id AS page, p.overrides FROM captures c JOIN pages p ON p.capture_id=c.id "
                              "WHERE c.status='ok' AND p.status='ok' AND p.part='F' AND c.layout='single'").fetchall()
    for row in rows:
        info = json.loads(row["info"] or "{}")
        if info.get("cover_checked") != 2 or json.loads(row["overrides"] or "{}") != {"mode": "spine"}:
            continue                                             # only what the automatic judging of before had decided
        img = cv2.imread(str(project.root / row["file"]), cv2.IMREAD_REDUCED_COLOR_4)
        c = covershot.look(img, sure=True) if img is not None else None
        info["cover_checked"] = CHECK
        project.db.execute("UPDATE captures SET info=? WHERE id=?", (json.dumps(info), row["id"]))
        if c is not None and c["aspect"] >= covershot.CLOSED:
            project.db.execute("UPDATE captures SET layout='double' WHERE id=?", (row["id"],))
            project.db.execute("UPDATE pages SET part='L', overrides=NULL WHERE id=?", (row["page"],))
            project.db.execute("UPDATE pages SET status='ok' WHERE capture_id=? AND part='R'", (row["id"],))


def _joined_by_itself(project) -> set[tuple[int, int]]:
    """Pairs of captures the scan joined on its own, because it took the first for a map (events.jsonl); pages joined by hand are not among them."""
    out, asked, last = set(), None, None
    try:
        with open(project.root / "events.jsonl", encoding="utf-8") as fh:
            for line in fh:
                if '"saved"' not in line and '"shift_' not in line:
                    continue
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                kind = ev.get("kind")
                if kind == "saved":
                    last = ev.get("scan")
                elif kind == "shift_needed":
                    asked = ev.get("scan") if ev.get("part") else None
                elif kind == "shift_done" and ev.get("positions") and asked and last:
                    out.add((asked, last))
                    asked = None
    except OSError:
        pass
    return out


def undo_joins(project) -> int:
    """Closed books that the scan took for a map and joined to the next picture: each is a picture of its own again, and is then told apart like any other."""
    rows = project.db.execute("SELECT p.id, p.capture_id, p.overrides, c.file, c.info FROM pages p JOIN captures c ON c.id=p.capture_id "
                              "WHERE p.status='ok' AND c.status='ok' AND c.layout='double' AND p.overrides LIKE '%\"stitch%'").fetchall()
    rows = [r for r in rows if not json.loads(r["info"] or "{}").get("join_checked")]
    if not rows:
        return 0
    pairs, n, seen = _joined_by_itself(project), 0, {}

    def closed(row) -> bool:
        cid = row["capture_id"]
        if cid not in seen:
            img = cv2.imread(str(project.root / row["file"]))
            seen[cid] = img is not None and judge(img, False, False)[0] is not None
        return seen[cid]

    here = {r["capture_id"]: r for r in rows}
    for row in rows:
        ov, info = json.loads(row["overrides"]), json.loads(row["info"] or "{}")
        info["join_checked"] = True
        project.db.execute("UPDATE captures SET info=? WHERE id=?", (json.dumps(info), row["capture_id"]))
        pair = next((x for x in pairs if row["capture_id"] in x), None)
        if pair is None or set(ov) - {"mode", "stitch", "stitch_into", "glare_with"}:
            continue
        if not all(closed(here[c]) for c in pair if c in here):       # (the other one may have found its place as a cover already)
            continue
        ov = {"glare_with": ov["glare_with"]} if ov.get("glare_with") else None
        project.db.execute("UPDATE pages SET overrides=? WHERE id=?", (json.dumps(ov) if ov else None, row["id"]))
        n += 1
    return n


def mark_covers(project) -> list[int]:
    """Looks once at every new double-page capture with little paper in it; returns the captures turned into covers."""
    _open_again(project)
    undo_joins(project)
    rows = project.db.execute("SELECT id, file, info FROM captures WHERE status='ok' AND layout='double' ORDER BY id").fetchall()
    found, sides = [], []
    _thick_spines(project)
    shape = None
    todo = []
    for n, row in enumerate(rows):
        info = json.loads(row["info"] or "{}")
        paper = (info.get("report") or {}).get("coverage")
        at_end = n < ENDS or n >= len(rows) - ENDS
        limit = MAX_PAPER_END if at_end else MAX_PAPER            # a large book covers much of the picture, also closed
        said = [json.loads(x[0] or "{}") for x in project.db.execute("SELECT overrides FROM pages WHERE capture_id=?", (row["id"],))]
        by_hand = any(set(x) - {"glare_with", "mark"} for x in said)      # (a second shot against the lamp, or "keep", is no word about what the picture shows)
        if by_hand or info.get("cover_checked") == CHECK or paper is None or not (paper < limit or at_end):
            continue
        todo.append((row, info, said, at_end, paper < limit))

    def look(job):
        img = cv2.imread(str(project.root / job[0]["file"]))
        return None if img is None else judge(img, job[3], job[4])

    def judged():
        with ThreadPoolExecutor(4) as ex:
            for n, (job, said_so) in enumerate(zip(todo, ex.map(look, todo)), 1):
                PG.report(PG.SORTING, n, len(todo))
                if said_so is not None:
                    yield job, said_so

    for (row, info, said, _, _), (mode, part) in judged():
        info["cover_checked"] = CHECK
        project.db.execute("UPDATE captures SET info=? WHERE id=?", (json.dumps(info), row["id"]))
        if mode is None:
            continue
        img = cv2.imread(str(project.root / row["file"]))
        ov = {"mode": mode, **next((x for x in said if x), {})}
        if part:
            shape = shape or _shape(project, rows)
            ov["cover_ratio"] = shape
        project.db.execute("UPDATE captures SET layout='single' WHERE id=?", (row["id"],))
        project.db.execute("UPDATE pages SET part='F', label=NULL, overrides=? WHERE capture_id=? AND part='L'", (json.dumps(ov), row["id"]))
        project.db.execute("UPDATE pages SET status='trash' WHERE capture_id=? AND part='R'", (row["id"],))
        was, now = f"s{row['id']:06d}_L", f"s{row['id']:06d}_F"            # the page changed its key: what was stitched to it follows
        for other in project.db.execute("SELECT id, overrides FROM pages WHERE overrides LIKE ?", (f"%{was}%",)).fetchall():
            project.db.execute("UPDATE pages SET overrides=? WHERE id=?", (other["overrides"].replace(was, now), other["id"]))
        found.append(row["id"])
        if mode == "spine":
            continue
        side = _side(img, ov.get("cover_ratio"))
        rank = (not bool((covershot.look(img, sure=part) or {}).get("cut")), float((info.get("report") or {}).get("score") or 0.0))       # all of it in the picture, then the better shot
        twin = next((x for x in sides if _alike(side, x[1]) > SAME_SIDE), None)
        if twin is None:
            sides.append([row["id"], side, rank])
        else:                                                   # the same side again: one picture from both
            page = {p.capture_id: p for p in project.pages() if p.capture_id in (row["id"], twin[0])}
            best, other = (twin[0], row["id"]) if rank <= twin[2] else (row["id"], twin[0])
            lend(project, page[best], page[other])
            if best == row["id"]:
                twin[:] = [row["id"], side, rank]
    return found
