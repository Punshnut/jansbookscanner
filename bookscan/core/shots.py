"""The second and third best picture of a burst, kept beside the book in <project>/alternates/. They create no pages; one
of them can take the place of the capture's picture by hand."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path


def folder(root: Path) -> Path:
    return Path(root) / "alternates"


def of(root: Path, capture: int) -> list[Path]:
    return sorted(folder(root).glob(f"s{capture:06d}_*.jpg"))


def keep(root: Path, capture: int, pictures: list[bytes]):
    d = folder(root)
    d.mkdir(parents=True, exist_ok=True)
    for n, data in enumerate(pictures, 2):
        (d / f"s{capture:06d}_{n}.jpg").write_bytes(data)


def use(project, capture: int, name: str):
    """Swaps a kept shot with the picture of the capture; nothing is lost, the old one becomes the kept shot."""
    other = next((f for f in of(project.root, capture) if f.name == name), None)
    row = project.db.execute("SELECT file, info FROM captures WHERE id=?", (capture,)).fetchone()
    if other is None or row is None:
        raise KeyError("Picture not found")
    raw = project.root / row["file"]
    tmp = raw.with_suffix(".tmp")
    shutil.copy2(other, tmp)
    shutil.copy2(raw, other)
    os.replace(tmp, raw)
    digest = hashlib.sha256(raw.read_bytes()).hexdigest()
    project.db.execute("UPDATE captures SET info=? WHERE id=?", (json.dumps({**json.loads(row["info"] or "{}"), "sha256": digest}), capture))
    side = raw.with_suffix(".json")
    if side.is_file():
        side.write_text(json.dumps({**json.loads(side.read_text()), "sha256": digest}, indent=1))
    for d in ("thumbs", "fp", "fp2"):                                  # made from the picture that was here before
        for f in (project.root / "cache" / d).glob(f"s{capture:06d}*"):
            f.unlink()
