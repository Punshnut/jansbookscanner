"""Blacking out (redaction) so that nothing can be brought back from what is exported.

The pixels of the straightened page are overwritten, at the one place everything else is made from: the page pictures of
every PDF and other format, and the text recognition. So there is no text under the black, neither visible nor hidden.
Areas are given as shares of the dewarped page. The raw pictures are untouched (they stay with the project, never go
into an export, and removing the area brings the page back)."""
from __future__ import annotations

import shutil
from pathlib import Path

import cv2
import numpy as np

SPARE = 2                 # pixels added around an area


def blacken(path: Path, rects: list) -> bool:
    """Paints the areas black in a page file; True if anything changed (the file is then written anew)."""
    img = cv2.imread(str(path))
    if img is None:
        raise RuntimeError(f"Cannot black out, page picture missing: {path}")
    H, W = img.shape[:2]
    changed = False
    for x0, y0, x1, y1 in rects:
        area = np.s_[max(0, int(y0 * H) - SPARE): min(H, int(np.ceil(y1 * H)) + SPARE),
                     max(0, int(x0 * W) - SPARE): min(W, int(np.ceil(x1 * W)) + SPARE)]
        if img[area].size and img[area].max() > 24:          # already black: leave the file alone
            img[area] = 0
            changed = True
    if changed:
        cv2.imwrite(str(path), img, [cv2.IMWRITE_JPEG_QUALITY, 93])
    return changed


def apply(pages: list, feats: dict) -> int:
    """Blacks out every page that has areas; returns how many pages have them. A page that should be blacked out but
    cannot be stops the run: rather no export than one that shows what must not be shown."""
    n = 0
    for p in pages:
        rects = (p.overrides or {}).get("redact")
        if not rects:
            continue
        f = feats.get(p.key)
        if not f or not f.get("ok"):
            continue                                        # a page that was not made is not exported either
        if Path(f["flat"]).name != f"{p.key}_flat.jpg":      # a joined double page has other coordinates than what was marked
            raise RuntimeError(f"Blacking out works on single pages: set the mode of scan {p.capture_id} to normal first")
        blacken(Path(f["flat"]), rects)
        n += 1
    return n


def clear_outputs(root: Path, name: str) -> list[str]:
    """Removes what earlier exports of this book left in pdf/ (they can all be made again, and may show what is now blacked
    out), and the kept PDF blocks. Other files and a saved project archive (.jbs) stay. Returns the names removed."""
    gone = []
    for f in sorted((Path(root) / "pdf").glob("*")):
        if not f.name.startswith((f"{name}.", f"{name}_")) or f.suffix == ".jbs":
            continue
        shutil.rmtree(f) if f.is_dir() else f.unlink()
        gone.append(f.name)
    shutil.rmtree(Path(root) / "cache" / "pdfparts", ignore_errors=True)
    return gone
