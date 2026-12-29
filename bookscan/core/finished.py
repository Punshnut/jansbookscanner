"""Where the finished files of a book lie: with the book (<book>/pdf), or in a folder of their own on another disk, <folder>/_exports/<book>.
The book notes its folder in finished.json. A book without a note follows the choice for all books (places.json) with its next export."""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from . import places

NOTE = "finished.json"
SHELF = "_exports"          # a name with "_" in front is never taken for a book


def _note(root: Path) -> dict:
    try:
        d = json.loads((Path(root) / NOTE).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(root: Path, folder: Path | None, every: str | None = None) -> None:
    tmp = Path(root) / (NOTE + ".tmp")
    tmp.write_text(json.dumps({"folder": str(folder) if folder else "", "book": str(Path(root).resolve()), "all": places.finished() if every is None else every}, indent=1), encoding="utf-8")
    os.replace(tmp, Path(root) / NOTE)


def _elsewhere(root: Path) -> Path | None:
    d = _note(root)
    if not d.get("folder"):
        return None
    folder, book = Path(d["folder"]), d.get("book")
    if folder.parent.name != SHELF:                     # only ever a folder that jbs made for one book
        return None
    if book and book != str(Path(root).resolve()) and (Path(book) / "project.db").is_file():
        return None                                     # a copy of a book must not write into the files of the original
    return folder


def folder(root: Path) -> Path:
    """The folder with the finished files of the book at `root`. It may be on a disk that is not connected (see `away`)."""
    return _elsewhere(root) or Path(root) / "pdf"


def away(root: Path) -> bool:
    """The finished files lie on a disk that is not connected: they exist, but nobody can look at them now."""
    f = _elsewhere(root)
    return f is not None and not f.parent.parent.is_dir()


def exported(root: Path) -> bool:
    return away(root) or any(folder(root).glob("*.pdf"))


def need(root: Path) -> Path:
    """The folder, for writing or deleting in it: an error when its disk is not connected."""
    if away(root):
        raise ValueError(f"The folder for the finished files is not connected: {folder(root).parent.parent}")
    return folder(root)


def _free_name(place: Path, name: str) -> Path:
    n, out = 2, place / SHELF / name
    while out.exists() and any(out.iterdir()):          # the files of another book of this name
        out, n = place / SHELF / f"{name}-{n}", n + 1
    return out


def move(root: Path, place: str | Path | None) -> Path:
    """The finished files go to <place>/_exports/<book>, or back to the book (place empty). Copied, compared, noted, and only then removed at the old place."""
    root = Path(root)
    old, now = need(root), _elsewhere(root)
    if place:
        place = Path(place).expanduser()
        if not places.check(place)["ok"]:
            raise ValueError(f"The folder for the finished files is not connected: {place}")
        if now and now.parent.parent == place:
            return old
        new = _free_name(place, root.name)
    else:
        new = root / "pdf"
        if now is None:
            _write(root, None)
            return old
    if old.is_dir() and any(old.iterdir()):
        places.copy_tree(old, new)
    else:
        places.make_dirs(new)
    _write(root, new if place else None)
    shutil.rmtree(old, ignore_errors=True)
    if place:
        (root / "pdf").mkdir(exist_ok=True)
    return new


def ready(project) -> Path:
    """Before an export: a book that has no place of its own yet goes where the choice for all books says, with the files it has. Returns the folder to write into."""
    root = Path(project.root)
    note, want = _note(root), places.finished()
    if want and not note.get("folder") and (not note or note.get("all", "") != want):      # "with the book" was said of this book: it holds until all books are told a new place
        move(root, want)
    out = places.make_dirs(need(root))
    from ..output import cleared
    if out != root / "pdf" and cleared.waiting(root):   # blacked out while the disk was not connected: the old files go now, before anything else
        cleared.clear_files(root, project.name, set())
    return out


def moved(root: Path) -> None:
    """The book itself was moved to `root`: its note names the new place."""
    d = _note(root)
    if d:
        _write(root, Path(d["folder"]) if d.get("folder") else None, str(d.get("all", "")))


def forget(root: Path) -> None:
    """Deletes the finished files that lie outside the folder of the book (the book is deleted for good)."""
    f = _elsewhere(root)
    if f is not None:
        need(root)
        shutil.rmtree(f, ignore_errors=True)
