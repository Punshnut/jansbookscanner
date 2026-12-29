"""The messages behind the bell: what happened while nobody was looking.

A message is kept here, not in a browser: it survives a reload, another browser and a restart, and it is read or removed for all of them at once.
One line per book and subject (`key`): the next export of a book replaces the message of the last one, so the list never fills with repeats.
Only the facts are stored (code and values); the browser puts them into words in its language (web/news.js).
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Callable

from ..core.log import swallowed

KEEP = 60                       # the newest messages that are kept
DISK_WARN_GB, DISK_CLEAR_GB = 8.0, 9.0          # the scan view turns yellow at the same value; the message goes only when there is clearly more room again
TROUBLE_S = 60                  # work in the background that recovers sooner than this is not worth a message


class News:
    def __init__(self, file: Callable[[], Path]):
        self._file, self._lock = file, threading.RLock()
        self._rows: list[dict] | None = None          # newest first: {id, at, code, kind, book, values, key, seen}
        self._told: dict[str, str] = {}               # key -> mark of the state that was told last (it is not told twice, also when the message was removed)
        self.rev = 0                                  # goes up with every change: the event stream sends the list when it differs

    def _load(self) -> list[dict]:
        if self._rows is None:
            self._rows = []
            try:
                d = json.loads(self._file().read_text(encoding="utf-8"))
                self._rows = [r for r in d["rows"] if isinstance(r, dict) and {"id", "at", "code", "key"} <= set(r)]
                self._told = {str(k): str(v) for k, v in d.get("told", {}).items()}
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                pass                                  # none yet, or a damaged file: the list starts empty
        return self._rows

    def _changed(self):
        self.rev += 1
        del self._rows[KEEP:]
        try:
            f = self._file()
            tmp = f.with_suffix(".tmp")
            tmp.write_text(json.dumps({"rows": self._rows, "told": dict(list(self._told.items())[-200:])}, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, f)
        except OSError:
            pass                                      # remembering is a convenience: it never stops the work

    def rows(self) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._load()]

    def add(self, code: str, book: str | None = None, kind: str = "", mark: str | None = None, **values):
        """A new message; it takes the place of the last one of this book and subject. With `mark` the same state is told only once."""
        key = f"{code.split('.')[0]}:{book or ''}"
        with self._lock:
            rows = self._load()
            if mark is not None and self._told.get(key) == mark:
                return
            if mark is not None:
                self._told.pop(key, None)
                self._told[key] = mark
            rows[:] = [r for r in rows if r["key"] != key]
            at = time.time()
            rows.insert(0, {"id": max([int(at * 1000)] + [r["id"] + 1 for r in rows]), "at": at, "code": code, "kind": kind, "book": book, "values": values, "key": key, "seen": False})
            self._changed()

    def over(self, code: str, book: str | None = None):
        """The condition behind a message has ended: the message goes, and it may come back when the condition does."""
        key = f"{code}:{book or ''}"
        with self._lock:
            rows = self._load()
            left = [r for r in rows if r["key"] != key]
            if len(left) != len(rows) or key in self._told:
                self._told.pop(key, None)
                rows[:] = left
                self._changed()

    def seen(self, upto: int):
        """Everything up to this message was looked at (what came in meanwhile stays new)."""
        with self._lock:
            new = [r for r in self._load() if not r["seen"] and r["id"] <= upto]
            for r in new:
                r["seen"] = True
            if new:
                self._changed()

    def drop(self, ids: list[int]):
        with self._lock:
            rows = self._load()
            left = [r for r in rows if r["id"] not in ids]
            if len(left) != len(rows):
                rows[:] = left
                self._changed()

    # ---------- what becomes a message ----------
    def job(self, job: dict):
        """The end of a task. What the user stopped by hand is no news for them; a backup is only one when it failed."""
        kind, book, res = job["kind"], job["project"], job.get("result") if isinstance(job.get("result"), dict) else {}
        if job["state"] == "error":
            return self.add(f"{kind}.failed", book, "bad", task=kind, error=str(job.get("error") or "")[:300])
        if job["state"] != "done" or kind in ("backup", "verify"):
            return None
        if kind == "check":
            return self.add("check.done", book, "" if res.get("findings") else "ok", findings=res.get("findings", 0))
        if kind == "export":
            s = res.get("summary") or {}
            left = str(res.get("left_out") or "")
            wrong = bool(s.get("problems") or left or res.get("copy_failed"))
            return self.add("export.done", book, "bad" if wrong else "ok", left_out=left, copy_failed=str(res.get("copy_failed") or ""),
                            **{k: s.get(k) for k in ("pages", "files", "mb", "seconds", "checked", "problems", "watch")})
        if kind == "import":
            return self.add("import.done", book, "bad" if res.get("failed") else "ok", captures=len(res["imported"]) if isinstance(res.get("imported"), list) else res.get("imported"), failed=res.get("failed", 0))
        if kind == "restore":
            return self.add("restore.done", book, "ok", name=re.split(r"[\\/]", str(res.get("folder") or book))[-1])
        if kind == "copy":
            return self.add("copy.done", book, "ok", to=str(res.get("copied_to") or ""), files=res.get("files", 0))
        return self.add(f"{kind}.done", book, "ok", task=kind)

    def scan(self, book: str, captures: int, minutes: float, error: str | None):
        if error:
            self.add("scan.stopped", book, "bad", captures=captures, error=error[:300])
        elif captures:
            self.add("scan.done", book, "ok", captures=captures, minutes=max(1, round(minutes)))

    def filled(self, f: dict | None):
        """Missing pages were captured and have found their places (or not)."""
        if f and f.get("stamp") and not f.get("reading") and (f["placed"] or f["unsure"] or f["duplicate"] or f["doubles"]):
            self.add("fill.done", f["project"], "ok" if not (f["missing"] or f["unsure"] or f["duplicate"]) else "", mark=f["stamp"],
                     **{k: f[k] for k in ("placed", "unsure", "duplicate", "doubles", "missing")})

    def disk(self, free_gb: float, stop_gb: float):
        if free_gb < DISK_WARN_GB:
            self.add("disk", None, "bad" if free_gb < stop_gb * 1.5 else "warn", mark="bad" if free_gb < stop_gb * 1.5 else "warn", free=round(free_gb, 1), stop=stop_gb)
        elif free_gb > DISK_CLEAR_GB:
            self.over("disk")


class Watch:
    """Looks now and then at what has no end of its own: the free space, the work in the background, a round of filling gaps."""

    def __init__(self, news: News, free: Callable[[], float], stop_gb: float, background: Callable[[], dict]):
        self.news, self.free, self.stop_gb, self.background = news, free, stop_gb, background
        self.trouble_since: float | None = None

    def look(self):
        try:
            self.news.disk(self.free(), self.stop_gb)
        except OSError:
            pass                                      # the disk is not connected: the free-space chip says so
        stat = self.background()
        self.news.filled(stat.get("fill"))
        if not stat.get("error"):
            self.trouble_since = None
            self.news.over("background")
        else:
            self.trouble_since = self.trouble_since or time.time()
            if time.time() - self.trouble_since > TROUBLE_S:
                self.news.add("background", None, "warn", mark="on")

    def run(self, every: float = 15.0):
        while True:
            time.sleep(every)
            try:
                self.look()
            except Exception:  # noqa: BLE001
                swallowed("news.watch")
