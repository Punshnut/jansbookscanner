"""Backups of the books on another disk or in another folder, with several states to go back to.

<place>/jbsbackup/<book>/files/   every file once, under its name and the start of its checksum (raw/s000012.1a2b3c4d5e.jpg): never overwritten
<place>/jbsbackup/<book>/states/  one small list per state (which file it had, with checksum); a state costs only what had changed

That needs no links, so a FAT stick will do, and the pictures can be taken out by hand. A state counts from the moment its list is written, as the last
step: a drive that is pulled out in the middle leaves the older states whole, and what was copied is not copied again. The drive may come and go; what is on
it is read from the drive itself, so two sticks in turn work as well. <Scans>/backups.json only remembers what to show while it is away.
Not in a backup: what can be computed again (cache, page folder, diagnostics)."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import uuid
from contextlib import suppress
from pathlib import Path

from . import finished as FIN, places, prefs, progress as PG
from .config import DEFAULTS

FOLDER = "jbsbackup"
ID = "jbsbackup.json"
BURNED = "burned.json"                       # in the book: when something was blacked out for good (older states show it and go)
KEYS = ("backup_dir", "backup_auto", "backup_keep", "backup_days", "backup_step", "backup_finished")
LEFT_OUT = {"cache", "pages", "debug", "backup", "pdf", "finished.json", "work.json"}       # made again, or true only for the place the book lies at
NOT_MEANT = {"project.db", "project.json", "events.jsonl"}      # they change without the book changing: the database is compared by what it says, the log and the copy of the settings not at all
FAT_LIMIT = 2 ** 32 - 1
RETRY_S = 3600
GAP_S = 600                                  # an automatic backup looks at a book again after this time at the earliest
_LOCK = threading.Lock()

README = """Backups made by jbs (jansbookscanner), one folder per book.

files/   the raw pictures, the database, corrections and finished files. Each file lies here once; the ten characters before the ending are the
         start of its checksum (SHA-256). The pictures can be opened and copied by hand.
states/  one list per state of the book, named by date and time.

To bring a book back: jbs > Settings > Backup, or in the terminal `jbs backup restore BOOK`.
Please do not rename or delete single files; old states are removed by jbs itself.
"""


class Away(ValueError):
    """The backup folder is not connected."""


# ---------------------------------------------------------------- where

def settings_of(root: Path) -> dict:
    """The backup settings as they count for this book. Read without opening the book (every minute, for every book)."""
    out = {k: v for k, v in prefs.base().items() if k in KEYS}
    db = sqlite3.connect(Path(root) / "project.db", timeout=5)
    try:
        out.update({k: json.loads(v) for k, v in db.execute("SELECT key, value FROM settings WHERE key LIKE 'backup%'") if k in KEYS})
    except sqlite3.Error:
        pass
    finally:
        db.close()
    return out


def _is_drive_there(path: Path) -> bool:
    mp = places.mount_point(path)
    if mp is None:
        return True
    return mp.is_dir() and (sys.platform != "darwin" or os.path.ismount(mp))       # (a folder of that name left on the inside disk is not the drive)


def _shelf(base: Path) -> Path:
    """The folder jbsbackup in the chosen folder: the chosen one itself when it is called so, or one that is there in another spelling."""
    if base.name.casefold() == FOLDER:
        return base
    with suppress(OSError):
        for d in base.iterdir():
            if d.name.casefold() == FOLDER and d.is_dir():
                return d
    return base / FOLDER


def _read(path: Path) -> dict:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(path: Path, data: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def _notes() -> dict:
    return _read(places.main() / "backups.json")


def _note(change) -> None:
    with _LOCK:
        d = _notes()
        change(d)
        with suppress(OSError):
            places.make_dirs(places.main())
            _write(places.main() / "backups.json", d)


def locate(folder: str) -> dict:
    """{folder, shelf, ok, id, name}: whether the chosen folder is within reach. A drive that comes back under another name or letter is known by its mark."""
    base = Path(folder).expanduser()
    if _is_drive_there(base) and (base.is_dir() or (base.name.casefold() == FOLDER and base.parent.is_dir())):
        shelf = _shelf(base)
        return {"folder": folder, "shelf": str(shelf), "ok": True, "id": _read(shelf / ID).get("id", ""), "name": places.disk_name(base)}
    known, mp = _notes().get("folders", {}).get(folder, ""), places.mount_point(base)
    if known:
        for drive in places._drives():
            shelf = _shelf(drive / base.relative_to(mp)) if mp else _shelf(drive)
            if _read(shelf / ID).get("id") == known:
                return {"folder": folder, "shelf": str(shelf), "ok": True, "id": known, "name": drive.name or str(drive)}
    return {"folder": folder, "shelf": str(_shelf(base)), "ok": False, "id": known, "name": places.disk_name(base)}


def drives() -> list[dict]:
    """Connected drives that could take backups (those of the system's own backup and the ones one cannot write to do not count)."""
    out = []
    for d in places._drives():
        try:
            names = os.listdir(d)
            if os.access(d, os.W_OK) and not any(n == "Backups.backupdb" or n.endswith((".backupbundle", ".sparsebundle", ".inProgress", ".previous")) for n in names):
                out.append({"path": str(d), "name": d.name or str(d), "free_gb": round(shutil.disk_usage(d).free / 1e9, 1), "ok": True, "why": "drive"})
        except OSError:
            continue
    return out


def check_folder(folder: str) -> str:
    """The folder as a setting: one that is there and can be written to, and not inside a book."""
    if not folder:
        return ""
    if folder in _notes().get("folders", {}):                  # used before: it may be away just now
        return folder
    base = Path(folder).expanduser()
    if not base.is_absolute() or not base.is_dir() or not _is_drive_there(base):
        raise ValueError(f"Folder not found: {folder}")
    if any((d / "project.db").is_file() for d in (base, *base.parents)):
        raise ValueError("The backup cannot lie inside a book")
    if not places.check(base)["ok"]:
        raise ValueError(f"Folder is not writable: {folder}")
    return str(base)


def _open_shelf(folder: str) -> dict:
    """The place, ready to write: with the mark and the note for people."""
    t = locate(folder)
    if not t["ok"]:
        raise Away(f"The backup folder is not connected: {folder}")
    shelf = places.make_dirs(Path(t["shelf"]))
    if not t["id"]:
        t["id"] = uuid.uuid4().hex
        _write(shelf / ID, {"id": t["id"], "made": time.strftime("%Y-%m-%d")})
    if not (shelf / "README.txt").exists():
        (shelf / "README.txt").write_text(README, encoding="utf-8")
    _note(lambda d: d.setdefault("folders", {}).update({folder: t["id"]}))
    return t


# ---------------------------------------------------------------- what

def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _wanted(root: Path, finished: bool) -> list[tuple[str, Path]]:
    """Every file of the book that cannot be computed again, and its finished files: [(name in the book, path)]. Whatever is new in a book is in it by itself."""
    out = []
    for d in sorted(root.iterdir()):
        if d.name in LEFT_OUT or d.name.startswith((".", "project.db")) or d.name.endswith(".tmp") or d.is_symlink():
            continue
        out += [(d.name, d)] if d.is_file() else [(f.relative_to(root).as_posix(), f) for f in sorted(d.rglob("*")) if f.is_file() and not f.is_symlink() and not f.name.startswith(".") and f.suffix != ".tmp"]
    if finished and not FIN.away(root):
        base = FIN.folder(root)
        out += [("pdf/" + f.relative_to(base).as_posix(), f) for f in sorted(base.rglob("*")) if f.is_file() and not f.is_symlink() and not f.name.startswith(".") and f.suffix not in (".tmp", ".part", ".jbs")]
    return out


def key(root: Path, finished: bool) -> str:
    """Changes whenever something in the book may have changed. Cheap: names, sizes and times, nothing is read."""
    root = Path(root)
    rows = []
    for name in ("project.db", "project.db-wal"):
        with suppress(OSError):
            s = (root / name).stat()
            if s.st_size:
                rows.append((name, s.st_size, s.st_mtime_ns))
    for name, f in _wanted(root, finished):
        if name not in NOT_MEANT:
            with suppress(OSError):
                s = f.stat()
                rows.append((name, s.st_size, s.st_mtime_ns))
    return hashlib.sha256(repr(rows).encode()).hexdigest()[:16]


def _says(db: Path) -> str:
    """Checksum of what the database says, without the work list of the background."""
    h, con = hashlib.sha256(), sqlite3.connect(db)
    try:
        for (table,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT IN ('tasks') AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall():
            h.update(table.encode())
            for row in con.execute(f'SELECT * FROM "{table}" ORDER BY rowid'):
                h.update(repr(tuple(row)).encode())
    finally:
        con.close()
    return h.hexdigest()


def _home(shelf: Path, root: Path, born: str) -> Path:
    """The folder of this book in the backup. Another book of the same name (deleted, begun anew) gets a folder of its own."""
    n, d = 2, shelf / root.name
    while d.exists() and _read(d / "book.json").get("born", born) != born:
        d, n = shelf / f"{root.name}-{n}", n + 1
    return d


def _lists(home: Path) -> list[Path]:
    return sorted((f for f in (home / "states").glob("*.json") if not f.name.startswith(".")), reverse=True) if (home / "states").is_dir() else []


def _stored(home: Path, entry: list) -> Path:
    """The file an entry of a list means. Lists come from a disk others may have written on: nothing outside the folder is ever touched."""
    f = (home / "files" / entry[3])
    if (home / "files").resolve() not in f.resolve().parents:
        raise ValueError(f"Unsafe file name in the backup: {entry[3]}")
    return f


def _name(rel: str, sha: str) -> str:
    p = Path(rel)
    return (p.parent / f"{p.stem}.{sha[:10]}{p.suffix}").as_posix()


def _put(source: Path, dest: Path, sha: str) -> None:
    """Copies one file and reads its checksum on the way; under its name it appears only when it is whole."""
    places.require_connected(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp, h = dest.with_name(dest.name + ".tmp"), hashlib.sha256()
    try:
        with open(source, "rb") as src, open(tmp, "wb") as out:
            for block in iter(lambda: src.read(1 << 20), b""):
                h.update(block)
                out.write(block)
            out.flush()
            os.fsync(out.fileno())
        if h.hexdigest() != sha or tmp.stat().st_size != source.stat().st_size:
            raise ValueError(f"The copy differs from the original: {source.name}")
        os.replace(tmp, dest)
    except BaseException:
        with suppress(OSError):
            tmp.unlink(missing_ok=True)
        raise


# ---------------------------------------------------------------- which states stay

def _period(ts: float, step: str) -> tuple | None:
    d = time.localtime(ts)
    return {"day": d[:3], "week": time.strftime("%G-%V", d)}.get(step)


def staying(states: list[dict], keep: int, days: int, now: float, burned: float = 0) -> list[dict]:
    """Which of the states (newest first: {at, raw, ...}) stay: the newest `keep`, none older than `days` (0 = no limit), the newest always.
    A loss never pushes out what was lost: when pictures are gone, the last state that still has clearly more of them stays beyond that. States from before a
    blacking out for good never stay."""
    alive = [s for s in states if s["at"] >= burned]
    out = [s for i, s in enumerate(alive[:max(1, keep)]) if i == 0 or not days or now - s["at"] <= days * 86400]
    if out:
        most = max(s["raw"] for s in out)
        fuller = next((s for s in alive if s not in out and s["raw"] > most * 1.1 and s["raw"] >= most + 5), None)
        if fuller:
            out.append(fuller)
    return out


def _raw(files: dict) -> int:
    return sum(1 for n in files if n.startswith("raw/") and n.lower().endswith((".jpg", ".jpeg", ".png", ".tif", ".tiff")))


def _sweep(home: Path) -> None:
    """Files that no state names any more go. If one list cannot be read nothing goes at all."""
    used = set()
    for f in _lists(home):
        files = _read(f).get("files")
        if not isinstance(files, dict):
            return
        used |= {e[3] for e in files.values()}
    base = home / "files"
    for f in list(base.rglob("*")):
        if f.is_file() and f.relative_to(base).as_posix() not in used:
            with suppress(OSError):
                f.unlink()


# ---------------------------------------------------------------- making one

def run(project, by_hand: bool = True) -> dict:
    """Brings the backup of a book up to date. {new, at, states, copied_mb, left_out}; new = False when nothing had changed since the last state."""
    root = Path(project.root)
    cfg = {k: project.setting(k) for k in KEYS}
    if not str(cfg["backup_dir"] or "").strip():
        raise ValueError("No folder for backups is set")
    t = _open_shelf(cfg["backup_dir"])
    try:
        return _run(project, root, cfg, t, by_hand)
    except OSError as e:
        if not locate(cfg["backup_dir"])["ok"]:                 # pulled out meanwhile: the older states are whole, the rest follows next time
            raise Away(f"The backup folder is not connected: {cfg['backup_dir']}") from e
        raise


def _run(project, root: Path, cfg: dict, t: dict, by_hand: bool) -> dict:
    from ..output import cleared
    with suppress(sqlite3.Error):
        project.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")   # else closing the book alone would look like a change
    shelf, now, before = Path(t["shelf"]), time.time(), key(root, cfg["backup_finished"])
    born = project.get_meta("created") or ""
    home = _home(shelf, root, born)
    (home / "states").mkdir(parents=True, exist_ok=True)
    old = {f: _read(f) for f in _lists(home)}
    last = next((s for s in old.values() if s.get("files")), {})
    known = last.get("files", {})
    fat = places.filesystem(shelf) in places.SMALL_FILES
    files: dict[str, list] = {}
    left_out: list[str] = []
    with tempfile.TemporaryDirectory(prefix="jbs-backup-") as tmp:
        db = Path(tmp) / "project.db"
        out = sqlite3.connect(db)
        try:
            project.db.backup(out)                              # first: every picture it names is there already
        finally:
            out.close()
        wanted = [("project.db", db)] + _wanted(root, cfg["backup_finished"])
        sizes, todo = {}, 0
        for rel, f in wanted:
            with suppress(FileNotFoundError):
                s = f.stat()
                sizes[rel] = s
                e = known.get(rel)
                if not (e and e[1] == s.st_size and e[2] == s.st_mtime_ns):
                    todo += s.st_size
        free = shutil.disk_usage(shelf).free
        if todo > free - 50e6:
            raise ValueError(f"Not enough room for the backup: {todo / 1e9:.1f} GB needed, {free / 1e9:.1f} GB free ({t['name'] or places.disk_name(shelf) or shelf})")
        whole, done, copied = sum(s.st_size for s in sizes.values()), 0, 0
        for rel, f in wanted:
            s = sizes.get(rel)
            if s is None:
                continue
            PG.report("Copying", done >> 20, max(1, whole >> 20))
            if fat and s.st_size > FAT_LIMIT:
                left_out.append(rel)
                continue
            try:
                e = known.get(rel)
                sha = e[0] if e and e[1] == s.st_size and e[2] == s.st_mtime_ns else _sha(f)
                entry = [sha, s.st_size, s.st_mtime_ns, _name(rel, sha)]
                dest = _stored(home, entry)
                if not (dest.is_file() and dest.stat().st_size == s.st_size):
                    _put(f, dest, sha)
                    copied += s.st_size
            except FileNotFoundError:
                if f.exists():
                    raise
                continue                                        # deleted meanwhile
            files[rel] = entry
            done += s.st_size
        says = _says(db)
    if FIN.away(root) and cfg["backup_finished"]:              # they exist, only not within reach now: the last copy stands for them
        files.update({r: e for r, e in known.items() if r.startswith("pdf/")})
    meaning = hashlib.sha256(json.dumps([says] + sorted((r, e[0]) for r, e in files.items() if r not in NOT_MEANT)).encode()).hexdigest()
    new = meaning != last.get("meaning")
    burned = float(_read(root / BURNED).get("at") or 0)
    if new:
        stamp, n = time.strftime("%Y-%m-%d_%H%M%S", time.localtime(now)), 2
        name = home / "states" / f"{stamp}.json"
        while name.exists():
            name, n = home / "states" / f"{stamp}-{n}.json", n + 1
        state = {"v": 1, "at": now, "book": root.name, "title": project.get_meta("title") or root.name, "pages": len(project.pages()), "captures": project.capture_count(),
                 "raw": _raw(files), "by_hand": by_hand, "meaning": meaning, "left_out": left_out, "files": files}
        _write(home / "book.json", {"born": born, "title": state["title"]})
        _write(name, state)
        period = _period(now, cfg["backup_step"])
        if last and period and not last.get("by_hand") and _period(last["at"], cfg["backup_step"]) == period and last.get("raw", 0) <= state["raw"] * 1.1 + 5:
            prev = next(f for f, s in old.items() if s is last)
            prev.unlink()                                       # one state a day (or week): the newer one takes its place
            old.pop(prev)
        old = {name: state, **old}
    good = [{**s, "file": f, "raw": s.get("raw", 0)} for f, s in old.items() if s.get("files") and s.get("at")]
    stay = {s["file"] for s in staying(good, int(cfg["backup_keep"]), int(cfg["backup_days"]), now, burned)}
    if not new and not stay and good:                           # everything on the drive is older than the blacking out, yet the book says the same: cannot be, keep the newest
        stay = {good[0]["file"]}
    for s in good:
        if s["file"] not in stay:
            s["file"].unlink(missing_ok=True)
    renewed = any(r.startswith("pdf/") for r in files) or cleared.waiting(root)      # (after a blacking out the old finished files must go here too)
    for s in good[1:] if new or cleared.waiting(root) else []:
        if s["file"] in stay and renewed and any(r.startswith("pdf/") for r in s["files"]):      # finished files are kept with the newest state only
            _write(s["file"], {**{k: v for k, v in s.items() if k != "file"}, "files": {r: e for r, e in s["files"].items() if not r.startswith("pdf/")}})
    _sweep(home)
    rows = states(home)
    _remember(root, t, before, now, rows)
    return {"new": new, "at": rows[0]["at"] if rows else now, "states": len(rows), "copied_mb": round(copied / 2**20, 1), "left_out": left_out}


def _remember(root: Path, t: dict, k: str, now: float, rows: list[dict]) -> None:
    def change(d):
        b = d.setdefault("books", {}).setdefault(str(root), {})
        b.pop("failed", None)
        b.setdefault("keys", {})[t["id"]] = k
        b.update(checked=now, place=t["folder"], disk=t["name"], states=[{x: r[x] for x in ("at", "mb", "pages", "captures")} for r in rows])
        d["books"] = {p: v for p, v in d["books"].items() if (Path(p) / "project.db").is_file() or places.mount_point(Path(p))}
    _note(change)


def failed(root: Path, why: str) -> None:
    """An automatic backup that failed is tried again after an hour, not every minute."""
    _note(lambda d: d.setdefault("books", {}).setdefault(str(root), {}).update(failed={"at": time.time(), "why": why[:300]}))


def due(root: Path, cfg: dict, t: dict) -> bool:
    """Whether an automatic backup has something to do on the drive `t` (see `locate`)."""
    if not (cfg.get("backup_dir") and cfg.get("backup_auto") and t["ok"]):
        return False
    b = _notes().get("books", {}).get(str(root), {})
    if time.time() - float((b.get("failed") or {}).get("at") or 0) < RETRY_S:
        return False
    if not t["id"] or t["id"] not in b.get("keys", {}):
        return True
    if b["keys"][t["id"]] != key(root, cfg["backup_finished"]):
        return time.time() - float(b.get("checked") or 0) >= GAP_S
    return not (Path(t["shelf"]) / root.name).is_dir() and not any(Path(t["shelf"]).glob(f"{root.name}-*"))      # deleted by hand on the drive


# ---------------------------------------------------------------- looking and going back

def states(home: Path) -> list[dict]:
    """The states of one book, newest first."""
    out = []
    for f in _lists(home):
        s = _read(f)
        files = s.get("files")
        if isinstance(files, dict) and s.get("at"):
            out.append({"id": f.stem, "at": s["at"], "title": s.get("title", ""), "pages": s.get("pages"), "captures": s.get("captures"), "raw": s.get("raw", 0), "by_hand": bool(s.get("by_hand")),
                        "finished": any(r.startswith("pdf/") for r in files), "left_out": s.get("left_out") or [], "mb": round(sum(e[1] for e in files.values()) / 2**20, 1)})
    return out


def home_of(project) -> Path | None:
    """The folder of this book in the backup, when it is within reach and there."""
    folder = str(project.setting("backup_dir") or "").strip()
    t = locate(folder) if folder else None
    d = _home(Path(t["shelf"]), Path(project.root), project.get_meta("created") or "") if t and t["ok"] else None
    return d if d and d.is_dir() else None


def overview() -> dict:
    """Every book with where its backup goes and how old it is, every place, and the books that are only in a backup."""
    notes, spots, books, mine = _notes().get("books", {}), {}, [], set()
    every = prefs.base().get("backup_dir") or ""
    for root in places.projects():
        cfg = settings_of(root)
        folder = str(cfg["backup_dir"] or "").strip()
        if folder and folder not in spots:
            spots[folder] = locate(folder)
        t, b = spots.get(folder), notes.get(str(root), {})
        same = b.get("place") == folder
        books.append({"name": root.name, "folder": folder, "auto": bool(cfg["backup_auto"]), "ok": bool(t and t["ok"]), "disk": t["name"] if t else "", "states": len(b.get("states") or []) if same else 0,
                      "at": b.get("checked") if same else None, "due": bool(folder) and (not same or (t["id"] or "?") not in b.get("keys", {}) or b["keys"][t["id"]] != key(root, cfg["backup_finished"])),
                      "same_disk": bool(t and t["ok"]) and _same_disk(root, Path(t["shelf"])), "failed": (b.get("failed") or {}).get("why", "")})
        mine.add(root.name)
    if every and every not in spots:
        spots[every] = locate(every)
    out = []
    for folder, t in spots.items():
        row = {**t, "free_gb": None, "others": []}
        if t["ok"]:
            shelf = Path(t["shelf"])
            with suppress(OSError):
                row["free_gb"] = round(shutil.disk_usage(shelf if shelf.is_dir() else shelf.parent).free / 1e9, 1)
                for d in sorted(shelf.iterdir()) if shelf.is_dir() else []:
                    if d.is_dir() and d.name not in mine and _lists(d):
                        row["others"].append({"name": d.name, "title": _read(d / "book.json").get("title") or d.name, "states": states(d)})
        out.append(row)
    return {"books": books, "places": out}


def _same_disk(root: Path, shelf: Path) -> bool:
    while not shelf.exists() and shelf != shelf.parent:
        shelf = shelf.parent
    try:
        return shelf.stat().st_dev == Path(root).stat().st_dev
    except OSError:
        return False


def verify(home: Path) -> dict:
    """Reads every file of the backup and compares its checksum. A damaged one is set aside, so that the next backup brings it anew."""
    entries = {e[3]: e for f in _lists(home) for e in (_read(f).get("files") or {}).values()}
    bad, whole, done = [], sum(e[1] for e in entries.values()), 0
    for e in entries.values():
        PG.report("Copying", done >> 20, max(1, whole >> 20))
        f = _stored(home, e)
        if not f.is_file():
            bad.append(e[3])
        elif _sha(f) != e[0]:
            bad.append(e[3])
            f.unlink()
        done += e[1]
    if bad:
        _note(lambda d: [b.pop("keys", None) for p, b in d.get("books", {}).items() if Path(p).name == home.name])
    hurt = [f.stem for f in _lists(home) if any(e[3] in bad for e in (_read(f).get("files") or {}).values())]
    return {"files": len(entries), "bad": sorted(bad), "states": hurt}


def restore(home: Path, state: str, back: bool = False) -> Path:
    """Brings a state back, every file compared by checksum. As a further book beside the present one, or (back) in its place: the present one then goes
    into the bin, from where it can be taken out again. Nothing is overwritten."""
    from . import trash, workplace
    from .project import Project
    home = Path(home)
    files = next((_read(f).get("files") for f in _lists(home) if f.stem == state), None)
    if not isinstance(files, dict) or "project.db" not in files:
        raise ValueError("This state is not in the backup any more")
    name = _read(home / "states" / f"{state}.json").get("book") or home.name
    if Path(name).name != name or name.startswith((".", "_")):
        raise ValueError(f"Unsafe file name in the backup: {name}")
    now = places.find(name)
    base = now.parent if now else places.new_books()
    day = state[:10]
    size = sum(e[1] for e in files.values())
    if shutil.disk_usage(base).free < size * 1.03 + 200e6:
        raise ValueError(f"Not enough disk space: {size / 1e9:.1f} GB needed")

    def free_name(want: str) -> Path:
        out, n = base / want, 2
        while out.exists():
            out, n = base / f"{want}-{n}", n + 1
        return out
    tmp = Path(tempfile.mkdtemp(dir=base, prefix=".restore-"))
    try:
        done = 0
        for rel, e in files.items():
            PG.report("Copying", done >> 20, max(1, size >> 20))
            out, src = tmp / rel, _stored(home, e)
            if tmp.resolve() not in out.resolve().parents:
                raise ValueError(f"Unsafe file name in the backup: {rel}")
            if not src.is_file():
                raise ValueError(f"A file is missing in the backup: {e[3]}")
            try:
                _put(src, out, e[0])
            except ValueError as err:
                raise ValueError(f"A file in the backup is damaged: {e[3]}") from err
            with suppress(OSError):
                os.utime(out, ns=(e[2], e[2]))
            done += e[1]
        if back and now:
            p = Project(now)
            try:
                p.check_lock()
                p.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            finally:
                p.db.close()
            link = workplace._link(now)
            aside = free_name(f"{name}_{time.strftime('%Y-%m-%d')}_before")
            os.replace(now, aside)
            FIN.moved(aside)
            workplace.moved(aside, link)
            trash.move_to_bin(aside)
            target = now
        else:
            target = free_name(name if now is None else f"{name}_{day}")
        os.replace(tmp, target)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    p = Project(target)
    try:
        if target.name != name:                                 # two books of the same title are told apart
            p.set_meta("title", f"{p.get_meta('title') or name} ({day})")
        p.rebuild_pages_dir()
    finally:
        p.db.close()
    return target


assert set(KEYS) <= set(DEFAULTS)
