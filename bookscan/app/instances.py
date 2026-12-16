"""Running web UI servers: find, stop, and never leave one behind. Works on macOS, Linux and Windows."""
from __future__ import annotations

import json
import os
import signal
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from ..core.system import pid_alive

REGISTRY = Path(tempfile.gettempdir()) / "jansbookscanner-servers"


def register(port: int):
    REGISTRY.mkdir(exist_ok=True)
    (REGISTRY / f"{os.getpid()}.json").write_text(json.dumps({"port": port}))


def unregister():
    (REGISTRY / f"{os.getpid()}.json").unlink(missing_ok=True)


def running() -> list[tuple[int, int]]:
    """(pid, port) of every web UI server of this user."""
    found = []
    for f in REGISTRY.glob("*.json"):
        try:
            pid, port = int(f.stem), int(json.loads(f.read_text())["port"])
        except (OSError, ValueError, KeyError):
            continue
        if pid_alive(pid) and pid != os.getpid():
            found.append((pid, port))
        elif pid != os.getpid():
            f.unlink(missing_ok=True)
    return found


def _end(pid: int, sig: int):
    try:
        os.kill(pid, sig)
    except OSError:
        pass


def stop_all(wait: float = 5.0) -> list[tuple[int, int]]:
    """Ask every server to end (a running scan is stopped cleanly); returns what was stopped.

    Graceful first (interrupt, so a scan can finish), forced only for servers that ignore it.
    """
    found = running()
    for pid, _ in found:
        _end(pid, signal.SIGTERM if os.name == "nt" else signal.SIGINT)
    t = time.time()
    while time.time() - t < wait and running():
        time.sleep(0.2)
    for pid, _ in running():
        _end(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
    for pid, _ in found:
        (REGISTRY / f"{pid}.json").unlink(missing_ok=True)
    return found


def is_ours(port: int) -> bool:
    """Is a jansbookscanner UI already answering on this port?"""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=15) as r:
            return "motto" in json.load(r)
    except (OSError, ValueError):
        return False


def stop_when_orphaned(shutdown, every: float = 2.0):
    """Call `shutdown` once the starting program (terminal, test run, agent shell) has gone."""
    parent = os.getppid()
    if parent <= 1:
        return                      # started detached on purpose (launchd, systemd)

    def watch():
        while os.getppid() == parent and pid_alive(parent):
            time.sleep(every)
        shutdown()

    threading.Thread(target=watch, daemon=True).start()
