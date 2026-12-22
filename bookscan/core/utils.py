"""Small shared helpers: worker count, stable hashing, processing-code version."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from .system import available_gb, memory_gb, on_battery

# Cache version: changes automatically whenever the processing code changes
_FILES = sorted((Path(__file__).parent.parent / "imaging").glob("*.py"))
def _version(files) -> str:
    return hashlib.sha1(b"".join(f.read_bytes() for f in files)).hexdigest()[:10]


PARAMS_VERSION = _version(_FILES)
# Straightening is the expensive stage, so it has a version of its own: a change to placing, rendering or joining pages must
# not straighten every book again. Changes to the measuring (layout.py) only measure the straightened pages again.
GEOMETRY_VERSION = _version([f for f in _FILES if f.name not in ("layout.py", "render.py", "composite.py")])
MEASURE_VERSION = _version([f for f in _FILES if f.name == "layout.py"])
MEASURED = ("text_box", "print_box", "pitch", "folio", "header", "body_box", "phase")        # what a new measuring may replace


def workers(settings: dict) -> int:
    """Number of worker processes: setting `workers`, or CPU cores minus two.

    Bounded by cores, installed memory and currently free memory.
    """
    w = int(settings.get("workers") or 0)
    if w > 0:
        return w
    n = max(1, min((os.cpu_count() or 4) - 2, int(memory_gb() // 2.0)))       # a worker peaks at about 1.2 GB on a 16-megapixel photo (measured); 2 GB leaves room for the system
    free = available_gb()                                                     # and what is free right now: other programs are open too
    if free is not None:
        n = max(1, min(n, int(free // 1.6)))
    return min(n, 2) if settings.get("power_save") else n


def background_workers(settings: dict) -> int:
    """Workers for the work done while scanning: they must leave room for the camera and the browser (cores - 4)."""
    if settings.get("power_save") or (settings.get("battery_slow", True) and on_battery()):      # quiet fans and a battery that lasts: one at a time
        return 1
    return max(1, min(workers(settings), (os.cpu_count() or 4) - 4))


def stable_hash(*parts) -> str:
    """Short deterministic hash of JSON-serialisable parts (used as cache keys)."""
    h = hashlib.sha1()
    for p in parts:
        h.update(json.dumps(p, sort_keys=True, default=str).encode())
    return h.hexdigest()[:16]
