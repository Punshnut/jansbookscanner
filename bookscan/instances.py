"""Running web UI servers: find, stop, and never leave one behind."""
from __future__ import annotations

import json
import os
import signal
import subprocess
import threading
import time
import urllib.request


def running() -> list[tuple[int, int]]:
    """(pid, port) of every web UI server of this user."""
    try:
        out = subprocess.run(["ps", "-U", str(os.getuid()), "-o", "pid=,command="], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    found = []
    for line in out.splitlines():
        pid, _, command = line.strip().partition(" ")
        argv = command.split()
        if "bookscan" not in argv or "ui" not in argv or int(pid) == os.getpid() or "python" not in argv[0].lower():
            continue
        port = argv[argv.index("--port") + 1] if "--port" in argv[:-1] else "8765"
        found.append((int(pid), int(port) if port.isdigit() else 8765))
    return found


def stop_all(wait: float = 5.0) -> list[tuple[int, int]]:
    """Ask every server to end (a running scan is stopped cleanly); returns what was stopped."""
    found = running()
    for pid, _ in found:
        try:
            os.kill(pid, signal.SIGINT)
        except OSError:
            pass
    t = time.time()
    while time.time() - t < wait and running():
        time.sleep(0.2)
    for pid, _ in running():
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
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
        return                      # started detached on purpose (launchd)

    def watch():
        while os.getppid() == parent:
            time.sleep(every)
        shutdown()

    threading.Thread(target=watch, daemon=True).start()
