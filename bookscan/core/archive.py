"""A whole project as one file (<name>.jbs): the raw pictures, the database with all corrections and notes, and a checksum
for every file. What can be computed again (cache, PDFs) stays out. Restoring checks every checksum and never
overwrites an existing project."""
from __future__ import annotations

import hashlib
import shutil
import sqlite3
import tempfile
import zipfile
from pathlib import Path
from . import finished as FIN

SUMS = "SHA256SUMS"
KEPT_FOLDERS = ("raw", "calibration")
KEPT_FILES = ("project.json", "events.jsonl")


def _sha(stream) -> str:
    h = hashlib.sha256()
    for block in iter(lambda: stream.read(1 << 20), b""):
        h.update(block)
    return h.hexdigest()


def pack(project, out: Path | None = None) -> Path:
    """Writes the archive (default: <project>/pdf/<name>.jbs) and returns its path."""
    root = Path(project.root)
    from . import rawgone
    rawgone.need(root)                                          # without the raw pictures it would replace a good archive by an empty one
    out = Path(out) if out else FIN.folder(root) / f"{project.name}.jbs"
    from . import places
    places.make_dirs(out.parent)
    sums, part = [], out.with_name(out.name + ".part")
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".pack-") as tmp, zipfile.ZipFile(part, "w", zipfile.ZIP_STORED) as z:
        db = Path(tmp) / "project.db"
        with sqlite3.connect(db) as copy:                       # a consistent copy, even while the project is open
            project.db.backup(copy)
        files = [(db, "project.db")] + [(root / n, n) for n in KEPT_FILES if (root / n).is_file()]
        files += [(f, f.relative_to(root).as_posix()) for d in KEPT_FOLDERS for f in sorted((root / d).rglob("*")) if f.is_file()]
        for path, name in files:
            with open(path, "rb") as fh:
                sums.append(f"{_sha(fh)}  {name}")
            z.write(path, name)
        z.writestr(SUMS, "\n".join(sums) + "\n")
    part.replace(out)
    return out


def unpack(archive: Path, base: Path, name: str | None = None) -> Path:
    """Restores into <base>/<name> (default: the archive's name, with a number if taken). Every file is checked."""
    archive, base = Path(archive), Path(base)
    name = name or archive.stem
    target, n = base / name, 2
    while target.exists():
        target, n = base / f"{name}-{n}", n + 1
    from . import places
    places.make_dirs(base)
    tmp = Path(tempfile.mkdtemp(dir=base, prefix=".restore-"))
    try:
        with zipfile.ZipFile(archive) as z:
            listed = dict(line.split("  ", 1)[::-1] for line in z.read(SUMS).decode().splitlines() if line)
            for member, expected in listed.items():
                out = (tmp / member).resolve()
                if tmp.resolve() not in out.parents:             # a name that leads outside the project
                    raise ValueError(f"Unsafe file name in the archive: {member}")
                if member not in z.NameToInfo:
                    raise ValueError(f"Missing file in the archive: {member}")
                out.parent.mkdir(parents=True, exist_ok=True)
                with z.open(member) as src, open(out, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                with open(out, "rb") as fh:
                    if _sha(fh) != expected:
                        raise ValueError(f"Damaged file in the archive: {member}")
        if "project.db" not in listed:
            raise ValueError("Not a project archive")
        tmp.rename(target)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return target
