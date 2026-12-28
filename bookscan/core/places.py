"""Where books are stored: the Scans folder and any further folders (external disk, network drive), one of them taking
new books. The list lives in <Scans>/places.json; a folder that is not connected stays on the list and is reported."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import config, progress as PG

NETWORK = ("smbfs", "nfs", "afpfs", "webdav", "cifs", "smb3", "fuse.sshfs")
SMALL_FILES = ("msdos", "vfat", "fat32")


def main() -> Path:
    return config.SCANS_ROOT.expanduser()


def _read() -> dict:
    try:
        d = json.loads((main() / "places.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(d: dict):
    make_dirs(main())
    tmp = main() / "places.json.tmp"
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    os.replace(tmp, main() / "places.json")


def folders() -> list[Path]:
    """The Scans folder first, then the further ones (connected or not)."""
    return [main()] + [Path(x) for x in _read().get("folders", [])]


def roots() -> list[Path]:
    return [r for r in folders() if r.is_dir()]


def new_books() -> Path:
    """Where a new book goes. A chosen disk that is not connected is an error, never silently replaced."""
    want = _read().get("default")
    if not want:
        return main()
    if not Path(want).is_dir():
        raise ValueError(f"The folder for new books is not connected: {want}")
    return Path(want)


def find(name: str) -> Path | None:
    return next((r / name for r in roots() if (r / name / "project.db").is_file()), None)


def projects() -> list[Path]:
    seen: dict[str, Path] = {}
    for r in roots():
        for d in r.iterdir():
            if not d.name.startswith((".", "_")) and (d / "project.db").is_file() and not (d / ".trashed").exists():     # a book in the bin is no longer listed
                seen.setdefault(d.name, d)
    return list(seen.values())


def filesystem(path: Path) -> str:
    """Type of the file system under `path` ("apfs", "exfat", "smbfs" ...), "" where it cannot be told."""
    try:
        if sys.platform == "linux":
            rows = [x.split() for x in Path("/proc/mounts").read_text().splitlines()]
            table = [(r[1], r[2]) for r in rows]
        else:
            out = subprocess.run(["mount"], capture_output=True, text=True, timeout=5).stdout
            table = [(line.split(" on ", 1)[1].rsplit(" (", 1)[0], line.rsplit(" (", 1)[1].split(",")[0].rstrip(")")) for line in out.splitlines() if " on " in line and " (" in line]
    except (OSError, subprocess.SubprocessError, IndexError):
        return ""
    real = str(Path(path).resolve())
    hits = [(m, t) for m, t in table if real == m or real.startswith(m.rstrip("/") + "/")]
    return max(hits, key=lambda h: len(h[0]))[1] if hits else ""


MOUNT_BASES = (("Volumes",), ("media", "*"), ("run", "media", "*"), ("mnt",))      # where external drives appear (macOS, Linux)


def mount_point(path: Path) -> Path | None:
    """The folder a drive is mounted at, when the path lies on an external drive (/Volumes/X, /media/user/X, /mnt/X): else None."""
    parts = Path(path).expanduser().parts
    if not parts or parts[0] != "/":
        return None
    for base in MOUNT_BASES:
        n = len(base)
        if len(parts) > n + 1 and all(b in ("*", q) for b, q in zip(base, parts[1:n + 1])):
            return Path(*parts[:n + 2])
    return None


def require_connected(path: Path) -> None:
    """An unplugged drive must never get a folder of its own at its place (a mount point made on the inside disk hides the real drive later)."""
    mp = mount_point(path)
    if mp is not None and not mp.is_dir():
        raise FileNotFoundError(f"The drive {mp.name} is not connected: {path} was not created")

def make_dirs(path: Path) -> Path:
    """mkdir -p, but never on a drive that is not connected."""
    path = Path(path)
    require_connected(path)
    path.mkdir(parents=True, exist_ok=True)
    return path


def check(path: Path) -> dict:
    """{ok, free_gb, warn}: connected and writable, the space left, and what to know about this kind of disk."""
    path = Path(path).expanduser()
    if not path.is_dir():
        return {"ok": False, "free_gb": None, "warn": "not connected"}
    probe = path / ".jbs-write-test"
    try:
        probe.write_bytes(b"x")
        probe.unlink()
    except OSError:
        return {"ok": False, "free_gb": None, "warn": "not writable"}
    kind = filesystem(path)
    warn = "network drive" if kind in NETWORK else "FAT disk" if kind in SMALL_FILES else ""
    return {"ok": True, "free_gb": round(shutil.disk_usage(path).free / 1e9, 1), "warn": warn}


def add(folder: str) -> Path:
    path = Path(folder).expanduser()
    if not path.is_absolute() or not path.is_dir():
        raise ValueError(f"Folder not found: {folder}")
    if not check(path)["ok"]:
        raise ValueError(f"Folder is not writable: {folder}")
    d = _read()
    if path != main() and str(path) not in d.get("folders", []):
        d["folders"] = d.get("folders", []) + [str(path)]
        _write(d)
    return path


def remove(folder: str):
    """Takes a folder off the list. Nothing on it is touched."""
    d = _read()
    d["folders"] = [x for x in d.get("folders", []) if x != folder]
    if d.get("default") == folder:
        d.pop("default")
    _write(d)


def set_default(folder: str):
    d = _read()
    if Path(folder).expanduser() == main():
        d.pop("default", None)
    elif folder in d.get("folders", []):
        d["default"] = folder
    else:
        raise ValueError(f"Folder not found: {folder}")
    _write(d)


def table() -> list[dict]:
    default = _read().get("default") or str(main())
    every = projects()
    return [{"path": str(f), "main": f == main(), "default": str(f) == default, "projects": sum(1 for p in every if p.parent == f), **(check(f) if f != main() or f.is_dir() else {"ok": True, "free_gb": None, "warn": ""})}
            for f in folders()]


def volumes(book: Path | None = None, extra: dict[str, str] | None = None) -> list[dict]:
    """The disks behind the folders of the settings, each one once: name ("" = the inside disk), space, how many books, what it is used for and
    whether it is the one in question (`here`: the disk of `book`, without a book the one that takes new books). Looks only, writes nothing.
    extra: further folders that were set, {"export": path, "backup": path}."""
    every, target = projects(), Path(_read().get("default") or main())
    asked = Path(book) if book else target
    rows: dict = {}
    for use, folder in [("books", f) for f in folders()] + [(k, Path(v).expanduser()) for k, v in (extra or {}).items() if v]:
        drive, at = mount_point(folder), folder
        there = (drive is None or drive.is_dir()) and (use != "books" or folder == main() or folder.is_dir())
        while there and not at.exists() and at != at.parent:             # a folder that is made later: the disk it will lie on
            at = at.parent
        try:
            key, space, real = (at.stat().st_dev, shutil.disk_usage(at), at.resolve()) if there else (str(drive or folder), None, folder)
        except OSError:                                                  # pulled out this very moment
            there, key, space, real = False, str(drive or folder), None, folder
        mount = mount_point(real)
        name = mount.name if mount else real.drive or ("" if there else folder.name)
        row = rows.setdefault(key, {"name": name, "ok": there, "writable": True, "free_gb": space and round(space.free / 1e9, 1),
                                    "total_gb": space and round(space.total / 1e9), "books": 0, "uses": [], "folders": [], "new_books": False, "here": False})
        row["writable"] = row["writable"] and (not there or os.access(at, os.W_OK))
        row["folders"].append(str(folder))
        if use not in row["uses"]:
            row["uses"].append(use)
        if use == "books":
            row["books"] += sum(1 for p in every if p.parent == folder)
            row["new_books"] = row["new_books"] or folder == target
            row["here"] = row["here"] or folder == (asked.parent if book else asked)
    return list(rows.values())


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def move(name: str, target: str) -> Path:
    """Moves a book to another folder of the list: copy, compare every file by checksum, only then delete the original.
    Anything that goes wrong (also Cancel) removes the half copy and leaves the book where it was."""
    from .project import Project
    source = find(name)
    dest_root = Path(target).expanduser()
    if source is None:
        raise ValueError(f"No project found: {name}")
    if dest_root not in folders() or not check(dest_root)["ok"]:
        raise ValueError(f"Folder not found: {target}")
    dest, part = dest_root / name, dest_root / f".{name}.moving"
    if dest == source:
        return source
    if dest.exists():
        raise ValueError(f"A folder with this name is already there: {dest}")
    p = Project(source)
    p.check_lock()
    p.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    p.db.close()
    files = [f for f in source.rglob("*") if f.is_file() and f.name != ".lock"]
    size = sum(f.stat().st_size for f in files)
    if shutil.disk_usage(dest_root).free < size * 1.05:
        raise ValueError(f"Not enough disk space: {size / 1e9:.1f} GB needed")
    shutil.rmtree(part, ignore_errors=True)
    try:
        for i, f in enumerate(files):
            out = part / f.relative_to(source)
            make_dirs(out.parent)
            shutil.copy2(f, out)
            if _sha(out) != _sha(f):
                raise ValueError(f"The copy differs from the original: {f.name}")
            PG.report("Copying", i + 1, len(files))
        make_dirs(part)
        os.replace(part, dest)
    except BaseException:
        shutil.rmtree(part, ignore_errors=True)
        raise
    shutil.rmtree(source)
    return dest


def use_scans_for_temp() -> None:
    """With the setting `temp_in_scans` the work files that tools and libraries make for a moment (Tesseract, Ghostscript, Python's tempfile) are made in
    <Scans>/.tmp, so that nothing is written outside the folder jbs was given. Files older than a day are swept away (a crash may leave some)."""
    import os
    import tempfile
    import time
    from . import prefs
    if not prefs.base().get("temp_in_scans"):
        return
    try:
        folder = make_dirs(main() / ".tmp")
        for f in folder.iterdir():
            try:
                if time.time() - f.stat().st_mtime > 86400:
                    shutil.rmtree(f, ignore_errors=True) if f.is_dir() else f.unlink(missing_ok=True)
            except OSError:
                continue
    except OSError:
        return
    os.environ["TMPDIR"] = str(folder)               # the tools started from here follow
    tempfile.tempdir = str(folder)
