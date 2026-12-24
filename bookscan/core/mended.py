"""Raw pictures stay as they were taken. Where two or more shots of one page were calculated into one (a hand lay over the print on the
sharp shot, the free shot was soft), the result is kept beside them in cache/mended/ and the geometry reads that one instead."""
from __future__ import annotations

import json
from pathlib import Path


def dir_of(root: Path) -> Path:
    return Path(root) / "cache" / "mended"


def path_for(root: Path, capture_id: int, raw: Path) -> Path | None:
    """The calculated picture of this capture, if there is one that was made from this very raw file (a retake makes it stale)."""
    img = dir_of(root) / f"s{capture_id:06d}.jpg"
    meta = img.with_suffix(".json")
    try:
        info = json.loads(meta.read_text(encoding="utf-8"))
        st = Path(raw).stat()
        if img.is_file() and info.get("base_size") == st.st_size and info.get("base_mtime") == int(st.st_mtime):
            return img
    except (OSError, ValueError):
        pass
    return None
