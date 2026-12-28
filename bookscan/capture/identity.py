"""Which page is this? Identity by content: a compact fingerprint (the strongest image features of the book) of every
capture, kept in the project, so that a new capture can be compared with ALL earlier ones, not only the last. This is what
makes paging back and forth, retakes and second shots safe: the same page is recognised wherever it lies in the book."""
from __future__ import annotations

import hashlib
import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from .presence import _features, one_to_one

N_FEATURES = 400
WIDTH = 1150             # the picture is compared at this width, slightly smoothed: a soft shot still shows the same page
SURE = 0.34              # only from here on a capture is replaced or left out: keeping a duplicate is harmless, losing a page is not. Measured 2026-12-28 on three books: second shots of a
                         # page 0.40 to 0.81 (also with a hand across it), different pages that show the same program windows up to 0.28 (at 0.25 a page of screenshots was taken for the one before it)
SAME = 0.12              # share of features found again, consistently placed: the same page (different pages stay below 0.03)


def fingerprint(img: np.ndarray, colour: bool = False) -> dict | None:
    if img.shape[1] > WIDTH:
        img = cv2.resize(img, (WIDTH, round(img.shape[0] * WIDTH / img.shape[1])), interpolation=cv2.INTER_AREA)
    kp, des = _features(cv2.GaussianBlur(img, (0, 0), 1.0), colour)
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


_PAIRS: dict = {}          # (id of a, id of b) -> (a, b, answer): one pair is asked several times in a row (the share, then each half); a and b are kept so that their ids stay theirs


def _inliers(a: dict | None, b: dict | None):
    """(the features of `a` that `b` shows again at consistent places, as indices) or None."""
    if not a or not b:
        return None
    hit = _PAIRS.get((id(a), id(b)))
    if hit is not None and hit[0] is a and hit[1] is b:
        return hit[2]
    out = _inliers_of(a, b)
    if len(_PAIRS) > 3000:
        _PAIRS.clear()
    _PAIRS[(id(a), id(b))] = (a, b, out)
    return out


def _inliers_of(a: dict, b: dict):
    pairs = one_to_one(a["desc"].astype(np.float32), b["desc"].astype(np.float32))
    if len(pairs) < 10:
        return None
    src = np.float32([a["pts"][m.queryIdx] for m in pairs])
    dst = np.float32([b["pts"][m.trainIdx] for m in pairs])
    _, inliers = cv2.findHomography(src, dst, cv2.RANSAC, 12.0)
    if inliers is None:
        return None
    return [pairs[i].queryIdx for i in range(len(pairs)) if inliers[i]]


def match(a: dict | None, b: dict | None) -> float:
    """Share (0..1) of the features of the smaller fingerprint that the other one shows again at consistent places."""
    hit = _inliers(a, b)
    return float(len(hit) / min(len(a["pts"]), len(b["pts"]))) if hit else 0.0


HALF_MIN_FEATURES = 40     # a half with fewer features (a blank page, a picture) cannot be judged on its own
HALF_SAME, HALF_NEW = 0.2, 0.04


def halves(a: dict | None, b: dict | None) -> tuple[float, float] | None:
    """(left, right): the share of the features of each half of `a` that `b` shows again. None where a half has too few features
    to tell. The halves are the two pages of an open book: one of them may be a page that is already there while the other is new
    (a leaf that was turned, a shot that still shows one page of the one before)."""
    if not a or len(a["pts"]) < 2 * HALF_MIN_FEATURES:
        return None
    xs = a["pts"][:, 0]
    mid = float(xs.min() + xs.max()) / 2
    left = xs < mid
    if left.sum() < HALF_MIN_FEATURES or (~left).sum() < HALF_MIN_FEATURES:
        return None
    hit = set(_inliers(a, b) or [])
    got = np.zeros(len(xs), bool)
    got[list(hit)] = True
    return float(got[left].sum() / left.sum()), float(got[~left].sum() / (~left).sum())


def half_repeat(a: dict | None, b: dict | None) -> str | None:
    """"left" or "right" when only that half of `a` is a page that `b` shows, the other half is not: a new page that stands beside an old one."""
    h = halves(a, b)
    if h is None:
        return None
    if h[0] >= HALF_SAME and h[1] <= HALF_NEW:
        return "left"
    if h[1] >= HALF_SAME and h[0] <= HALF_NEW:
        return "right"
    return None


class FingerprintStore:
    """The fingerprints of a project, one small file per capture in cache/fp2/. Those of the earlier method (cache/fp/) do
    not compare with these: they are made again from the raw picture, in the background and when first asked for.

    Two-level cache (memory and compressed .npz files) for the image features that identify a page.
    """

    def __init__(self, root: Path):
        self.root = Path(root)
        self.dir, self.old = self.root / "cache" / "fp2", self.root / "cache" / "fp"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.mem: dict[int, dict | None] = {}
        self._pairs: dict | None = None
        self._dirty = False
        self._making = threading.Lock()
        if any(self.old.glob("s*.npz")):
            threading.Thread(target=self._convert, daemon=True).start()

    def _convert(self):
        for f in sorted(self.old.glob("s*.npz")):
            try:
                self.get(int(f.stem[1:]))
            except Exception:  # noqa: BLE001 (a book that was moved away meanwhile)
                return

    def _path(self, cid: int) -> Path:
        return self.dir / f"s{cid:06d}.npz"

    def put(self, cid: int, fp: dict | None):
        self.mem[cid] = fp
        if fp:
            tmp = self.dir / f"tmp{cid}.npz"
            np.savez_compressed(tmp, pts=fp["pts"], desc=fp["desc"])
            os.replace(tmp, self._path(cid))

    def get(self, cid: int) -> dict | None:
        if cid in self.mem:
            return self.mem[cid]
        f = self._path(cid)
        fp = None
        if not f.exists() and (self.old / f.name).exists():
            with self._making:
                raw = next(self.root.glob(f"raw/*/s{cid:06d}_*.jpg"), None)
                if not f.exists() and (self.old / f.name).exists() and raw is not None:
                    img = cv2.imread(str(raw))
                    if img is not None:
                        self.put(cid, fingerprint(img))
                    (self.old / f.name).unlink(missing_ok=True)
        if f.exists():
            try:
                d = np.load(f)
                fp = {"pts": d["pts"], "desc": d["desc"]}
            except Exception:  # noqa: BLE001
                fp = None
        self.mem[cid] = fp
        return fp

    @staticmethod
    def _mark(fp: dict | None) -> str:
        return hashlib.md5(fp["desc"].tobytes()).hexdigest()[:10] if fp else ""

    def pair(self, a_id: int, b_id: int, a: dict | None, b: dict | None) -> float:
        """match(a, b), remembered in cache/fp2/pairs.json between runs: two captures that did not change are not compared again at every check (a book of 800 pages is
        about 5000 comparisons, a few milliseconds each). A pair is made again if the fingerprint of one of the two changed."""
        if not a or not b:
            return 0.0
        if self._pairs is None:
            try:
                d = json.loads((self.dir / "pairs.json").read_text())
                self._pairs = d if isinstance(d, dict) else {}
            except (OSError, ValueError):
                self._pairs = {}
        ka, kb = self._mark(a), self._mark(b)
        rec = self._pairs.get(f"{a_id}:{b_id}")
        if rec and rec[0] == ka and rec[1] == kb:
            return float(rec[2])
        score = match(a, b)
        self._pairs[f"{a_id}:{b_id}"] = [ka, kb, score]
        self._dirty = True
        return score

    def flush(self):
        if self._pairs is not None and self._dirty:
            try:
                tmp = self.dir / "pairs.tmp"
                tmp.write_text(json.dumps(self._pairs))
                os.replace(tmp, self.dir / "pairs.json")
                self._dirty = False
            except OSError:
                pass

    def known(self) -> list[int]:
        return sorted({int(f.stem[1:]) for d in (self.dir, self.old) for f in d.glob("s*.npz")})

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
    row = p.db.execute("SELECT status, info, file FROM captures WHERE id=?", (cid,)).fetchone()
    if not row or row["status"] != "ok":
        return out
    half = half_repeat(fp, ident.get(cid))
    if half:                         # one page of the shot is there already, the other is not: nothing may be taken out, a whole capture would lose that page
        out["half"] = half
        out["position"] = next((i for i, q in enumerate(p.pages(), 1) if q.capture_id == cid), None)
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
    if out["verdict"] == "drop" and _hand_on_old(p, row["file"]):
        out["old_score"] *= OCCLUDED_OLD        # the earlier shot has a hand over the print: the quality score does not see that, the new one is the better page
        out["verdict"] = "replace" if new_score > out["old_score"] * 1.05 + 1.0 else "drop"
        out["old_had_hand"] = True
    return out


OCCLUDED_OLD = 0.5      # an earlier shot with a hand on the text counts only this much


def _hand_on_old(p, file) -> bool:
    """Does the earlier shot of this page show a hand over the print? (Looked at only when the new shot would be turned away.)"""
    try:
        import cv2
        from .presence import hand_blocks
        img = cv2.imread(str(p.root / file))
        return img is not None and bool(hand_blocks(img)[0])
    except Exception:  # noqa: BLE001
        return False


def _stat(path: Path) -> list:
    try:
        st = path.stat()
        return [st.st_size, st.st_mtime_ns]
    except OSError:
        return [0, 0]


def repeated_pages_of(project, pages: list, near: int = 8) -> dict[int, int]:
    """Pages that show a page photographed shortly before (a second shot that stayed in the book): index of the page ->
    index of the first one. Compared by the whole capture, so both halves of a double page repeat together. They stay in
    the book; page numbering just does not count them."""
    import cv2

    store = FingerprintStore(project.root)
    order, at = [], {}
    for i, p in enumerate(pages):
        if p.capture_id not in at:
            at[p.capture_id] = {}
            order.append((p.capture_id, p.file))
        at[p.capture_id][p.part] = i
    # the answer only changes with the captures (order, the parts of each, the raw files): kept, the comparison of every capture with its neighbours is not done again at each export
    memo = project.root / "cache" / "repeats.json"
    stamp = hashlib.sha1(json.dumps([near, SURE, SAME, WIDTH, N_FEATURES, [(c, f, sorted(at[c].items()), _stat(project.root / f)) for c, f in order]]).encode()).hexdigest()
    try:
        kept = json.loads(memo.read_text(encoding="utf-8"))
        if kept.get("stamp") == stamp:
            return {int(i): int(j) for i, j in kept["repeats"].items()}
    except (OSError, ValueError, KeyError, AttributeError):
        pass
    first: dict[int, int] = {}                     # repeated capture -> the capture it repeats
    for n, (cid, file) in enumerate(order):
        for other, path in order[max(0, n - near): n + 1]:
            if store.get(other) is None:
                img = cv2.imread(str(project.root / path))
                if img is not None:
                    store.put(other, fingerprint(img))
        before = [first.get(c, c) for c, _ in order[max(0, n - near): n]]
        same, share = store.find(store.get(cid), cids=list(dict.fromkeys(before)))
        if same is not None and share >= SURE and set(at[same]) == set(at[cid]):
            first[cid] = same
    found = {i: at[old][part] for cid, old in first.items() for part, i in at[cid].items()}
    try:
        memo.write_text(json.dumps({"stamp": stamp, "repeats": {str(i): j for i, j in found.items()}}), encoding="utf-8")
    except OSError:
        pass
    return found
