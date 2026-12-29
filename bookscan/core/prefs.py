"""Settings that count for every book: <Scans>/settings.json. A project's own value goes before them, they go before
the built-in defaults. So a setting can be changed for one book or for all, and taken back at either level."""
from __future__ import annotations

import copy
import json
import os
import threading

from . import places
from .config import DEFAULTS, validate_setting

_LOCK = threading.Lock()


def _path():
    return places.main() / "settings.json"


_seen: tuple = (None, {})          # (which file in which state, what it says): asked for thousands of times, changed a few times a year


def load() -> dict:
    """What is set for all books; a value that no longer passes the check (older version, edited file) is left out."""
    global _seen
    f = _path()
    try:
        st = f.stat()
    except OSError:
        return {}
    state = (str(f), st.st_mtime_ns, st.st_size, st.st_ino)
    if _seen[0] != state:
        _seen = (state, _read(f))
    return copy.deepcopy(_seen[1])


def _read(f) -> dict:
    try:
        raw = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {}
    for key, value in raw.items() if isinstance(raw, dict) else []:
        try:
            out[key] = validate_setting(key, value)
        except (ValueError, TypeError):
            continue
    return out


def change(values: dict | None = None, reset: list | str = ()) -> dict:
    """Sets `values` and takes back `reset` (a list of keys, or "all"); everything is checked before anything is written."""
    checked = {k: validate_setting(k, v) for k, v in (values or {}).items()}
    with _LOCK:
        now = {} if reset == "all" else {k: v for k, v in load().items() if k not in set(reset)}
        now.update(checked)
        from . import places
        places.make_dirs(_path().parent)
        tmp = _path().with_suffix(".tmp")
        tmp.write_text(json.dumps(now, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, _path())
    return now


def base() -> dict:
    """The defaults as they count here: built in, with what is set for all books."""
    return {**DEFAULTS, **load()}
