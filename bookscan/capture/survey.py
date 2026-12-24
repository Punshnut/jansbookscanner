"""The survey: before anything is checked or exported, every shot of the book is looked at - the active ones, the ones in the bin and the
replaced ones - and the shots of the same page are put together into a group. Then each group is settled on its own:

- one shot is free (no hand over the print): the sharpest free shot stays, the others leave (they go to the bin, which can be undone);
  a shot that lay in the bin comes back if it is the one that stays;
- no shot is free, or the sharp one has a hand over it: the shots are calculated into one (`mend`), the hand area of the sharpest shot
  is taken from the others where they show the print free; the result is kept beside the raw pictures (core/mended.py).

Nothing is deleted; the raw pictures stay as they were taken. The result of every run is written to cache/survey.json for the report.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import cv2
import numpy as np

from ..core import mended as MD
from ..core.log import swallowed
from .identity import SAME, SURE, FingerprintStore, fingerprint, match
from .presence import _skin_from_outside, hand_blocks

NEAR = 10                # shots this close in the order of capture are compared (a retake comes right after)
HAND_FAR = 0.05          # share of the frame a hand covers from which a shot counts as covered (a thumb at the edge is 1 %)
FILLED = 0.85            # share of the hand area that other shots must show free for the mend to count
MIN_INLIERS = 40         # matches that must agree before two shots are laid over each other


def _info(raw) -> dict:
    try:
        return json.loads(raw or "{}")
    except ValueError:
        return {}


def groups(project, near: int = NEAR) -> list[list[dict]]:
    """Shots that show the same page(s), every status: [{id, file, status, parts, sharp, score}], earliest first; singles are left out."""
    rows = project.db.execute("SELECT id, file, status, info FROM captures ORDER BY id").fetchall()
    parts: dict[int, tuple] = {}
    for cid, part in project.db.execute("SELECT capture_id, part FROM pages ORDER BY id"):
        parts.setdefault(cid, set()).add(part)
    special: set[int] = set()                  # second shots for glare, covers, spines, spreads: more shots of a page on purpose
    files = {cid: file for cid, file, _s, _i in rows}
    for cid, ov in project.db.execute("SELECT capture_id, overrides FROM pages"):
        o = _info(ov)
        more = o.get("glare_with") or []
        if (o.get("mode") or "auto") not in ("auto", "normal") or more:
            special.add(cid)
        for f in ([more] if isinstance(more, str) else more):
            special.update(c for c, file in files.items() if file == f)
    store = FingerprintStore(project.root)
    shots = []
    for cid, file, status, info in rows:
        path = project.root / file
        if not path.is_file() or cid not in parts or cid in special:
            continue
        rep = _info(info).get("report") or {}
        shots.append({"id": cid, "file": file, "status": status, "parts": tuple(sorted(parts[cid])),
                      "sharp": float(rep.get("sharpness") or 0.0), "score": float(rep.get("score") or 0.0)})
    parent = {s["id"]: s["id"] for s in shots}

    def root_of(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for n, s in enumerate(shots):
        for o in shots[max(0, n - near): n]:
            if s["parts"] != o["parts"]:
                continue
            for x in (s, o):
                if store.get(x["id"]) is None:
                    img = cv2.imread(str(project.root / x["file"]))
                    if img is not None:
                        store.put(x["id"], fingerprint(img))
            m = match(store.get(s["id"]), store.get(o["id"]))
            if m >= SAME:                                     # other pages stay under 0.03: a half soft shot still reaches this
                parent[root_of(s["id"])] = root_of(o["id"])
                s["link"] = max(s.get("link", 0.0), m)        # how surely this shot is the page of an earlier one
    by: dict[int, list[dict]] = {}
    for s in shots:
        by.setdefault(root_of(s["id"]), []).append(s)
    return [sorted(g, key=lambda x: x["id"]) for g in by.values() if len(g) > 1]


def hand_of(img: np.ndarray) -> tuple[bool, float]:
    blocked, on_page, _ = hand_blocks(img)
    return bool(blocked) or on_page >= HAND_FAR, float(on_page)


def _hand_mask(img: np.ndarray) -> np.ndarray:
    """Skin that reaches in from outside, at full size, grown a little (the shadow and the sleeve edge belong to the hand)."""
    small = _skin_from_outside(img)
    k = max(3, small.shape[1] // 22) | 1                           # bracelet, cuff and the shadow of the hand are part of it
    grown = cv2.morphologyEx(small, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    grown = cv2.dilate(grown, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    return cv2.resize(grown, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_LINEAR) > 0


def _align(a: np.ndarray, b: np.ndarray):
    """Homography taking `b` onto `a` (SIFT and RANSAC on the paper only), or None."""
    from ..imaging.geometry import paper_mask
    sc = 1600 / a.shape[1]
    ga, gb = (cv2.cvtColor(cv2.resize(x, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY) for x in (a, b))
    masks = [cv2.erode(paper_mask(cv2.cvtColor(x, cv2.COLOR_GRAY2BGR)), np.ones((15, 15), np.uint8)) for x in (ga, gb)]
    sift = cv2.SIFT_create(5000)
    (ka, da), (kb, db) = sift.detectAndCompute(ga, masks[0]), sift.detectAndCompute(gb, masks[1])
    if da is None or db is None:
        return None
    pairs = [m for m, n in (p for p in cv2.BFMatcher().knnMatch(da, db, k=2) if len(p) == 2) if m.distance < 0.75 * n.distance]
    if len(pairs) < MIN_INLIERS:
        return None
    pa, pb = (np.float32([k[i].pt for i in idx]) / sc for k, idx in ((ka, [m.queryIdx for m in pairs]), (kb, [m.trainIdx for m in pairs])))
    H, inl = cv2.findHomography(pb, pa, cv2.RANSAC, 6.0)
    return H if H is not None and int(inl.sum()) >= MIN_INLIERS else None


def _soft_zones(a: np.ndarray, b: np.ndarray, ok: np.ndarray) -> tuple[np.ndarray, float]:
    """Where `b` (aligned to `a`) is clearly sharper than `a`: a weight 0..1 over the picture and the share of the area it covers. Measured by how
    strong the edges of the print are over a stretch of a few lines, so a blank part (no edges in either) is never chosen."""
    sc = 1200 / a.shape[1]
    small = lambda x: cv2.cvtColor(cv2.resize(x, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32)  # noqa: E731
    ga, gb = small(a), small(b)
    edge = lambda g: cv2.GaussianBlur(np.abs(cv2.Laplacian(cv2.GaussianBlur(g, (0, 0), 0.8), cv2.CV_32F, ksize=3)), (0, 0), 14)  # noqa: E731
    ea, eb = edge(ga), edge(gb)
    okk = cv2.resize(ok.astype(np.uint8), (ga.shape[1], ga.shape[0]), interpolation=cv2.INTER_NEAREST) > 0
    okk = cv2.erode(okk.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
    if okk.sum() < 2000:
        return np.zeros(a.shape[:2], np.float32), 0.0
    floor = 0.25 * float(np.percentile(eb[okk], 90))
    soft = okk & (eb > floor) & (eb > 1.6 * (ea + 0.5))
    w = cv2.GaussianBlur(cv2.dilate(soft.astype(np.uint8), np.ones((7, 7), np.uint8)).astype(np.float32), (0, 0), 3.0)
    w = cv2.resize(np.clip(w * 1.3, 0, 1), (a.shape[1], a.shape[0]), interpolation=cv2.INTER_LINEAR)
    return w, float(soft.sum()) / float(okk.sum())


def mend(base: np.ndarray, donors: list[np.ndarray], soft: bool = True) -> tuple[np.ndarray, float | None, float] | None:
    """The best of several shots of one page in one picture: the hand area of `base` is taken from the other shots where they show the print
    free, and the zones where another shot is clearly sharper are taken from it. Returns (picture, share of the hand area filled or None when
    there was no hand, share of the page that came from a sharper shot) or None when nothing could be laid over the base."""
    need = _hand_mask(base)
    out = base.astype(np.float32)
    open_ = need.copy()
    size = (base.shape[1], base.shape[0])
    k = max(5, base.shape[1] // 120) | 1
    used, sharpened = 0, 0.0
    for d in donors:
        H = _align(base, d)
        if H is None:
            continue
        wd = cv2.warpPerspective(d, H, size, flags=cv2.INTER_CUBIC)
        seen = cv2.warpPerspective(np.full(d.shape[:2], 255, np.uint8), H, size) > 250
        dh = cv2.warpPerspective(_hand_mask(d).astype(np.uint8) * 255, H, size) > 0
        ok = seen & ~dh & ~need
        if ok.sum() < 1000:
            continue
        gain = np.median(base[ok].reshape(-1, 3).astype(np.float32) / np.maximum(wd[ok].reshape(-1, 3).astype(np.float32), 1.0), axis=0)   # the light of the other shot
        donor = np.clip(wd.astype(np.float32) * gain, 0, 255)
        take = open_ & seen & ~dh
        if take.sum() >= 0.02 * max(1, open_.sum()) and open_.any():
            w = cv2.GaussianBlur(cv2.dilate(take.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(np.float32), (0, 0), k / 2)[..., None]
            w = np.clip(w * 1.4, 0.0, 1.0) * (seen & ~dh)[..., None]
            out = out * (1 - w) + donor * w
            open_ &= ~take
            used += 1
        if soft:
            sw, share = _soft_zones(np.clip(out, 0, 255).astype(np.uint8), np.clip(donor, 0, 255).astype(np.uint8), ok)
            if share >= 0.02:
                w = (sw * (seen & ~dh & ~need))[..., None]
                out = out * (1 - w) + donor * w
                sharpened += share
                used += 1
    if not used:
        return None
    filled = None if not need.any() else 1.0 - float(open_.sum()) / float(need.sum())
    return np.clip(out, 0, 255).astype(np.uint8), filled, min(1.0, sharpened)


SOFT_MIN = 0.08          # share of the page that must come from a sharper shot before a picture is calculated for that alone


def key_of(group: list[dict]) -> str:
    return "-".join(str(x) for x in sorted(s["id"] for s in group))


def _snapshot(project, ids: list[int]) -> dict:
    """What undo needs: the status of the shots and the place, numbers and settings of their pages."""
    caps = {cid: st for cid, st in project.db.execute(f"SELECT id, status FROM captures WHERE id IN ({','.join('?' * len(ids))})", ids)}
    pages = [{"id": r[0], "capture": r[1], "status": r[2], "sort_key": r[3], "overrides": r[4], "label": r[5]} for r in
             project.db.execute(f"SELECT id, capture_id, status, sort_key, overrides, label FROM pages WHERE capture_id IN ({','.join('?' * len(ids))})", ids)]
    return {"captures": caps, "pages": pages}


def settle(project, group: list[dict], act: bool = True, drop: bool = True) -> dict:
    """One group: look at every shot, decide, and (when `act`) do it. Returns what was found and done."""
    for s in group:
        img = cv2.imread(str(project.root / s["file"]))
        s["covered"], s["hand"] = hand_of(img) if img is not None else (False, 0.0)
    ids = [s["id"] for s in group]
    # the shot that is in the book keeps its seat unless another is clearly sharper (a few percent is no reason to shuffle)
    ranked = sorted(group, key=lambda s: -(s["sharp"] or s["score"]) * (1.15 if s["status"] == "ok" else 1.0))
    base = ranked[0]
    res = {"key": key_of(group), "shots": [{k: s[k] for k in ("id", "status", "covered", "hand", "sharp")} for s in group],
           "keep": base["id"], "mended": None, "restored": False, "set_aside": []}
    free = [s for s in ranked if not s["covered"]]
    keep = free[0] if (base["covered"] and free) else base
    # shots are put aside or taken out of the bin only where they are surely the same page; a weaker likeness may still be calculated together
    # (the alignment itself proves it), but nothing is removed
    sure = all(s.get("link", 1.0) >= SURE for s in group if s is not group[0])
    drop = drop and sure
    done = MD.path_for(project.root, base["id"], project.root / base["file"])
    meta = json.loads(done.with_suffix(".json").read_text(encoding="utf-8")) if done else {}
    if done and meta.get("shots") == ids:                                   # made before from these very shots: not calculated again
        made = (None, meta.get("filled"), float(meta.get("sharpened") or 0.0))
    else:
        base_img = cv2.imread(str(project.root / base["file"]))
        donors = [cv2.imread(str(project.root / s["file"])) for s in group if s is not base]
        made = mend(base_img, [d for d in donors if d is not None]) if base_img is not None else None
    if made:
        hand_ok = made[1] is None or made[1] >= FILLED
        worth = made[1] is not None if base["covered"] else made[2] >= SOFT_MIN        # a covered base must be mended; a free one only for the zones
        if hand_ok and worth:
            keep = base
            res["mended"] = {"filled": None if made[1] is None else round(made[1], 2), "sharpened": round(made[2], 2), "from": [s["id"] for s in group if s is not base]}
            if act and made[0] is not None:
                _write_mend(project, base, made[0], ids, made[1], made[2])
    res["keep"] = keep["id"]
    if not act:
        return res
    res["before"] = _snapshot(project, ids)
    kept = next(s for s in group if s["id"] == res["keep"])
    if not sure:
        return res                                           # a calculated picture may stand, but nothing is moved, taken out or put aside
    if kept["status"] != "ok":
        project.restore_capture(kept["id"])
        res["restored"] = True
    if drop:
        active = [s for s in group if s["status"] == "ok" and s["id"] != kept["id"]]
        if active and (res["restored"] or kept["status"] == "ok"):
            _take_place(project, kept, active)
        for s in group:
            if s["id"] != kept["id"] and s["status"] in ("ok",):
                project.trash_capture(s["id"])
                res["set_aside"].append(s["id"])
    return res


def _take_place(project, kept: dict, others: list[dict]) -> None:
    """The shot that stays takes over the place, the numbers and what was set by hand of the first active shot of the page."""
    pages = project.pages()
    first = next((s for s in others if any(p.capture_id == s["id"] for p in pages)), None)
    if first is None:
        return
    theirs = [p for p in pages if p.capture_id == first["id"]]
    mine = [p for p in project.db.execute("SELECT id, part FROM pages WHERE capture_id=? ORDER BY id", (kept["id"],)).fetchall()]
    for (pid, part), gone in zip(mine, sorted(theirs, key=lambda p: p.part)):
        project.db.execute("UPDATE pages SET sort_key=?, overrides=?, label=? WHERE id=?", (gone.sort_key, json.dumps(gone.overrides), gone.label, pid))


def _write_mend(project, base: dict, img: np.ndarray, ids: list[int], filled: float | None, sharpened: float) -> None:
    d = MD.dir_of(project.root)
    d.mkdir(parents=True, exist_ok=True)
    out = d / f"s{base['id']:06d}.jpg"
    cv2.imwrite(str(out), img, [cv2.IMWRITE_JPEG_QUALITY, 95])
    st = (project.root / base["file"]).stat()
    meta = {"base_size": st.st_size, "base_mtime": int(st.st_mtime), "shots": ids, "made": time.time(),
            "filled": None if filled is None else round(filled, 3), "sharpened": round(sharpened, 3)}
    out.with_suffix(".json").write_text(json.dumps(meta), encoding="utf-8")


def _load(project) -> dict:
    try:
        return json.loads((project.root / "cache" / "survey.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _locks(project) -> set[str]:
    try:
        return set(json.loads((project.root / "cache" / "survey_locks.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return set()


def run(project, act: bool = True) -> dict:
    """The survey of the whole book (cache/survey.json). With `act` False only looks and writes the map. Duplicates are put aside only
    when the project setting `drop_duplicates` is on; restoring and mending always happen, they lose nothing. A group the user took back
    (`undo`) is left as it is."""
    out = {"groups": [], "restored": 0, "mended": 0, "set_aside": 0}
    try:
        drop = bool(project.setting("drop_duplicates"))
        if not project.setting("page_identity"):                  # look-alike sheets (forms, receipts) must never be taken for the same page
            out["acted"], out["skipped"] = False, "page identity is off for this project"
            (project.root / "cache" / "survey.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
            return out
        if project.setting("repair_mode") == "ask":              # the user wants to be asked before anything is changed: the map only
            act = False
        out["acted"] = act
        prev = {g["key"]: g for g in _load(project).get("groups", []) if g.get("key")}
        locked = _locks(project)
        for g in groups(project):
            key = key_of(g)
            r = settle(project, g, act=act and key not in locked, drop=drop)
            if key in locked:
                r["locked"] = True
            old = prev.get(key)
            if act and old and old.get("before") and not r["restored"] and not r["set_aside"] and not old.get("undone"):
                r["before"], r["restored"], r["set_aside"] = old["before"], old["restored"], old["set_aside"]      # done in an earlier run: the way back stays
            if old and old.get("undone"):
                r["undone"] = True
            out["groups"].append(r)
            out["restored"] += int(r["restored"])
            out["mended"] += int(bool(r["mended"]))
            out["set_aside"] += len(r["set_aside"])
        if act and (out["restored"] or out["set_aside"]):
            project.rebuild_pages_dir()
        (project.root / "cache" / "survey.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:  # noqa: BLE001 - the survey helps, it never stops a run
        swallowed("survey.run")
    return out


def undo(project, key: str) -> dict:
    """Takes one group back as it was before the survey touched it (status of the shots, place and numbers of the pages) and removes the
    calculated picture; the group is left alone from then on."""
    data = _load(project)
    g = next((x for x in data.get("groups", []) if x.get("key") == key), None)
    if g is None or not g.get("before"):
        raise ValueError("Nothing to take back for this page")
    before = g["before"]
    for cid, status in before["captures"].items():
        project.db.execute("UPDATE captures SET status=? WHERE id=?", (status, int(cid)))
    for pg in before["pages"]:
        project.db.execute("UPDATE pages SET status=?, sort_key=?, overrides=?, label=? WHERE id=?", (pg["status"], pg["sort_key"], pg["overrides"], pg["label"], pg["id"]))
    for f in MD.dir_of(project.root).glob(f"s{g['keep']:06d}.*"):
        f.unlink(missing_ok=True)
    project.rebuild_pages_dir()
    g.update(undone=True, restored=False, set_aside=[], mended=None)
    data["restored"] = sum(int(x["restored"]) for x in data["groups"])
    data["set_aside"] = sum(len(x["set_aside"]) for x in data["groups"])
    data["mended"] = sum(int(bool(x["mended"])) for x in data["groups"])
    (project.root / "cache" / "survey.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    (project.root / "cache" / "survey_locks.json").write_text(json.dumps(sorted(_locks(project) | {key})), encoding="utf-8")
    return g


def lines(root: Path) -> list[str]:
    """For the quality report."""
    try:
        d = json.loads((Path(root) / "cache" / "survey.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not d.get("groups"):
        return []
    if d.get("acted") is False:
        return [f"- Survey of the shots: {len(d['groups'])} pages were photographed more than once; nothing was changed (repair mode ask: `jbs repair` shows them)"]
    md = [f"- Survey of the shots: {len(d['groups'])} pages were photographed more than once; "
          f"{d['restored']} better shot(s) taken out of the bin, {d['set_aside']} put aside, {d['mended']} calculated from several shots"]
    for g in d["groups"]:
        if g.get("mended") or g.get("restored"):
            m = g.get("mended")
            what = ", ".join(x for x in (f"hand area filled to {m['filled'] * 100:.0f} %" if m and m.get("filled") is not None else "",
                                         f"{m['sharpened'] * 100:.0f} % of the page taken from a sharper shot" if m and m.get("sharpened") else "") if x)
            md.append(f"  - shots {', '.join(str(s['id']) for s in g['shots'])}: "
                      + (f"calculated into one ({what})" if m else f"shot {g['keep']} taken out of the bin (the others had a hand over the print or were softer)"))
    return md
