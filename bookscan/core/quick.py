"""What a look into a big folder found, kept on the inside disk (<Scans>/_quick) until something in that folder changes. On an external disk a book of a
thousand pages costs seconds to minutes when every page is asked for by itself; the date of the folder says in one look whether that is needed again.
Only for folders whose files are put there anew (written beside and renamed), never changed in place. Everything here can be deleted at any time."""
from __future__ import annotations

import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import places
from .log import swallowed
from .utils import stable_hash

SETTLED = 5.0                       # seconds: a folder that changed just now may change again within the resolution of its date (FAT: 2 s)
_known: dict[tuple[str, str], tuple[int, object]] = {}


def _file(folder: str, kind: str) -> Path:
    return places.main() / "_quick" / f"{kind}_{stable_hash(folder)}.json"


def look(folder: Path, kind: str, make):
    """`make()` (something JSON can hold) for this folder, or what it gave last time if the folder has not changed since. OSError if there is no folder."""
    at, name = os.stat(folder).st_mtime_ns, os.path.realpath(folder)
    hit = _known.get((name, kind))
    if hit and hit[0] == at:
        return hit[1]
    f = _file(name, kind)
    try:
        kept = json.loads(f.read_text(encoding="utf-8"))
        if kept["at"] == at:
            _known[(name, kind)] = (at, kept["data"])
            return kept["data"]
    except (OSError, ValueError, KeyError, TypeError):
        pass                                            # nothing kept yet, or not readable: look again
    data = make()
    if time.time() - at / 1e9 > SETTLED:
        _known[(name, kind)] = (at, data)
        write(f, {"at": at, "data": data})
    return data


def write(f: Path, d: dict) -> None:
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(f".{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(d), encoding="utf-8")
        os.replace(tmp, f)
    except OSError:
        swallowed("quick.write")                        # a full disk: it is only a shortcut


def side_by_side(work, items: list) -> list:
    """`work` for each of a few books at once, answers in the order of the items: nearly all of it is waiting for a disk."""
    if len(items) < 2:
        return [work(x) for x in items]
    with ThreadPoolExecutor(min(4, len(items)), thread_name_prefix="look") as ex:
        return list(ex.map(work, items))


class Shared:
    """A slow answer that several ask for at once (two browsers, two views) is worked out once, and all of them get it."""

    def __init__(self, make):
        self.make, self.lock, self.run = make, threading.Lock(), None

    def __call__(self):
        with self.lock:
            mine = self.run is None
            if mine:
                self.run = {"done": threading.Event()}
            run = self.run
        if not mine:
            run["done"].wait()
            if "answer" in run:
                return run["answer"]
            return self.make()                          # the other one failed: with an error of its own
        try:
            run["answer"] = self.make()
            return run["answer"]
        finally:
            with self.lock:
                self.run = None
            run["done"].set()
