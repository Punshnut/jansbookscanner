"""Progress reports for long tasks (processing, OCR, PDF). The web UI sets `callback`."""
from __future__ import annotations

import contextlib
import threading
from .log import swallowed

callback = None          # callable(stage: str, done: int, total: int)
_local = threading.local()


@contextlib.contextmanager
def silent():
    """Reports made by this thread inside the block are dropped (background work must not move the progress of a job)."""
    _local.off = getattr(_local, "off", 0) + 1
    try:
        yield
    finally:
        _local.off -= 1


class Cancelled(BaseException):
    """Raised by the listener to stop a task. A BaseException: the "a failing listener never breaks the task" rule and the
    per-page error handling must not swallow it."""


stopped = lambda: False          # set by the web UI while a job runs


def report(stage: str, done: int, total: int) -> None:
    """Forward progress to the callback; a failing listener never breaks the task."""
    cb = callback
    if cb is not None and not getattr(_local, "off", 0):
        try:
            cb(stage, done, total)
        except Exception:  # noqa: BLE001
            swallowed("progress.report")
