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


def disk_name(path: Path) -> str:
    """The name of the drive a folder lies on, "" for the inside disk."""
    mp = mount_point(path)
    return mp.name if mp else ""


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
    for use in ("default", "finished", "work"):
        if d.get(use) == folder:
            d.pop(use)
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
    return [{"path": str(f), "main": f == main(), "default": str(f) == default, "finished": str(f) == finished(), "work": str(f) == work(), "name": disk_name(f), "projects": sum(1 for p in every if p.parent == f), **(check(f) if f != main() or f.is_dir() else {"ok": True, "free_gb": None, "warn": ""})}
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


def finished() -> str:
    """The folder for the finished files of all books that have no place of their own ("" = with the book)."""
    return _read().get("finished") or ""


def work() -> str:
    """The same for the work files (core/workplace.py)."""
    return _read().get("work") or ""


def _set(use: str, folder: str):
    d = _read()
    if not folder:
        d.pop(use, None)
    elif Path(folder).expanduser() in folders():
        d[use] = str(Path(folder).expanduser())
    else:
        raise ValueError(f"Folder not found: {folder}")
    _write(d)


def set_finished(folder: str):
    _set("finished", folder)


def set_work(folder: str):
    _set("work", folder)


def suggest(typed: str = "", used: list[str] | None = None) -> list[dict]:
    """Folders to choose from: those of the list, connected drives, folders other settings use, and, once a path is typed, the folders that begin like it.
    [{path, name, free_gb, ok, why: list | drive | used | folder}]. Looks only."""
    out = [{"path": f["path"], "name": f["name"], "free_gb": f["free_gb"], "ok": f["ok"], "why": "list"} for f in table()]
    out += [{"path": f["path"], "name": f["name"], "free_gb": f["free_gb"], "ok": True, "why": "drive"} for f in found()]
    for u in used or []:
        p = Path(u).expanduser()
        out.append({"path": str(p), "name": disk_name(p), "free_gb": None, "ok": p.is_dir(), "why": "used"})
    typed = typed.strip()
    if typed.startswith(("/", "~")) or (sys.platform == "win32" and typed[1:2] == ":"):
        p = Path(typed).expanduser()
        base, start = (p, "") if typed.endswith(("/", "\\")) or typed == "~" else (p.parent, p.name)
        try:
            inside = sorted(d for d in base.iterdir() if not d.name.startswith((".", "_")) and d.name.casefold().startswith(start.casefold()) and d.is_dir())
        except OSError:
            inside = []
        out += [{"path": str(d), "name": disk_name(d), "free_gb": None, "ok": True, "why": "folder"} for d in ([p] if p.is_dir() else []) + inside[:20]]
    seen: set = set()
    return [f for f in out if not (f["path"] in seen or seen.add(f["path"]))]


def _drives() -> list[Path]:
    """The drives that are connected beside the inside disk."""
    if sys.platform == "win32":
        own = Path(os.environ.get("SystemDrive", "C:") + "\\")
        return [Path(d) for d in getattr(os, "listdrives", lambda: [])() if Path(d) != own]
    out = []
    for base in MOUNT_BASES:
        fixed = Path("/", *[b for b in base if b != "*"])
        try:
            parents = [x for x in fixed.iterdir() if x.is_dir()] if base[-1] == "*" else [fixed]
        except OSError:
            continue
        for parent in parents:
            try:
                out += [x for x in parent.iterdir() if not x.name.startswith(".") and not x.is_symlink() and os.path.ismount(x)]
            except OSError:
                continue
    return sorted(set(out))


def found() -> list[dict]:
    """Drives that could take books: every connected drive one can write to that no folder of the list lies on, with its folder "Scans" (or "scans",
    however it is written). A drive without one gets it when it is chosen. Backup drives and drives of the system do not count. Writes nothing."""
    known = set()
    for f in folders():
        try:
            known.add(f.stat().st_dev)
        except OSError:
            continue
    out = []
    for drive in _drives():
        try:
            names = os.listdir(drive)
            if drive.stat().st_dev in known or not os.access(drive, os.W_OK) or any(n == "Backups.backupdb" or n.endswith((".backupbundle", ".sparsebundle", ".inProgress")) for n in names):
                continue
            own = next((n for n in ("Scans", "scans", *sorted(names)) if n in names and n.casefold() == "scans" and (drive / n).is_dir()), None)
            space = shutil.disk_usage(drive)
        except OSError:                                          # a backup drive of the system may not be looked into
            continue
        out.append({"path": str(drive / (own or "Scans")), "name": drive.name or str(drive), "exists": own is not None,
                    "free_gb": round(space.free / 1e9, 1), "total_gb": round(space.total / 1e9)})
    return sorted(out, key=lambda x: (not x["exists"], -x["free_gb"]))


def adopt(folder: str) -> Path:
    """A folder to move something to: one of the list, or one `found` offers. That one is made, if need be, and put on the list."""
    path = Path(folder or "").expanduser()
    if path in folders():
        if not check(path)["ok"]:
            raise ValueError(f"The folder is not connected: {folder}")
        return path
    if not folder or str(path) not in {x["path"] for x in found()}:
        raise ValueError(f"Folder not found: {folder}")
    path.mkdir(exist_ok=True)
    return add(str(path))


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


NOT_COPIED = (".lock", "project.db-shm")


def copy_tree(source: Path, dest: Path) -> None:
    """Copies a folder to a new place and compares every file by checksum; `dest` appears only when all of it is there. Several names for one file (the
    pages in book order) stay one file. What changes while it is copied is copied again. Anything that goes wrong (also Cancel) leaves nothing behind."""
    def look() -> dict[Path, os.stat_result]:
        out = {}
        for f in source.rglob("*"):
            try:
                if f.name not in NOT_COPIED and f.is_file():
                    s = f.stat()
                    if s.st_size or f.name != "project.db-wal":      # (the empty log of the database comes and goes with every look at the book)
                        out[f.relative_to(source)] = s
            except FileNotFoundError:
                continue
        return out
    part = dest.with_name(f".{dest.name}.moving")
    make_dirs(dest.parent)
    shutil.rmtree(part, ignore_errors=True)
    files = look()
    size = sum({(s.st_dev, s.st_ino): s.st_size for s in files.values()}.values())
    if shutil.disk_usage(dest.parent).free < size * 1.05:
        raise ValueError(f"Not enough disk space: {size / 1e9:.1f} GB needed")
    done: dict[Path, tuple] = {}
    try:
        make_dirs(part)
        for d in source.rglob("*"):
            if d.is_dir():
                (part / d.relative_to(source)).mkdir(parents=True, exist_ok=True)
        for _ in range(4):
            todo = [r for r, s in files.items() if done.get(r) != (s.st_mtime_ns, s.st_size)]
            gone = [r for r in done if r not in files]
            if not todo and not gone:
                break
            for r in gone:
                (part / r).unlink(missing_ok=True)
                done.pop(r)
            links: dict[tuple, Path] = {}
            whole, sofar = sum(files[r].st_size for r in todo), 0
            for r in todo:
                s, out = files[r], part / r
                make_dirs(out.parent)
                out.unlink(missing_ok=True)
                first = links.get((s.st_dev, s.st_ino)) if s.st_nlink > 1 else None
                try:
                    if first is None:
                        raise OSError
                    os.link(first, out)
                except OSError:                                  # the first name of the file, or a disk that knows no second names
                    try:
                        shutil.copy2(source / r, out)
                    except FileNotFoundError:
                        if (source / r).exists():
                            raise
                        continue                                 # gone meanwhile: the next look no longer finds it
                    if _sha(out) != _sha(source / r) and (source / r).stat().st_mtime_ns == s.st_mtime_ns:
                        raise ValueError(f"The copy differs from the original: {r.name}")
                    links[(s.st_dev, s.st_ino)] = out
                done[r] = (s.st_mtime_ns, s.st_size)
                sofar += s.st_size
                PG.report("Copying", sofar >> 20, max(1, whole >> 20))
            files = look()
        else:
            raise ValueError("The book is being changed: move it when nothing else works on it")
        if dest.is_dir():
            dest.rmdir()                                         # an empty folder gives way, a filled one is an error
        os.replace(part, dest)
    except BaseException:
        shutil.rmtree(part, ignore_errors=True)
        raise


def move(name: str, target: str) -> Path:
    """Moves a book to another folder of the list: copy, compare every file by checksum, only then delete the original.
    Anything that goes wrong (also Cancel) removes the half copy and leaves the book where it was."""
    from . import finished as FIN, workplace
    from .project import Project
    source = find(name)
    dest_root = Path(target).expanduser()
    if source is None:
        raise ValueError(f"No project found: {name}")
    if dest_root not in folders() or not check(dest_root)["ok"]:
        raise ValueError(f"Folder not found: {target}")
    dest = dest_root / name
    if dest == source:
        return source
    if dest.exists():
        raise ValueError(f"A folder with this name is already there: {dest}")
    linked = workplace._link(source)
    if linked is not None and not workplace.can_link(dest_root):
        raise ValueError("The disk of this book knows no links: its work files have to stay with it")
    p = Project(source)
    try:
        p.check_lock()
        p.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        p.db.close()
    copy_tree(source, dest)
    old = source.with_name(f".{name}.moved")                     # from here on there is one book of this name, the new one
    shutil.rmtree(old, ignore_errors=True)
    os.replace(source, old)
    FIN.moved(dest)
    workplace.moved(dest, linked)
    shutil.rmtree(old, ignore_errors=True)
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
