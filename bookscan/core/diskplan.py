"""Which disk for what: measures the connected disks and says where the books (read), the work files (written and read again) and the finished files
(written) lie best. An export reads and writes at once. A hard disk has to move its head back and forth for that, two disks do not; a fast disk is best for
the work files. Nothing here moves anything: `best` proposes, `apply` sets the choice for all books (places.py)."""
from __future__ import annotations

import os
import plistlib
import random
import re
import shutil
import subprocess
import sys
import time
from contextlib import suppress
from itertools import product
from pathlib import Path

from . import places, workplace

MB = 1 << 20
AMOUNT = {"books": 170, "work": 430, "finished": 290}       # megabytes per 100 pages (measured on books of 246 and 764 pages)
ROOM_GB = 20                                                # so much has to be free where something is put anew: work and files of a thick book
GAIN = 0.1                                                  # a change has to save at least this share of the disk time, or things stay as they are
SECONDS = 2.0                                               # each of the four measurements of a disk ends after this time
SIZE_MB = 192
PROBE = ".jbs-speed-test"


def _mac(path: Path) -> dict:
    mount = Path(path)
    while not os.path.ismount(mount):
        mount = mount.parent
    raw = subprocess.run(["diskutil", "info", "-plist", str(mount)], capture_output=True, timeout=15).stdout
    d = plistlib.loads(raw)
    stores = [str(x.get("APFSPhysicalStore", "")) for x in d.get("APFSPhysicalStores") or []]
    part = stores[0] if stores and stores[0] else str(d.get("ParentWholeDisk") or d.get("DeviceIdentifier") or "")
    m = re.match(r"disk\d+", part)                           # two volumes, one disk: they share its head
    return {"disk": m.group(0) if m else "", "solid": d.get("SolidState")}


def _linux(path: Path) -> dict:
    dev = os.stat(path).st_dev
    node = Path(f"/sys/dev/block/{os.major(dev)}:{os.minor(dev)}").resolve(strict=True)
    while (node / "slaves").is_dir() and any((node / "slaves").iterdir()):      # encrypted or logical volume: the disk below it
        node = next((node / "slaves").iterdir()).resolve()
    if (node / "partition").exists():
        node = node.parent
    turns = node / "queue" / "rotational"
    return {"disk": node.name, "solid": turns.read_text().strip() == "0" if turns.exists() else None}


def facts(path: Path) -> dict:
    """{disk, solid}: the piece of hardware a folder lies on, and whether it is a solid-state disk (None = cannot be told, the measurement decides)."""
    path = Path(path).expanduser()
    out: dict = {"disk": "", "solid": None}
    with suppress(OSError, ValueError, StopIteration, subprocess.SubprocessError, plistlib.InvalidFileException):
        out.update(_mac(path) if sys.platform == "darwin" else _linux(path) if sys.platform == "linux" else {})
    if not out["disk"]:
        with suppress(OSError):
            out["disk"] = f"dev{os.stat(path).st_dev}"
    return out


def _open(path: Path, flags: int) -> int:
    """Past the memory of the system, or the test measures that instead of the disk."""
    fd = os.open(path, flags | getattr(os, "O_BINARY", 0), 0o600)
    if sys.platform == "darwin":
        import fcntl
        fcntl.fcntl(fd, fcntl.F_NOCACHE, 1)
    return fd


def _flush(fd: int) -> None:
    if sys.platform == "darwin":
        import fcntl
        with suppress(OSError):
            fcntl.fcntl(fd, fcntl.F_FULLFSYNC)
            return
    os.fsync(fd)
    if hasattr(os, "posix_fadvise"):
        os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)


def measure(folder: str | Path, seconds: float = SECONDS, size_mb: int = SIZE_MB) -> dict:
    """{read, write, both} in megabytes a second, {wait} in milliseconds until a disk finds another place. `both` is reading and writing in turns, as an
    export does on one disk. Writes one file of at most twice `size_mb` and removes it."""
    base = Path(folder).expanduser()
    if shutil.disk_usage(base).free < 4 * size_mb * MB:
        raise ValueError(f"Not enough disk space: {4 * size_mb / 1000:.1f} GB needed")
    one, two, block = base / f"{PROBE}-1", base / f"{PROBE}-2", os.urandom(4 * MB)
    fds: list[int] = []

    def until(step, most: int) -> tuple[int, float]:
        t, n = time.perf_counter(), 0
        while n < most and (n < 2 or time.perf_counter() - t < seconds):
            step(n)
            n += 1
        return n, t
    try:
        w = _open(one, os.O_RDWR | os.O_CREAT | os.O_TRUNC)
        fds.append(w)
        n, t = until(lambda i: os.write(w, block), size_mb // 4)
        _flush(w)
        write = n * 4 / (time.perf_counter() - t)
        blocks = n
        r = _open(one, os.O_RDONLY)
        fds.append(r)
        n, t = until(lambda i: os.read(r, 4 * MB), blocks)
        read = n * 4 / (time.perf_counter() - t)

        def jump(_):
            os.lseek(r, random.randrange(0, blocks * 4 * MB - 16384) // 4096 * 4096, os.SEEK_SET)
            os.read(r, 16384)
        n, t = until(jump, 200)
        wait = (time.perf_counter() - t) / n * 1000
        os.lseek(r, 0, os.SEEK_SET)
        x = _open(two, os.O_RDWR | os.O_CREAT | os.O_TRUNC)
        fds.append(x)

        def turn(_):
            os.write(x, os.read(r, 4 * MB))
        n, t = until(turn, blocks)
        _flush(x)
        both = n * 8 / (time.perf_counter() - t)
    finally:
        for fd in fds:
            with suppress(OSError):
                os.close(fd)
        for f in (one, two):
            f.unlink(missing_ok=True)
    return {"read": round(read, 1), "write": round(write, 1), "both": round(both, 1), "wait": round(wait, 2)}


def disks() -> list[dict]:
    """Every folder jbs uses and every connected drive that could be used: {path, name, used, ok, free_gb, warn, disk, solid, work (can hold work files of books)}."""
    out = [{"path": f["path"], "name": f["name"], "used": True, "ok": f["ok"], "free_gb": f["free_gb"], "warn": f["warn"]} for f in places.table()]
    out += [{"path": f["path"], "name": f["name"], "used": False, "ok": True, "free_gb": f["free_gb"], "warn": ""} for f in places.found()]
    for d in out:
        near = Path(d["path"])
        near = near if near.is_dir() else near.parent
        d.update(facts(near) if d["ok"] else {"disk": "", "solid": None})
        if d["ok"] and not d["warn"]:
            kind = places.filesystem(near)
            d["warn"] = "network drive" if kind in places.NETWORK else "FAT disk" if kind in places.SMALL_FILES else ""
    return out


def now() -> dict:
    """The choice for all books as it stands: {books, work, finished}, each a folder."""
    try:
        books = str(places.new_books())
    except ValueError:                                       # its disk is not connected
        books = str(places.main())
    return {"books": books, "work": places.work() or books, "finished": places.finished() or books}


def seconds(where: dict, by: dict[str, dict]) -> float:
    """Disk time of an export per 100 pages: photos in and work files out, then work files in and finished files out. On one disk in turns, on two at once."""
    def step(src: str, mb_in: float, dst: str, mb_out: float) -> float:
        a, b = by[src], by[dst]
        if src == dst or a["disk"] and a["disk"] == b["disk"]:
            return (mb_in + mb_out) / min(a["speed"]["both"], b["speed"]["both"])
        return max(mb_in / a["speed"]["read"], mb_out / b["speed"]["write"])
    return step(where["books"], AMOUNT["books"], where["work"], AMOUNT["work"]) + step(where["work"], AMOUNT["work"], where["finished"], AMOUNT["finished"])


def best(rows: list[dict], cur: dict, stay: bool = False) -> dict:
    """The fastest way to share out the measured disks. Among ways that are about as fast the one with the fewest changes, then the fewest disks.
    `stay`: the books are not moved.
    {now, best: {books, work, finished}, seconds_now, seconds, change}"""
    by = {r["path"]: r for r in rows if r.get("speed")}
    if not by:
        raise ValueError("No disk could be measured")

    def fits(use: str, path: str) -> bool:
        r = by[path]
        if path == cur[use]:
            return True
        return not r["warn"] and (r["free_gb"] or 0) >= ROOM_GB
    ways = [dict(zip(AMOUNT, w)) for w in product(by, repeat=3)]
    ways = [w for w in ways if (not stay or w["books"] == cur["books"]) and all(fits(u, p) for u, p in w.items()) and (w["work"] == w["books"] or by[w["books"]].get("links", True))]
    known = all(p in by for p in cur.values())
    was = seconds(cur, by) if known else None
    if not ways:
        return {"now": cur, "best": cur, "seconds_now": was, "seconds": was, "change": False}
    top = min(seconds(w, by) for w in ways)
    near = [w for w in ways if seconds(w, by) <= top * 1.05]
    pick = min(near, key=lambda w: (sum(w[u] != cur[u] for u in w), len(set(w.values())), seconds(w, by)))
    if was is not None and was - seconds(pick, by) < GAIN * was:
        pick = cur
    return {"now": cur, "best": pick, "seconds_now": was, "seconds": seconds(pick, by), "change": pick != cur}


def run(paths: list[str], tell=lambda name: None) -> dict:
    """Measures the chosen folders, one after the other (two at once would disturb each other), and proposes. A disk that fails is reported, not used."""
    rows = [d for d in disks() if d["path"] in paths and d["ok"]]
    for d in rows:
        tell(d["name"] or d["path"])
        home = Path(d["path"])
        home = home if home.is_dir() else home.parent        # the folder "Scans" of a new drive is only made when it is chosen
        try:
            d["speed"], d["links"] = measure(home), workplace.can_link(home)
            if d["solid"] is None and d["speed"]["wait"] > 2:      # a head that has to travel
                d["solid"] = False
        except (OSError, ValueError) as e:
            d["speed"], d["failed"] = None, str(e)
    todo = moves(rows)
    return {"disks": rows, **best(rows, now()), "moves": todo, "mb": round(sum(m["mb"] for m in todo), 1)}


def apply(where: dict) -> None:
    """Sets the choice for all books. A drive that is new to jbs gets its folder first; the same folder as the books means "with the book"."""
    at = {u: str(places.adopt(where[u])) for u in ("books", "work", "finished")}
    places.set_default(at["books"])
    places.set_work("" if at["work"] == at["books"] else at["work"])
    places.set_finished("" if at["finished"] == at["books"] else at["finished"])


def moves(rows: list[dict]) -> list[dict]:
    """The books that are there already: each keeps its photos where they are, its work files and finished files go where they serve it best.
    [{name, mb, work, finished}] (only what changes; "" = with the book). Books touched last come first; what no longer fits stays as it is."""
    from . import finished as FIN, storage
    left = {r["path"]: float(r["free_gb"] or 0) for r in rows}
    out = []
    for root in sorted(places.projects(), key=lambda r: -(r / "project.db").stat().st_mtime):
        home = str(root.parent)
        if workplace.away(root) or FIN.away(root) or not any(r["path"] == home and r.get("speed") for r in rows):
            continue
        files = FIN.folder(root)
        cur = {"books": home, "work": workplace.place(root) or home, "finished": home if files.is_relative_to(root) else str(files.parent.parent)}
        mb = {"work": storage.size_mb(workplace.folder(root)), "finished": storage.size_mb(files)}
        want = best([{**r, "free_gb": left[r["path"]]} for r in rows], cur, stay=True)["best"]
        go = {u: want[u] for u in mb if want[u] != cur[u]}
        need: dict[str, float] = {}
        for u, path in go.items():
            need[path] = need.get(path, 0.0) + mb[u] / 954
        if not go or any(left[path] - gb < ROOM_GB for path, gb in need.items()):
            continue
        for path, gb in need.items():
            left[path] -= gb
        out.append({"name": root.name, "mb": round(sum(mb[u] for u in go), 1), **{u: "" if path == home else path for u, path in go.items()}})
    return out
