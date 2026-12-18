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


# The stages of an export in the order they run; a stage with nothing to do is left out but keeps its number,
# so "run 4 of 7" always names the same kind of work.
PHASES = ("Dewarping pages", "Weak pages with neighbour model", "Rendering pages (3 variants)", "OCR", "PDF color", "PDF gray", "PDF bw")
PHASES_TOTAL = len(PHASES)


# Rough share of the whole export each stage takes (percent, sums to 100): reading text is the longest, the PDFs the shortest.
WEIGHTS = (25, 5, 20, 35, 7, 4, 4)


def overall(stage: str, done: int, total: int) -> float:
    """Percent of the whole export that is finished while `stage` is at done/total (0 for stages outside the list)."""
    k = phase_of(stage)
    if not k:
        return 0.0
    return sum(WEIGHTS[:k - 1]) + WEIGHTS[k - 1] * (done / total if total else 0.0)


def phase_of(stage: str) -> int:
    """1-based number of a stage in the export, 0 when it is not one of them."""
    return PHASES.index(stage) + 1 if stage in PHASES else 0


def report(stage: str, done: int, total: int) -> None:
    """Forward progress to the callback; a failing listener never breaks the task."""
    cb = callback
    if cb is not None and not getattr(_local, "off", 0):
        try:
            cb(stage, done, total)
        except Exception:  # noqa: BLE001
            swallowed("progress.report")
