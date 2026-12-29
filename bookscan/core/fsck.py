"""Integrity check of a project (jbs fsck): is the database sound, are all raw pictures there and readable, do the PDFs open,
and (if the raw pictures were sealed) are they still byte for byte what they were."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .project import Project
from . import finished as FIN

SEAL = "raw.sha256"                       # lines "<sha256>  <relative path>", like sha256sum


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for blk in iter(lambda: f.read(1 << 20), b""):
            h.update(blk)
    return h.hexdigest()


def seal(p: Project) -> int:
    """Records the checksum of every raw picture of the project; returns how many."""
    rows = []
    for r in p.db.execute("SELECT file FROM captures WHERE status != 'missing' ORDER BY id"):
        f = p.root / r["file"]
        if f.is_file():
            rows.append(f"{_sha(f)}  {r['file']}")
    (p.root / SEAL).write_text("\n".join(rows) + "\n")
    return len(rows)


def check(p: Project, deep: bool = False) -> list[tuple[str, str]]:
    """List of (level, message); level is 'error' or 'warn'. `deep` also decodes every raw picture and opens every PDF.

    Read-only consistency check between database, raw folder and, with `deep`, the file contents.
    """
    out: list[tuple[str, str]] = []
    bad = p.damaged()
    if bad:
        out.append(("error", bad))
    from . import rawgone
    if rawgone.gone(p.root):
        out.append(("warn", f"The raw pictures were deleted for good on {rawgone.gone(p.root)}"))
        return out
    known = set()
    for r in p.db.execute("SELECT id, file, status FROM captures"):
        known.add(r["file"])
        f = p.root / r["file"]
        if r["status"] in ("ok", "trash", "replaced") and not f.is_file():
            out.append(("error", f"Raw picture of scan {r['id']} is missing: {r['file']}"))
        elif deep and f.is_file() and f.stat().st_size == 0:
            out.append(("error", f"Raw picture of scan {r['id']} is empty: {r['file']}"))
    for f in sorted((p.root / "raw").rglob("s*.jpg")):
        rel = str(f.relative_to(p.root))
        if rel not in known and "_glare" not in f.stem and "_second" not in f.stem:
            out.append(("warn", f"Raw picture is not in the database: {rel} (jbs doctor or opening the project registers it)"))
    for r in p.db.execute("SELECT id, capture_id FROM pages WHERE capture_id NOT IN (SELECT id FROM captures)"):
        out.append(("error", f"Page {r['id']} points to scan {r['capture_id']}, which does not exist"))
    if deep:                                     # every picture still as it arrived
        for r in p.db.execute("SELECT id, file, info FROM captures"):
            f = p.root / r["file"]
            want = json.loads(r["info"] or "{}").get("sha256")
            if want and f.is_file() and _sha(f) != want:
                out.append(("error", f"Raw picture of scan {r['id']} has changed since it was taken: {r['file']}"))
    sealed = p.root / SEAL
    if sealed.is_file():
        for line in sealed.read_text().splitlines():
            if "  " not in line:
                continue
            want, rel = line.split("  ", 1)
            f = p.root / rel
            if not f.is_file():
                out.append(("error", f"Sealed raw picture is gone: {rel}"))
            elif _sha(f) != want:
                out.append(("error", f"Raw picture changed since it was sealed: {rel}"))
    if deep:
        import cv2
        import numpy as np
        for r in p.db.execute("SELECT id, file FROM captures WHERE status='ok'"):
            f = p.root / r["file"]
            if f.is_file() and cv2.imdecode(np.fromfile(str(f), np.uint8), cv2.IMREAD_REDUCED_COLOR_8) is None:
                out.append(("error", f"Raw picture of scan {r['id']} cannot be decoded: {r['file']}"))
        try:
            import pikepdf
        except ImportError:
            pikepdf = None
        if pikepdf:
            for f in sorted(FIN.folder(p.root).rglob("*.pdf")):
                try:
                    with pikepdf.open(f):
                        pass
                except Exception as e:  # noqa: BLE001
                    out.append(("error", f"PDF does not open: {f.name} ({e})"))
    return out


def summary(p: Project, deep: bool = False) -> dict:
    res = check(p, deep)
    return {"project": p.name, "errors": [m for l, m in res if l == "error"], "warnings": [m for l, m in res if l == "warn"],
            "sealed": (p.root / SEAL).is_file(), "deep": deep}
