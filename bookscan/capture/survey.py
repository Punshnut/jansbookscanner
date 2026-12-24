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
from .identity import SURE, FingerprintStore, fingerprint, match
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
            if match(store.get(s["id"]), store.get(o["id"])) >= SURE:
                parent[root_of(s["id"])] = root_of(o["id"])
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


def mend(base: np.ndarray, donors: list[np.ndarray]) -> tuple[np.ndarray, float] | None:
    """The hand area of `base` taken from the other shots where they show the print free. Returns (picture, share of the hand area that
    could be filled) or None when nothing could be laid over the base."""
    need = _hand_mask(base)
    if not need.any():
        return None
    out = base.astype(np.float32)
    open_ = need.copy()
    size = (base.shape[1], base.shape[0])
    k = max(5, base.shape[1] // 120) | 1
    used = 0
    for d in donors:
        if not open_.any():
            break
        H = _align(base, d)
        if H is None:
            continue
        wd = cv2.warpPerspective(d, H, size, flags=cv2.INTER_CUBIC)
        seen = cv2.warpPerspective(np.full(d.shape[:2], 255, np.uint8), H, size) > 250
        dh = cv2.warpPerspective(_hand_mask(d).astype(np.uint8) * 255, H, size) > 0
        take = open_ & seen & ~dh
        if take.sum() < 0.02 * open_.sum():
            continue
        ok = seen & ~dh & ~need
        if ok.sum() < 1000:
            continue
        gain = np.median(base[ok].reshape(-1, 3).astype(np.float32) / np.maximum(wd[ok].reshape(-1, 3).astype(np.float32), 1.0), axis=0)   # the light of the other shot
        w = cv2.GaussianBlur(cv2.dilate(take.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(np.float32), (0, 0), k / 2)[..., None]
        w = np.clip(w * 1.4, 0.0, 1.0) * (seen & ~dh)[..., None]
        out = out * (1 - w) + np.clip(wd.astype(np.float32) * gain, 0, 255) * w
        open_ &= ~take
        used += 1
    if not used:
        return None
    return np.clip(out, 0, 255).astype(np.uint8), 1.0 - float(open_.sum()) / float(need.sum())


def settle(project, group: list[dict], act: bool = True, drop: bool = True) -> dict:
    """One group: look at every shot, decide, and (when `act`) do it. Returns what was found and done."""
    for s in group:
        img = cv2.imread(str(project.root / s["file"]))
        s["covered"], s["hand"] = hand_of(img) if img is not None else (False, 0.0)
    ids = [s["id"] for s in group]
    # the shot that is in the book keeps its seat unless another is clearly sharper (a few percent is no reason to shuffle)
    ranked = sorted(group, key=lambda s: -(s["sharp"] or s["score"]) * (1.15 if s["status"] == "ok" else 1.0))
    base = ranked[0]
    res = {"shots": [{k: s[k] for k in ("id", "status", "covered", "hand", "sharp")} for s in group], "keep": base["id"], "mended": None, "restored": False, "set_aside": []}
    free = [s for s in ranked if not s["covered"]]
    if base["covered"]:
        keep = free[0] if free else base
        made = None
        done = MD.path_for(project.root, base["id"], project.root / base["file"])
        meta = json.loads(done.with_suffix(".json").read_text(encoding="utf-8")) if done else {}
        if done and meta.get("shots") == ids and meta.get("filled"):          # made before from these very shots: not calculated again
            made = (None, float(meta["filled"]))
        else:
            base_img = cv2.imread(str(project.root / base["file"]))
            donors = [cv2.imread(str(project.root / s["file"])) for s in group if s is not base]
            made = mend(base_img, [d for d in donors if d is not None]) if base_img is not None else None
        if made and made[1] >= FILLED:
            keep, res["mended"] = base, {"filled": round(made[1], 2), "from": [s["id"] for s in group if s is not base]}
            if act and made[0] is not None:
                _write_mend(project, base, made[0], ids, made[1])
        res["keep"] = keep["id"]
    else:
        keep = base
    if not act:
        return res
    kept = next(s for s in group if s["id"] == res["keep"])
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


def _write_mend(project, base: dict, img: np.ndarray, ids: list[int], filled: float) -> None:
    d = MD.dir_of(project.root)
    d.mkdir(parents=True, exist_ok=True)
    out = d / f"s{base['id']:06d}.jpg"
    cv2.imwrite(str(out), img, [cv2.IMWRITE_JPEG_QUALITY, 95])
    st = (project.root / base["file"]).stat()
    out.with_suffix(".json").write_text(json.dumps({"base_size": st.st_size, "base_mtime": int(st.st_mtime), "shots": ids, "filled": round(filled, 3), "made": time.time()}), encoding="utf-8")


def run(project, act: bool = True) -> dict:
    """The survey of the whole book (cache/survey.json). With `act` False only looks and writes the map. Duplicates are put aside only
    when the project setting `drop_duplicates` is on; restoring and mending always happen, they lose nothing."""
    out = {"groups": [], "restored": 0, "mended": 0, "set_aside": 0}
    try:
        drop = bool(project.setting("drop_duplicates"))
        if project.setting("repair_mode") == "ask":              # the user wants to be asked before anything is changed: the map only
            act = False
        out["acted"] = act
        for g in groups(project):
            r = settle(project, g, act=act, drop=drop)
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
            md.append(f"  - shots {', '.join(str(s['id']) for s in g['shots'])}: " + ("calculated into one (hand area filled to "
                      f"{g['mended']['filled'] * 100:.0f} %)" if g.get("mended") else f"shot {g['keep']} taken out of the bin (the others had a hand over the print or were softer)"))
    return md
