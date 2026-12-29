"""Where a project's space goes: every folder and file of the project, sorted into what must stay (the raw pictures, the
database, the finished files, backups), what can be made again (caches, diagnostics: see clean.py) and the rest.
Used by the storage view; the clean-up itself is clean.py."""
from __future__ import annotations

import os
import shutil
import threading
import time
from pathlib import Path

from . import clean

KEEP = {"raw", "pdf", "backup", "calibration", "project.db", "project.db-wal", "project.db-shm", "project.json", "finished.json", "work.json", "raw_gone.json", "burned.json", "events.jsonl",
        "corrections.json", "toc_edits.json", "table_edits.json", "formula_edits.json", "heading_edits.json", "fill_wanted.json", "notes", "metadata.json"}
ASIDE = {"duplicates", "alternates"}                     # shots that were set aside (a double, a second shot): listed, never removed by the program
MAX_CHILDREN = 30

_TOTALS: dict[str, tuple[float, float]] = {}


def _walk(path: Path, seen: set) -> int:
    """Bytes of a file or folder tree. A file that is only another name (a hard link) of one already counted adds nothing: the folder
    pages/ holds links to the raw pictures and takes no space of its own."""
    total = 0
    try:
        if path.is_symlink() or path.is_file():
            st = path.lstat()
            key = (st.st_dev, st.st_ino)
            if st.st_nlink > 1:
                if key in seen:
                    return 0
                seen.add(key)
            return st.st_size
    except OSError:
        return 0
    for dp, _dn, fn in os.walk(path):
        for f in fn:
            try:
                st = os.lstat(os.path.join(dp, f))
            except OSError:
                continue
            if st.st_nlink > 1:
                key = (st.st_dev, st.st_ino)
                if key in seen:
                    continue
                seen.add(key)
            total += st.st_size
    return total


def _work(root: Path, seen: set) -> int:
    """Bytes of the work files when they lie on another disk (the walk through the book does not follow the link)."""
    cache = root / "cache"
    return _walk(Path(os.path.realpath(cache)), seen) if cache.is_symlink() and cache.is_dir() else 0


def _rebuild_map() -> dict[str, tuple[str, str, str]]:
    return {d: (key, level, note) for key, level, dirs, note in clean.PARTS for d in dirs}


def _kids(path: Path, rel: str, rebuild: dict, seen: set) -> list[dict]:
    rows = []
    try:
        entries = list(os.scandir(path))
    except OSError:
        return rows
    for e in entries:
        r = f"{rel}/{e.name}"
        node = {"name": e.name, "rel": r, "mb": round(_walk(Path(e.path), seen) / 2**20, 2), "dir": e.is_dir()}
        if r in rebuild:
            node.update(kind="rebuild", key=rebuild[r][0], level=rebuild[r][1], note=rebuild[r][2])
        else:
            node["kind"] = "other"
        rows.append(node)
    rows.sort(key=lambda x: -x["mb"])
    if len(rows) > MAX_CHILDREN:
        rest = rows[MAX_CHILDREN:]
        rows = rows[:MAX_CHILDREN] + [{"name": "", "rel": "", "mb": round(sum(x["mb"] for x in rest), 2), "dir": False, "kind": "more", "count": len(rest)}]
    return rows


def tree(root: Path) -> dict:
    """{total_mb, kept_mb, rebuild_mb, other_mb, parts: [...]}; a part has name, mb, kind (keep | rebuild | aside | other), and children
    one level down (for pdf/ that is every finished file, for cache/ every cache folder)."""
    root = Path(root)
    rebuild = _rebuild_map()
    parts = []
    try:
        top = sorted(os.scandir(root), key=lambda e: (e.name not in KEEP, e.name))          # what is kept first: a link is counted there
    except OSError:
        top = []
    seen: set = set()
    for e in top:
        if e.name.startswith(".") and e.name != ".lock":
            continue
        p = Path(e.path)
        before = set(seen)
        node = {"name": e.name, "rel": e.name, "mb": round((_work(root, seen) if e.name == "cache" and e.is_symlink() else _walk(p, seen)) / 2**20, 2), "dir": e.is_dir()}
        if e.name in rebuild:
            node.update(kind="rebuild", key=rebuild[e.name][0], level=rebuild[e.name][1], note=rebuild[e.name][2])
        elif e.name in KEEP:
            node["kind"] = "keep"
        elif e.name in ASIDE:
            node["kind"] = "aside"
        elif e.name == "pages":
            node["kind"] = "links"                     # names for the raw pictures in book order (hard links)
        elif e.name == "cache":
            node["kind"] = "mixed"
        else:
            node["kind"] = "other"
        if e.is_dir() and node["mb"] > 0:
            node["children"] = _kids(p, e.name, rebuild, before)
        parts.append(node)
    parts.sort(key=lambda x: -x["mb"])
    total = sum(x["mb"] for x in parts)
    kept = sum(x["mb"] for x in parts if x["kind"] == "keep")
    rebuilt = sum(x["mb"] for x in parts if x["kind"] == "rebuild") + sum(c["mb"] for x in parts if x["kind"] == "mixed" for c in x.get("children", []) if c["kind"] == "rebuild")
    return {"total_mb": round(total, 1), "kept_mb": round(kept, 1), "rebuild_mb": round(rebuilt, 1), "other_mb": round(max(0.0, total - kept - rebuilt), 1), "parts": parts}


_measuring: set[str] = set()


def total_soon(root: Path, ttl: float = 120.0) -> float | None:
    """The size as it was last measured, without waiting: a book of tens of thousands of files is measured beside the answer (None: not known yet)."""
    key = str(root)
    hit = _TOTALS.get(key)
    if (not hit or time.time() - hit[0] >= ttl) and key not in _measuring:
        _measuring.add(key)

        def measure():
            try:
                total_mb(root, 0)
            finally:
                _measuring.discard(key)
        threading.Thread(target=measure, daemon=True, name="size").start()
    return hit[1] if hit else None


def total_mb(root: Path, ttl: float = 120.0) -> float:
    """The whole size of a project folder, remembered for a while (it is shown on every card)."""
    key, now = str(root), time.time()
    hit = _TOTALS.get(key)
    if hit and now - hit[0] < ttl:
        return hit[1]
    seen: set = set()
    mb = round((_walk(Path(root), seen) + _work(Path(root), seen)) / 2**20, 1)
    _TOTALS[key] = (now, mb)
    return mb


def size_mb(folder: Path) -> float:
    return _walk(Path(folder), set()) / 2**20


def forget(root: Path | None = None):
    """After something was written or removed: the next look measures again."""
    if root is None:
        _TOTALS.clear()
    else:
        _TOTALS.pop(str(root), None)


def remove_parts(root: Path, keys: list[str]) -> float:
    """Removes the rebuildable parts with these keys (see clean.PARTS); returns the megabytes freed."""
    known = {k for k, *_ in clean.PARTS}
    bad = [k for k in keys if k not in known]
    if bad:
        raise ValueError(f"Unknown part: {', '.join(bad)}")
    clean.spared(root)
    if "processed" in keys:
        clean.note_sizes(root)
    freed = 0.0
    for item in clean.plan(root):
        if item["key"] in keys:
            for d in item["dirs"]:
                shutil.rmtree(Path(root) / d, ignore_errors=True)
            freed += item["mb"]
    for d in ("cache/geometry", "cache/processed", "cache/ocr", "cache/render", "cache/thumbs"):
        (Path(root) / d).mkdir(parents=True, exist_ok=True)
    forget(root)
    return round(freed, 1)


def empty_aside(root: Path, which: str) -> float:
    """Deletes what was set aside ("duplicates" or "alternates"): only the pictures and their notes in that one folder, nothing else
    of the book. Returns the megabytes freed. The caller asks the user first: the next export would have looked at the doubles again."""
    if which not in ASIDE:
        raise ValueError("Only doubles and second shots can be emptied")
    folder = Path(root) / which
    freed = 0
    if folder.is_dir():
        for f in folder.iterdir():
            if f.is_file() and not f.is_symlink() and f.suffix.lower() in (".jpg", ".jpeg", ".json", ".png"):
                try:
                    freed += f.stat().st_size
                    f.unlink()
                except OSError:
                    pass
            elif f.is_dir() and not f.is_symlink():        # second shots lie in a folder per capture
                freed += _walk(f, set())
                shutil.rmtree(f, ignore_errors=True)
    forget(root)
    return round(freed / 2**20, 1)
