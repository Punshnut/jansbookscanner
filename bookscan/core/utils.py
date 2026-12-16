"""Small shared helpers: worker count, stable hashing, processing-code version."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from .system import available_gb, memory_gb

# Cache version: changes automatically whenever the processing code changes
_FILES = sorted((Path(__file__).parent.parent / "imaging").glob("*.py"))
PARAMS_VERSION = hashlib.sha1(b"".join(f.read_bytes() for f in _FILES)).hexdigest()[:10]


def workers(settings: dict) -> int:
    """Number of worker processes: setting `workers`, or CPU cores minus two.

    Bounded by cores, installed memory and currently free memory.
    """
    w = int(settings.get("workers") or 0)
    if w > 0:
        return w
    n = max(1, min((os.cpu_count() or 4) - 2, int(memory_gb() // 2.5)))       # each worker needs about 2 GB
    free = available_gb()                                                     # and what is free right now: other programs are open too
    if free is not None:
        n = max(1, min(n, int(free // 1.6)))
    return min(n, 2) if settings.get("power_save") else n


def background_workers(settings: dict) -> int:
    """Workers for the work done while scanning: they must leave room for the camera and the browser (cores - 4)."""
    if settings.get("power_save"):
        return 1
    return max(1, min(workers(settings), (os.cpu_count() or 4) - 4))


def stable_hash(*parts) -> str:
    """Short deterministic hash of JSON-serialisable parts (used as cache keys)."""
    h = hashlib.sha1()
    for p in parts:
        h.update(json.dumps(p, sort_keys=True, default=str).encode())
    return h.hexdigest()[:16]
