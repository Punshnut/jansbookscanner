"""The parts around the pages of a book - front cover, spine, back cover - found, told apart and put where they belong,
however often and in whatever order they were scanned.

Front or back is decided by what the picture shows, not by when it was taken: a barcode that can be read means the back; a picture like a
cover already known is the same side (a later, better scan); the words of the title mean the front. Said by hand, it stays
as said. Of several pictures of one side the best one leads and takes over what the others show better; those go to the trash (from where they can be
taken back) - but only when they really show the same thing."""
from __future__ import annotations

import json
import re

import cv2
import numpy as np

from ..core.log import swallowed
from ..imaging.closed import lend
from ..imaging.covershot import cut_out, stand_up
from ..imaging.spine import flatten_spine
from ..imaging.spinejoin import fits

SAME_COVER = 30          # consistent feature matches from which two pictures show the same cover


def _info(project, cid: int) -> dict:
    row = project.db.execute("SELECT info FROM captures WHERE id=?", (cid,)).fetchone()
    try:
        return json.loads(row[0] or "{}") if row else {}
    except (ValueError, TypeError):
        return {}


def _picture(project, page) -> np.ndarray | None:
    """The straightened cover if it has been made, else the book cut out of the camera picture: with the table around it, front and back
    would look alike by the grid of the mat they lie on."""
    flat = project.root / "cache" / "processed" / f"{page.key}_flat.jpg"
    img = cv2.imread(str(flat), cv2.IMREAD_REDUCED_GRAYSCALE_2) if flat.is_file() else None
    if img is not None:
        return img
    raw = project.root / page.file
    img = cv2.imread(str(raw), cv2.IMREAD_REDUCED_COLOR_2) if raw.is_file() else None
    if img is None:
        return None
    img = flatten_spine(stand_up(img)) if (page.overrides or {}).get("mode") == "spine" else cut_out(img, (page.overrides or {}).get("cover_ratio"), quick=True)[0]
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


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


def _same(side: str, a: np.ndarray | None, b: np.ndarray | None) -> bool:
    return a is not None and b is not None and (same_cover(a, b) or side == "spine" and fits(a, b))


def _has_title(project, page, title: str) -> bool:
    words = {w for w in re.findall(r"[^\W\d_]{4,}", title.lower())}
    f = project.root / "cache" / "ocr" / f"{page.key}.hocr"
    if not words or not f.is_file():
        return False
    text = f.read_text(encoding="utf-8", errors="replace").lower()
    return sum(w in text for w in words) >= max(1, len(words) // 2)


def _barcode(img: np.ndarray) -> str:
    """"read" (its number could be read), "seen" (something striped, which bold lettering is too) or "" for none."""
    if not hasattr(cv2, "barcode"):
        return ""
    try:
        _, codes, _, points = cv2.barcode.BarcodeDetector().detectAndDecodeWithType(cv2.cvtColor(img, cv2.COLOR_GRAY2BGR))
    except cv2.error:
        return ""
    return "read" if any(codes or ()) else "seen" if points is not None else ""


def _coded(project, page, picture: np.ndarray) -> str:
    """A barcode on the cover (`_barcode`): looked for in the reduced picture, then in the whole one (a small or dull code shows only there)."""
    found = _barcode(picture)
    if found == "read":
        return found
    f = project.root / "cache" / "processed" / f"{page.key}_flat.jpg"
    whole = cv2.imread(str(f), cv2.IMREAD_GRAYSCALE) if f.is_file() else None
    return (_barcode(whole) if whole is not None else "") or found


def _quality(project, cid: int) -> tuple[float, int]:
    return float((_info(project, cid).get("report") or {}).get("score") or 0.0), cid


def sides(project, outer: list, pictures: dict | None = None) -> dict[int, str]:
    """capture id -> "front" | "back" | "spine" for the outer captures, oldest first."""
    title = str(project.metadata().get("title") or "")
    pictures = pictures or {p.capture_id: _picture(project, p) for p in outer}
    out: dict[int, str] = {}
    open_ = []
    ours = {p.capture_id for p in outer}
    last = max((x.capture_id for x in project.pages() if x.capture_id not in ours), default=None)       # what was taken after the last page of the book is its back
    first = min((x.capture_id for x in project.pages() if x.capture_id not in ours), default=0)
    striped = set()
    for p in sorted(outer, key=lambda x: x.capture_id):
        ov = p.overrides or {}
        code = "" if ov.get("mode") == "spine" or pictures[p.capture_id] is None else _coded(project, p, pictures[p.capture_id])
        if ov.get("mode") == "spine":
            out[p.capture_id] = "spine"
        elif ov.get("cover_side_by") == "hand" and ov.get("cover_side") in ("front", "back"):
            out[p.capture_id] = ov["cover_side"]
        elif code == "read" or code == "seen" and p.capture_id > first:      # a code that cannot be read may be lettering: before the first page it does not make a back
            out[p.capture_id] = "back"
        elif _has_title(project, p, title) and ("front" not in out.values() or _alike_side(pictures, out, p, "front")):
            out[p.capture_id] = "front"                  # a back cover names the book too: only one picture is the front
        else:
            open_.append(p)
            striped |= {p.capture_id} if code else set()
    for p in sorted(open_, key=lambda x: x.capture_id in striped):                              # by likeness to one already told apart, else by the order of capture
        img = pictures[p.capture_id]
        alike = next((s for cid, s in out.items() if s != "spine" and img is not None and pictures[cid] is not None and same_cover(pictures[cid], img)), None)
        out[p.capture_id] = alike or ("back" if "front" in out.values() or last is not None and p.capture_id > last else "front")
    return out


def _alike_side(pictures: dict, out: dict, page, side: str) -> bool:
    img = pictures[page.capture_id]
    return img is not None and any(s == side and pictures[c] is not None and same_cover(pictures[c], img) for c, s in out.items())


def flap_sides(project, pages: list) -> dict[str, str]:
    """page key -> "front" | "back" for the flaps of the jacket. Said by hand it stays; else the front flap folds out to the left and the back flap to the
    right, which the picture shows; else (no picture yet) the flap belongs to the end of the book that is nearer."""
    flaps = [p for p in pages if (p.overrides or {}).get("mode") == "flap" and not (p.overrides or {}).get("stitch_into")]
    out = {}
    for p in flaps:
        ov = p.overrides or {}
        said = ov.get("cover_side") if ov.get("cover_side") in ("front", "back") and (ov.get("cover_side_by") == "hand" or project is None) else None
        lies = p.part if p.part in ("L", "R") else _flap_lies(project, p) if project is not None else None
        i = pages.index(p)
        out[p.key] = said or {"L": "front", "R": "back"}.get(lies) or ("front" if i <= len(pages) - 1 - i else "back")
    return out


def _flap_lies(project, page) -> str | None:
    """L | R: the side of its picture the flap was found on (kept with the straightened page)."""
    try:
        d = json.loads((project.root / "cache" / "geometry" / f"s{page.capture_id:06d}.json").read_text())
        return next((x["measure"].get("sheet_side") for x in d["pages"] if x.get("key") == page.key), None)
    except (OSError, ValueError, KeyError, TypeError):
        return None


def arrange(project) -> dict:
    """Puts the outer captures where they belong: front cover and front flap first, then the pages, then the back flap, the spine and the back cover.
    Returns {"changed": the order or a side changed, "superseded": [capture ids put into the trash]}."""
    pages = project.pages()
    outer = [p for p in pages if (p.overrides or {}).get("mode") in ("cover", "spine") and p.part == "F"]
    result = {"changed": False, "superseded": []}
    flaps = flap_sides(project, pages)
    if not outer and not flaps:
        return result
    try:
        pictures = {p.capture_id: _picture(project, p) for p in outer}
        side = sides(project, outer, pictures)
        by_cid = {p.capture_id: p for p in outer}
        chosen: dict[str, list] = {"front": [], "spine": [], "back": []}
        for name in chosen:
            group = [by_cid[c] for c, s in side.items() if s == name]
            if not group:
                continue
            by_hand = [p for p in group if (p.overrides or {}).get("cover_side_by") == "hand"]
            best = max(by_hand or group, key=lambda p: _quality(project, p.capture_id))
            chosen[name].append(best)
            known, rest = [best], [p for p in group if p is not best]
            for a in known:                                      # grows: a shot of the lower end of the spine may be alike only to one of its middle
                for p in list(rest):
                    if _same(name, pictures[a.capture_id], pictures[p.capture_id]):
                        lend(project, best, p)                   # its picture still helps: where the lamp stood in the better one, or with the other end of the spine
                        result["changed"] = True
                        result["superseded"].append(p.capture_id)
                        known.append(p)
                        rest.remove(p)
            chosen[name] += rest                                 # something else: kept beside it, somebody decides
        for name, group in chosen.items():
            for p in group:
                ov = dict(p.overrides or {})
                if name != "spine" and ov.get("cover_side") != name:
                    ov["cover_side"] = name
                    project.update_page(p.id, overrides=ov)
                    result["changed"] = True
        for p in pages:
            if p.key in flaps and (p.overrides or {}).get("cover_side") != flaps[p.key]:
                project.update_page(p.id, overrides={**(p.overrides or {}), "cover_side": flaps[p.key]})
                result["changed"] = True
        head = chosen["front"] + [p for p in pages if flaps.get(p.key) == "front"]
        tail = [p for p in pages if flaps.get(p.key) == "back"] + chosen["spine"] + chosen["back"]
        outer_ids = {p.id for p in outer} | {p.id for p in pages if p.key in flaps}
        inner = [p for p in pages if p.id not in outer_ids]
        order = head + inner + tail
        now = [p.id for p in pages if p.capture_id not in result["superseded"]]
        if [p.id for p in order] != now:
            low = inner[0].sort_key if inner else 0.0
            high = inner[-1].sort_key if inner else 0.0
            for i, p in enumerate(head):
                project.db.execute("UPDATE pages SET sort_key=? WHERE id=?", (low - len(head) + i, p.id))
            for i, p in enumerate(tail):
                project.db.execute("UPDATE pages SET sort_key=? WHERE id=?", (high + 1 + i, p.id))
            result["changed"] = True
        if result["changed"] or result["superseded"]:
            project.rebuild_pages_dir()
    except Exception:  # noqa: BLE001
        swallowed("covers.arrange")                              # the order of covers never stops an export
    return result
