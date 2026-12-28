"""Import of existing photos (JPEG and other picture files) into a project, as if they had been scanned.

Two steps, so nothing happens by surprise:
  plan(...)     looks at the files (readable? size, layout, exact copies, already imported) and returns a list the user can check
  run(...)      stores the accepted files as captures, in the chosen order; by content the same page is only taken once

Raw files are never changed: a JPEG without a rotation tag is stored byte for byte, anything else is converted to JPEG once.
The pipeline treats the imported captures like scanned ones (dewarping, cleaning, OCR, checks, export)."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

from ..core.project import EXTRA, OUTSIDE, Project
from .identity import FingerprintStore, fingerprint, judge

from .readers import EXT, heic_available, read_all
MIN_SIDE = 700                      # smaller pictures are too small to read a page from
LANDSCAPE = 1.15                    # width / height from which a picture counts as an open double page
ORDERS = ("name", "date")


def natural_key(p: Path):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", p.name)]


def collect(paths: list[str | Path]) -> list[Path]:
    """Files from files and folders (folders are searched recursively; hidden files are ignored)."""
    out: list[Path] = []
    for raw in paths:
        p = Path(str(raw)).expanduser()
        if p.is_dir():
            out += [f for f in p.rglob("*") if f.is_file() and f.suffix.lower() in EXT and not any(x.startswith(".") for x in f.relative_to(p).parts)]
        elif p.is_file() and p.suffix.lower() in EXT:
            out.append(p)
        elif not p.exists():
            raise FileNotFoundError(f"Not found: {p}")
    seen, uniq = set(), []
    for f in out:
        r = f.resolve()
        if r not in seen:
            seen.add(r)
            uniq.append(f)
    return uniq


def order_files(files: list[Path], order: str = "name") -> list[Path]:
    if order == "date":
        return sorted(files, key=lambda f: (f.stat().st_mtime, natural_key(f)))
    return sorted(files, key=lambda f: (str(f.parent).lower(), natural_key(f)))


def sha1(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as fh:
        for blk in iter(lambda: fh.read(1 << 20), b""):
            h.update(blk)
    return h.hexdigest()


def _size(path: Path) -> list[tuple[int, int]] | None:
    """(w, h) of every picture in the file as shown (rotation tag applied); None if nothing can be read."""
    try:
        return [(i.shape[1], i.shape[0]) for i in read_all(path)]
    except Exception:  # noqa: BLE001
        return None


def thumbnail(path: Path, width: int = 120) -> bytes:
    """Small JPEG of a picture file (first page of a PDF or TIFF) for the preview list."""
    img = read_all(path)[0]
    h = max(1, int(img.shape[0] * width / img.shape[1]))
    return cv2.imencode(".jpg", cv2.resize(img, (width, h), interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 70])[1].tobytes()


def known_hashes(p: Project) -> set[str]:
    out = set()
    for (info,) in p.db.execute("SELECT info FROM captures"):
        try:
            h = json.loads(info or "{}").get("source_sha1")
        except ValueError:
            h = None
        if h:
            out.add(h)
    return out


def pick_layout(w: int, h: int, wanted: str) -> str:
    if wanted in ("double", "single"):
        return wanted
    return "double" if w / h >= LANDSCAPE else "single"


def plan(p: Project, paths: list, layout: str = "auto", order: str = "name") -> dict:
    """Items for the preview, one per picture (a multi-page TIFF or a PDF gives several).
    status: new | copy (same file twice in the list) | imported (already in the project) | unreadable | small.

    Side-effect free dry run that classifies every picture before anything is written.
    """
    files = order_files(collect(paths), order)
    have = known_hashes(p)
    seen: set[str] = set()
    items = []
    for f in files:
        base = {"file": str(f), "bytes": f.stat().st_size}
        try:
            sizes = _size(f)
            h = sha1(f)
        except OSError:
            sizes, h = None, ""
        if not sizes:
            items.append({**base, "name": f.name, "status": "unreadable", "layout": None, "w": 0, "h": 0, "index": 0})
            continue
        for n, (w, hh) in enumerate(sizes):
            key = h if len(sizes) == 1 else f"{h}:{n}"
            status = "small" if min(w, hh) < MIN_SIDE else "imported" if key in have else "copy" if key in seen else "new"
            seen.add(key)
            items.append({**base, "name": f.name if len(sizes) == 1 else f"{f.name} ({n + 1})", "status": status, "w": w, "h": hh,
                          "layout": pick_layout(w, hh, layout), "sha1": key, "index": n})
    count = {}
    for it in items:
        count[it["status"]] = count.get(it["status"], 0) + 1
    return {"items": items, "counts": count, "layout": layout, "order": order,
            "pages": sum((2 if i["layout"] == "double" else 1) for i in items if i["status"] == "new"),
            "heic": heic_available()}


def store(p: Project, ident: FingerprintStore, sid: int, img: np.ndarray, it: dict, layout: str, skip_same: bool, after: int | None,
          kind: str, raw_file: bytes | None, trigger: str = "import") -> dict:
    """Puts one picture into the book. The same decisions as in a live scan: by content the page is new, replaces an earlier
    shot of it (better quality), or is dropped. Returns {"verdict", "scan", "pages", ...}.

    Single-picture ingest: quality report, content fingerprint verdict, then add or replace the capture.
    """
    try:
        from . import quality as Q
        report = Q.analyze(img)
        rep, score = report.as_dict(), report.score
    except Exception:  # noqa: BLE001
        rep, score = None, 90.0
    fp = fingerprint(img) if (skip_same and kind == "page") else None
    replace_pos, verdict = None, "new"
    if fp is not None:
        j = judge(p, ident, fp, score)
        if j["verdict"] == "drop":
            return {"verdict": "same_page", "scan": j["scan"], "match": round(j["match"], 3), "old_score": j["old_score"], "new_score": score}
        if j["verdict"] == "replace" and j["position"]:
            replace_pos, verdict = j["position"], "replaced"
    raw = raw_file
    if raw is None or _raw_size(raw) != (img.shape[1], img.shape[0]):
        raw = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 98])[1].tobytes()          # not a plain JPEG, or turned by a tag
    lay = "single" if kind in (*OUTSIDE, *EXTRA) else pick_layout(img.shape[1], img.shape[0], layout)
    info = {"imported": it["name"], "source_sha1": it.get("sha1"), "trigger": trigger, "report": rep,
            "flat_source": bool(rep and len(rep.get("touches") or []) >= 3)}
    cid, pids = p.add_capture(raw, sid, "manual", lay, info, after_position=None if replace_pos else after, replace_position=replace_pos)
    if fp is not None:
        ident.put(cid, fp)
    return {"verdict": verdict, "scan": cid, "pages": len(pids), "score": score}


def run(p: Project, items: list[dict], layout: str = "auto", skip_same: bool = True, after: int | None = None,
        progress: Callable[[str, int, int], None] | None = None, kind: str = "page", first_cover: bool = False) -> dict:
    """Stores the items whose status is 'new' (in list order). skip_same: a picture of a page already in the book is left out,
    unless it is clearly better - then it replaces the old shot (like a retake during scanning).

    Sequential import with the same duplicate logic as a live scan. Only the last decoded file is cached, to keep
    memory flat with large multi-page inputs.
    """
    todo = [i for i in items if i.get("status") == "new"]
    skip_same = skip_same and bool(p.setting("page_identity"))          # forms and letters look alike: documents keep them all
    ident = FingerprintStore(p.root)
    sid = p.start_session("import", layout if layout != "auto" else "double", "imported from files")
    out = {"imported": 0, "replaced": 0, "same_page": [], "failed": [], "captures": []}
    pos = after
    cache: dict[str, list[np.ndarray]] = {}
    try:
        for n, it in enumerate(todo, 1):
            if progress:
                progress(f"importing {it['name']}", n - 1, len(todo))
            f = Path(it["file"])
            try:
                if it["file"] not in cache:
                    cache.clear()
                    cache[it["file"]] = read_all(f)
                img = cache[it["file"]][it.get("index", 0)]
                raw = f.read_bytes() if f.suffix.lower() in (".jpg", ".jpeg", ".jpe", ".jfif") and len(cache[it["file"]]) == 1 else None
                k_now = "cover" if (first_cover and n == 1) else kind
                r = store(p, ident, sid, img, it, layout, skip_same, pos, k_now, raw)
                if r["verdict"] == "same_page":
                    out["same_page"].append({"name": it["name"], **{k: r[k] for k in ("scan", "match")}})
                    continue
                if r["verdict"] == "replaced":
                    out["replaced"] += 1
                elif pos is not None:
                    pos += r["pages"]
                out["imported"] += 1
                out["captures"].append(r["scan"])
            except Exception as e:  # noqa: BLE001
                out["failed"].append({"name": it["name"], "error": str(e)})
    finally:
        p.end_session(sid)
    if progress:
        progress("done", len(todo), len(todo))
    return out


def watch(p: Project, folder: str | Path, layout: str = "auto", skip_same: bool = True, kind: str = "page", stop=None,
          interval: float = 2.0, on_event: Callable[[str, dict], None] | None = None) -> int:
    """Automatic import: pictures that appear in `folder` (scanner software, a camera app syncing to a folder) are taken in as they
    arrive, in the order they appeared. A file counts as finished when its size stopped changing. Runs until `stop` (an Event) is set."""
    import time
    folder = Path(folder).expanduser()
    if not folder.is_dir():
        raise FileNotFoundError(f"Not a folder: {folder}")
    taken = set(str(f) for f in collect([folder]))                      # what is there at the start stays untouched
    sizes: dict[str, int] = {}
    count = 0
    while stop is None or not stop.is_set():
        fresh = [f for f in collect([folder]) if str(f) not in taken]
        ready = []
        for f in sorted(fresh, key=lambda f: (f.stat().st_mtime, natural_key(f))):
            sz = f.stat().st_size
            if sizes.get(str(f)) == sz and sz > 0:
                ready.append(f)
            sizes[str(f)] = sz
        if ready:
            pl = plan(p, ready, layout, "date")
            res = run(p, pl["items"], layout, skip_same, kind=kind)
            taken.update(str(f) for f in ready)
            count += res["imported"]
            if on_event:
                on_event("imported", {"files": [f.name for f in ready], **{k: res[k] for k in ("imported", "replaced")}, "same_page": len(res["same_page"]), "failed": res["failed"]})
        time.sleep(interval) if stop is None else stop.wait(interval)
    return count


def _raw_size(raw: bytes) -> tuple[int, int] | None:
    """Size of the stored picture without the rotation tag, to find out whether a tag turns it."""
    img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
    return None if img is None else (img.shape[1], img.shape[0])
