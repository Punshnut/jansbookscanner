"""A drive that goes away for a while and comes back: a hub that loses its power, a loose cable, a disk that was pulled out.

Whoever works in a folder for longer holds it open (`Hold`). A folder held open tells for sure whether its drive went away in between, also when it is back
already: what was begun before cannot be trusted then, files may have been skipped without a word. Such a job is run again (it keeps what it had finished), a scan
opens its book anew.

SQLite maps a small file of an open book into memory. Touching that after the drive has gone does not raise an error, it ends the whole program. So the
database of a book (`Database`) looks at the held folder before every step, and one whose drive has gone is only let go of, in a way that touches nothing."""
from __future__ import annotations

import os
import sqlite3
import time
import weakref
from pathlib import Path

STEADY_S = 6.0               # so long a drive has to stay before it is used again: a loose contact comes and goes
_open: "weakref.WeakSet[Database]" = weakref.WeakSet()
_kept: list = []             # databases whose drive went away while they wrote: letting go of one would touch the mapped file


class Gone(sqlite3.OperationalError, OSError):
    """The drive of the book is not there any more."""


class Hold:
    """A folder held open. `lost()` is true from the moment its drive went away, and stays so."""

    def __init__(self, folder):
        self.folder, self._lost = Path(folder), False
        try:
            self.fd = os.open(self.folder, os.O_RDONLY)
        except OSError:                                    # Windows opens no folders; there it only counts whether the folder is there
            self.fd = None
            self._lost = not self.folder.is_dir()

    def lost(self) -> bool:
        if not self._lost:
            try:
                if self.fd is None:
                    self._lost = not self.folder.is_dir()
                else:
                    here, there = os.fstat(self.fd), os.stat(self.folder)
                    self._lost = (here.st_dev, here.st_ino) != (there.st_dev, there.st_ino)
            except OSError:
                self._lost = True
        return self._lost

    def close(self) -> None:
        fd, self.fd = self.fd, None
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass

    def __del__(self):
        self.close()


class Database(sqlite3.Connection):
    """The database of a book that is never touched once its drive has gone."""
    hold: Hold | None = None

    def __init__(self, *a, **how):
        self._asked = weakref.WeakSet()                     # questions that may not be read to the end: each keeps the file open
        super().__init__(*a, **how)

    def _there(self):
        if self.hold is not None and self.hold.lost():
            raise Gone(f"The drive of this book is gone: {self.hold.folder}")

    def execute(self, *a):
        self._there()
        answer = super().execute(*a)
        self._asked.add(answer)
        return answer

    def executemany(self, *a):
        self._there()
        return super().executemany(*a)

    def executescript(self, *a):
        self._there()
        return super().executescript(*a)

    def backup(self, *a, **how):
        self._there()
        return super().backup(*a, **how)

    def commit(self):
        self._there()
        return super().commit()

    def close(self):
        hold = self.hold
        if hold is not None and hold.lost():
            if self in _kept:
                return
            if self.in_transaction:      # letting go would take back what was begun, and read the mapped file for it
                _kept.append(self)
                return
            for answer in list(self._asked):
                answer.close()
            self.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)      # closing must not tidy up in a file that is not there
        super().close()
        _open.discard(self)
        if hold is not None:
            hold.close()

    def __del__(self):
        try:
            self.close()
        except sqlite3.Error:
            pass


def connect(folder, **how) -> Database:
    """Opens the database of the book in this folder. What this program still holds of it from before its drive went away is let go first: SQLite would share the
    dead mapping with the new connection."""
    file = Path(folder) / "project.db"
    for old in list(_open):
        if old.hold is not None and old.hold.lost():
            old.close()
    if file.exists():
        st = file.stat()
        if any(old.mark == (st.st_dev, st.st_ino) for old in _kept):
            raise Gone("The drive went away in the middle of writing. Please restart jbs, then this book opens again")
    db = sqlite3.connect(file, factory=Database, **how)
    db.hold = Hold(folder)
    st = file.stat()
    db.mark = (st.st_dev, st.st_ino)
    _open.add(db)
    return db


def readable(folder) -> bool:
    """Whether the book in this folder can be read right now."""
    try:
        with open(Path(folder) / "project.db", "rb") as f:
            return len(f.read(16)) == 16
    except OSError:
        return False


class Return:
    """Watches for a drive that went away: `steady()` once the book could be read for STEADY_S on end."""

    def __init__(self, folder, steady_s: float | None = None):
        self.folder, self.steady_s, self.since, self.hold = Path(folder), STEADY_S if steady_s is None else steady_s, None, None

    def steady(self) -> bool:
        if self.hold is None or self.hold.lost() or not readable(self.folder):
            self.stop()
            if readable(self.folder):
                self.hold, self.since = Hold(self.folder), time.monotonic()
            return self.hold is not None and self.steady_s <= 0
        return time.monotonic() - self.since >= self.steady_s

    def stop(self) -> None:
        if self.hold is not None:
            self.hold.close()
        self.hold = self.since = None


def name(folder) -> str:
    from . import places
    return places.disk_name(Path(folder)) or Path(folder).name
