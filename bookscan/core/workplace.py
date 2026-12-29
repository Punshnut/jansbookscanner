"""Where the work files of a book lie: with the book (<book>/cache), or in a folder of their own on another disk, <folder>/_work/<book>.
<book>/cache is then a link to that folder, so everything that works on a book finds them as before. A book that was not told anything follows the choice
for all books (places.json) with its next export. While the disk is not connected the book can be looked at, but nothing works on it (see `need`)."""
from __future__ import annotations

import json
import os
import shutil
from contextlib import suppress
from pathlib import Path

from . import places

NOTE = "work.json"
SHELF = "_work"             # a name with "_" in front is never taken for a book
OWNER = ".book.json"        # in the folder elsewhere: the book it belongs to
OLD, NEW = ".cache.old", ".cache.new"


def _link(root: Path) -> Path | None:
    cache = Path(root) / "cache"
    return Path(os.readlink(cache)) if cache.is_symlink() else None


def _ours(folder: Path | None) -> bool:
    return folder is not None and folder.parent.name == SHELF


def folder(root: Path) -> Path:
    return _link(root) or Path(root) / "cache"


def place(root: Path) -> str:
    """The folder of the list the work files lie in, "" = with the book."""
    f = _link(root)
    return "" if f is None else str(f.parent.parent) if _ours(f) else str(f)


def away(root: Path) -> bool:
    f = _link(root)
    return f is not None and not (f.parent.parent if _ours(f) else f).is_dir()


def need(root: Path) -> None:
    if away(root):
        raise ValueError(f"The folder for the work files is not connected: {place(root)}")


def _owner(f: Path) -> str:
    try:
        return str(json.loads((f / OWNER).read_text(encoding="utf-8")).get("book", ""))
    except (OSError, ValueError, AttributeError):
        return ""


def _own(f: Path, root: Path) -> None:
    (f / OWNER).write_text(json.dumps({"book": str(root)}), encoding="utf-8")


def _note(root: Path) -> dict:
    try:
        d = json.loads((Path(root) / NOTE).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _point(root: Path, target: Path) -> None:
    """The link takes the place of the folder `cache`; a crash in between is put right by `settle`."""
    new = root / NEW
    new.unlink(missing_ok=True)
    os.symlink(target, new, target_is_directory=True)
    cache = root / "cache"
    if cache.is_symlink():
        os.replace(new, cache)
        return
    if cache.is_dir():
        shutil.rmtree(root / OLD, ignore_errors=True)
        os.replace(cache, root / OLD)
    with suppress(FileNotFoundError):                  # `settle` of a request that came in between was quicker
        os.replace(new, cache)


def settle(root: Path) -> None:
    """When a book is opened: an interrupted change is finished, and a copy of a book never works in the files of the original."""
    root = Path(root)
    cache = root / "cache"
    if not os.path.lexists(cache):
        for left in (NEW, OLD):
            if os.path.lexists(root / left):
                with suppress(FileNotFoundError):
                    os.replace(root / left, cache)
                break
    f = _link(root)
    if not _ours(f) or away(root):
        return
    owner = _owner(f)
    if owner == str(root):
        return
    if owner and (Path(owner) / "project.db").is_file() and _link(Path(owner)) == f:
        cache.unlink()                                 # a copy: it starts with work files of its own
        return
    f.mkdir(parents=True, exist_ok=True)               # the book was moved or renamed by hand, or the folder is new
    _own(f, root)


def can_link(folder: Path) -> bool:
    """Some disks (FAT, some network drives) and Windows without the right for it know no links."""
    probe = Path(folder) / f".jbs-link-{os.getpid()}"
    try:
        os.symlink(folder, probe, target_is_directory=True)
        probe.unlink()
        return True
    except (OSError, NotImplementedError):
        return False


def move(root: Path, to: str | Path | None, stay: bool = False) -> Path:
    """The work files go to <to>/_work/<book>, or back to the book (to empty). Copied, compared, linked, and only then removed at the old place.
    Back to the book also works while their disk is not connected: the book then starts with empty work files.
    `stay`: the book itself is about to leave its disk, and the work files are to remain on it."""
    root = Path(root).resolve()
    now, cache = _link(root), root / "cache"
    if to:
        to = Path(to).expanduser()
        need(root)
        if not places.check(to)["ok"]:
            raise ValueError(f"The folder for the work files is not connected: {to}")
        if now is not None and place(root) == str(to):
            return now
        if to == root.parent and not stay:
            return move(root, None)
        if not can_link(root):
            raise ValueError("The disk of this book knows no links: its work files have to stay with it")
        n, new = 2, to / SHELF / root.name
        while new.exists() and any(new.iterdir()):
            new, n = to / SHELF / f"{root.name}-{n}", n + 1
        places.copy_tree(now or cache, new)
        _own(new, root)
        _point(root, new)
    else:
        new = cache
        if now is not None:
            gone = away(root)
            if not gone:
                part = root / OLD
                shutil.rmtree(part, ignore_errors=True)
                places.copy_tree(now, part)
                (part / OWNER).unlink(missing_ok=True)
            cache.unlink()
            if not gone:
                with suppress(FileNotFoundError):      # (`settle` was quicker)
                    os.replace(root / OLD, cache)
            else:
                cache.mkdir(exist_ok=True)
                now = None                             # stays on its disk; "Free up space" offers it when that is connected
    (root / NOTE).write_text(json.dumps({"all": places.work()}), encoding="utf-8")
    if _ours(now):
        shutil.rmtree(now, ignore_errors=True)
    shutil.rmtree(root / OLD, ignore_errors=True)
    return new


def ready(root: Path) -> None:
    """Before an export: a book that was not told anything goes with the choice for all books. "With the book", said of this book, holds until all are told a new place."""
    want, note = places.work(), _note(root)
    if want and _link(root) is None and (not note or note.get("all", "") != want):
        move(root, want)


def moved(root: Path, target: Path | None) -> None:
    """The book was copied to `root`: its link goes along."""
    if target is not None:
        shutil.rmtree(Path(root) / "cache", ignore_errors=True)
        os.symlink(target, Path(root) / "cache", target_is_directory=True)
        if _ours(target):
            _own(target, Path(root).resolve())


def forget(root: Path) -> None:
    """The book is deleted for good: its work files elsewhere too."""
    f = _link(root)
    if _ours(f):
        need(root)
        if _owner(f) in ("", str(Path(root).resolve())):
            shutil.rmtree(f, ignore_errors=True)


def orphans() -> list[Path]:
    """Work files whose book is there but works elsewhere by now. A book that cannot be seen (its disk is not connected) says nothing."""
    out = []
    for r in places.roots():
        for f in (r / SHELF).glob("*"):
            owner = _owner(f) if f.is_dir() else ""
            if owner and (Path(owner) / "project.db").is_file() and _link(Path(owner)) != f:
                out.append(f)
    return out
