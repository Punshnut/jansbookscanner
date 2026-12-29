"""Final blacking out: the area is painted black in the raw pictures themselves and everything made from them is destroyed.
Nothing brings it back. The ordinary blacking out (imaging/redact.py) keeps the raw picture; this does not.

The area was marked on the straightened page. Where it lies in a camera picture is found by matching the two pictures
(letters around the area), which is why the result is always shown first and confirmed by a person."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from pathlib import Path

import cv2
import numpy as np

from ..imaging import redact
from ..output import notes as NT
from . import refused as REFUSED
from . import shots as SHOTS
from . import copies as COPIES
from . import finished as FIN, workplace

MARGIN = 0.012              # of the page height, added around every area
FIT_MIN = 60                # matched points that make a place on a camera picture believable
SAME_MIN = 150              # from here on another picture shows this very page; other pages of a book share letters and reach about 100


def _features(img: np.ndarray, side: int):
    k = min(1.0, side / max(img.shape[:2]))
    g = cv2.cvtColor(cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    pts, des = cv2.SIFT_create(nfeatures=12000).detectAndCompute(g, None)
    return np.float32([p.pt for p in pts]) / k, des


def _terms(p: np.ndarray, scale: np.ndarray) -> np.ndarray:
    x, y = (p / scale).T
    return np.stack([x ** i * y ** j for i in range(4) for j in range(4 - i)], axis=1)      # a page curves: third order


def match(page, picture) -> dict | None:
    """How the straightened page lies in a camera picture: {n, to(points) -> points, error, near(rect)}; None if it is not there."""
    (fp, fd), (rp, rd) = page, picture
    if fd is None or rd is None or len(rp) < 2:
        return None
    pairs = cv2.BFMatcher(cv2.NORM_L2).knnMatch(fd, rd, k=2)
    good = [a for a, b in (m for m in pairs if len(m) == 2) if a.distance < 0.75 * b.distance]
    if len(good) < 8:
        return None
    src, dst = fp[[m.queryIdx for m in good]], rp[[m.trainIdx for m in good]]
    H, mask = cv2.findHomography(src, dst, cv2.RANSAC, 30.0)
    if H is None:
        return None
    use = mask.ravel().astype(bool)
    if use.sum() < 8:
        return None
    scale = np.maximum(src.max(axis=0), 1.0)
    A = _terms(src, scale)
    for _ in range(6):                                          # bend the flat fit along the page, dropping what disagrees
        if use.sum() < 12:
            return {"n": int(use.sum()), "to": None, "error": 99.0, "src": src[use]}
        coef = np.linalg.lstsq(A[use], dst[use], rcond=None)[0]
        off = np.linalg.norm(A @ coef - dst, axis=1)
        use = off < max(4.0, 3 * float(np.median(off[use])))
    return {"n": int(use.sum()), "to": lambda p: _terms(p, scale) @ coef, "error": float(np.median(off[use])), "src": src[use]}


def outline(m: dict, rect: list, flat_size: tuple, raw_size: tuple) -> list | None:
    """The area as a polygon in shares of the camera picture, with its margin; None where the fit cannot be trusted there."""
    W, H = flat_size
    if m["to"] is None or m["n"] < FIT_MIN or m["error"] > 8.0:
        return None
    x0, y0, x1, y1 = rect[0] * W, rect[1] * H, rect[2] * W, rect[3] * H
    reach = 0.2 * H
    near = m["src"][(m["src"][:, 0] > x0 - reach) & (m["src"][:, 0] < x1 + reach) & (m["src"][:, 1] > y0 - reach) & (m["src"][:, 1] < y1 + reach)]
    if len(near) < 8:                                           # no letters around it: the fit would be a guess
        return None
    g = MARGIN * H + 2 * m["error"]
    xs, ys = np.linspace(x0 - g, x1 + g, 24), np.linspace(y0 - g, y1 + g, 12)
    edge = np.array([(x, ys[0]) for x in xs] + [(xs[-1], y) for y in ys] + [(x, ys[-1]) for x in xs[::-1]] + [(xs[0], y) for y in ys[::-1]], dtype=np.float32)
    pts = np.clip(m["to"](edge) / np.float32([raw_size[0], raw_size[1]]), 0, 1)
    return [[round(float(x), 5), round(float(y), 5)] for x, y in pts]


def plan(project, position: int) -> dict:
    """What a final blacking out of this page would do. Reads only."""
    page = project.pages()[position - 1]
    rects = (page.overrides or {}).get("redact")
    if not rects:
        raise ValueError("Black out an area on this page first")
    if page.overrides.get("stitch") or page.overrides.get("stitch_into"):
        raise ValueError("Undo the stitching of this page first")
    flat = cv2.imread(str(project.root / "cache" / "processed" / f"{page.key}_flat.jpg"))
    if flat is None:
        raise ValueError("Process the page first, then black it out")
    want = _features(flat, 2200)
    size = (flat.shape[1], flat.shape[0])
    pages = project.pages()
    rows = project.db.execute("SELECT id, file, status FROM captures ORDER BY id").fetchall()
    burn, destroy = [], []
    for r in rows:
        own = r["id"] == page.capture_id
        active = r["status"] == "ok"
        # the other pictures in use that can hold the same page: the neighbours in time and those with the same number
        if active and not own and abs(r["id"] - page.capture_id) > 3 and not any(p.capture_id == r["id"] and p.label and p.label == page.label for p in pages):
            continue
        img = cv2.imread(str(project.root / r["file"]))
        if img is None:
            continue
        m = match(want, _features(img, 2600))
        n = m["n"] if m else 0
        if not active:
            if n >= SAME_MIN:
                destroy.append({"kind": "capture", "id": r["id"], "file": r["file"]})
            continue
        if not own and n < SAME_MIN:
            continue
        polys = [outline(m, rc, size, (img.shape[1], img.shape[0])) for rc in rects] if m else [None] * len(rects)
        burn.append({"capture": r["id"], "own": own, "polys": [p for p in polys if p], "unsure": sum(1 for p in polys if not p)})
    for f in sorted(REFUSED.folder(project.root).glob("*.jpg")):
        img = cv2.imread(str(f))
        m = match(want, _features(img, 2600)) if img is not None else None
        if m and m["n"] >= SAME_MIN:
            destroy.append({"kind": "duplicate", "file": f.name})
    for name in (page.overrides.get("glare_with") or []) if isinstance(page.overrides.get("glare_with"), list) else [page.overrides.get("glare_with")]:
        if name:
            destroy.append({"kind": "glare", "file": name})
    return {"key": page.key, "rects": rects, "burn": burn, "destroy": destroy}


def _shred(path: Path):
    """Overwrite before removing. On SSDs and copy-on-write disks old blocks can survive: that is said to the user."""
    try:
        if path.stat().st_nlink >= 1:
            with open(path, "r+b") as fh:
                fh.write(b"\0" * path.stat().st_size)
                fh.flush()
                os.fsync(fh.fileno())
    except OSError:
        pass
    path.unlink(missing_ok=True)


def _paint(project, capture: int, polys: list):
    row = project.db.execute("SELECT file, info FROM captures WHERE id=?", (capture,)).fetchone()
    raw = project.root / row["file"]
    img = cv2.imread(str(raw))
    if img is None:
        raise RuntimeError(f"Raw image not readable: {raw}")
    H, W = img.shape[:2]
    for poly in polys:
        cv2.fillPoly(img, [np.int32([(x * W, y * H) for x, y in poly])], (0, 0, 0))
    ok, data = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 95])
    if not ok:
        raise RuntimeError("Could not write the picture")
    tmp = raw.with_suffix(".tmp")
    tmp.write_bytes(data.tobytes())                             # the new picture is safe on disk before the old one goes
    _shred(raw)
    os.replace(tmp, raw)
    digest = hashlib.sha256(data.tobytes()).hexdigest()
    info = {**json.loads(row["info"] or "{}"), "sha256": digest, "burned": True}
    project.db.execute("UPDATE captures SET info=? WHERE id=?", (json.dumps(info), capture))
    side = raw.with_suffix(".json")
    if side.is_file():
        side.write_text(json.dumps({**json.loads(side.read_text()), "sha256": digest, "burned": True}, indent=1))


def _forget(project, key: str):
    """Everything made from the pictures of one page. All of it is made again from the painted picture."""
    root = project.root
    cid = int(key[1:7])
    for d in ("processed", "processed/prior", "ocr", "render", "preview", "thumbs", "fp", "fp2"):
        for pattern in (f"s{cid:06d}_*", f"s{cid:06d}[._]*"):
            for f in (root / "cache" / d).glob(pattern):
                if f.is_file():
                    _shred(f)
    for f in (root / "cache" / "geometry").glob(f"s{cid:06d}*"):
        _shred(f)
    for name in ("layout.json", "issues.json", "toc.json", "science.json", "script.json", "ocr_conf.json"):
        (root / "cache" / name).unlink(missing_ok=True)
    for d in ("cache/reads", "cache/pdfparts", "debug", "backup"):
        for f in sorted((root / d).rglob("*"), reverse=True):
            if f.is_file():
                _shred(f)
    shutil.rmtree(root / "cache" / "reads", ignore_errors=True)


def apply(project, position: int, planned: dict, extra: dict) -> dict:
    """Does what `planned` showed, plus the areas a person drew on the camera pictures ({capture: [[x0, y0, x1, y1]]})."""
    workplace.need(project.root)
    FIN.need(project.root)                               # the finished files show it too: they have to be within reach
    page = project.pages()[position - 1]
    if page.key != planned["key"] or page.overrides.get("redact") != planned["rects"]:
        raise ValueError("The page has changed since it was shown: look again")
    polys = {}
    for item in planned["burn"]:
        drawn = [[[x0, y0], [x1, y0], [x1, y1], [x0, y1]] for x0, y0, x1, y1 in
                 ([min(1.0, max(0.0, float(v))) for v in r] for r in extra.get(str(item["capture"]), []))]
        if item["unsure"] and not drawn:
            raise ValueError("Not every area was found on the pictures: draw it there by hand")
        polys[item["capture"]] = item["polys"] + drawn
    if page.capture_id not in polys:
        raise ValueError("The picture of this page cannot be read")
    root = project.root
    for cid in [*polys, *(d["id"] for d in planned["destroy"] if d["kind"] == "capture")]:
        for f in SHOTS.of(root, cid):                          # kept shots of a burst show the same page
            _shred(f)
    for cid, shapes in polys.items():
        if shapes:
            _paint(project, cid, shapes)
    for d in planned["destroy"]:
        if d["kind"] == "capture":
            _shred(root / d["file"])
            _shred((root / d["file"]).with_suffix(".json"))
            project.db.execute("UPDATE captures SET status='missing' WHERE id=?", (d["id"],))
            _forget(project, f"s{d['id']:06d}_F")
        elif d["kind"] == "duplicate":
            f = REFUSED.folder(root) / d["file"]
            _shred(f)
            f.with_suffix(".json").unlink(missing_ok=True)
        else:
            _shred(root / d["file"])
    # words corrected by hand, and notes that quote the page or lie on the area, may repeat what was blacked out
    cor = root / "corrections.json"
    if cor.is_file():
        data = json.loads(cor.read_text(encoding="utf-8"))

        gone = data.get("pages", {}).pop(page.key, {})
        said = {w for pair in gone.values() for w in pair}
        data["names"] = [w for w in data.get("names", []) if w not in said]
        cor.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    notes = 0
    for n in NT.load(project):
        if n.get("key") != page.key:
            continue
        r = n.get("rect")
        if n.get("quote") or (r and any(r[0] < c and a < r[2] and r[1] < d and b < r[3] for a, b, c, d in planned["rects"])):
            NT.delete(project, n["id"])
            notes += 1
    for cid, shapes in polys.items():
        if shapes:
            _forget(project, f"s{cid:06d}_F")
    ov = dict(page.overrides)
    ov["burned"] = list(planned["rects"])
    ov.pop("glare_with", None)
    project.update_page(page.id, overrides=ov)
    from ..output import cleared
    cleared.clear_files(root, project.name, {page.key})
    cleared.wait_for(root, {page.key})
    for f in FIN.folder(root).glob("*.jbs"):                      # a saved project archive holds the old pictures
        _shred(f)
    COPIES.clear(root, project.name, str(project.setting("export_dir") or ""), _shred)
    project.db.execute("VACUUM")                                # deleted rows do not stay readable inside the database file
    project.rebuild_pages_dir()
    project.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    project.backup(keep=1)
    (root / "burned.json").write_text(json.dumps({"at": time.time()}), encoding="utf-8")      # older states in the backups show it: they go with the next backup (core/backup.py)
    return {"burned": len(polys), "destroyed": len(planned["destroy"]), "notes": notes}
