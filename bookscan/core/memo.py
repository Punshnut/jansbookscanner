"""Small pieces of work remembered by what went in: the second reading of a table or a picture, a formula turned into
LaTeX. The same pixels with the same settings are read once, however often the book is exported; a piece that changed
gets another name and is read again."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import threading
from pathlib import Path

from .log import swallowed


def key(*parts) -> str:
    h = hashlib.sha1()
    for p in parts:
        h.update(p if isinstance(p, bytes) else json.dumps(p, sort_keys=True, default=str).encode())
        h.update(b"\x00")
    return h.hexdigest()


def file_mark(path) -> list:
    """State of a file for a key: a file written again has another time."""
    st = Path(path).stat()
    return [Path(path).name, st.st_size, st.st_mtime_ns]


class Memo:
    """One folder of answers, each a small JSON file. Without a folder nothing is remembered."""

    def __init__(self, folder: Path | None):
        self.folder = Path(folder) if folder else None
        self.shared: Path | None = None
        self.hits = self.misses = 0

    def page(self, name: str) -> "Memo":
        """The answers that belong to one page, in a folder of their own: what was read there can be forgotten without the rest of the book."""
        if self.folder is None:
            return self
        own = Memo(self.folder / name)
        own.shared = self.folder
        return own

    def forget(self, name: str) -> None:
        """Away with everything read on this page, and with what an older version kept without noting the page."""
        if self.folder is None:
            return
        shutil.rmtree(self.folder / name, ignore_errors=True)
        for f in self.folder.glob("*.json"):
            f.unlink(missing_ok=True)

    def put(self, name: str, value) -> None:
        """Notes an answer found on another way than get()."""
        self.get(name, lambda: value, keep_empty=True)

    def get(self, name: str, make, keep_empty: bool = False):
        f = self.folder / f"{name}.json" if self.folder else None
        if self.shared is not None and f is not None and not f.is_file() and (self.shared / f.name).is_file():      # read by an older version: from now on it belongs to its page
            try:
                f.parent.mkdir(parents=True, exist_ok=True)
                os.replace(self.shared / f.name, f)
            except OSError:
                pass
        if f is not None and f.is_file():
            try:
                value = json.loads(f.read_text(encoding="utf-8"))
                self.hits += 1
                return value
            except (OSError, ValueError):
                swallowed("memo.get")
        value = make()
        self.misses += 1
        if f is not None and (keep_empty or value not in (None, "", [], 0)):          # a failure is tried again next time (keep_empty: nothing found is an answer too)
            tmp = f.with_name(f"{name}.{os.getpid()}_{threading.get_ident()}.tmp")       # two threads may work on the same content at once
            try:
                f.parent.mkdir(parents=True, exist_ok=True)
                tmp.write_text(json.dumps(value), encoding="utf-8")
                tmp.replace(f)
            except OSError:                                                                # a full disk costs the memory, not the answer
                swallowed("memo.put")
                tmp.unlink(missing_ok=True)
        return value
