"""Deleting the raw pictures of a finished book for good. This is the one thing in jbs that nothing can make again: the book has to be scanned anew.
So it is never part of a clean-up, only of its own two questions (`look`, then `delete` with everything confirmed), and only for a book whose finished files
are there. Afterwards the book is marked: it can be read, searched, moved and thrown away, but nothing scans into it, exports it or changes it, so that the
finished files can never be overwritten by something worse."""
from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path

from . import finished, freeing, storage

MARK = "raw_gone.json"
FOLDERS = ("raw", "pages", *sorted(storage.ASIDE))       # pages: further names of the same pictures; set aside: useless without the others
CONFIRM = ("looked", "copies", "final", "liability")     # what has to be said yes to, one by one


def gone(root: Path) -> str:
    """The day the raw pictures were deleted, "" when they are there."""
    try:
        return str(json.loads((Path(root) / MARK).read_text(encoding="utf-8")).get("at") or "?")
    except FileNotFoundError:
        return ""
    except (OSError, ValueError, AttributeError):
        return "?"


def need(root: Path) -> None:
    day = gone(root)
    if day:
        raise ValueError(f"The raw pictures of this book were deleted on {day}: it can be read, but no longer scanned into, exported or changed")


def room(root: Path) -> float:
    return freeing.room([d for d in (Path(root) / f for f in FOLDERS) if d.is_dir()])


def why_not(root: Path) -> str:
    """Why the raw pictures of this book cannot be deleted now: "never" exported, finished files "away", "" = they can."""
    if finished.away(root):
        return "away"
    return "" if _files(root) else "never"


def _files(root: Path) -> list[Path]:
    """The finished PDFs of the whole book."""
    names = {f"{Path(root).name}_{v}.pdf" for v in ("color", "gray", "bw")}
    return sorted(f for f in finished.folder(root).glob("*.pdf") if f.name in names and f.stat().st_size > 0)


def state(root: Path) -> list:
    """The finished files as they were looked at: when they change before the second yes, the look counts no longer."""
    return [(f.name, f.stat().st_size, f.stat().st_mtime_ns) for f in _files(root)]


def look(project) -> dict:
    """What the first question shows: the finished files, what the last check says about the book, whether a copy with the raw pictures exists."""
    from ..output import todos
    root = Path(project.root)
    archive = finished.folder(root) / f"{root.name}.jbs"
    return {"name": root.name, "mb": round(room(root), 1), "why_not": why_not(root), "pages": len(project.pages()), "captures": project.capture_count(),
            "files": [{"name": f.name, "mb": round(f.stat().st_size / 2**20, 1), "at": f.stat().st_mtime} for f in _files(root)],
            "archive": archive.stat().st_mtime if archive.is_file() else None, "checks": todos.handover(project)}


def delete(project, seen: list, confirmed: list[str]) -> float:
    """Deletes them. seen: the `state` when the book was looked at. Returns the megabytes freed."""
    root = Path(project.root)
    if set(confirmed) != set(CONFIRM):
        raise ValueError("Every point has to be confirmed")
    if why_not(root):
        raise ValueError("The raw pictures can only be deleted when the finished files are there")
    if seen != state(root):
        raise ValueError("The finished files have changed since you looked: look at them again")
    project.check_lock()
    mb = room(root)
    tmp = root / (MARK + ".tmp")
    tmp.write_text(json.dumps({"at": gone(root) or time.strftime("%Y-%m-%d"), "captures": project.capture_count(), "files": [s[0] for s in seen], "confirmed": sorted(confirmed)}, indent=1), encoding="utf-8")
    os.replace(tmp, root / MARK)                         # first the mark: whatever happens now, nothing exports half a book
    freeing.keep(root, True)                             # page view and search live on work files that cannot be made again
    for f in FOLDERS:
        shutil.rmtree(root / f, ignore_errors=True)
    for f in ("raw", "pages"):
        (root / f).mkdir(exist_ok=True)
    storage.forget(root)
    return round(mb - room(root), 1)
