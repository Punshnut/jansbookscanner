"""Progress reports for long tasks (processing, OCR, PDF). The web UI sets `callback`."""
from __future__ import annotations

callback = None          # callable(stage: str, done: int, total: int)


def report(stage: str, done: int, total: int) -> None:
    cb = callback
    if cb is not None:
        try:
            cb(stage, done, total)
        except Exception:  # noqa: BLE001
            pass
