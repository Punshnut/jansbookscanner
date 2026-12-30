"""What was seen in the small files of a book, so that the next look asks only for their size and time.

A big book has thousands of finished pictures and records. On an external disk every file that is opened costs about 20 ms (several at a time do not help), while the
sizes and times of a whole folder come at once: opening each file again only to see that it is still there and complete took minutes, several times per export.
Kept in cache/looked.json per book. A file that changed in size or time is read again; without the record everything is read as before."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from .log import swallowed

NAME = "looked.json"
WHOLE = 1                    # stands for "opened and found complete"; a record keeps its text instead

_books: dict[str, "Looked"] = {}
_lock = threading.Lock()


class Looked:
    def __init__(self, root: Path):
        self.root, self.file, self.new = str(root) + os.sep, Path(root) / "cache" / NAME, False
        try:
            d = json.loads(self.file.read_text(encoding="utf-8"))
            self.seen = d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            self.seen = {}

    def _key(self, f) -> str:
        f = str(f)
        return f[len(self.root):] if f.startswith(self.root) else f

    def known(self, f, st: os.stat_result):
        """What was seen in this file, None if it was never looked into or changed since."""
        x = self.seen.get(self._key(f))
        return x[2] if x and x[0] == st.st_mtime_ns and x[1] == st.st_size else None

    def keep(self, f, st: os.stat_result, what):
        self.seen[self._key(f)] = [st.st_mtime_ns, st.st_size, what]
        self.new = True

    def text(self, f) -> str:
        """The text of a small record (OSError like reading it)."""
        st = os.stat(f)
        x = self.known(f, st)
        if isinstance(x, str):
            return x
        x = Path(f).read_text(encoding="utf-8")
        self.keep(f, st, x)                     # (looked at before reading: written in between, its time no longer fits and it is read again)
        return x

    def save(self):
        """Written once after a run; what is gone is left out."""
        if not self.new:
            return
        self.new = False
        try:
            there = {}
            for d in {os.path.dirname(k) for k in list(self.seen)}:
                try:
                    there[d] = {e.name for e in os.scandir(os.path.join(self.root, d))}
                except OSError:
                    there[d] = set()
            self.seen = {k: v for k, v in list(self.seen.items()) if os.path.basename(k) in there[os.path.dirname(k)]}
            tmp = self.file.with_name(f"{NAME}.{os.getpid()}.tmp")
            tmp.write_text(json.dumps(self.seen, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            os.replace(tmp, self.file)
        except (OSError, RuntimeError):           # (a missing record costs time, nothing else)
            swallowed("looked.save")


def of(root) -> Looked:
    """The memory of a book; one per program run, so that all steps of an export share it."""
    with _lock:
        got = _books.get(str(root))
        if got is None or (got.seen and not got.file.parent.is_dir()):
            got = _books[str(root)] = Looked(Path(root))
        return got


def forget(root) -> None:
    """For a book whose files are taken away for good: neither here nor on the disk stays anything of them."""
    with _lock:
        _books.pop(str(root), None)
    (Path(root) / "cache" / NAME).unlink(missing_ok=True)
