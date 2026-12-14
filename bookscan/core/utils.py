"""Small shared helpers: worker count, stable hashing, processing-code version."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from .system import memory_gb

# Cache version: changes automatically whenever the processing code changes
_FILES = sorted((Path(__file__).parent.parent / "imaging").glob("*.py"))
PARAMS_VERSION = hashlib.sha1(b"".join(f.read_bytes() for f in _FILES)).hexdigest()[:10]


def workers(settings: dict) -> int:
    """Number of worker processes: setting `workers`, or CPU cores minus two."""
    w = int(settings.get("workers") or 0)
    if w > 0:
        return w
    return max(1, min((os.cpu_count() or 4) - 2, int(memory_gb() // 2.5)))       # each worker needs about 2 GB


def stable_hash(*parts) -> str:
    """Short deterministic hash of JSON-serialisable parts (used as cache keys)."""
    h = hashlib.sha1()
    for p in parts:
        h.update(json.dumps(p, sort_keys=True, default=str).encode())
    return h.hexdigest()[:16]
