"""Which page is this? Identity by content: a compact fingerprint (the strongest image features of the book) of every
capture, kept in the project, so that a new capture can be compared with ALL earlier ones, not only the last. This is what
makes paging back and forth, retakes and second shots safe: the same page is recognised wherever it lies in the book."""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from .presence import _features, one_to_one

N_FEATURES = 400
SURE = 0.25              # only from here on a capture is replaced or left out: keeping a duplicate is harmless, losing a page is not
SAME = 0.12              # share of features found again, consistently placed: the same page (different pages stay below 0.03)


def fingerprint(img: np.ndarray) -> dict | None:
    kp, des = _features(img)
    if des is None or len(kp) < 40:
        return None
    order = np.argsort([-k.response for k in kp])[:N_FEATURES]
    return {"pts": np.float32([kp[i].pt for i in order]), "desc": np.clip(des[order], 0, 255).astype(np.uint8)}


def _could_match(q: np.ndarray, q2: np.ndarray, desc: np.ndarray) -> bool:
    """Whether match() can reach SAME at all: its consistent pairs are a part of the features that pass the ratio test,
    and counting those is one matrix product - many times faster than the matcher."""
    d = desc.astype(np.float32)
    far = q2[:, None] + np.einsum("ij,ij->i", d, d)[None, :] - 2.0 * (q @ d.T)       # squared distances
    best = np.partition(far, 1, axis=1)
    passed = best[:, 0] < 0.49 * best[:, 1]                                         # 0.49: the 0.7 ratio, squared
    passing = len(np.unique(far.argmin(axis=1)[passed]))                             # one per feature over there
    return passing >= max(10, SAME * min(len(q), len(d)))


def match(a: dict | None, b: dict | None) -> float:
    """Share (0..1) of the features of the smaller fingerprint that the other one shows again at consistent places."""
    if not a or not b:
        return 0.0
    pairs = one_to_one(a["desc"].astype(np.float32), b["desc"].astype(np.float32))
    if len(pairs) < 10:
        return 0.0
    src = np.float32([a["pts"][m.queryIdx] for m in pairs])
    dst = np.float32([b["pts"][m.trainIdx] for m in pairs])
    _, inliers = cv2.findHomography(src, dst, cv2.RANSAC, 12.0)
    return float(inliers.sum() / min(len(a["pts"]), len(b["pts"]))) if inliers is not None else 0.0


class FingerprintStore:
    """The fingerprints of a project, one small file per capture in cache/fp/.

    Two-level cache (memory and compressed .npz files) for the image features that identify a page.
    """

    def __init__(self, root: Path):
        self.dir = Path(root) / "cache" / "fp"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.mem: dict[int, dict | None] = {}

    def _path(self, cid: int) -> Path:
        return self.dir / f"s{cid:06d}.npz"

    def put(self, cid: int, fp: dict | None):
        self.mem[cid] = fp
        if fp:
            np.savez_compressed(self._path(cid), pts=fp["pts"], desc=fp["desc"])

    def get(self, cid: int) -> dict | None:
        if cid in self.mem:
            return self.mem[cid]
        f = self._path(cid)
        fp = None
        if f.exists():
            try:
                d = np.load(f)
                fp = {"pts": d["pts"], "desc": d["desc"]}
            except Exception:  # noqa: BLE001
                fp = None
        self.mem[cid] = fp
        return fp

    def known(self) -> list[int]:
        return sorted(int(f.stem[1:]) for f in self.dir.glob("s*.npz"))

    def find(self, fp: dict | None, cids: list[int] | None = None, exclude: set[int] | None = None) -> tuple[int | None, float]:
        """The earlier capture that shows the same page: (capture id, score) of the best match above SAME, else (None, best score)."""
        best, score = None, 0.0
        q = None if fp is None else fp["desc"].astype(np.float32)
        q2 = None if q is None else np.einsum("ij,ij->i", q, q)
        ids = [c for c in (cids if cids is not None else self.known()) if not (exclude and c in exclude)]
        stored = [(c, o) for c, o in ((c, self.get(c)) for c in ids) if o is not None and len(o["desc"]) >= 2] if q is not None else []
        with ThreadPoolExecutor(max(1, min(8, os.cpu_count() or 1))) as pool:            # the matrix products run side by side
            near = list(pool.map(lambda x: _could_match(q, q2, x[1]["desc"]), stored))
        for (cid, other), maybe in zip(stored, near):
            if not maybe:
                continue
            s = match(fp, other)
            if s > score:
                best, score = cid, s
        return (best, score) if score >= SAME else (None, score)


OTHER_VIEW = 0.1         # share of the frame: the paper takes up this much more or less - unfolded, another flap, not a retake


def other_view(a: float | None, b: float | None) -> bool:
    return a is not None and b is not None and abs(a - b) > OTHER_VIEW


def judge(p, ident: FingerprintStore, fp: dict | None, new_score: float, coverage: float | None = None) -> dict:
    """The decision both ways of getting pages into a book share (live scan and import): is this picture a page that is
    already there? verdict: "new" | "replace" (same page, the new shot is better) | "drop" (same page, not better).
    Also returns scan (capture id), position (1-based, or None), match, old_score."""
    import json
    cid, score = ident.find(fp)
    out = {"verdict": "new", "scan": cid, "position": None, "match": float(score), "old_score": 0.0}
    if cid is None or score < SURE:
        return out
    row = p.db.execute("SELECT status, info FROM captures WHERE id=?", (cid,)).fetchone()
    if not row or row["status"] != "ok":
        return out
    try:
        info = json.loads(row["info"] or "{}")
        old = info.get("report") or {}
        out["old_score"] = float(old.get("score") or 0.0)
    except (ValueError, TypeError):
        info, old = {}, {}
    # a shot somebody took on purpose is never taken out by the automatic mode, and another view of a fold-out is not the same page
    if info.get("trigger") == "manual" or other_view(old.get("coverage"), coverage):
        return out
    out["position"] = next((i for i, q in enumerate(p.pages(), 1) if q.capture_id == cid), None)
    out["verdict"] = "replace" if new_score > out["old_score"] * 1.05 + 1.0 else "drop"
    return out
