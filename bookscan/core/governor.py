"""How much of the computer the work may take right now.

While the camera runs, the live picture, the browser and the fans come first: an export or the work in the background
then uses fewer workers and gives way, and it takes the cores back as soon as the scan stops. The number is asked again
before every new task, so a long export follows the scan without being restarted.
"""
import os
import threading

_watch = [None]                    # () -> bool, set by the server: is a scan running
_lock = threading.Lock()


def watch_scan(fn) -> None:
    """Tell the governor how to find out whether a scan is running."""
    with _lock:
        _watch[0] = fn


def scanning() -> bool:
    fn = _watch[0]
    try:
        return bool(fn()) if fn else False
    except Exception:  # noqa: BLE001
        return False


def reserve() -> int:
    """Cores kept free for the camera and the browser while scanning."""
    return 4


def allowed(nmax: int) -> int:
    """How many tasks may run at the same moment, at most `nmax`; at least one."""
    n = max(1, int(nmax))
    if scanning():
        n = min(n, max(1, (os.cpu_count() or 4) - reserve()))
    return n


def niceness() -> int:
    """Priority offset for a worker that is started now (higher = gives way sooner)."""
    return 10 if scanning() else 0
