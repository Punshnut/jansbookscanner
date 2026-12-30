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


# A change to the render code that leaves every page as it was to the last bit (it only acts on pages that carry a new mark): the new version of the code -> the
# version whose pictures it makes. Compared on pages of several books before it is entered; any further change gives a version of its own again.
SAME_PICTURES = {"200a9f4c31": "e8eea12528"}         # pale pages (2026-12-30)
# The same for the straightening: the search for a standing spine only got faster, its corners are the same to the last bit (20 pictures of seven books).
SAME_STRAIGHT = {"5cf74ccb2a": "d6fb69046f"}


def _code_versions() -> tuple[str, str, str, str]:
    """(GEOMETRY_VERSION, RENDER_VERSION, MEASURE_VERSION, COVER_VERSION), each made only from the code its results can depend on (core/codeversion.py), not from all of the image code: a change
    to the paper clean-up does not straighten the pages again, a change to the straightening does not depend on the files of the render. Worked out from the
    source once and kept in a small file (keyed by the sizes and times of the program files), since every worker process asks for it."""
    import tempfile
    root = Path(__file__).resolve().parent.parent
    stamp = hashlib.sha1("".join(f"{f.relative_to(root)}{f.stat().st_mtime_ns}{f.stat().st_size}" for f in sorted(root.rglob("*.py"))).encode()).hexdigest()[:16]
    cache = Path(tempfile.gettempdir()) / "jbs-codeversion.json"
    try:
        d = json.loads(cache.read_text())
        if d.get("stamp") == stamp and d.get("root") == str(root):
            return d["geometry"], d["render"], d["measure"], d["cover"]
    except (OSError, ValueError, KeyError):
        pass
    from . import codeversion as CV
    infra = ("governor", "config", "term", "progress", "log", "system", "utils")            # how work is scheduled, reported and logged: it makes no picture
    geo = CV.version(root / "imaging" / "pipeline.py", ["process_capture"], skip=("layout", "render", "composite") + infra)
    ren = CV.version(root / "imaging" / "render.py", None, skip=infra)
    mea = CV.version(root / "imaging" / "layout.py", ["measure_page"], skip=infra)                 # (the placing of the pages in the same file does not measure anything)
    cov = CV.version(root / "imaging" / "covershot.py", ["straighten"], skip=("layout", "render", "composite") + infra)
    ren, geo = SAME_PICTURES.get(ren, ren), SAME_STRAIGHT.get(geo, geo)
    try:
        cache.write_text(json.dumps({"stamp": stamp, "root": str(root), "geometry": geo, "render": ren, "measure": mea, "cover": cov}))
    except OSError:
        pass
    return geo, ren, mea, cov


# Straightening is the expensive stage, so it has a version of its own: a change to placing, rendering or joining pages must not straighten every book again
# (and a change that only the paper clean-up or the PDFs use does not either). Changes to the measuring (layout.py) only measure the straightened pages again.
GEOMETRY_VERSION, RENDER_VERSION, MEASURE_VERSION, COVER_VERSION = _code_versions()
MEASURED = ("text_box", "print_box", "pitch", "folio", "header", "body_box", "phase", "junk_top")        # what a new measuring may replace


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
    from . import governor as GV
    cores = os.cpu_count() or 4
    n = GV.beside_scan() if GV.scanning() else max(1, cores // 3)          # the work next to the scan is easy-going: a sixth of the cores while the camera runs (each worker keeps two busy), a third otherwise
    if GV.scanning() and (available_gb() or 99) < 5.0:                       # a worker takes about 2 GB on a 16-megapixel photo (measured): with less than that to spare the computer starts to swap
        n = 1
    if GV.crowded():                                                         # and half of that while other programs take much of the computer
        n = max(1, n // 2)
    return max(1, min(workers(settings), cores - 4, n))


def stable_hash(*parts) -> str:
    """Short deterministic hash of JSON-serialisable parts (used as cache keys)."""
    h = hashlib.sha1()
    for p in parts:
        h.update(json.dumps(p, sort_keys=True, default=str).encode())
    return h.hexdigest()[:16]
