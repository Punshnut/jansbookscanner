"""Version check: is there a newer release on GitHub? One small request, at most once a day, never blocking the program.

Versions look like v2026.1.0 (year.counter.patch) and are compared number by number. The request carries no project, no
name, nothing about the computer - only a plain GET of the public "latest release" page of the repository, like opening it in
a browser. It can be switched off: set the environment variable JBS_NO_UPDATE_CHECK=1 or create the empty file
~/Scans/.no-update-check. The program then never talks to the internet by itself."""
from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.request

from .. import __version__
from .config import SCANS_ROOT

REPO = "Punshnut/jansbookscanner"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
PAGE = f"https://github.com/{REPO}/releases/latest"
EVERY = 24 * 3600
_lock = threading.Lock()
_state: dict = {"checked": 0.0, "latest": None, "error": None, "busy": False}


def parse(v: str) -> tuple[int, ...] | None:
    m = re.fullmatch(r"\s*v?(\d+)\.(\d+)(?:\.(\d+))?\s*", str(v or ""))
    return tuple(int(x or 0) for x in m.groups()) if m else None


def is_newer(latest: str, current: str = __version__) -> bool:
    a, b = parse(latest), parse(current)
    return bool(a and b and a > b)


def disabled() -> bool:
    return bool(os.environ.get("JBS_NO_UPDATE_CHECK")) or (SCANS_ROOT.expanduser() / ".no-update-check").exists()


def _fetch() -> str:
    req = urllib.request.Request(API, headers={"Accept": "application/vnd.github+json", "User-Agent": "jansbookscanner-update-check"})
    with urllib.request.urlopen(req, timeout=5) as r:
        return str(json.load(r).get("tag_name") or "")


def refresh(force: bool = False) -> None:
    """Asks GitHub in the background (not more than once a day unless forced)."""
    with _lock:
        if _state["busy"] or disabled() or (not force and time.time() - _state["checked"] < EVERY):          # (also after a failure or when nothing is published: every open page asked GitHub again and again)
            return
        _state["busy"] = True

    def work():
        """Body of the background thread: fetch the latest tag and record the result or the error type."""
        try:
            tag = _fetch()
            _state.update(latest=tag or None, error=None)
        except Exception as e:  # noqa: BLE001
            _state["error"] = f"{type(e).__name__}"
        finally:
            _state.update(checked=time.time(), busy=False)

    threading.Thread(target=work, daemon=True).start()


def status() -> dict:
    latest = _state["latest"]
    return {"current": f"v{__version__}", "latest": latest, "newer": bool(latest and is_newer(latest)), "url": PAGE,
            "enabled": not disabled(), "checking": _state["busy"], "error": _state["error"]}
