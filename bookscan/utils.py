"""Small shared helpers: worker count, stable hashing, processing-code version."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

# Cache version: changes automatically whenever the processing code changes
_FILES = ("geometry.py", "light.py", "objects.py", "pipeline.py", "pageclean.py", "layout.py", "render.py", "composite.py", "gloss.py")
PARAMS_VERSION = hashlib.sha1(b"".join((Path(__file__).parent / f).read_bytes() for f in _FILES)).hexdigest()[:10]


def workers(settings: dict) -> int:
    """Number of worker processes: setting `workers`, or CPU cores minus two."""
    w = int(settings.get("workers") or 0)
    return w if w > 0 else max(1, (os.cpu_count() or 4) - 2)


def stable_hash(*parts) -> str:
    """Short deterministic hash of JSON-serialisable parts (used as cache keys)."""
    h = hashlib.sha1()
    for p in parts:
        h.update(json.dumps(p, sort_keys=True, default=str).encode())
    return h.hexdigest()[:16]
