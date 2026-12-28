"""Small pieces of work remembered by what went in: the second reading of a table or a picture, a formula turned into
LaTeX. The same pixels with the same settings are read once, however often the book is exported; a piece that changed
gets another name and is read again."""
from __future__ import annotations

import hashlib
import json
import os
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
        self.hits = self.misses = 0

    def get(self, name: str, make, keep_empty: bool = False):
        f = self.folder / f"{name}.json" if self.folder else None
        if f is not None and f.is_file():
            try:
                value = json.loads(f.read_text(encoding="utf-8"))
                self.hits += 1
                return value
            except (OSError, ValueError):
                swallowed("memo.get")
        value = make()
        self.misses += 1
        if f is not None and (keep_empty or value not in (None, "", [])):          # a failure is tried again next time (keep_empty: nothing found is an answer too)
            tmp = f.with_name(f"{name}.{os.getpid()}_{threading.get_ident()}.tmp")       # two threads may work on the same content at once
            try:
                f.parent.mkdir(parents=True, exist_ok=True)
                tmp.write_text(json.dumps(value), encoding="utf-8")
                tmp.replace(f)
            except OSError:                                                                # a full disk costs the memory, not the answer
                swallowed("memo.put")
                tmp.unlink(missing_ok=True)
        return value
