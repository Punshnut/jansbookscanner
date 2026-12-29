"""A trash bin for books, simulated: a book in the bin gets a marker file and drops out of every list; its folder stays where it is.
Taking it out of the bin removes the marker. Only "delete for good" really removes the folder, and only for a book that is in the bin."""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from . import finished, places, workplace

MARK = ".trashed"


def is_trashed(root: Path) -> bool:
    return (Path(root) / MARK).is_file()


def move_to_bin(root: Path):
    (Path(root) / MARK).write_text(json.dumps({"at": time.time()}), encoding="utf-8")


def restore(root: Path):
    (Path(root) / MARK).unlink(missing_ok=True)


def when(root: Path) -> float:
    try:
        return float(json.loads((Path(root) / MARK).read_text(encoding="utf-8")).get("at") or 0)
    except (OSError, ValueError):
        return 0.0


def listing() -> list[Path]:
    """The books in the bin, newest first."""
    out = []
    for r in places.roots():
        try:
            for d in r.iterdir():
                if not d.name.startswith((".", "_")) and (d / "project.db").is_file() and is_trashed(d):
                    out.append(d)
        except OSError:
            continue
    return sorted(out, key=when, reverse=True)


def find(name: str) -> Path | None:
    return next((d for d in listing() if d.name == name), None)


def purge(root: Path):
    """Removes the folder of a book that is in the bin - nothing else, whatever the path says."""
    root = Path(root)
    if not is_trashed(root) or root.parent not in places.roots() or not (root / "project.db").is_file():
        raise ValueError("Only a book in the bin can be deleted for good")
    finished.forget(root)                               # also what was put on another disk; an error when that is not connected
    workplace.forget(root)
    shutil.rmtree(root)


def due(days: int, now: float | None = None) -> list[Path]:
    """The books that have been in the bin for `days` days or more (none when days is 0)."""
    if not days or days <= 0:
        return []
    limit = (now or time.time()) - days * 86400
    return [d for d in listing() if when(d) and when(d) <= limit]


def purge_at(root: Path, days: int) -> float | None:
    """When the bin will delete this book by itself (None when it never does)."""
    return when(root) + days * 86400 if days and days > 0 and when(root) else None


def sweep(days: int, busy=lambda name: False) -> list[str]:
    """Deletes what has been in the bin for `days` days (not what is busy); returns the names."""
    gone = []
    for d in due(days):
        if busy(d.name):
            continue
        try:
            purge(d)
            gone.append(d.name)
        except (OSError, ValueError):
            continue
    return gone
