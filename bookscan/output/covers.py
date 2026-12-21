"""The parts around the pages of a book - front cover, spine, back cover - found, told apart and put where they belong,
however often and in whatever order they were scanned.

Front or back is decided by what the picture shows, not by when it was taken: a barcode means the back; a picture like a
cover already known is the same side (a later, better scan); the words of the title mean the front. Said by hand, it stays
as said. Of several pictures of one side the best one is kept, the others go to the trash (from where they can be taken
back) - but only when they really show the same thing."""
from __future__ import annotations

import json
import re

import cv2
import numpy as np

from ..core.log import swallowed

SAME_COVER = 30          # consistent feature matches from which two pictures show the same cover


def _info(project, cid: int) -> dict:
    row = project.db.execute("SELECT info FROM captures WHERE id=?", (cid,)).fetchone()
    try:
        return json.loads(row[0] or "{}") if row else {}
    except (ValueError, TypeError):
        return {}


def _picture(project, page) -> np.ndarray | None:
    """The straightened cover if it has been made, else the camera picture."""
    for f in (project.root / "cache" / "processed" / f"{page.key}_flat.jpg", project.root / page.file):
        img = cv2.imread(str(f), cv2.IMREAD_REDUCED_GRAYSCALE_2) if f.is_file() else None
        if img is not None:
            return img
    return None


def same_cover(a: np.ndarray, b: np.ndarray) -> bool:
    """Two pictures of the same cover (or spine): many points found again, in the same arrangement."""
    orb = cv2.ORB_create(1500)
    found = []
    for img in (a, b):
        k = 700 / max(img.shape[:2])
        found.append(orb.detectAndCompute(cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA), None))
    (ka, da), (kb, db) = found
    if da is None or db is None or len(ka) < SAME_COVER or len(kb) < SAME_COVER:
        return False
    pairs = [p[0] for p in cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(da, db, k=2) if len(p) == 2 and p[0].distance < 0.75 * p[1].distance]
    if len(pairs) < SAME_COVER:
        return False
    src = np.float32([ka[m.queryIdx].pt for m in pairs])
    dst = np.float32([kb[m.trainIdx].pt for m in pairs])
    _, inliers = cv2.findHomography(src, dst, cv2.RANSAC, 5.0)
    return inliers is not None and int(inliers.sum()) >= SAME_COVER


def _has_title(project, page, title: str) -> bool:
    words = {w for w in re.findall(r"[^\W\d_]{4,}", title.lower())}
    f = project.root / "cache" / "ocr" / f"{page.key}.hocr"
    if not words or not f.is_file():
        return False
    text = f.read_text(encoding="utf-8", errors="replace").lower()
    return sum(w in text for w in words) >= max(1, len(words) // 2)


def _has_barcode(img: np.ndarray) -> bool:
    if not hasattr(cv2, "barcode"):
        return False
    try:
        ok, points = cv2.barcode.BarcodeDetector().detect(cv2.cvtColor(img, cv2.COLOR_GRAY2BGR))
    except cv2.error:
        return False
    return bool(ok) and points is not None


def _quality(project, cid: int) -> tuple[float, int]:
    return float((_info(project, cid).get("report") or {}).get("score") or 0.0), cid


def sides(project, outer: list) -> dict[int, str]:
    """capture id -> "front" | "back" | "spine" for the outer captures, oldest first."""
    title = str(project.metadata().get("title") or "")
    pictures = {p.capture_id: _picture(project, p) for p in outer}
    out: dict[int, str] = {}
    open_ = []
    for p in sorted(outer, key=lambda x: x.capture_id):
        ov = p.overrides or {}
        if ov.get("mode") == "spine":
            out[p.capture_id] = "spine"
        elif ov.get("cover_side_by") == "hand" and ov.get("cover_side") in ("front", "back"):
            out[p.capture_id] = ov["cover_side"]
        elif pictures[p.capture_id] is not None and _has_barcode(pictures[p.capture_id]):
            out[p.capture_id] = "back"
        elif _has_title(project, p, title) and ("front" not in out.values() or _alike_side(pictures, out, p, "front")):
            out[p.capture_id] = "front"                  # a back cover names the book too: only one picture is the front
        else:
            open_.append(p)
    for p in open_:                              # by likeness to one already told apart, else by the order of capture
        img = pictures[p.capture_id]
        alike = next((s for cid, s in out.items() if s != "spine" and img is not None and pictures[cid] is not None and same_cover(pictures[cid], img)), None)
        out[p.capture_id] = alike or ("front" if "front" not in out.values() else "back")
    return out


def _alike_side(pictures: dict, out: dict, page, side: str) -> bool:
    img = pictures[page.capture_id]
    return img is not None and any(s == side and pictures[c] is not None and same_cover(pictures[c], img) for c, s in out.items())


def arrange(project) -> dict:
    """Puts the outer captures where they belong: front cover first, then the pages, then the spine and the back cover.
    Returns {"changed": the order or a side changed, "superseded": [capture ids put into the trash]}."""
    pages = project.pages()
    outer = [p for p in pages if (p.overrides or {}).get("mode") in ("cover", "spine") and p.part == "F"]
    result = {"changed": False, "superseded": []}
    if not outer:
        return result
    try:
        side = sides(project, outer)
        by_cid = {p.capture_id: p for p in outer}
        chosen: dict[str, list] = {"front": [], "spine": [], "back": []}
        for name in chosen:
            group = [by_cid[c] for c, s in side.items() if s == name]
            if not group:
                continue
            by_hand = [p for p in group if (p.overrides or {}).get("cover_side_by") == "hand"]
            best = max(by_hand or group, key=lambda p: _quality(project, p.capture_id))
            chosen[name].append(best)
            for p in group:
                if p is best:
                    continue
                a, b = _picture(project, best), _picture(project, p)
                if a is not None and b is not None and same_cover(a, b):
                    project.trash_capture(p.capture_id)          # an earlier or weaker picture of the same thing
                    result["superseded"].append(p.capture_id)
                else:
                    chosen[name].append(p)                       # something else: kept beside it, somebody decides
        for name, group in chosen.items():
            for p in group:
                ov = dict(p.overrides or {})
                if name != "spine" and ov.get("cover_side") != name:
                    ov["cover_side"] = name
                    project.update_page(p.id, overrides=ov)
                    result["changed"] = True
        outer_ids = {p.id for p in outer}
        inner = [p for p in pages if p.id not in outer_ids]
        order = chosen["front"] + inner + chosen["spine"] + chosen["back"]
        now = [p.id for p in pages if p.capture_id not in result["superseded"]]
        if [p.id for p in order] != now:
            low = inner[0].sort_key if inner else 0.0
            high = inner[-1].sort_key if inner else 0.0
            for i, p in enumerate(chosen["front"]):
                project.db.execute("UPDATE pages SET sort_key=? WHERE id=?", (low - len(chosen["front"]) + i, p.id))
            for i, p in enumerate(chosen["spine"] + chosen["back"]):
                project.db.execute("UPDATE pages SET sort_key=? WHERE id=?", (high + 1 + i, p.id))
            result["changed"] = True
        if result["changed"] or result["superseded"]:
            project.rebuild_pages_dir()
    except Exception:  # noqa: BLE001
        swallowed("covers.arrange")                              # the order of covers never stops an export
    return result
